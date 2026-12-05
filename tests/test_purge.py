"""Blocked student folders (R7) and deleting student uploads collected by mistake (R10)."""
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync.common import Paths, Rejected
from coursesync.collectors import batch, entry, collect_public_drive
from coursesync.ledger import Ledger, restore
from coursesync.migration import migrate
from coursesync.purge import plan_purge, apply_purge, summary
import test_m2 as fixtures
import test_drive_runtime

STUDENT_1 = fixtures.PDF.replace(b"%%EOF", b"% student one\n%%EOF")
STUDENT_2 = fixtures.PDF.replace(b"%%EOF", b"% student two\n%%EOF")
TEACHER = fixtures.PDF.replace(b"%%EOF", b"% teacher brief\n%%EOF")


class PurgeCase(unittest.TestCase):
    """Drive tree:  root/ 02_Deliveries/  Information/brief.pdf  Studio C/{R1B1_Rossi.pdf, DWG/R1B2_Bianchi.pdf, copy_of_brief.pdf}"""

    def setUp(self):
        self.d = test_drive_runtime.DriveRuntimeCase("runTest"); self.d.setUp(); self.c = self.d.c
        files = [entry("t1", "brief.pdf", "file", "info"), entry("s1", "R1B1_Rossi.pdf", "file", "studio"),
                 entry("s2", "R1B2_Bianchi.pdf", "file", "dwg"), entry("dup", "copy_of_brief.pdf", "file", "studio")]
        batches = [batch("root", None, self.c.time, [entry("delivery", "02_Deliveries", "folder", "root"),
                       entry("info", "Information", "folder", "root"), entry("studio", "Studio C", "folder", "root")], "fixture closed"),
                   batch("info", "root", self.c.time, [files[0]], "fixture closed"),
                   batch("studio", "root", self.c.time, [files[1], files[3], entry("dwg", "DWG", "folder", "studio")], "fixture closed"),
                   batch("dwg", "studio", self.c.time, [files[2]], "fixture closed")]
        # Before the block existed, Studio C was collected like any other folder (what happened on 2026-10-20).
        with patch("coursesync.inventory.blocked_folders", return_value={"02_Deliveries": True}):
            result = self.c.import_(batches, check=self.c.check(self.c.drive), identity={"folder_id": "root", "evidence": "fixture"})
            self.assertEqual(result["admission_state"], "accepted", result)
            collected = {"collection": result, "downloads": {f["remote_id"]: "https://drive.google.com/uc?id=" + f["remote_id"] for f in files}}
            transport, _ = self.d.transport({"t1": TEACHER, "s1": STUDENT_1, "s2": STUDENT_2, "dup": TEACHER})
            downloads = self.d.run_downloads(collected, transport, limit=10)
        self.assertTrue(all(x["receipt"]["admission_state"] == "accepted" for x in downloads), downloads)
        self.paths = Paths(self.c.root)

    def tearDown(self): self.d.tearDown()

    def original(self, remote):
        return self.c.l.one("""SELECT a.path FROM resource_versions v JOIN resources r ON r.resource_id=v.resource_id
            JOIN artifacts a ON a.artifact_id=v.original_ref WHERE r.remote_resource_id=?""", (remote,))[0]

    def test_apply_removes_read_only_library_links(self):
        from coursesync import library
        library.build(self.paths, library.plan(self.c.l.db))   # originals become read-only, with a second name in the library
        student = self.c.root / self.original("s1")
        self.assertFalse(student.stat().st_mode & 0o200)
        apply_purge(self.c.l, self.paths, plan_purge(self.c.l, self.paths, self.c.drive, "studio"))
        self.assertFalse(student.exists())
        names = [p.name for p in (self.c.root / "data/library").rglob("*") if p.is_file()]
        self.assertNotIn("R1B1_Rossi.pdf", names); self.assertNotIn("R1B2_Bianchi.pdf", names)
        self.assertIn("brief.pdf", names)
        for p in (self.c.root / "data").rglob("*"):
            if p.is_file(): p.chmod(0o666)   # let the test folder be removed

    def test_dry_run_changes_nothing(self):
        before = sorted(p for p in (self.c.root / "data").rglob("*") if p.is_file())
        s = summary(plan_purge(self.c.l, self.paths, self.c.drive, "studio"), False)
        # The teacher's copy inside the blocked folder has its own original: it goes too (review 2026-12-05); the
        # teacher's brief in Information keeps its own original, staging copy and prepared copy.
        self.assertEqual((s["files"], s["versions"], s["originals_to_delete"], s["originals_kept_shared"]), (3, 3, 3, 0))
        self.assertEqual(s["staging_copies"], 2)
        self.assertEqual(sorted(p for p in (self.c.root / "data").rglob("*") if p.is_file()), before)
        self.assertEqual(self.c.l.one("SELECT count(*) FROM purges")[0], 0)

    def test_apply_deletes_only_student_files_and_records_them(self):
        teacher = self.original("t1")
        r = apply_purge(self.c.l, self.paths, plan_purge(self.c.l, self.paths, self.c.drive, "studio"))
        self.assertTrue(r["applied"])
        self.assertFalse((self.c.root / self.original("s1")).exists())
        self.assertFalse((self.c.root / self.original("s2")).exists())
        self.assertTrue((self.c.root / teacher).exists(), "shared teacher content must stay")
        staged = [p.read_bytes() for p in (self.c.root / "data/staging").rglob("*") if p.is_file()]
        self.assertNotIn(STUDENT_1, staged); self.assertNotIn(STUDENT_2, staged); self.assertIn(TEACHER, staged)
        rows = self.c.l.db.execute("SELECT original_deleted, count(*) FROM purges GROUP BY 1 ORDER BY 1").fetchall()
        self.assertEqual([tuple(x) for x in rows], [(1, 3)])
        self.assertEqual(len(list((self.c.root / "data/logs/purge").iterdir())), 1)

    def test_prepared_copies_of_student_files_go_too(self):
        """R10: originals "and any temporary copies"; a converted copy shared with a kept file stays."""
        sha = lambda remote: self.c.l.one("""SELECT v.content_sha256 FROM resource_versions v JOIN resources r
            ON r.resource_id=v.resource_id WHERE r.remote_resource_id=?""", (remote,))[0]
        student, teacher = self.c.root / "data/prepared" / sha("s1"), self.c.root / "data/prepared" / sha("dup")
        for folder in (student, teacher):
            (folder / "members").mkdir(parents=True); (folder / "members/a.pdf").write_bytes(b"x"); (folder / "manifest.json").write_text("{}")
        r = apply_purge(self.c.l, self.paths, plan_purge(self.c.l, self.paths, self.c.drive, "studio"))
        self.assertEqual(r["prepared_copies"], 1)
        self.assertFalse(student.exists()); self.assertTrue(teacher.exists())

    def test_running_again_is_safe(self):
        apply_purge(self.c.l, self.paths, plan_purge(self.c.l, self.paths, self.c.drive, "studio"))
        again = apply_purge(self.c.l, self.paths, plan_purge(self.c.l, self.paths, self.c.drive, "studio"))
        self.assertEqual(again["already_recorded"], 3)
        self.assertEqual(self.c.l.one("SELECT count(*) FROM purges")[0], 3)

    def test_interrupted_purge_is_finished_by_the_next_run(self):
        plan = plan_purge(self.c.l, self.paths, self.c.drive, "studio")
        with patch("pathlib.Path.unlink", side_effect=OSError("power cut")):
            with self.assertRaises(OSError): apply_purge(self.c.l, self.paths, plan)
        self.assertEqual(self.c.l.one("SELECT count(*) FROM purges")[0], 3)  # recorded before deleting
        self.assertTrue((self.c.root / self.original("s1")).exists())
        apply_purge(self.c.l, self.paths, plan_purge(self.c.l, self.paths, self.c.drive, "studio"))
        self.assertFalse((self.c.root / self.original("s1")).exists())

    def test_backup_and_restore_skip_purged_originals(self):
        apply_purge(self.c.l, self.paths, plan_purge(self.c.l, self.paths, self.c.drive, "studio"))
        name = "data/backups/after-purge"
        self.c.l.backup(name)
        restored = restore(self.c.root, name, "data/restored-after-purge")
        self.assertGreater(restored["file_count"], 0)

    def test_refuses_folders_that_are_not_blocked(self):
        with self.assertRaisesRegex(Rejected, "folder_not_blocked"): plan_purge(self.c.l, self.paths, self.c.drive, "info")
        with self.assertRaisesRegex(Rejected, "unknown_drive_folder"): plan_purge(self.c.l, self.paths, self.c.drive, "nope")

    def test_a_folder_blocked_by_decision_can_be_purged(self):
        # D64: a sub-folder of student uploads found later is blocked with `drive-folders`, then purged.
        from coursesync.folders import decide
        decide(self.c.l, self.c.drive, "dwg", "collect", "user", "looked fine")
        with self.assertRaisesRegex(Rejected, "folder_not_blocked"): plan_purge(self.c.l, self.paths, self.c.drive, "dwg")
        decide(self.c.l, self.c.drive, "dwg", "block", "user", "classmates' uploads")
        r = apply_purge(self.c.l, self.paths, plan_purge(self.c.l, self.paths, self.c.drive, "dwg"))
        self.assertEqual((r["files"], r["originals_to_delete"]), (1, 1))
        self.assertFalse((self.c.root / self.original("s2")).exists())
        self.assertTrue((self.c.root / self.original("s1")).exists(), "only the blocked sub-folder is purged")

    def test_purge_records_cannot_be_changed(self):
        apply_purge(self.c.l, self.paths, plan_purge(self.c.l, self.paths, self.c.drive, "studio"))
        with self.assertRaises(sqlite3.DatabaseError): self.c.l.db.execute("UPDATE purges SET reason='x'")
        with self.assertRaises(sqlite3.DatabaseError): self.c.l.db.execute("DELETE FROM purges")

    def test_blocked_folder_contents_are_rejected_by_inventory(self):
        c = self.c
        result = c.import_([batch("root", None, c.time, [entry("delivery", "02_Deliveries", "folder", "root"),
                                entry("studio", "Studio C", "folder", "root")], "fixture closed"),
                            batch("studio", "root", c.time, [entry("s3", "R2B1_Verdi.pdf", "file", "studio")], "fixture closed")],
                           check=c.check(c.drive), identity={"folder_id": "root", "evidence": "fixture"})
        self.assertEqual(result["reason_code"], "excluded_subtree_was_traversed")


