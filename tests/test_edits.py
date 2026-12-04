"""No hand-editing (M11 steps 1-2): drive-add, teacher-add, teacher-remove; with a ledger and before the first run."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import edits
from coursesync.common import Rejected, encoded, parse, sha
import test_m2 as fixtures

ROOT = Path(__file__).resolve().parents[1]
CONFIG = "config/test.json"
MAIL = "config/mail.local.json"
ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz_-01"


class LinkCase(unittest.TestCase):
    def test_folder_ids(self):
        for link in (ID, f"https://drive.google.com/drive/folders/{ID}", f"https://drive.google.com/drive/folders/{ID}?usp=sharing",
                     f"https://drive.google.com/drive/u/0/folders/{ID}", f"https://drive.google.com/open?id={ID}", f"  {ID}  "):
            self.assertEqual(edits.folder_id(link), ID, link)
        for bad in ("http://drive.google.com/drive/folders/" + ID, "https://evil.example/drive/folders/" + ID,
                    "https://drive.google.com/file/d/" + ID + "/view", "https://drive.google.com/drive/folders/", "short", "",
                    f"https://drive.google.com/uc?id={ID}&export=download", f"https://drive.google.com/file/d/x/view?id={ID}"):
            with self.assertRaisesRegex(Rejected, "not_a_drive_folder_link"):
                edits.folder_id(bad)
        with self.assertRaisesRegex(Rejected, "drive_folder_needs_a_resource_key"):
            edits.folder_id(f"https://drive.google.com/drive/folders/{ID}?resourcekey=0-abc")


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.CollectionCase("runTest"); self.c.setUp()
        self.c.ok("finish_run", scope_note="idle ledger for config changes")
        self.root = self.c.root
        shutil.copy(ROOT / "config/mail.example.json", self.root / "config/mail.example.json")

    def tearDown(self): self.c.tearDown()

    def cfg(self):
        return parse((self.root / CONFIG).read_bytes())

    def accepted(self):
        return {r[0] for r in self.c.l.db.execute("SELECT DISTINCT configuration_revision FROM sources")}

    def drive(self, **kw):
        return edits.drive_add(self.root, kw.pop("link", ID), kw.pop("course", "geomatics"), config=CONFIG, **kw)

    def test_drive_add(self):
        for kw, code in (({}, "say_the_hand_in_folders"), ({"hand_in": ["A"], "no_hand_in": True}, "say_the_hand_in_folders"),
                         ({"hand_in": ["a/b"]}, "blocked_folders_invalid"), ({"hand_in": ["A", " A "]}, "blocked_folders_invalid"),
                         ({"hand_in": ["A"], "course": "nope"}, "unknown_course"),
                         ({"hand_in": ["A"], "course": "studio_c"}, "course_already_has_a_drive_folder")):
            with self.assertRaisesRegex(Rejected, code): self.drive(**kw)
        before = (self.root / CONFIG).read_bytes()
        dry = self.drive(hand_in=["02_Deliveries", "  Hand  in "])   # two spaces inside: kept, as Drive shows it
        self.assertFalse(dry["applied"]); self.assertEqual((self.root / CONFIG).read_bytes(), before)
        self.assertEqual(dry["sources_added"], ["drive_geomatics"]); self.assertEqual(dry["hand_in_folders_blocked"], ["02_Deliveries", "Hand  in"])
        done = self.drive(hand_in=["02_Deliveries", "Hand in"], apply=True)
        self.assertTrue(done["applied"]); self.assertEqual(self.accepted(), {sha((self.root / CONFIG).read_bytes())})
        source = next(s for s in self.cfg()["sources"] if s["source_id"] == "drive_geomatics")
        self.assertEqual(source["blocked_folders"], [{"name": "02_Deliveries", "must_exist": True}, {"name": "Hand in", "must_exist": True}])
        self.assertEqual(source["folder_id"], ID)
        self.assertEqual((self.root / done["old_file_kept_as"]).read_bytes(), before)
        with self.assertRaisesRegex(Rejected, "drive_folder_already_added"): self.drive(hand_in=["A"], course="building_physics_1")
        self.assertEqual(self.drive(link="X" * 20, course="building_physics_1", no_hand_in=True)["sources_added"], ["drive_building_physics_1"])

    def teacher(self, first="Ada", last="Lovelace", course="geomatics", remove=False, **kw):
        command = edits.teacher_remove if remove else edits.teacher_add
        return command(self.root, first, last, course, config=CONFIG, mail_config=MAIL, **kw)

    def test_teachers(self):
        with self.assertRaisesRegex(Rejected, "teacher_not_found"): self.teacher(remove=True)   # no list yet
        for kw, code in (({"first": "A"}, "invalid_mail_teacher"), ({"course": "nope"}, "unknown_course")):
            with self.assertRaisesRegex(Rejected, code): self.teacher(**kw)
        dry = self.teacher()
        self.assertFalse(dry["applied"]); self.assertFalse((self.root / MAIL).exists())
        self.assertEqual(dry["mail_source_added"], "mail_geomatics")   # the course had no mail source
        first = self.teacher(apply=True)
        mail = parse((self.root / MAIL).read_bytes())   # made from the example, without its catch-up list
        self.assertNotIn("catch_up", mail); self.assertEqual([t["last"] for t in mail["teachers"]], ["Lovelace"])
        self.assertTrue(first["config"]["applied"]); self.assertEqual(self.accepted(), {sha((self.root / CONFIG).read_bytes())})
        self.assertEqual(self.teacher(first="ADA", last="Lovelace")["reason"], "already_on_the_list")   # compared like mail-check
        self.assertNotIn("reason", self.teacher(first="Ada Love", last="Lace"))   # first and last name compared separately
        second = self.teacher(first="Alan", last="Turing", apply=True)
        self.assertNotIn("mail_source_added", second)   # the course has one now
        before = (self.root / MAIL).read_bytes()
        gone = self.teacher(first="Alan", last="Turing", remove=True, apply=True)
        self.assertEqual((self.root / gone["old_file_kept_as"]).read_bytes(), before)
        self.assertEqual(len(parse((self.root / MAIL).read_bytes())["teachers"]), 1)
        with self.assertRaisesRegex(Rejected, "teacher_list_would_be_empty"): self.teacher(remove=True, apply=True)


    def test_course_add_and_source_remove_after_the_first_run(self):
        done = edits.course_add(self.root, "04PQRST", "444", "Robotics", year="2026/27", apply=True, config=CONFIG)
        self.assertTrue(done["applied"]); self.assertEqual(self.accepted(), {sha((self.root / CONFIG).read_bytes())})
        source = next(s for s in self.cfg()["sources"] if s["source_id"] == done["source_id"])
        self.assertEqual((source["course_code"], source["teaching_assignment_id"], source["course_mapping_status"]),
                         ("04PQRST", "444", "added_by_course_add"))
        with self.assertRaisesRegex(Rejected, "course_page_already_added"):
            edits.course_add(self.root, "04PQRST", "444", "Robotics", config=CONFIG)
        with self.assertRaisesRegex(Rejected, "sources_cannot_be_removed_after_the_first_run"):
            edits.source_remove(self.root, [done["source_id"]], config=CONFIG)

    def test_refused_while_a_run_is_active(self):
        from coursesync import runs
        runs.run_start(self.root)
        for call in (lambda: self.drive(hand_in=["A"]), lambda: self.teacher()):
            with self.assertRaisesRegex(Rejected, "config_update_requires_idle_ledger"): call()


class BeforeTheFirstRunCase(unittest.TestCase):
    """A new student adds the Drive folder before any run: there is no ledger, so the file is checked and written."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="edits-", dir=fixtures.TEST_ROOT)); (self.root / "config").mkdir()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        cfg = parse((ROOT / "config/sources.example.json").read_bytes())
        cfg["sources"] = [s for s in cfg["sources"] if s["kind"] != "google_drive_folder"]
        (self.root / CONFIG).write_bytes(encoded(cfg))

    def test_drive_add_without_a_ledger(self):
        before = (self.root / CONFIG).read_bytes()
        done = edits.drive_add(self.root, ID, "studio_c", hand_in=["02_Deliveries"], apply=True, config=CONFIG)
        self.assertTrue(done["applied"]); self.assertFalse(done["recorded_by_a_run"])
        self.assertEqual((self.root / done["old_file_kept_as"]).read_bytes(), before)
        self.assertFalse((self.root / "data/state.sqlite3").exists())   # nothing was created: the first run records it
        with self.assertRaisesRegex(Rejected, "course_already_has_a_drive_folder"):
            edits.drive_add(self.root, "Y" * 20, "studio_c", hand_in=["x"], config=CONFIG)

    def test_teachers_and_retiring_without_a_ledger(self):
        from coursesync import semester
        shutil.copy(ROOT / "config/mail.example.json", self.root / "config/mail.example.json")
        done = edits.teacher_add(self.root, "Ada", "Lovelace", "geomatics", apply=True, config=CONFIG, mail_config=MAIL)
        self.assertTrue(done["applied"]); self.assertFalse(done["config"]["recorded_by_a_run"])
        self.assertEqual(len(parse((self.root / MAIL).read_bytes())["teachers"]), 1)
        self.assertFalse((self.root / "config/mail.local.json.part").exists())
        retired = semester.course_retire(self.root, "geomatics", day="2027-03-01", apply=True, config=CONFIG)
        self.assertTrue(retired["applied"]); self.assertFalse((self.root / "data/state.sqlite3").exists())


