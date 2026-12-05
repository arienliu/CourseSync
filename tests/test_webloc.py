import plistlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync.common import Rejected, sha
from coursesync.storage import validate_file
import test_m1 as fixtures

TEST_ROOT = ROOT / "data/m1-tests"


class WeblocCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="webloc-", dir=TEST_ROOT))

    def tearDown(self):
        assert self.root.resolve().is_relative_to(TEST_ROOT.resolve())
        shutil.rmtree(self.root)

    def test_binary_and_xml_links_preserve_original_bytes(self):
        path = self.root / "link.webloc"
        for fmt in (plistlib.FMT_BINARY, plistlib.FMT_XML):
            with self.subTest(format=fmt):
                raw = plistlib.dumps({"URL": "https://example.invalid/saved-reference"}, fmt=fmt)
                path.write_bytes(raw)
                with patch("urllib.request.urlopen", side_effect=AssertionError("Saved link is data only")):
                    data, checksum, media, suffix = validate_file(path, len(raw), sha(raw))
                self.assertEqual(data, raw); self.assertEqual(path.read_bytes(), raw)
                self.assertEqual(checksum, sha(raw)); self.assertEqual(suffix, ".webloc")
                self.assertEqual(media, "application/x-plist")

    def test_malformed_and_missing_url_remain_rejected(self):
        path = self.root / "bad.webloc"
        examples = [b"bplist00broken", b"not a plist", b"<?xml version='1.0'?><plist><dict>",
                    plistlib.dumps([]), plistlib.dumps({"URL": 42}), plistlib.dumps({"URL": " "})]
        for raw in examples:
            with self.subTest(raw=raw[:16]):
                path.write_bytes(raw)
                with self.assertRaises(Rejected): validate_file(path)

    def test_other_text_encoding_rule_remains_strict(self):
        path = self.root / "ordinary.txt"; path.write_bytes(b"\xff\xfe\x00")
        with self.assertRaisesRegex(Rejected, "invalid_text_encoding"): validate_file(path)
        path.write_bytes(b"PK\x03\x04\x00\x00\xe9binary")   # not UTF-8, and control bytes rule out cp1252
        with self.assertRaisesRegex(Rejected, "invalid_text_encoding"): validate_file(path)

    def test_older_windows_text_is_accepted(self):
        """Review 2026-12-05: a DXF or Notepad file in the older Windows encoding was refused and never arrived."""
        for name, raw in (("plan.dxf", "  0\r\nSECTION\r\n999\r\nCittà – progetto\r\n".encode("cp1252")),
                          ("notes.txt", "Università\r\n".encode("utf-16")),
                          ("plan2.dxf", b"AutoCAD Binary DXF\r\n\x1a\x00\x00\x01"),
                          ("ctr.txt", "Tratto\x00 CTR\r\n".encode("utf-8"))):   # a real teacher file had a stray NUL
            with self.subTest(name=name):
                path = self.root / name; path.write_bytes(raw)
                self.assertEqual(validate_file(path)[2], "text/plain")


class WeblocRecoveryCase(unittest.TestCase):
    def test_original_task_local_recovery_preserves_failure_and_acquisition(self):
        case = fixtures.LocalCase("runTest"); case.setUp()
        try:
            raw = plistlib.dumps({"URL": "https://example.invalid/reference"}, fmt=plistlib.FMT_BINARY)
            path = case.root / "input/reference.webloc"; path.write_bytes(raw)
            acquired = case.time
            task = case.accepted("create_download", source_id=case.source, remote_resource_id="saved-link",
                display_name="reference.webloc", input_revision="original", observed_at=acquired)["task_id"]
            old_attempt = case.start(task)
            fields = dict(task_id=task, path=str(path), download_complete=True, acquired_at=acquired,
                expected_size=len(raw), expected_sha256=sha(raw), processing_policy="save_only",
                policy_revision="storage-v0.10", policy_basis="Saved reference only")
            with patch("coursesync.service.validate_file", side_effect=Rejected("invalid_text_encoding")):
                rejected = case.call("register_download", attempt_id=old_attempt["attempt_id"], **fields)
            self.assertEqual(rejected["admission_state"], "rejected")
            case.accepted("fail_attempt", attempt_id=old_attempt["attempt_id"], category="resource",
                error_code="invalid_text_encoding", evidence="Original validation ended")
            history = dict(case.l.one("SELECT * FROM attempts WHERE attempt_id=?", (old_attempt["attempt_id"],)))
            case.time = "2026-10-19T10:01:00.000Z"
            case.accepted("resume_task", task_id=task, evidence="Binary plist support verified; same saved input and original acquisition")
            attempt = case.start(task)
            saved = case.accepted("register_download", attempt_id=attempt["attempt_id"], **fields)
            self.assertEqual(saved["acquired_at"], acquired)
            self.assertEqual(saved["reading_state"], "not_applicable")
            self.assertEqual(case.l.one("SELECT count(*) FROM tasks")[0], 1)
            self.assertEqual(case.l.one("SELECT state FROM tasks WHERE task_id=?", (task,))[0], "completed")
            self.assertEqual(dict(case.l.one("SELECT * FROM attempts WHERE attempt_id=?", (old_attempt["attempt_id"],))), history)
            version = case.l.one("SELECT original_ref FROM resource_versions WHERE version_id=?", (saved["version_id"],))
            self.assertEqual(case.l.verify_artifact(version["original_ref"]), raw)
        finally:
            case.tearDown()


if __name__ == "__main__": unittest.main()