class ListingFromBeforeTheBlockCase(unittest.TestCase):
    """Regression (2026-10-20): a file still waiting since a listing that went into Studio C (before it was
    blocked) could not be downloaded later, because the old listing was re-checked against the new block."""

    def setUp(self):
        self.d = test_drive_runtime.DriveRuntimeCase("runTest"); self.d.setUp(); self.c = self.d.c

    def tearDown(self): self.d.tearDown()

    def test_old_listing_does_not_block_a_later_download(self):
        c = self.c
        root = [entry("delivery", "02_Deliveries", "folder", "root"), entry("info", "Information", "folder", "root"), entry("studio", "Studio C", "folder", "root")]
        brief = entry("t1", "brief.pdf", "file", "info")
        with patch("coursesync.inventory.blocked_folders", return_value={"02_Deliveries": True}):
            old = c.import_([batch("root", None, c.time, root, "end"), batch("info", "root", c.time, [brief], "end"),
                             batch("studio", "root", c.time, [entry("s1", "R1B1_Rossi.pdf", "file", "studio")], "end")],
                            check=c.check(c.drive), identity={"folder_id": "root", "evidence": "fixture"})
        self.assertEqual(old["admission_state"], "accepted", old)
        new = c.import_([batch("root", None, c.time, root, "end"), batch("info", "root", c.time, [brief], "end")],
                        check=c.check(c.drive), identity={"folder_id": "root", "evidence": "fixture"})
        self.assertEqual(new["scan_state"], "complete", new)
        collected = {"collection": new, "downloads": {"t1": "https://drive.google.com/uc?id=t1"}}
        out = self.d.run_downloads(collected, self.d.transport({"t1": TEACHER})[0], limit=1)
        self.assertEqual(out[0]["receipt"]["admission_state"], "accepted", out)


