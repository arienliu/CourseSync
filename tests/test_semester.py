"""A new semester (M10 step 2): course-retire and config-update --accept-proposal, on a synthetic ledger."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import subprocess
from unittest import mock
from coursesync import config_update, semester
from coursesync.common import Paths, Rejected, encoded, parse, sha
import test_m2 as fixtures

CONFIG = "config/test.json"
MAIL = "config/mail.local.json"
TEACHERS = {"schema_version": 1, "mailbox_url": "https://mail.studenti.polito.it/", "collect_from": "2026-10-01",
            "sender_domain": "polito.it", "teachers": [{"first": "Ada", "last": "Lovelace", "course_id": "geomatics"}]}


class SemesterCase(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.CollectionCase("runTest"); self.c.setUp()
        self.c.ok("finish_run", scope_note="idle ledger for config changes")
        self.root = self.c.root

    def tearDown(self): self.c.tearDown()

    def cfg(self):
        return parse((self.root / CONFIG).read_bytes())

    def accepted(self):
        return {r[0] for r in self.c.l.db.execute("SELECT DISTINCT configuration_revision FROM sources")}

    def retire(self, course, **kw):
        return semester.course_retire(self.root, course, config=CONFIG, **kw)

    def kept(self):
        return sorted(p.name for p in (self.root / "config").glob("*.old-*"))

    def test_retire_a_course_with_modules(self):
        before = (self.root / CONFIG).read_bytes()
        dry = self.retire("studio_c", day="2027-02-20")
        self.assertFalse(dry["applied"]); self.assertEqual((self.root / CONFIG).read_bytes(), before)   # a dry run writes nothing
        self.assertEqual(sorted(dry["sources_changed"]), ["example_drive_studio_c", "example_studio_c_aud",
                                                          "example_studio_c_statistics", "example_studio_c_up"])
        self.assertEqual(len(dry["settings_changed"]), 4)
        done = self.retire("studio_c", day="2027-02-20", apply=True)
        self.assertTrue(done["applied"])
        self.assertEqual(self.accepted(), {sha((self.root / CONFIG).read_bytes())})   # the new file is the accepted one
        self.assertEqual((self.root / done["old_file_kept_as"]).read_bytes(), before)   # the old file is kept, unchanged
        retired = {s["source_id"]: s.get("retired") for s in self.cfg()["sources"]}
        self.assertEqual(retired["example_studio_c_aud"], "2027-02-20"); self.assertIsNone(retired["example_geomatics"])
        self.assertEqual(self.retire("studio_c", day="2027-02-20", apply=True)["reason"], "nothing_to_change")
        self.assertEqual(self.retire("studio_c", day="2027-03-01")["sources_changed"], [])   # an earlier day is kept
        self.assertEqual(len(self.retire("studio_c", day="2027-02-01")["sources_changed"]), 4)   # an earlier one replaces it
        undo = self.retire("studio_c_aud", undo=True, apply=True)   # one module back
        self.assertEqual(undo["sources_changed"], ["example_studio_c_aud"])
        self.assertNotIn("retired", next(s for s in self.cfg()["sources"] if s["source_id"] == "example_studio_c_aud"))
        self.assertEqual(len(self.kept()), 2)

    def test_retire_refusals(self):
        for course, code in (("no_such_course", "unknown_course"),):
            with self.assertRaisesRegex(Rejected, code): self.retire(course)
        for bad in ("next week", "2027-W07-6"):
            with self.assertRaisesRegex(Rejected, "invalid_retired_date"): self.retire("geomatics", day=bad)
        cfg = self.cfg(); cfg["sources"][0]["course_name"] = "edited by hand"
        (self.root / CONFIG).write_bytes(encoded(cfg))
        with self.assertRaisesRegex(Rejected, "config_has_unaccepted_changes"): self.retire("geomatics", apply=True)

    def test_a_failed_acceptance_puts_the_old_file_back(self):
        before, revision = (self.root / CONFIG).read_bytes(), self.accepted()
        with mock.patch.object(config_update.Ledger, "import_config", side_effect=OSError("disk full")):
            with self.assertRaises(OSError): self.retire("geomatics", apply=True)
        self.assertEqual((self.root / CONFIG).read_bytes(), before); self.assertEqual(self.accepted(), revision)

    def test_a_failure_after_the_ledger_took_it_keeps_the_new_file(self):
        # Only the log write fails, after the commit: the new file must stay, so the file and the ledger agree.
        original = Paths.immutable

        def failing(paths, relative, data):
            if relative.startswith("data/logs/config/"): raise OSError("disk full")
            return original(paths, relative, data)
        with mock.patch.object(Paths, "immutable", failing):
            with self.assertRaises(OSError): self.retire("geomatics", apply=True)
        self.assertEqual(self.accepted(), {sha((self.root / CONFIG).read_bytes())})
        self.assertIn("retired", self.cfg()["sources"][0])

    def test_the_file_changed_meanwhile(self):
        raw = (self.root / CONFIG).read_bytes()
        with config_update.idle_ledger(self.root) as ledger, self.assertRaisesRegex(Rejected, "config_changed_meanwhile"):
            config_update.change_config(ledger, CONFIG, raw + b" ", sha(raw + b"x"), apply=True)

    def test_command_line(self):
        root = Path(__file__).resolve().parents[1]

        def run(*args):
            done = subprocess.run([sys.executable, str(root / "scripts/coursesync.py"), "--root", str(self.root), *args],
                                  capture_output=True, timeout=120)
            return done.returncode, json.loads(done.stdout.decode("utf-8").strip().splitlines()[-1])
        (self.root / "config/sources.local.json").write_bytes((self.root / CONFIG).read_bytes())
        code, out = run("course-retire", "--course", "nope")
        self.assertEqual((code, out["reason_code"]), (2, "unknown_course"))
        code, out = run("config-update", "--accept-proposal", "--file", CONFIG)
        self.assertEqual((code, out["reason_code"]), (2, "accept_proposal_uses_the_config_file"))

    def write_proposal(self, name, change):
        cfg = self.cfg(); change(cfg)
        (self.root / "config" / name).write_bytes(encoded(cfg))

    def accept(self, **kw):
        return semester.accept_proposal(self.root, config=CONFIG, mail_config=MAIL, **kw)

    def test_accept_only_adds(self):
        with self.assertRaisesRegex(Rejected, "no_proposal_found"): self.accept()

        def new_semester(cfg):
            cfg["courses"].append({"course_id": "robotics", "parent_course_id": None, "course_name": "Robotics", "teaching_unit": True})
            extra = copy.deepcopy(cfg["sources"][0]); extra.update(source_id="polito_robotics", course_id="robotics",
                                                                    course_code="04PQRST", teaching_assignment_id="444")
            cfg["sources"].append(extra)
            cfg["sources"][1]["course_name"] = "a proposal's old copy must not change the config"
        self.write_proposal("sources.proposed.local.json", lambda cfg: None)   # an older proposal with nothing new
        self.write_proposal("sources.proposed-2.local.json", new_semester)
        self.retire("geomatics", day="2027-02-20", apply=True)   # made after the proposal: must stay
        teachers = copy.deepcopy(TEACHERS)
        (self.root / MAIL).write_bytes(encoded(teachers))
        teachers["teachers"] += [{"first": "Alan", "last": "Turing", "course_id": "robotics"},
                                 {"first": "ADA", "last": "Lovelace", "course_id": "geomatics"},   # already there
                                 {"first": "Grace", "last": "Hopper", "course_id": "unknown_course"}]
        (self.root / "config/mail.proposed.local.json").write_bytes(encoded(teachers))
        mail_before = (self.root / MAIL).read_bytes()

        dry = self.accept()
        self.assertEqual(dry["proposal"], "config/sources.proposed-2.local.json")   # the newest
        self.assertEqual((dry["courses_added"], dry["sources_added"]), (["robotics"], ["polito_robotics"]))
        self.assertEqual(dry["teachers_added"], ["Alan Turing (robotics)"]); self.assertEqual(len(dry["teachers_skipped"]), 1)
        self.assertFalse(dry["applied"]); self.assertEqual((self.root / MAIL).read_bytes(), mail_before)

        done = self.accept(apply=True)
        self.assertTrue(done["applied"])
        cfg = self.cfg()
        self.assertEqual(cfg["sources"][0]["retired"], "2027-02-20")
        self.assertNotIn("old copy", cfg["sources"][1]["course_name"])
        self.assertIsNotNone(self.c.l.one("SELECT 1 FROM sources WHERE source_id='polito_robotics'", required=False))
        self.assertEqual(len(parse((self.root / MAIL).read_bytes())["teachers"]), 2)
        self.assertEqual((self.root / done["mail_old_file_kept_as"]).read_bytes(), mail_before)
        self.assertEqual(self.accept(apply=True)["reason"], "nothing_new")   # again: nothing to add
        self.assertTrue((self.root / "config/sources.proposed-2.local.json").is_file())   # proposals are left as they are

    def test_accept_never_brings_back_what_the_user_removed(self):
        """Review 2026-12-04: a proposal is a whole config; a source, teacher or the e-mail the user took out after it
        (or before it, still on the school's pages) stays out."""
        def robotics(cfg, mail=False):
            cfg["courses"].append({"course_id": "robotics", "parent_course_id": None, "course_name": "Robotics", "teaching_unit": True})
            extra = copy.deepcopy(cfg["sources"][0]); extra.update(source_id="polito_robotics", course_id="robotics",
                                                                    course_code="04PQRST", teaching_assignment_id="444")
            extra.pop("teaching_period", None); cfg["sources"].append(extra)
            if mail:
                cfg["sources"].append({"source_id": "mail_robotics", "kind": "polito_mail", "enabled": False, "course_id": "robotics",
                                       "mailbox": "mail.studenti.polito.it", "teacher_list": MAIL})
        self.write_proposal("sources.proposed.local.json", lambda cfg: robotics(cfg, mail=True))
        self.assertFalse(any(s["kind"] == "polito_mail" for s in self.cfg()["sources"]))   # no e-mail in this config
        old = self.cfg(); robotics(old)
        (self.root / "config/test.json.old-20261101T090000").write_bytes(encoded(old))   # robotics was there, then removed
        teachers = copy.deepcopy(TEACHERS)
        (self.root / MAIL).write_bytes(encoded(teachers))
        alan = {"first": "Alan", "last": "Turing", "course_id": "geomatics"}
        gone = copy.deepcopy(TEACHERS); gone["teachers"].append(alan)
        (self.root / "config/mail.old-20261101T090000.local.json").write_bytes(encoded(gone))   # teacher-remove kept this
        teachers["teachers"] += [alan, {"first": "Grace", "last": "Hopper", "course_id": "geomatics"}]
        (self.root / "config/mail.proposed.local.json").write_bytes(encoded(teachers))
        out = self.accept()
        self.assertEqual((out["sources_added"], out["courses_added"]), ([], []))
        self.assertEqual(out["removed_not_added_again"], ["polito_robotics", "Alan Turing (geomatics)"])
        self.assertEqual(out["mail_not_added"], ["mail_robotics"])
        self.assertEqual(out["teachers_added"], ["Grace Hopper (geomatics)"])
        (self.root / "config/test.json.old-20261101T090000").unlink()   # never there before: a new course, without e-mail
        out = self.accept(apply=True)
        self.assertEqual((out["sources_added"], out["courses_added"], out["mail_not_added"]), (["polito_robotics"], ["robotics"], ["mail_robotics"]))
        self.assertFalse(any(s["kind"] == "polito_mail" for s in self.cfg()["sources"]))

    def test_a_page_proposed_under_another_id_is_the_same_page(self):
        """Review 2026-12-05: removed and listed sources were compared by ID only, so a page school-setup named
        differently came back after source-remove, or would have been listed twice."""
        page = next(s for s in self.cfg()["sources"] if s["kind"] == "polito_course")
        def renamed(cfg):
            for s in cfg["sources"]:
                if s["source_id"] == page["source_id"]: s["source_id"] = "polito_renamed_page"
        self.write_proposal("sources.proposed.local.json", renamed)
        out = self.accept()
        self.assertEqual((out["sources_added"], out["already_listed"]), ([], ["polito_renamed_page"]))
        old = self.cfg(); (self.root / "config/test.json.old-20261101T090000").write_bytes(encoded(old))
        cfg = self.cfg(); cfg["sources"] = [s for s in cfg["sources"] if s["source_id"] != page["source_id"]]
        (self.root / CONFIG).write_bytes(encoded(cfg))   # as if source-remove had taken the page out
        out = self.accept()
        self.assertEqual(out["sources_added"], []); self.assertIn("polito_renamed_page", out["removed_not_added_again"])

    def test_the_same_place_twice_is_refused_and_course_settings_are_shown(self):
        """Review 2026-12-04: a second source for a page already listed is refused; a course's own settings
        (wiki folder, prefix, hints) are listed among the changes like a source's."""
        raw = (self.root / CONFIG).read_bytes()
        cfg = self.cfg(); page = next(s for s in cfg["sources"] if s["kind"] == "polito_course")
        cfg["sources"].append({**copy.deepcopy(page), "source_id": "polito_same_page_again"})
        with config_update.idle_ledger(self.root) as ledger, self.assertRaises(Rejected) as e:
            config_update.change_config(ledger, CONFIG, encoded(cfg), sha(raw))
        self.assertEqual(e.exception.code, "source_already_listed"); self.assertIn(page["source_id"], e.exception.detail)
        cfg = self.cfg(); cfg["courses"][0]["hints"] = ["xyzq"]
        with config_update.idle_ledger(self.root) as ledger:
            plan = config_update.change_config(ledger, CONFIG, encoded(cfg), sha(raw))
        self.assertEqual(plan["settings_changed"], [f"course {cfg['courses'][0]['course_id']}.hints"])

    def test_accept_teaching_periods(self):
        def periods(cfg):
            cfg["sources"][0]["teaching_period"] = "1"
            cfg["sources"][1].update(teaching_period="2", teaching_assignment_id="999")   # another page now: not taken
        self.write_proposal("sources.proposed.local.json", periods)
        out = self.accept(apply=True)
        self.assertEqual(out["periods_added"], [self.cfg()["sources"][0]["source_id"]]); self.assertTrue(out["applied"])
        self.assertEqual([s.get("teaching_period") for s in self.cfg()["sources"][:2]], ["1", None])
        self.assertEqual(self.accept()["reason"], "nothing_new")

    def test_a_refused_proposal_writes_no_teachers(self):
        def bad(cfg):
            drive = copy.deepcopy(cfg["sources"][-1]); drive.update(source_id="drive_new", folder_id="new_root")
            drive.pop("blocked_folders", None); cfg["sources"].append(drive)   # a Drive source must declare hand-in folders
        self.write_proposal("sources.proposed.local.json", bad)
        (self.root / MAIL).write_bytes(encoded(TEACHERS))
        teachers = copy.deepcopy(TEACHERS); teachers["teachers"].append({"first": "Alan", "last": "Turing", "course_id": "geomatics"})
        (self.root / "config/mail.proposed.local.json").write_bytes(encoded(teachers))
        before = [(self.root / f).read_bytes() for f in (CONFIG, MAIL)]
        with self.assertRaises(Rejected): self.accept(apply=True)
        self.assertEqual([(self.root / f).read_bytes() for f in (CONFIG, MAIL)], before); self.assertEqual(self.kept(), [])


if __name__ == "__main__": unittest.main()
