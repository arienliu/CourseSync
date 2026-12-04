"""Retired courses (M10 step 1): a retired school page or Drive folder is checked once a week; mail stays active."""
import sys
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import report, retired
from coursesync.common import Rejected, encoded
from coursesync.config_update import plan_config
import test_m2 as fixtures

SCHOOL = {"source_id": "s", "kind": "polito_course"}
MAIL = {"source_id": "m", "kind": "polito_mail"}


class RuleCase(unittest.TestCase):
    def test_the_date_is_checked(self):
        self.assertIsNone(retired.retired_on(SCHOOL))
        self.assertEqual(retired.retired_on({**SCHOOL, "retired": "2027-02-20"}), date(2027, 2, 20))
        for bad in ("2027-2-20", "20/02/2027", "2027-02-30", 20270220, True, "", "2027-02-20T00:00", "2027-W07-6"):
            with self.assertRaisesRegex(Rejected, "invalid_retired_date"):
                retired.retired_on({**SCHOOL, "retired": bad})
        with self.assertRaisesRegex(Rejected, "retired_not_for_mail"):
            retired.retired_on({**MAIL, "retired": "2027-02-20"})

    def test_once_a_week_from_the_retirement_day(self):
        s = {**SCHOOL, "retired": "2027-02-20"}
        self.assertTrue(retired.due(SCHOOL, date(2027, 3, 1), date(2027, 3, 1)))         # active: every day
        self.assertTrue(retired.due(s, date(2027, 2, 19), date(2027, 2, 19)))           # not retired yet
        self.assertTrue(retired.due(s, None, date(2027, 2, 21)))                        # never checked
        self.assertFalse(retired.due(s, date(2027, 2, 20), date(2027, 2, 21)))
        self.assertFalse(retired.due(s, date(2027, 2, 20), date(2027, 2, 26)))          # 6 days
        self.assertTrue(retired.due(s, date(2027, 2, 20), date(2027, 2, 27)))           # 7 calendar days, whatever the hour


    def test_when_a_course_is_over(self):
        page = {"kind": "polito_course", "academic_year": "2026/27"}
        cases = {"1": date(2027, 3, 1), "2": date(2027, 8, 1), "1-2": date(2027, 8, 1), " 2 ": date(2027, 8, 1),
                 "1 e 2": date(2027, 8, 1), "1/2": date(2027, 8, 1), "2, 1": date(2027, 8, 1),
                 "Annual": None, "3": None, "10": None, "": None, "12": None, "Semestre 1 anno 2": None, "1° periodo": None}
        for period, over in cases.items():
            self.assertEqual(retired.finished_on({**page, "teaching_period": period}), over, period)
        self.assertIsNone(retired.finished_on(page))                                                # not known
        self.assertIsNone(retired.finished_on({**page, "teaching_period": 1}))                      # not text
        self.assertIsNone(retired.finished_on({**page, "teaching_period": "1", "academic_year": "2026"}))
        self.assertIsNone(retired.finished_on({**page, "teaching_period": "1", "kind": "google_drive_folder"}))


