"""Holding new Drive folders and big batches of new files, and remembering decisions (R8, R9)."""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Rejected, HOLD_BATCH
from coursesync.collectors import batch, entry, collect_public_drive
from coursesync.folders import decide, current_decisions, held
import test_m2 as fixtures
import test_drive_runtime


def html(folders, files=()):
    """A minimal public Drive folder page: folder links and file links."""
    def row(i, n, href): return '<div class="flip-entry" id="entry-' + i + '"><a href="' + href + '"><div class="flip-entry-title">' + n + '</div></a></div>'
    rows = [row(i, n, "https://drive.google.com/drive/folders/" + i) for i, n in folders] + [row(i, n, "https://drive.google.com/file/d/" + i + "/view") for i, n in files]
    return ('<html><body><div class="flip-entries">' + "".join(rows) + "</div></body></html>").encode()


class CollectorHoldCase(unittest.TestCase):
    def run_listing(self, folders, known, trusted=(), files_in_info=0, checked=()):
        seen = []
        class Public:
            def body(self, url):
                folder = url.split("id=")[1]; seen.append(folder)
                if folder == "root": return html(folders)
                return html([], [(f"f{i}", f"lecture{i}.pdf") for i in range(files_in_info)]) if folder == "info" else html([])
        result, _ = collect_public_drive({"folder_id": "root", "blocked_folders": [{"name": "02_Deliveries", "must_exist": True}, {"name": "Studio C", "must_exist": False}]}, lambda: "2026-10-20T10:00:00.000Z", lambda f, b: None, Public(),
                                         known_ids=set(known), trusted_ids=set(trusted), checked_ids=set(checked))
        return result, seen

    def test_new_top_folder_is_listed_but_not_opened(self):
        result, seen = self.run_listing([("delivery", "02_Deliveries"), ("info", "01_Information"), ("new", "03_Group_Work")], {"delivery", "info"})
        self.assertEqual(seen, ["root", "info"])
        self.assertIn({"code": "folder_held", "reference": "new"}, result["gaps"])

    def test_trusted_folder_is_opened(self):
        result, seen = self.run_listing([("delivery", "02_Deliveries"), ("new", "03_Group_Work")], {"delivery"}, trusted={"new"})
        self.assertEqual(seen, ["root", "new"]); self.assertEqual(result["gaps"], [])

    def test_big_batch_of_new_files_is_held(self):
        result, _ = self.run_listing([("delivery", "02_Deliveries"), ("info", "01_Information")], {"delivery", "info"}, files_in_info=HOLD_BATCH)
        self.assertIn({"code": "files_held", "reference": "info"}, result["gaps"])

    def test_small_batch_and_trusted_folder_are_not_held(self):
        result, _ = self.run_listing([("delivery", "02_Deliveries"), ("info", "01_Information")], {"delivery", "info"}, files_in_info=HOLD_BATCH - 1)
        self.assertEqual(result["gaps"], [])
        result, _ = self.run_listing([("delivery", "02_Deliveries"), ("info", "01_Information")], {"delivery", "info"}, trusted={"info"}, files_in_info=HOLD_BATCH)
        self.assertEqual(result["gaps"], [])

    def test_a_folder_claude_approved_keeps_its_batch_checks(self):
        """Review 2026-12-05: Claude judges from a name a classmate may have chosen; only the user's collect trusts."""
        result, seen = self.run_listing([("delivery", "02_Deliveries"), ("info", "01_Information")], {"delivery", "info"},
                                        trusted={"info"}, checked={"info"}, files_in_info=HOLD_BATCH)
        self.assertEqual(seen, ["root", "info"])   # opened
        self.assertIn({"code": "files_held", "reference": "info"}, result["gaps"])   # but its big batch still held

    def run_inside_info(self, info_folders=(), info_files=(), known=("delivery", "info")):
        """root/ 02_Deliveries/  01_Information/ <info_folders> <info_files>"""
        seen = []
        class Public:
            def body(self, url):
                folder = url.split("id=")[1]; seen.append(folder)
                if folder == "root": return html([("delivery", "02_Deliveries"), ("info", "01_Information")])
                return html(info_folders, info_files) if folder == "info" else html([])
        result, _ = collect_public_drive({"folder_id": "root", "blocked_folders": [{"name": "02_Deliveries", "must_exist": True}, {"name": "Studio C", "must_exist": False}]}, lambda: "2026-11-18T10:00:00.000Z", lambda f, b: None, Public(),
                                         known_ids=set(known))
        return result, seen

    def test_new_hand_in_subfolder_is_held_at_any_depth(self):
        # What happened on 2026-11-17: a new sub-folder for the groups' mid-term PDFs (D64).
        result, seen = self.run_inside_info([("mid", "MIDTERM AUD 17th NOVEMBER ")])
        self.assertNotIn("mid", seen)
        self.assertIn({"code": "folder_held", "reference": "mid"}, result["gaps"])

    def test_new_teacher_subfolder_is_still_opened(self):
        result, seen = self.run_inside_info([("ex3", "EXERCISE_3_AUD")])
        self.assertIn("ex3", seen); self.assertEqual(result["gaps"], [])

    def test_a_few_group_work_files_are_held(self):
        group = [("g5", "Group05_.pdf"), ("g7", "Group07.pdf"), ("g8", "GROUP08.pdf"), ("g8b", "group8 Typical floor plan.pdf")]
        result, _ = self.run_inside_info(info_files=group)
        self.assertIn({"code": "files_held", "reference": "info"}, result["gaps"])
        # One file with a group number, or words that only contain "group", are not enough.
        result, _ = self.run_inside_info(info_files=[("a", "Group 1 area map.pdf"), ("b", "background_groups.pdf"), ("c", "lecture3.pdf")])
        self.assertEqual(result["gaps"], [])


