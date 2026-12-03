"""Cleaning up temporary download copies (M2.5 step 6): only exact copies of verified archived originals go."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Paths
from coursesync.collectors import entry
from coursesync.staging import plan_staging, apply_staging, summary
import test_m2 as fixtures
import test_drive_runtime


class StagingCleanupCase(unittest.TestCase):
    def setUp(self):
        self.d = test_drive_runtime.DriveRuntimeCase("runTest"); self.d.setUp(); self.c = self.d.c
        collected = self.d.collection([entry("one", "one.pdf", "file", "root")])
        self.out = self.d.run_downloads(collected, limit=1)
        self.paths = Paths(self.c.root)
        self.staged = self.c.root / "data/staging" / self.out[0]["attempt_id"] / "original.pdf"
        self.original = self.c.root / self.c.l.one("SELECT a.path FROM resource_versions v JOIN artifacts a ON a.artifact_id=v.original_ref")[0]

    def tearDown(self): self.d.tearDown()

    def test_dry_run_changes_nothing(self):
        s = summary(plan_staging(self.c.l, self.paths), False)
        self.assertEqual((s["delete_files"], s["keep_files"]), (1, 0))
        self.assertTrue(self.staged.is_file())

    def test_archived_copy_is_deleted_and_original_kept(self):
        apply_staging(self.paths, plan_staging(self.c.l, self.paths))
        self.assertFalse(self.staged.exists()); self.assertFalse(self.staged.parent.exists())
        self.assertTrue(self.original.is_file())
        self.assertEqual(len(list((self.c.root / "data/logs/staging").iterdir())), 1)

    def test_empty_attempt_folders_are_removed(self):
        empty = self.c.root / "data/staging/Afailed"; empty.mkdir(parents=True)
        apply_staging(self.paths, plan_staging(self.c.l, self.paths))
        self.assertFalse(empty.exists())

    def test_unarchived_file_is_kept(self):
        stray = self.c.root / "data/staging/Aunknown/original.pdf"; stray.parent.mkdir(parents=True)
        stray.write_bytes(fixtures.PDF.replace(b"%%EOF", b"% never archived\n%%EOF"))
        plan = plan_staging(self.c.l, self.paths)
        apply_staging(self.paths, plan)
        self.assertTrue(stray.is_file())
        self.assertEqual(plan["keep"][0]["why"], "no verified archived original with the same content")

    def test_copy_whose_original_is_damaged_is_kept(self):
        self.original.write_bytes(b"damaged")
        plan = plan_staging(self.c.l, self.paths)
        self.assertEqual(plan["delete"], []); self.assertEqual(len(plan["keep"]), 1)

    def test_active_download_is_kept(self):
        self.c.l.db.execute("UPDATE attempts SET state='running' WHERE attempt_id=?", (self.out[0]["attempt_id"],))
        plan = plan_staging(self.c.l, self.paths)
        self.assertEqual(plan["delete"], []); self.assertEqual(plan["keep"][0]["why"], "download attempt still active")


if __name__ == "__main__": unittest.main()
