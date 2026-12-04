"""D81: `mail-stop` stops collecting teachers' mail after the first run (a source can't be removed then, D29).

A stopped mail source is never checked: run-sources leaves it out, mail-check skips it and refuses it by name, and the
report says "stopped" (not "not checked", never "no updates"). The saved mail stays; `--undo` resumes. Only mail can be
stopped, with a YYYY-MM-DD date; the config change is accepted as a setting and the old config is kept.
"""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import courses, mail, report, retired, semester
from coursesync.common import Rejected, encoded, parse
from coursesync.config_update import plan_config
from coursesync.mail_runtime import mail_check
import test_mail

CONFIG = "config/test.json"
MAIL = "example_mail_geomatics"
SCHOOL = {"source_id": "s", "kind": "polito_course"}
MAILSRC = {"source_id": "m", "kind": "polito_mail"}


class RuleCase(unittest.TestCase):
    def test_only_mail_with_a_real_date(self):
        self.assertIsNone(retired.stopped_on(MAILSRC))
        self.assertEqual(retired.stopped_on({**MAILSRC, "stopped": "2026-12-04"}), date(2026, 12, 4))
        for bad in ("2026-12-4", "04/12/2026", "2026-02-30", 20261204, True, "", "soon"):
            with self.assertRaisesRegex(Rejected, "invalid_stopped_date"):
                retired.stopped_on({**MAILSRC, "stopped": bad})
        for kind in ("polito_course", "google_drive_folder"):
            with self.assertRaisesRegex(Rejected, "stopped_only_for_mail"):
                retired.stopped_on({**SCHOOL, "kind": kind, "stopped": "2026-12-04"})
        with self.assertRaisesRegex(Rejected, "retired_not_for_mail"):
            retired.retired_on({**MAILSRC, "retired": "2026-12-04"})   # mail is stopped, never retired

    def test_never_due_from_its_day(self):
        s = {**MAILSRC, "stopped": "2026-12-04"}
        self.assertTrue(retired.due(s, None, date(2026, 12, 3)))                 # a future day: still collected until then
        self.assertFalse(retired.due(s, None, date(2026, 12, 4)))
        self.assertFalse(retired.due(s, date(2026, 11, 1), date(2027, 6, 1)))    # not weekly: never