class HoldInLedgerCase(unittest.TestCase):
    def setUp(self):
        self.d = test_drive_runtime.DriveRuntimeCase("runTest"); self.d.setUp(); self.c = self.d.c

    def tearDown(self): self.d.tearDown()

    def import_(self, root_entries, more=(), gaps=None):
        c = self.c
        batches = [batch("root", None, c.time, [entry("delivery", "02_Deliveries", "folder", "root")] + root_entries, "fixture closed")] + list(more)
        return c.import_(batches, check=c.check(c.drive), identity={"folder_id": "root", "evidence": "fixture"}, gaps=gaps)

    def test_held_folder_keeps_the_scan_honest(self):
        r = self.import_([entry("new", "03_Group_Work", "folder", "root")], gaps=[{"code": "folder_held", "reference": "new"}])
        self.assertEqual(r["scan_state"], "incomplete"); self.assertEqual(r["pending_containers"], [])
        self.assertFalse(r["zero_update_supported"])
        self.assertEqual(held(self.c.l.db, self.c.drive)[0]["folder_name"], "03_Group_Work")

    def test_held_files_are_listed_but_not_downloaded(self):
        files = [entry("old", "old.pdf", "file", "root"), entry("new1", "G01_final.pdf", "file", "root")]
        r = self.import_(files, gaps=[{"code": "files_held", "reference": "root"}])
        self.assertEqual(r["scan_state"], "complete"); self.assertEqual(r["change_verification"], "partial")
        collected = {"collection": r, "downloads": {f["remote_id"]: "https://drive.google.com/uc?id=" + f["remote_id"] for f in files},
                     "held_folders": {"root"}, "known": {"old"}}
        transport, seen = self.d.transport()
        self.d.run_downloads(collected, transport, limit=5)
        self.assertEqual(seen, ["old"])
        self.assertEqual(held(self.c.l.db, self.c.drive)[0]["files"], ["G01_final.pdf", "old.pdf"])

    def test_held_files_stay_new_until_their_folder_is_decided(self):
        """Review 2026-12-05: held files were listed, so the next check took them as known and downloaded them."""
        from coursesync.folders import waiting
        self.import_([entry("old", "old.pdf", "file", "root")])
        self.c.time = "2026-10-19T10:00:01.000Z"
        self.import_([entry("old", "old.pdf", "file", "root"), entry("new1", "G01_final.pdf", "file", "root")],
                     gaps=[{"code": "files_held", "reference": "root"}, {"code": "folder_held", "reference": "x"}])
        self.assertEqual(waiting(self.c.l.db, self.c.drive), {"new1", "x"})

    def test_decisions_are_remembered_and_newest_wins(self):
        self.import_([entry("new", "03_Group_Work", "folder", "root")])
        decide(self.c.l, self.c.drive, "new", "collect", "claude", "looks like teacher material")
        decide(self.c.l, self.c.drive, "new", "block", "user", "these are student uploads")
        self.assertEqual(current_decisions(self.c.l.db, self.c.drive)["new"]["decision"], "block")
        with self.assertRaises(sqlite3.DatabaseError): self.c.l.db.execute("UPDATE folder_decisions SET decision='collect'")
        with self.assertRaises(sqlite3.DatabaseError): self.c.l.db.execute("DELETE FROM folder_decisions")

    def test_blocked_by_decision_is_never_entered(self):
        self.import_([entry("new", "03_Group_Work", "folder", "root")])
        decide(self.c.l, self.c.drive, "new", "block", "user", "student uploads")
        r = self.import_([entry("new", "03_Group_Work", "folder", "root")])
        self.assertEqual(r["scan_state"], "complete")  # not opened, and not counted as missing
        r = self.import_([entry("new", "03_Group_Work", "folder", "root")], more=[batch("new", "root", self.c.time, [entry("x", "x.pdf", "file", "new")], "fixture closed")])
        self.assertEqual(r["reason_code"], "excluded_subtree_was_traversed")

    def test_a_single_file_can_be_blocked(self):
        sheet = entry("groups", "GROUPS", "file", "root", mime_type="application/vnd.google-apps.spreadsheet")
        self.import_([sheet, entry("brief", "brief.pdf", "file", "root")])
        with self.assertRaisesRegex(Rejected, "files_can_only_be_blocked"): decide(self.c.l, self.c.drive, "groups", "collect", "user", "x")
        decide(self.c.l, self.c.drive, "groups", "block", "user", "lists classmates' names")
        r = self.import_([sheet, entry("brief", "brief.pdf", "file", "root")])
        self.assertEqual(r["scan_state"], "complete")
        work = {row[0] for row in self.c.l.db.execute("""SELECT r.remote_resource_id FROM verification_obligations v
            JOIN resources r ON r.resource_id=v.resource_id WHERE v.check_id=?""", (r["check_id"],))}
        self.assertEqual(work, {"brief"})
        self.assertIsNotNone(self.c.l.one("""SELECT 1 FROM visibility_observations o JOIN resources r ON r.resource_id=o.resource_id
            WHERE r.remote_resource_id='groups' AND o.check_id=? AND o.state='out_of_scope'""", (r["check_id"],), False))

    def test_builtin_blocks_cannot_be_lifted_and_folders_must_exist(self):
        self.import_([])
        with self.assertRaisesRegex(Rejected, "builtin_block_cannot_be_lifted"): decide(self.c.l, self.c.drive, "delivery", "collect", "user", "x")
        with self.assertRaisesRegex(Rejected, "unknown_drive_folder"): decide(self.c.l, self.c.drive, "nope", "block", "user", "x")
        with self.assertRaisesRegex(Rejected, "invalid_folder_decision"): decide(self.c.l, self.c.drive, "delivery", "maybe", "user", "x")


if __name__ == "__main__": unittest.main()
