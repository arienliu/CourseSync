"""M10 step 4: a whole school year on synthetic data, through the commands a student uses.

October: first-semester courses. February: school-setup proposes the second semester (and each page's teaching period);
the student accepts it. March: the report suggests retiring the finished course; the student retires it; for two weeks
the retired page is checked only on its weekly day, and the report never calls it "not checked" or "no updates" on the
other days, and earns "no updates" on its weekly day. Later the student makes it active again. Nothing is ever deleted:
every old config and teacher list is kept. (Run times are 11:00 UTC, the same calendar day from UTC-11 to UTC+12.)
"""
import os
import sys
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import courses, report, retired, runs, semester
from coursesync.common import encoded, parse
from coursesync.guard import claim, process_birth
from coursesync.service import Service
import test_m2 as fixtures

CONFIG = "config/test.json"
MAIL = "config/mail.local.json"
TEACHERS = {"schema_version": 1, "mailbox_url": "https://mail.studenti.polito.it/", "collect_from": "2026-10-01",
            "sender_domain": "polito.it", "teachers": [{"first": "Ada", "last": "Lovelace", "course_id": "geomatics"}]}


class YearCase(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.CollectionCase("runTest"); self.c.setUp()   # 2026-10-19: the first run of the year
        self.c.ok("finish_run", scope_note="first semester")
        self.root, self.db = self.c.root, self.c.l.db
        self.geomatics = self.c.school   # a first-semester course

    def tearDown(self): self.c.tearDown()

    def run_on(self, at, *checked):
        """One daily run at `at` (UTC) that checks these sources completely, then closes."""
        c = self.c
        c.time = at; c.identity = claim(c.l, os.getpid(), process_birth(os.getpid())); c.s = Service(c.l, c.identity, clock=lambda: c.time)
        c.begin()
        for source in checked:
            check = c.check(source)
            self.db.execute("UPDATE source_checks SET scan_state='complete', change_verification='complete' WHERE check_id=?",
                            (check["check_id"],))
        c.ok("finish_run", scope_note="synthetic daily run"); self.db.commit()
        return at

    def status(self, source_id, today, run_started=None):
        """The report's facts for one source, with the configuration the ledger has accepted."""
        configured = {s["source_id"]: s for s in courses.registered(self.db)["sources"]}
        row = self.db.execute("SELECT * FROM sources WHERE source_id=?", (source_id,)).fetchone()
        return report.source_status(self.db, row, run_started, "2026-10-01T00:00:00.000Z", configured=configured[source_id], today=today)

    def due(self, today):
        return retired.run_sources(self.root, CONFIG, today=today)["school"]

    def test_a_school_year(self):
        cfg = parse((self.root / CONFIG).read_bytes())
        first_config = (self.root / CONFIG).read_bytes()
        (self.root / MAIL).write_bytes(encoded(TEACHERS))

        # February: school-setup's proposal (as it writes one, see test_school_setup): the config as it is, plus the
        # second-semester course with its page and teacher, plus each existing page's teaching period.
        cfg["sources"][0]["teaching_period"] = "1"
        cfg["courses"].append({"course_id": "robotics", "parent_course_id": None, "course_name": "Robotics", "teaching_unit": True})
        robotics = {**cfg["sources"][0], "source_id": "polito_robotics_2026_27", "course_id": "robotics", "course_code": "04PQRST",
                    "teaching_assignment_id": "444", "teaching_period": "2"}
        cfg["sources"].append(robotics)
        (self.root / "config/sources.proposed.local.json").write_bytes(encoded(cfg))
        teachers = {**TEACHERS, "teachers": TEACHERS["teachers"] + [{"first": "Alan", "last": "Turing", "course_id": "robotics"}]}
        (self.root / "config/mail.proposed.local.json").write_bytes(encoded(teachers))

        accepted = semester.accept_proposal(self.root, apply=True, config=CONFIG, mail_config=MAIL)
        self.assertEqual((accepted["courses_added"], accepted["sources_added"]), (["robotics"], ["polito_robotics_2026_27"]))
        self.assertEqual(accepted["periods_added"], [self.geomatics]); self.assertEqual(accepted["teachers_added"], ["Alan Turing (robotics)"])
        self.assertEqual(len(self.due(date(2027, 2, 15))), 7)   # six first-semester pages and the new one, every day

        # End of February: the winter exams are not over, no suggestion. 1 March: the report suggests retiring.
        self.run_on("2027-02-27T11:00:00.000Z", self.geomatics)
        self.assertIsNone(self.status(self.geomatics, date(2027, 2, 28))["retire_suggestion"])
        self.assertEqual(self.status(self.geomatics, date(2027, 3, 1))["retire_suggestion"]["course_id"], "geomatics")
        self.assertIsNone(self.status("polito_robotics_2026_27", date(2027, 3, 1))["retire_suggestion"])   # still taught

        # The student says "retire geomatics": dry run, then apply.
        self.assertFalse(semester.course_retire(self.root, "geomatics", day="2027-03-01", config=CONFIG)["applied"])
        done = semester.course_retire(self.root, "geomatics", day="2027-03-01", apply=True, config=CONFIG)
        self.assertEqual(done["sources_changed"], [self.geomatics]); self.assertTrue(done["applied"])
        self.assertIsNone(self.status(self.geomatics, date(2027, 3, 1))["retire_suggestion"])   # no longer suggested

        # A week of daily runs. The retired page was last checked on 27 February: due on 6 March, then 13 March.
        days = {}
        last = date(2027, 2, 27)
        for day in range(1, 15):
            today = date(2027, 3, day)
            started = f"2027-03-{day:02d}T11:00:00.000Z"
            todays = self.due(today)
            self.assertIn("polito_robotics_2026_27", todays)                         # an active page: every day
            is_due = self.geomatics in todays
            days[day] = is_due
            self.assertEqual(is_due, (today - last).days >= 7, today)
            if day == 4:   # once, the way the daily run asks: report-status during an active run (run-start)
                runs.run_start(self.root, clock=lambda: started)
            self.run_on(started, *([self.geomatics] if is_due else []))
            if day == 4:
                whole = report.report_status(self.root, now=datetime(2027, 3, 4, 13, 0))
                mine = next(s for s in whole["sources"] if s["source_id"] == self.geomatics)
                self.assertEqual((mine["retired"], mine["due_today"], mine["checked_in_this_run"], mine["no_updates_earned"]),
                                 ("2027-03-01", False, False, False))
                (self.root / "data/runs/active.json").unlink()   # the run's end (run-end also checks the wiki: not here)
            facts = self.status(self.geomatics, today, started)
            self.assertEqual(facts["retired"], "2027-03-01")
            self.assertEqual(facts["due_today"], is_due); self.assertEqual(facts["checked_in_this_run"], is_due)
            # "No updates" only on its weekly day, when it was checked in full and nothing was new.
            self.assertEqual(facts["no_updates_earned"], is_due)
            if is_due:
                last = today
        self.assertEqual([d for d, due in days.items() if due], [6, 13])

        # A resit date is posted: the student makes the course active again; it is checked daily from then on.
        back = semester.course_retire(self.root, "geomatics", undo=True, apply=True, config=CONFIG)
        self.assertTrue(back["applied"])
        self.assertIn(self.geomatics, self.due(date(2027, 3, 15)))
        self.assertIsNone(self.status(self.geomatics, date(2027, 3, 15))["retired"])

        # Nothing was deleted: the three changes each kept the file before them, the first one byte for byte.
        kept = sorted((self.root / "config").glob("test.json.old-*"))
        self.assertEqual(len(kept), 3)
        self.assertIn(first_config, [k.read_bytes() for k in kept])
        self.assertTrue((self.root / "config/sources.proposed.local.json").is_file())
        self.assertEqual(len(parse((self.root / MAIL).read_bytes())["teachers"]), 2)
        self.assertEqual([k.read_bytes() for k in (self.root / "config").glob("mail.old-*.local.json")], [encoded(TEACHERS)])


if __name__ == "__main__": unittest.main()