class StopCase(unittest.TestCase):
    """Through the real ledger, after the first run (so removing the source would be refused)."""

    def setUp(self):
        test_mail.MailLedger.setUp(self)   # a mail source next to the fixture's sources
        self.c.ok("finish_run", scope_note="first run")
        self.root = self.c.root

    def tearDown(self): self.c.tearDown()

    def config(self):
        return parse((self.root / CONFIG).read_bytes())

    def mine(self):
        return next(s for s in self.config()["sources"] if s["source_id"] == MAIL)

    def test_stop_and_resume(self):
        before = (self.root / CONFIG).read_bytes()
        dry = semester.mail_stop(self.root, day="2026-10-20", config=CONFIG)
        self.assertEqual((dry["applied"], dry["sources_changed"], dry["settings_changed"]), (False, [MAIL], [MAIL + ".stopped"]))
        self.assertEqual((self.root / CONFIG).read_bytes(), before)   # a dry run writes nothing
        done = semester.mail_stop(self.root, day="2026-10-20", apply=True, config=CONFIG)
        self.assertTrue(done["applied"]); self.assertEqual(self.mine()["stopped"], "2026-10-20")
        kept = [p for p in (self.root / "config").iterdir() if p.name != "test.json" and p.read_bytes() == before]
        self.assertEqual(len(kept), 1)   # the old config is kept next to the new one (rule 1)
        self.assertEqual(courses.registered(self.c.l.db)["sources"][-1].get("stopped"), "2026-10-20")   # accepted by the ledger

        # The same or a later day changes nothing (the earlier stop is kept); an earlier day moves it.
        self.assertEqual(semester.mail_stop(self.root, day="2026-10-25", config=CONFIG)["reason"], "nothing_to_change")
        self.assertEqual(semester.mail_stop(self.root, day="2026-10-19", config=CONFIG)["sources_changed"], [MAIL])   # dry run

        # run-sources: not in `mail`, listed under `stopped`; before its day it is still collected.
        out = retired.run_sources(self.root, CONFIG, today=date(2026, 10, 20))
        self.assertEqual((out["mail"], out["stopped"]), ([], [{"source_id": MAIL, "stopped": "2026-10-20"}]))
        self.assertEqual(retired.run_sources(self.root, CONFIG, today=date(2026, 10, 19))["mail"], [MAIL])
        self.assertEqual(len(out["school"]), 6)   # nothing else changes

        # mail-check: nothing left to check, and the stopped source is refused by name (before any window opens).
        self.assertEqual(mail.mail_sources(self.root, CONFIG, date(2026, 10, 20)), [])
        with self.assertRaisesRegex(Rejected, "all_mail_stopped"):
            mail_check(self.root, CONFIG, today=date(2026, 10, 20), browser_factory=self.fail)
        with self.assertRaisesRegex(Rejected, "mail_source_stopped"):
            mail_check(self.root, CONFIG, [MAIL], today=date(2026, 10, 20), browser_factory=self.fail)

        # The report: "stopped", not due (so never "not checked" or partial), never "no updates".
        db = self.c.l.db
        row = db.execute("SELECT * FROM sources WHERE source_id=?", (MAIL,)).fetchone()
        facts = report.source_status(db, row, "2026-10-20T09:00:00.000Z", "2026-10-01T00:00:00.000Z",
                                     configured=self.mine(), today=date(2026, 10, 20))
        self.assertEqual((facts["stopped"], facts["due_today"], facts["no_updates_earned"]), ("2026-10-20", False, False))
        self.assertIsNone(facts["retired"])

        # Resume: the setting goes, and the source is collected again.
        back = semester.mail_stop(self.root, undo=True, apply=True, config=CONFIG)
        self.assertEqual((back["action"], back["sources_changed"]), ("undo", [MAIL])); self.assertNotIn("stopped", self.mine())
        self.assertEqual(retired.run_sources(self.root, CONFIG, today=date(2026, 10, 21))["mail"], [MAIL])
        self.assertEqual(semester.mail_stop(self.root, undo=True, config=CONFIG)["reason"], "nothing_to_change")

    def fail(self):
        raise AssertionError("no browser may open")

    def test_one_course(self):
        self.assertEqual(semester.mail_stop(self.root, course="geomatics", config=CONFIG)["sources_changed"], [MAIL])
        with self.assertRaisesRegex(Rejected, "unknown_course"):
            semester.mail_stop(self.root, course="nope", config=CONFIG)
        other = next(c["course_id"] for c in self.config()["courses"] if c["course_id"] != "geomatics")
        with self.assertRaisesRegex(Rejected, "no_mail_source"):
            semester.mail_stop(self.root, course=other, config=CONFIG)
        with self.assertRaisesRegex(Rejected, "invalid_stopped_date"):
            semester.mail_stop(self.root, day="tomorrow", config=CONFIG)

    def test_courses_added_later_stay_stopped(self):
        """"Stop collecting e-mail" also covers next semester: a mail source added after every one was stopped starts stopped."""
        from coursesync import edits
        mails = "config/mail.test.json"
        other = next(c["course_id"] for c in self.config()["courses"] if c["course_id"] != "geomatics")
        self.assertEqual(semester.keep_mail_stopped(self.config()["sources"], self.config()), [])   # nothing stopped: no change
        semester.mail_stop(self.root, day="2026-10-20", apply=True, config=CONFIG)

        # teacher-add on a course without mail: its new mail source is stopped, and the output says so.
        added = edits.teacher_add(self.root, "Grace", "Hopper", other, config=CONFIG, mail_config=mails)
        self.assertEqual(added["mail_added_stopped"], [added["mail_source_added"]]); self.assertEqual(added["note"], semester.STOPPED_NOTE)
        self.assertEqual(added["config"]["settings_changed"], []); self.assertEqual(added["config"]["refused"], [])
        # teacher-add on a stopped course: listed, but its mail is not collected; the output says so.
        self.assertEqual(edits.teacher_add(self.root, "Grace", "Hopper", "geomatics", config=CONFIG, mail_config=mails)["note"],
                         semester.STOPPED_NOTE)
        # course-add: its mail source starts stopped.
        course = edits.course_add(self.root, "09ZYXWV", "999999", "Robotics", "2026/27", config=CONFIG, mail_config=mails)
        new_mail = [s for s in course["sources_added"] if s != course["source_id"]]
        self.assertEqual(course["mail_added_stopped"], new_mail); self.assertEqual(len(new_mail), 1)
        # school-setup's next proposal, accepted: the same.
        cfg = self.config()
        cfg["courses"].append({"course_id": "robotics", "parent_course_id": None, "course_name": "Robotics", "teaching_unit": True})
        cfg["sources"].append({"source_id": "mail_robotics", "kind": "polito_mail", "enabled": False, "course_id": "robotics",
                               "mailbox": "mail.studenti.polito.it"})
        (self.root / "config/sources.proposed.local.json").write_bytes(encoded(cfg))
        accepted = semester.accept_proposal(self.root, config=CONFIG, mail_config=mails)
        self.assertEqual((accepted["sources_added"], accepted["mail_added_stopped"]), (["mail_robotics"], ["mail_robotics"]))
        self.assertEqual(accepted["plan"]["refused"], [])

        # Once one course's mail is collected again, new courses are collected as usual.
        semester.mail_stop(self.root, course="geomatics", undo=True, apply=True, config=CONFIG)
        self.assertNotIn("mail_added_stopped", semester.accept_proposal(self.root, config=CONFIG, mail_config=mails))

    def test_a_school_page_cannot_be_stopped(self):
        cfg = self.config()
        cfg["sources"][0]["stopped"] = "2026-10-20"
        (self.root / CONFIG).write_bytes(encoded(cfg))
        with self.assertRaisesRegex(Rejected, "stopped_only_for_mail"):
            plan_config(self.c.l, CONFIG)


if __name__ == "__main__": unittest.main()
