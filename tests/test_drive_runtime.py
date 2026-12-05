import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Rejected
from coursesync.collectors import batch, entry, export_url
from coursesync.drive_runtime import collect_drive, download_drive, settings_for
from coursesync.folders import decide
import test_m2 as fixtures


class DriveRuntimeCase(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.CollectionCase("runTest"); self.c.setUp()

    def tearDown(self): self.c.tearDown()

    def session(self, fail_commit=None):
        c = self.c
        def submit(op, **fields):
            if op == "register_download" and fail_commit is not None:
                if fail_commit: c.call(op, **fields)
                raise Rejected("storage_or_contract_error")
            return c.call(op, **fields)
        return SimpleNamespace(submit=submit, call=lambda msg: c.l.query(msg["kind"], msg["ref"]))

    def collection(self, files):
        c = self.c
        result = c.import_([batch("root", None, c.time, files + [entry("delivery", "02_Deliveries", "folder", "root")], "fixture closed")], check=c.check(c.drive), identity={"folder_id": "root", "evidence": "fixture"})
        self.assertEqual(result["admission_state"], "accepted", result)
        return {"collection": result, "downloads": {f["remote_id"]: "https://drive.google.com/uc?id=" + f["remote_id"] for f in files}}

    def transport(self, contents=None):
        seen = []
        def download(url, destination, expected_size=None):
            remote = url.split("id=")[1] if "id=" in url else url.split("/d/")[1].split("/")[0]; seen.append(remote)
            raw = (contents or {}).get(remote, fixtures.PDF)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(raw, Exception): raise raw
            destination.write_bytes(raw)
            return {"path": str(destination), "size": len(raw)}
        return SimpleNamespace(download=download), seen

    def run_downloads(self, collected, transport=None, **kw):
        return download_drive(self.session(), self.c.root, collected, transport=transport or self.transport()[0], clock=lambda: self.c.time, **kw)

    def test_exact_staging_selection(self):
        c = self.c
        collected = self.collection([entry("one", "one.pdf", "file", "root"), entry("two", "two.pdf", "file", "root")])
        transport, seen = self.transport()
        result = self.run_downloads(collected, transport, limit=3, selected_ids=["two"])
        self.assertEqual(seen, ["two"]); self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["receipt"]["admission_state"], "accepted")
        self.assertTrue((c.root / "data/staging" / result[0]["attempt_id"] / "original.pdf").is_file())
        self.assertEqual(c.l.one("SELECT count(*) FROM external_actions WHERE state!='ended'")[0], 0)

    def test_native_google_doc_is_exported_as_pdf(self):
        c = self.c
        collected = self.collection([entry("native", "INSTRUCTION", "file", "root", mime_type="application/vnd.google-apps.document")])
        self.assertEqual(c.l.one("SELECT state FROM verification_obligations v JOIN resources r ON v.resource_id=r.resource_id WHERE r.remote_resource_id='native'")[0], "pending")
        collected["downloads"]["native"] = export_url("document", "native")
        transport, seen = self.transport()
        result = self.run_downloads(collected, transport, limit=1)
        self.assertEqual(seen, ["native"])
        self.assertEqual(result[0]["receipt"]["admission_state"], "accepted", result)
        self.assertTrue((c.root / "data/staging" / result[0]["attempt_id"] / "original.pdf").is_file())
        self.assertEqual(c.l.one("SELECT v.processing_policy FROM resource_versions v JOIN resources r ON r.resource_id=v.resource_id WHERE r.remote_resource_id='native'")[0], "read")

    def test_html_failure_retained_and_next_blob_completes(self):
        c = self.c
        collected = self.collection([entry("bad", "bad.pdf", "file", "root"), entry("good", "good.pdf", "file", "root")])
        result = self.run_downloads(collected, self.transport({"bad": b"<html>Permission or confirmation page</html>"})[0], limit=2)
        self.assertEqual(result[0]["receipt"]["reason_code"], "html_instead_of_file")
        self.assertEqual(result[1]["receipt"]["admission_state"], "accepted")
        self.assertEqual(c.l.one("SELECT count(*) FROM attempts WHERE state='failed' AND error_code='html_instead_of_file'")[0], 1)
        self.assertEqual(c.l.one("SELECT count(*) FROM resource_versions")[0], 1)

    def test_transfer_failure_settles_and_does_not_retry(self):
        c = self.c
        collected = self.collection([entry("bad", "bad.pdf", "file", "root"), entry("good", "good.pdf", "file", "root")])
        transport, seen = self.transport({"bad": Rejected("http_403")})
        result = self.run_downloads(collected, transport, limit=2)
        self.assertEqual(seen, ["bad", "good"])
        self.assertEqual(result[0]["reason_code"], "http_403")
        self.assertEqual(result[1]["receipt"]["admission_state"], "accepted")
        self.assertEqual(c.l.one("SELECT count(*) FROM attempts WHERE state IN('prepared','running','unknown')")[0], 0)

    def test_paused_temporary_failure_is_retried_once_after_gap(self):
        # D69: a transfer cut off by the network pauses the file; a check 1 minute later leaves it alone,
        # the next day's check tries it once more and saves it.
        c = self.c
        files = [entry("bad", "bad.pdf", "file", "root")]
        transport, seen = self.transport({"bad": Rejected("network_unavailable")})
        self.assertEqual(self.run_downloads(self.collection(files), transport)[0]["reason_code"], "network_unavailable")
        self.assertEqual(c.l.one("SELECT state FROM tasks WHERE stage='download'")[0], "paused")
        c.time = "2026-10-19T10:01:00.000Z"
        transport, seen = self.transport()
        self.assertEqual(self.run_downloads(self.collection(files), transport), []); self.assertEqual(seen, [])
        c.new_run("2026-10-20T10:00:00.000Z")
        result = self.run_downloads(self.collection(files), transport)
        self.assertEqual(seen, ["bad"]); self.assertEqual(result[0]["receipt"]["admission_state"], "accepted", result)
        self.assertEqual(c.l.one("SELECT count(*) FROM resource_versions")[0], 1)

    def test_retries_stop_after_three(self):
        c = self.c
        files = [entry("bad", "bad.pdf", "file", "root")]
        transport, seen = self.transport({"bad": Rejected("network_unavailable")})
        self.run_downloads(self.collection(files), transport)
        for day in ("20", "21", "22", "23"):
            c.new_run(f"2026-10-{day}T10:00:00.000Z")
            self.run_downloads(self.collection(files), transport)
        self.assertEqual(seen, ["bad"] * 4)   # the first try and three retries; nothing on the 23rd
        self.assertEqual(c.l.one("SELECT state FROM tasks WHERE stage='download'")[0], "paused")

    def test_paused_failure_that_needs_a_person_stays_paused(self):
        c = self.c
        files = [entry("bad", "bad.pdf", "file", "root")]
        self.run_downloads(self.collection(files), self.transport({"bad": Rejected("http_403")})[0])
        c.new_run("2026-10-21T10:00:00.000Z")
        transport, seen = self.transport()
        self.assertEqual(self.run_downloads(self.collection(files), transport), []); self.assertEqual(seen, [])
        self.assertEqual(c.l.one("SELECT state FROM tasks WHERE stage='download'")[0], "paused")

    def test_current_md5_mismatch_cannot_publish_version(self):
        collected = self.collection([entry("one", "one.pdf", "file", "root", md5="0" * 32)])
        result = self.run_downloads(collected)
        self.assertEqual(result[0]["receipt"]["reason_code"], "remote_md5_mismatch")
        self.assertEqual(self.c.l.one("SELECT count(*) FROM resource_versions")[0], 0)

    def test_admission_error_before_commit_is_failed_safely(self):
        collected = self.collection([entry("one", "one.pdf", "file", "root")])
        result = download_drive(self.session(False), self.c.root, collected, transport=self.transport()[0], clock=lambda: self.c.time)
        self.assertEqual(result[0]["receipt"]["reason_code"], "download_admission_storage_or_contract_error")
        self.assertEqual(self.c.l.one("SELECT state FROM attempts")[0], "failed")

    def test_admission_error_after_commit_uses_actual_receipt(self):
        collected = self.collection([entry("one", "one.pdf", "file", "root")])
        result = download_drive(self.session(True), self.c.root, collected, transport=self.transport()[0], clock=lambda: self.c.time)
        self.assertEqual(result[0]["receipt"]["admission_state"], "accepted")
        self.assertEqual(self.c.l.one("SELECT count(*) FROM resource_versions")[0], 1)
        self.assertEqual(self.c.l.one("SELECT state FROM attempts")[0], "completed")

    def test_wrong_source_is_rejected_before_network(self):
        with self.assertRaisesRegex(Rejected, "drive_source_selection_required"):
            settings_for(self.c.root, "config/test.json", self.c.school)

    def test_real_coordinator_collection_closes_action_and_keeps_exclusion(self):
        from urllib.parse import parse_qs, urlsplit
        c = self.c; seen = []; html = fixtures.AdapterCase("runTest").html
        class Public:
            def body(self, url):
                folder = parse_qs(urlsplit(url).query)["id"][0]; seen.append(folder)
                return html([("delivery", "02_Deliveries"), ("safe", "Information")]) if folder == "root" else html([])
        with patch("coursesync.drive_runtime.now", side_effect=lambda: c.time):
            first = collect_drive(self.session(), c.root, "config/test.json", c.drive, time.monotonic() + 60, Public())
        # A brand-new source: its top-level folders are new, so they are held until decided (R8).
        self.assertEqual(seen, ["root"])
        self.assertEqual(first["collection"]["scan_state"], "incomplete")
        self.assertIn({"code": "folder_held", "reference": "safe"}, first["collection"]["gaps"])
        decide(c.l, c.drive, "safe", "collect", "user", "teacher material")
        seen.clear()
        with patch("coursesync.drive_runtime.now", side_effect=lambda: c.time):
            result = collect_drive(self.session(), c.root, "config/test.json", c.drive, time.monotonic() + 60, Public())
        self.assertEqual(seen, ["root", "safe"])
        self.assertEqual(result["collection"]["scan_state"], "complete")
        self.assertEqual(c.l.one("SELECT count(*) FROM external_actions WHERE state!='ended'")[0], 0)
        self.assertTrue(Path(result["download_map"]).is_file())

    def test_a_renamed_hand_in_folder_does_not_stop_the_scan(self):
        """Review 2026-12-05: once its ID is known, a renamed 02_Deliveries is skipped by ID, not a reason to stop."""
        from urllib.parse import parse_qs, urlsplit
        c = self.c; seen = []; html = fixtures.AdapterCase("runTest").html; name = ["02_Deliveries"]
        class Public:
            def body(self, url):
                folder = parse_qs(urlsplit(url).query)["id"][0]; seen.append(folder)
                return html([("delivery", name[0]), ("safe", "Information")]) if folder == "root" else html([])
        with patch("coursesync.drive_runtime.now", side_effect=lambda: c.time):
            collect_drive(self.session(), c.root, "config/test.json", c.drive, time.monotonic() + 60, Public())
        decide(c.l, c.drive, "safe", "collect", "user", "teacher material")
        name[0] = "02_Deliveries_closed"; seen.clear()
        with patch("coursesync.drive_runtime.now", side_effect=lambda: c.time):
            result = collect_drive(self.session(), c.root, "config/test.json", c.drive, time.monotonic() + 60, Public())
        self.assertEqual(seen, ["root", "safe"])   # the renamed hand-in folder is still never opened
        self.assertEqual(result["collection"]["scan_state"], "complete")

    def test_a_held_folder_stays_held_until_decided(self):
        """Review 2026-12-05: the held folder was listed, so the next check took it as known and opened it."""
        from urllib.parse import parse_qs, urlsplit
        c = self.c; seen = []; html = fixtures.AdapterCase("runTest").html
        class Public:
            def body(self, url):
                folder = parse_qs(urlsplit(url).query)["id"][0]; seen.append(folder)
                return html([("delivery", "02_Deliveries"), ("safe", "Uploads")]) if folder == "root" else html([])
        for _ in range(2):
            seen.clear()
            with patch("coursesync.drive_runtime.now", side_effect=lambda: c.time):
                result = collect_drive(self.session(), c.root, "config/test.json", c.drive, time.monotonic() + 60, Public())
            self.assertEqual(seen, ["root"])
            self.assertIn({"code": "folder_held", "reference": "safe"}, result["collection"]["gaps"])
            self.assertEqual(result["collection"]["scan_state"], "incomplete")


if __name__ == "__main__": unittest.main()