class CommandsOnlyCase(unittest.TestCase):
    """M11 done-when: a new student sets everything up with commands only, starting from no config at all
    (school-setup unusable): every change is shown first, checked, and keeps the old file."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="edits-", dir=fixtures.TEST_ROOT)); (self.root / "config").mkdir()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        for name in ("sources.polito-2026-27.example.json", "mail.example.json"):
            shutil.copy(ROOT / "config" / name, self.root / "config" / name)

    def kept(self):
        return sorted(p.name for p in (self.root / "config").iterdir() if ".old-" in p.name)

    def test_a_setup_by_commands_only(self):
        from coursesync import retired
        root, cfg = self.root, lambda: parse((self.root / CONFIG).read_bytes())
        for bad, code in ((("1abc", "1", "X Y"), "invalid_course_code"), (("01ABCDE", "to_inc=1", "Name"), "invalid_course_page_number"),
                          (("01ABCDE", "111", "M"), "invalid_course_name")):
            with self.assertRaisesRegex(Rejected, code): edits.course_add(root, *bad, config=CONFIG)
        with self.assertRaisesRegex(Rejected, "say_the_academic_year"):   # no page yet to take the year from
            edits.course_add(root, "01ABCDE", "111", "Machine Learning", config=CONFIG)
        dry = edits.course_add(root, "01ABCDE", "111", "Machine Learning", year="2026/27", config=CONFIG)
        self.assertFalse(dry["applied"]); self.assertFalse((root / CONFIG).exists())   # shown first, nothing written
        first = edits.course_add(root, "01ABCDE", "111", "Machine Learning", year="2026/27", apply=True, config=CONFIG)
        self.assertEqual(first["sources_added"], ["polito_machine_learning_2026_27"])   # no teacher list yet: no mail source
        edits.course_add(root, "02FGHIJ", "222", "Wrong Course", apply=True, config=CONFIG)   # the year from the config
        edits.course_add(root, "03KLMNO", "333", "Design Studio", apply=True, config=CONFIG)
        self.assertEqual({s["academic_year"] for s in cfg()["sources"]}, {"2026/27"})
        removed = edits.source_remove(root, ["polito_wrong_course_2026_27"], apply=True, config=CONFIG)
        self.assertEqual(removed["courses_removed"], ["wrong_course"])
        added = edits.teacher_add(root, "Ada", "Lovelace", "machine_learning", apply=True, config=CONFIG, mail_config=MAIL)
        self.assertEqual(added["mail_source_added"], "mail_machine_learning")
        edits.drive_add(root, ID, "design_studio", hand_in=["Deliveries"], apply=True, config=CONFIG)
        with self.assertRaisesRegex(Rejected, "unknown_source"):
            edits.source_remove(root, ["nope"], config=CONFIG)
        no_mail = edits.source_remove(root, all_mail=True, config=CONFIG)   # a dry run: who wants no mail at all
        self.assertEqual((no_mail["sources_removed"], no_mail["courses_removed"], no_mail["applied"]), (["mail_machine_learning"], [], False))
        final = cfg()
        self.assertEqual(sorted(s["source_id"] for s in final["sources"]),
                         ["drive_design_studio", "mail_machine_learning", "polito_design_studio_2026_27", "polito_machine_learning_2026_27"])
        self.assertEqual(sorted(c["course_id"] for c in final["courses"]), ["design_studio", "machine_learning"])
        self.assertEqual(sorted(retired.run_sources(root, CONFIG)["school"]), ["polito_design_studio_2026_27", "polito_machine_learning_2026_27"])
        self.assertEqual(len(self.kept()), 5)   # every change after the first kept the file before it
        self.assertFalse((root / "data/state.sqlite3").exists())   # no ledger: the first run records the config


    def test_second_page_newest_year_and_teachers_of_a_removed_course(self):
        root, cfg = self.root, lambda: parse((self.root / CONFIG).read_bytes())
        edits.course_add(root, "01ABCDE", "111", "Studio", year="2025/26", apply=True, config=CONFIG)
        edits.course_add(root, "02FGHIJ", "222", "Robotics", year="2026/27", apply=True, config=CONFIG)
        third = edits.course_add(root, "03KLMNO", "333", "Ethics", apply=True, config=CONFIG)
        self.assertEqual(third["academic_year"], "2026/27")   # the newest, not the oldest of a tie
        # The studio's second page (a module school-setup missed) joins the course already listed: no new parent.
        second = edits.course_add(root, "01ABCDE", "112", "Studio (Urban)", year="2025/26", apply=True, config=CONFIG)
        self.assertEqual(second["course_id"], "studio"); self.assertEqual(second["sources_added"], [second["source_id"]])
        self.assertEqual(sorted(c["course_id"] for c in cfg()["courses"]), ["ethics", "robotics", "studio"])
        edits.teacher_add(root, "Alan", "Turing", "robotics", apply=True, config=CONFIG, mail_config=MAIL)
        edits.teacher_add(root, "Ada", "Lovelace", "ethics", apply=True, config=CONFIG, mail_config=MAIL)
        gone = edits.source_remove(root, [s["source_id"] for s in cfg()["sources"] if s["course_id"] == "robotics"], apply=True, config=CONFIG)
        self.assertEqual((gone["courses_removed"], gone["teachers_of_removed_courses"]), (["robotics"], ["Alan Turing (robotics)"]))
        done = edits.teacher_remove(root, "Alan", "Turing", "robotics", apply=True, config=CONFIG, mail_config=MAIL)   # its course is gone
        self.assertTrue(done["applied"])


if __name__ == "__main__": unittest.main()
