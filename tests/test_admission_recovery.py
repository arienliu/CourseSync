import sys
import sqlite3
import unittest
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Rejected, encoded, sha, uid
from coursesync.school_runtime import collect_school, download_school
import test_m1 as m1
import test_m2 as m2


class SchoolAdmissionCase(unittest.TestCase):
    def setUp(self):
        self.case = m2.CollectionCase("runTest"); self.case.setUp()

    def tearDown(self): self.case.tearDown()

    def execute(self, committed):
        c = self.case
        item = c.file(remote="123")
        collection = {"collector_version": "fixture", "identity": {"course_code": "01TEST", "academic_year": "2026/27", "teaching_assignment_id": "100", "evidence": "fixture"}, "batches": c.school_batches([item]), "gaps": []}
        def submit(op, **fields):
            if op == "register_download":
                if committed: c.call(op, **fields)
                raise Rejected("storage_or_contract_error")
            return c.call(op, **fields)
        def download(url, destination, head):
            destination.parent.mkdir(parents=True); destination.write_bytes(m2.PDF)
            return {"path": str(destination), "size": len(m2.PDF), "sha256": sha(m2.PDF), "acquired_at": c.time}
        session = SimpleNamespace(submit=submit, call=lambda msg: c.l.query(msg["kind"], msg["ref"]))
        browser = SimpleNamespace(collect=lambda *args: (collection, {"123": "https://file.didattica.polito.it/dl/MATDID/123"}, {"123": item["metadata"]["head"]}), download=download)
        collected = collect_school(session, c.root, "config/test.json", c.school, browser, float("inf"))
        return download_school(session, c.root, collected, browser, 1)

    def test_guard_error_before_commit_settles_ended_attempt(self):
        result = self.execute(False); c = self.case
        self.assertEqual(result[0]["reason_code"], "download_admission_storage_or_contract_error")
        self.assertEqual(c.l.one("SELECT state FROM attempts")[0], "failed")
        self.assertEqual(c.l.one("SELECT count(*) FROM external_actions WHERE state!='ended'")[0], 0)
        c.ok("finish_run", scope_note="Admission failed safely; original staging retained")

    def test_guard_error_after_commit_recovers_real_receipt(self):
        result = self.execute(True); c = self.case
        self.assertEqual(result[0]["receipt"]["admission_state"], "accepted")
        self.assertEqual(c.l.one("SELECT state FROM attempts")[0], "completed")
        self.assertEqual(c.l.one("SELECT count(*) FROM resource_versions")[0], 1)
        self.assertEqual(c.l.one("SELECT count(*) FROM attempts WHERE state='failed'")[0], 0)


class SQLiteAdmissionCase(unittest.TestCase):
    def test_read_lock_commit_failure_keeps_input_and_is_replayable(self):
        c = m1.LocalCase("runTest"); c.setUp(); reader = None
        try:
            path = c.root / "input/sample.pdf"
            task = c.accepted("create_download", source_id=c.source, remote_resource_id="lock-fixture", display_name="sample.pdf", input_revision="one", observed_at=c.time)["task_id"]
            attempt = c.start(task)
            body = dict(contract_version=1, request_id=uid("J"), operation="register_download", run_id=c.run,
                task_id=task, attempt_id=attempt["attempt_id"], path=str(path), download_complete=True,
                acquired_at=c.time, expected_size=len(m1.PDF), expected_sha256=sha(m1.PDF),
                processing_policy="read", policy_revision="fixture", policy_basis="Controlled SQLite commit failure")
            reader = sqlite3.connect(c.l.path); reader.execute("BEGIN")
            reader.execute("SELECT count(*) FROM tasks").fetchone()
            c.l.db.execute("PRAGMA busy_timeout=1")
            with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                c.service.submit(encoded(body))
            reader.rollback(); reader.close(); reader = None
            self.assertEqual(c.l.one("SELECT count(*) FROM resource_versions")[0], 0)
            self.assertEqual(c.l.one("SELECT state FROM attempts")[0], "running")
            self.assertTrue(list((c.root / "data/originals").rglob("original.pdf")))
            saved = c.service.submit(encoded(body))
            self.assertEqual(saved["admission_state"], "accepted")
            self.assertEqual(c.l.one("SELECT count(*) FROM resource_versions")[0], 1)
            self.assertEqual(c.l.one("SELECT count(*) FROM content_observations")[0], 1)
        finally:
            if reader is not None: reader.close()
            c.tearDown()


if __name__ == "__main__": unittest.main()
