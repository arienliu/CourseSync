"""The library (M4 step 4): read-only hard links by course and online folder, one _old_and_removed folder."""
import os
import stat
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import library
from coursesync.common import uid
import test_reading
import test_m2 as fixtures

INFO = "Studio C Drive/01_Information"


class LibraryCase(unittest.TestCase):
    """The fake Drive collection of the reading tests: brief, lecture, book, a duplicate brief and a save-only file."""
    def setUp(self):
        self.q = test_reading.QueueCase("runTest"); self.q.setUp(); self.c = self.q.c
        self.lib = self.c.root / "data/library"

    def tearDown(self):
        for f in self.c.root.rglob("*"):
            if f.is_file(): f.chmod(stat.S_IWRITE | stat.S_IREAD)
        self.q.tearDown()

    def build(self, apply=True):
        return library.build(self.q.paths, library.plan(self.c.l.db), apply)

    def test_plan_follows_online_folders(self):
        paths = sorted(e["path"] for e in library.plan(self.c.l.db))
        self.assertEqual(paths, [f"{INFO}/EXERCISE 1_AUD/brief.pdf", f"{INFO}/Lectures_PSM/Lecture1.pdf", f"{INFO}/REFERENCES/book.pdf",
                                 f"{INFO}/brief copy.pdf", f"{INFO}/style.qml"])

    def test_links_are_read_only_and_build_is_idempotent(self):
        r = self.build()
        self.assertEqual((len(r["added"]), r["kept"], r["removed"]), (5, 0, []))
        brief = self.lib / f"{INFO}/EXERCISE 1_AUD/brief.pdf"
        original = next(self.c.root.joinpath(e["original"]) for e in library.plan(self.c.l.db) if e["path"].endswith("/brief.pdf"))
        self.assertTrue(os.path.samefile(brief, original))   # a hard link: the same file, no copy
        self.assertFalse(brief.stat().st_mode & stat.S_IWRITE); self.assertFalse(original.stat().st_mode & stat.S_IWRITE)
        with self.assertRaises(PermissionError):
            brief.open("ab")
        again = self.build()
        self.assertEqual((again["added"], again["kept"], again["removed"]), ([], 5, []))

    def test_stale_links_go_and_hand_made_files_stay(self):
        self.build()
        stale = self.lib / "Studio C Drive/old place/brief.pdf"; stale.parent.mkdir(parents=True)
        os.link(self.lib / f"{INFO}/EXERCISE 1_AUD/brief.pdf", stale)
        mine = self.lib / "my notes.txt"; mine.write_text("mine", encoding="utf-8")
        r = self.build()
        self.assertEqual(r["removed"], ["data/library/Studio C Drive/old place/brief.pdf"])
        self.assertEqual(r["not_links_left_alone"], ["data/library/my notes.txt"])
        self.assertFalse(stale.parent.exists()); self.assertTrue(mine.exists())
        original = next(self.c.root.joinpath(e["original"]) for e in library.plan(self.c.l.db) if e["path"].endswith("/brief.pdf"))
        self.assertFalse(original.stat().st_mode & stat.S_IWRITE)   # still protected after a link was removed

    def test_removed_online_and_old_versions(self):
        db = self.c.l.db
        lecture = db.execute("SELECT r.resource_id, r.latest_saved_version_id FROM resources r WHERE remote_resource_id='l1'").fetchone()
        db.execute("INSERT INTO visibility_observations VALUES(?,?,?,?,?,?,?)", (uid("VO"), self.c.drive, lecture[0],
                   db.execute("SELECT check_id FROM source_checks LIMIT 1").fetchone()[0], "not_observed", "fixture", "2026-10-20T10:00:00.000Z"))
        book = db.execute("SELECT v.* FROM resource_versions v JOIN resources r ON r.latest_saved_version_id=v.version_id WHERE r.remote_resource_id='book'").fetchone()
        new = uid("V")
        db.execute("INSERT INTO resource_versions SELECT ?, resource_id, 2, ?, original_ref, media_type, processing_policy, policy_revision,"
                   " policy_basis, source_version_label, '2026-10-20T10:00:00.000Z' FROM resource_versions WHERE version_id=?", (new, "f" * 64, book["version_id"]))
        db.execute("UPDATE resources SET latest_saved_version_id=? WHERE latest_saved_version_id=?", (new, book["version_id"]))
        db.commit()
        entries = {e["path"]: e["state"] for e in library.plan(db)}
        self.assertEqual(entries["_old_and_removed/Studio C Drive - Lecture1 (removed online, saved 2026-10-19).pdf"], "removed")
        self.assertEqual(entries["_old_and_removed/Studio C Drive - book (version of 2026-10-19, replaced 2026-10-20).pdf"], "old")
        self.assertEqual(entries[f"{INFO}/REFERENCES/book.pdf"], "current")

    def test_names_are_safe_short_and_unique(self):
        self.assertEqual(library.clean('a:b?"c'), "a_b__c")
        self.assertEqual(library.clean("CON.pdf"), "_CON.pdf")
        long = library.clean("x" * 100 + ".pdf")
        self.assertEqual((len(long), long.endswith(".pdf")), (library.PART_MAX - 3, True))
        self.assertNotEqual(library.clean("x" * 100 + "1"), library.clean("x" * 100 + "2"))
        out = library.unique([{"path": "A/b.pdf"}, {"path": "A/B.pdf"}])
        self.assertEqual([e["path"] for e in out], ["A/b.pdf", "A/B (2).pdf"])
        self.assertEqual(library.file_name("L1_AUD", "application/pdf"), "L1_AUD.pdf")


if __name__ == "__main__": unittest.main()