class BlockedFolderCollectorCase(unittest.TestCase):
    def listing(self, root_entries):
        html = fixtures.AdapterCase("runTest").html; seen = []
        class Public:
            def body(self, url):
                folder = url.split("id=")[1]; seen.append(folder)
                return html(root_entries) if folder == "root" else html([])
        result, _ = collect_public_drive({"folder_id": "root", "blocked_folders": [{"name": "02_Deliveries", "must_exist": True}, {"name": "Studio C", "must_exist": False}]}, lambda: "2026-10-20T10:00:00.000Z", lambda f, b: None, Public())
        return result, seen

    def test_studio_c_is_never_opened(self):
        result, seen = self.listing([("delivery", "02_Deliveries"), ("studio", "Studio C"), ("safe", "01_Information")])
        self.assertEqual(seen, ["root", "safe"]); self.assertEqual(result["gaps"], [])

    def test_studio_c_may_be_missing_but_deliveries_may_not(self):
        result, seen = self.listing([("delivery", "02_Deliveries"), ("safe", "01_Information")])
        self.assertEqual(seen, ["root", "safe"]); self.assertEqual(result["gaps"], [])
        result, seen = self.listing([("safe", "01_Information")])
        self.assertEqual(seen, ["root"]); self.assertEqual(result["gaps"][0]["code"], "excluded_subtree_ambiguous")

    def test_two_folders_with_a_blocked_name_stop_the_scan(self):
        result, seen = self.listing([("delivery", "02_Deliveries"), ("s1", "Studio C"), ("s2", "Studio C"), ("safe", "Info")])
        self.assertEqual(seen, ["root"]); self.assertEqual(result["gaps"][0]["reference"], "Studio C")


