"""The report (M4 step 3): report-status facts, 'Coming up', earned 'no updates', report-publish."""
import stat
import sys
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import report, runs
from coursesync.common import Rejected
import test_reading
from test_reading import note

TODAY = date(2026, 10, 21)


def row(ident, due, status="open"):
    return {"id": ident, "task": "Task " + ident, "due": due, "was": [], "status": status}


class ComingUpCase(unittest.TestCase):
    def test_window_and_year_not_stated(self):
        rows = {"up": [row("UP-1", ["2026-10-27 23:59"]), row("UP-2", ["2026-11-20"]), row("UP-3", ["2026-10-20"], "passed"),
                       row("UP-4", ["26 Oct (year not stated)"], "unclear"), row("UP-5", ["unclear"], "unclear"),
                       row("UP-6", ["2026-10-30", "2026-10-28"], "conflict")]}
        out = report.coming_up(rows, TODAY)
        self.assertEqual([(x["id"], x["date"], x["year_stated"]) for x in out],
                         [("UP-4", "2026-10-26", False), ("UP-1", "2026-10-27", True), ("UP-6", "2026-10-28", True), ("UP-6", "2026-10-30", True)])


class ReportStatusCase(unittest.TestCase):
    def setUp(self):
        self.q = test_reading.QueueCase("runTest"); self.q.setUp(); self.c = self.q.c
        self.reports = self.c.root / "data/reports"; self.reports.mkdir(parents=True)

    def tearDown(self):
        for f in self.c.root.rglob("*"):
            if f.is_file(): f.chmod(stat.S_IWRITE | stat.S_IREAD)
        self.q.tearDown()

    def status(self, **kw):
        self.c.l.db.commit()
        return report.report_status(self.c.root, pdf_pages=self.q.fake_pages, now=datetime(2026, 10, 21, 8, 45), **kw)

    def test_first_report_lists_no_files_and_earns_nothing(self):
        r = self.status()
        self.assertTrue(r["first_report"]); self.assertEqual(r["files"], [])
        self.assertEqual(r["report_file"], "data/reports/2026-10-21_0845.md")
        drive = next(s for s in r["sources"] if s["name"] == "Studio C Drive")
        self.assertFalse(drive["checked_in_this_run"]); self.assertFalse(drive["no_updates_earned"])
        self.assertEqual(r["backlog"], {"read": 0, "waiting": 3, "could_not_read": [], "tool_missing": None})

    def test_changes_since_a_time(self):
        self.q.write_note("brief", note(sha=self.q.sha["brief"]), "aud")
        r = self.status(since="2026-01-01T00:00:00.000Z")
        self.assertFalse(r["first_report"])
        self.assertEqual(len(r["files"]), 5)
        brief = next(f for f in r["files"] if f["name"] == "brief.pdf")
        self.assertEqual(brief["change"], "new"); self.assertEqual(brief["library"], "data/library/Studio C Drive/01_Information/EXERCISE 1_AUD/brief.pdf")
        self.assertEqual(brief["note"], f"data/wiki/aud/files/x--{self.q.sha['brief'][:8]}.md")
        drive = next(s for s in r["sources"] if s["name"] == "Studio C Drive")
        self.assertEqual(drive["new"], 5); self.assertFalse(drive["no_updates_earned"])   # something is new

    def test_run_window_and_earned_no_updates(self):
        db = self.c.l.db
        runs.run_start(self.c.root, clock=lambda: "2026-10-19T09:00:00.000Z")
        db.execute("UPDATE source_checks SET change_verification='complete'")
        self.assertFalse(any(s["no_updates_earned"] for s in self.status()["sources"]))   # first report: nothing to compare with
        r = self.status(since="2026-10-19T11:00:00.000Z")
        drive = next(s for s in r["sources"] if s["name"] == "Studio C Drive")
        self.assertTrue(drive["checked_in_this_run"]); self.assertTrue(drive["no_updates_earned"])
        school = next(s for s in r["sources"] if s["name"] != "Studio C Drive")
        self.assertFalse(school["no_updates_earned"])   # never checked
        self.assertEqual(drive["verified_by"], "bytes")
        db.execute("UPDATE source_checks SET change_verification='partial'")
        db.execute("UPDATE verification_obligations SET state='pending' WHERE obligation_id=(SELECT min(obligation_id) FROM verification_obligations)")
        self.assertFalse(self.drive("2026-10-19T11:00:00.000Z")["no_updates_earned"])   # a due byte re-check did not succeed

    def drive(self, since):
        return next(s for s in self.status(since=since)["sources"] if s["name"] == "Studio C Drive")

    def test_head_checks_earn_no_updates(self):
        # D42: a 'partial' check (files only HEAD-checked, not due for a byte re-check) earns "no updates" when the list is
        # complete, no gap is open and every due byte re-check succeeded.
        db = self.c.l.db
        runs.run_start(self.c.root, clock=lambda: "2026-10-19T09:00:00.000Z")
        db.execute("UPDATE source_checks SET change_verification='partial'")
        db.execute("UPDATE verification_obligations SET state='satisfied'")
        since = "2026-10-19T11:00:00.000Z"
        d = self.drive(since)
        self.assertTrue(d["no_updates_earned"]); self.assertEqual(d["verified_by"], "head")
        db.execute("UPDATE verification_obligations SET state='pending' WHERE obligation_id=(SELECT min(obligation_id) FROM verification_obligations)")
        d = self.drive(since)
        self.assertFalse(d["no_updates_earned"]); self.assertIsNone(d["verified_by"])
        db.execute("UPDATE verification_obligations SET state='satisfied'")
        check = db.execute("SELECT check_id FROM source_checks WHERE source_id=?", (d["source_id"],)).fetchone()[0]
        db.execute("INSERT INTO check_gaps VALUES('G1',?,'head_missing','x',0)", (check,))
        d = self.drive(since)
        self.assertEqual(d["gaps"], ["head_missing"]); self.assertFalse(d["no_updates_earned"])   # a file without HEAD values

    def test_news_and_removed_files_block_no_updates(self):
        db = self.c.l.db
        runs.run_start(self.c.root, clock=lambda: "2026-10-19T09:00:00.000Z")
        db.execute("UPDATE source_checks SET change_verification='complete'")
        since = "2026-10-19T11:00:00.000Z"
        source, check = db.execute("SELECT source_id, check_id FROM source_checks").fetchone()
        res, art = db.execute("""SELECT r.resource_id, v.original_ref FROM resources r JOIN resource_versions v
            ON v.version_id=r.latest_saved_version_id ORDER BY r.resource_id LIMIT 1""").fetchone()
        db.execute("INSERT INTO announcement_revisions VALUES('AR1',?,?,?,NULL,'2026-10-19T12:00:00.000Z')", (res, "b" * 64, art))
        d = self.drive(since)
        self.assertEqual(d["news"], 1); self.assertFalse(d["no_updates_earned"])   # a new announcement is an update
        db.execute("DELETE FROM announcement_revisions WHERE announcement_revision_id='AR1'")
        self.assertTrue(self.drive(since)["no_updates_earned"])
        db.execute("INSERT INTO visibility_observations VALUES('VO1',?,?,?,'not_observed','x','2026-10-19T12:00:00.000Z')", (source, res, check))
        d = self.drive(since)
        self.assertEqual(d["removed"], 1); self.assertFalse(d["no_updates_earned"])   # a file gone online is an update

    def write(self, name, text):
        p = self.reports / name; p.write_text(text, encoding="utf-8"); return f"data/reports/{name}"

    def test_publish_copies_exactly(self):
        (self.c.root / "data/wiki/aud").mkdir(parents=True, exist_ok=True)
        (self.c.root / "data/wiki/aud/assignments.md").write_text('<a id="aud-1"></a>\n## AUD-1 — x\n', encoding="utf-8")
        text = "# CourseSync report · Wed 2026-10-21 08:45\n\n- [AUD-1](../wiki/aud/assignments.md#aud-1) and [index](<../wiki/aud/assignments.md>)\n"
        r = report.report_publish(self.c.root, self.write("2026-10-21_0845.md", text))
        self.assertTrue(r["published"])
        self.assertEqual((self.reports / "LATEST.md").read_bytes(), (self.reports / "2026-10-21_0845.md").read_bytes())

    def test_publish_refuses_broken_reports(self):
        r = report.report_publish(self.c.root, self.write("2026-10-21_0845.md", "# CourseSync report\n\n[x](../wiki/nope.md)\n"))
        self.assertEqual(r, {"published": False, "errors": ["line 3: broken link: ../wiki/nope.md"]})
        self.assertFalse((self.reports / "LATEST.md").exists())
        for name, text, code in [("today.md", "# CourseSync report\n", "report_name_must_be_data/reports/YYYY-MM-DD_HHMM.md"),
                                 ("2026-10-21_0900.md", "Hello\n", "report_must_start_with_title")]:
            with self.assertRaises(Rejected) as e:
                report.report_publish(self.c.root, self.write(name, text))
            self.assertEqual(e.exception.code, code)


if __name__ == "__main__": unittest.main()