class LedgerCase(unittest.TestCase):
    """With a real ledger: run-sources, config validation and the report's fields."""

    def setUp(self):
        self.c = fixtures.CollectionCase("runTest"); self.c.setUp()
        self.c.check(); self.c.check(self.c.drive)   # both checked on 2026-10-19 (the fixture's clock)
        self.c.l.db.execute("UPDATE source_checks SET scan_state='complete'")   # as if every page's list was read in full
        self.c.l.db.commit()

    def tearDown(self): self.c.tearDown()

    def write(self, change):
        change(self.c.cfg)   # changes add up within a test
        (self.c.root / "config/test.json").write_bytes(encoded(self.c.cfg))

    def retire(self, source_id, day="2026-10-01"):
        self.write(lambda cfg: next(s for s in cfg["sources"] if s["source_id"] == source_id).update(retired=day))

    def run_sources(self, today):
        return retired.run_sources(self.c.root, "config/test.json", today=today)

    def test_all_active(self):
        out = self.run_sources(date(2026, 10, 20))
        self.assertEqual(len(out["school"]), 6); self.assertEqual(out["drive"], [self.c.drive]); self.assertEqual(out["retired"], [])

    def test_a_retired_page_waits_a_week(self):
        self.retire(self.c.school); self.retire(self.c.drive)
        out = self.run_sources(date(2026, 10, 25))
        self.assertNotIn(self.c.school, out["school"]); self.assertEqual(len(out["school"]), 5)   # the other pages: every day
        self.assertEqual(out["drive"], [])
        self.assertEqual(out["retired"][0], {"source_id": self.c.school, "retired": "2026-10-01", "last_check": "2026-10-19",
                                             "due_today": False, "next_check": "2026-10-26"})
        out = self.run_sources(date(2026, 10, 26))
        self.assertIn(self.c.school, out["school"]); self.assertEqual(out["drive"], [self.c.drive])
        self.assertTrue(all(r["due_today"] and r["next_check"] == "2026-10-26" for r in out["retired"]))
        never = self.c.cfg["sources"][1]["source_id"]   # retired but never checked: due at once
        self.retire(never)
        self.assertIn(never, self.run_sources(date(2026, 10, 25))["school"])

    def test_a_failed_check_does_not_count(self):
        # Rule 2: a weekly check that failed (list not read in full) must not start a new week; it is due again tomorrow.
        self.retire(self.c.school)
        self.c.l.db.execute("UPDATE source_checks SET scan_state='incomplete' WHERE source_id=?", (self.c.school,))
        self.c.l.db.commit()
        self.assertIn(self.c.school, self.run_sources(date(2026, 10, 20))["school"])
        self.c.l.db.execute("UPDATE source_checks SET scan_state='complete'"); self.c.l.db.commit()
        self.assertNotIn(self.c.school, self.run_sources(date(2026, 10, 20))["school"])

    def test_a_future_retirement_day(self):
        self.retire(self.c.school, "2026-10-21")
        self.assertIn(self.c.school, self.run_sources(date(2026, 10, 20))["school"])
        self.assertNotIn(self.c.school, self.run_sources(date(2026, 10, 21))["school"])

    def test_without_a_ledger(self):
        empty = self.c.root / "elsewhere"; (empty / "config").mkdir(parents=True)
        (empty / "config/test.json").write_bytes(encoded(self.c.cfg))
        self.assertEqual(len(retired.run_sources(empty, "config/test.json", today=date(2026, 10, 25))["school"]), 6)

    def test_config_update_accepts_it_as_a_setting(self):
        self.retire(self.c.school)
        plan = plan_config(self.c.l, "config/test.json")
        self.assertEqual(plan["settings_changed"], [self.c.school + ".retired"]); self.assertEqual(plan["refused"], [])
        self.retire(self.c.school, "soon")
        with self.assertRaisesRegex(Rejected, "invalid_retired_date"):
            plan_config(self.c.l, "config/test.json")

    def test_school_attended_default_list(self):
        from coursesync import school_runtime

        class Day(date):
            @classmethod
            def today(cls): return date(2026, 10, 25)
        with mock.patch.object(retired, "date", Day):
            self.retire(self.c.school)
            self.assertEqual(len(school_runtime.school_sources(self.c.root, "config/test.json")), 5)
            for s in self.c.cfg["sources"]:
                s["retired"] = "2026-10-01"
            self.write(lambda cfg: None)
            week = {s["source_id"]: date(2026, 10, 20) for s in self.c.cfg["sources"]}
            # Every page retired and checked this week: a clear stop before any window opens.
            with mock.patch.object(retired, "last_checks", return_value=week),                     self.assertRaisesRegex(Rejected, "no_school_page_due_today"):
                school_runtime.school_attended(self.c.root, "config/test.json")

    def test_the_report_fields(self):
        db = self.c.l.db
        school = db.execute("SELECT * FROM sources WHERE source_id=?", (self.c.school,)).fetchone()
        conf = {"source_id": self.c.school, "kind": "polito_course", "retired": "2026-10-01"}

        def status(today, run_started):
            return report.source_status(db, school, run_started, None, configured=conf, today=today)
        active = report.source_status(db, school, None, None, today=date(2026, 10, 25))
        self.assertEqual((active["retired"], active["due_today"]), (None, True))
        out = status(date(2026, 10, 25), "2026-10-25T07:00:00.000Z")
        self.assertEqual((out["retired"], out["due_today"], out["checked_in_this_run"]), ("2026-10-01", False, False))
        self.assertFalse(out["no_updates_earned"])
        self.assertIsNone(out["retire_suggestion"])   # already retired: nothing to suggest
        active = {**conf, "academic_year": "2026/27", "teaching_period": "1"}; del active["retired"]
        suggest = lambda today: report.source_status(db, school, None, None, configured=active, today=today)["retire_suggestion"]
        self.assertIsNone(suggest(date(2027, 2, 28)))   # the winter exam session is not over yet
        self.assertEqual(suggest(date(2027, 3, 1)), {"course_id": school["course_id"], "over_since": "2027-03-01"})
        self.assertIsNone(report.source_status(db, school, None, None, configured={**active, "retired": "2027-06-01"},
                                                today=date(2027, 3, 1))["retire_suggestion"])   # retiring already planned
        # Checked in this run on its weekly day: a week-old complete check came before this run, so the page was due
        # (the check before this run decides, not today's), and it can earn "no updates".
        db.execute("""INSERT INTO source_checks SELECT 'CHK_OLD', source_id, run_id, scope_revision, '2026-10-12T10:00:00.000Z',
                      observed_until, manifest_ref, scan_state, change_verification FROM source_checks WHERE source_id=?""", (self.c.school,))
        out = status(date(2026, 10, 19), "2026-10-19T09:00:00.000Z")
        self.assertTrue(out["due_today"]); self.assertTrue(out["checked_in_this_run"])
        db.execute("UPDATE source_checks SET observed_from='2026-10-14T10:00:00.000Z' WHERE check_id='CHK_OLD'")
        self.assertFalse(status(date(2026, 10, 19), "2026-10-19T09:00:00.000Z")["due_today"])   # only 5 days old
        db.execute("UPDATE source_checks SET scan_state='incomplete' WHERE check_id='CHK_OLD'")
        self.assertTrue(status(date(2026, 10, 19), "2026-10-19T09:00:00.000Z")["due_today"])    # a failed check does not count


if __name__ == "__main__": unittest.main()