class MigrationToV3Case(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="migration3-", dir=fixtures.TEST_ROOT)); (self.root / "data").mkdir()
        c = sqlite3.connect(self.root / "data/state.sqlite3")
        c.executescript((ROOT / "src/coursesync/schema.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "src/coursesync/migrations/002_collection.sql").read_text(encoding="utf-8"))
        c.execute("INSERT INTO schema_meta VALUES(2,'fixture')"); c.commit(); c.close()

    def tearDown(self): shutil.rmtree(self.root)

    def test_v2_ledger_upgrades_with_a_database_backup(self):
        with self.assertRaisesRegex(Rejected, "incompatible_schema"): Ledger(self.root)
        r = migrate(self.root)
        self.assertEqual([(s["from"], s["to"]) for s in r["steps"]], [(2, 3), (3, 4)]); self.assertEqual(r["to"], 4)
        self.assertTrue((self.root / r["database_backup"]).is_file())
        l = Ledger(self.root)
        try:
            self.assertEqual(l.version, 4); self.assertEqual(l.one("SELECT count(*) FROM purges")[0], 0)
        finally: l.close()
        self.assertFalse(migrate(self.root)["changed"])

    def test_failed_v3_migration_leaves_v2(self):
        original = Path.read_text
        def read(path, *a, **kw):
            return original(path, *a, **kw) + "\nINVALID SQL;" if path.name == "003_purges.sql" else original(path, *a, **kw)
        with patch.object(Path, "read_text", read):
            with self.assertRaises(sqlite3.Error): migrate(self.root)
        c = sqlite3.connect(self.root / "data/state.sqlite3")
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 2)
        self.assertEqual(c.execute("SELECT count(*) FROM sqlite_master WHERE name='purges'").fetchone()[0], 0); c.close()


if __name__ == "__main__": unittest.main()
