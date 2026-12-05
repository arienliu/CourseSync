"""The report (M4 step 3): report-status facts, 'Coming up', earned 'no updates', report-publish."""
import stat
import sys
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import report, retry, runs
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


    def test_a_january_day_in_december_is_next_year(self):
        """Review 2026-12-05: "5 Jan (year not stated)" seen on 25 Dec was guessed as last January and dropped."""
        rows = {"up": [row("UP-1", ["5 Jan (year not stated)"], "unclear"), row("UP-2", ["2026-12-25 08:00"], "passed · changed")]}
        out = report.coming_up(rows, date(2026, 12, 25))
        self.assertEqual([(x["id"], x["date"]) for x in out], [("UP-1", "2027-01-05")])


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

    def test_paused_files_are_listed(self):
        # D69: a paused download keeps a check partial; the report says which file, why, and who retries it.
        db = self.c.l.db
        ob, task = db.execute("SELECT obligation_id, task_id FROM verification_obligations ORDER BY obligation_id LIMIT 1").fetchone()
        db.execute("UPDATE verification_obligations SET state='pending' WHERE obligation_id=?", (ob,))
        db.execute("UPDATE tasks SET state='paused', blocked_reason='resource' WHERE task_id=?", (task,))
        db.execute("""UPDATE attempts SET state='failed', error_code='school_request_failed', ended_at='2026-10-19T10:00:00.000Z'
            WHERE attempt_id=(SELECT attempt_id FROM attempts WHERE task_id=? ORDER BY attempt_seq DESC LIMIT 1)""", (task,))
        r = self.status()
        [paused] = r["paused_files"]
        self.assertEqual((paused["retry"], paused["error_code"], paused["saved_before"], paused["tries"]), ("next check", "school_request_failed", True, 1))
        d = next(s for s in r["sources"] if s["source_id"] == paused["source_id"])
        self.assertEqual((d["downloads_paused"], d["downloads_waiting"]), (1, 0)); self.assertFalse(d["no_updates_earned"])
        # still listed, and still blocking "no updates", when the latest check had no reason to look at the file again
        runs.run_start(self.c.root, clock=lambda: "2026-10-19T09:00:00.000Z")
        db.execute("UPDATE source_checks SET change_verification='complete'"); db.execute("UPDATE verification_obligations SET state='satisfied'")
        d = self.drive("2026-10-19T11:00:00.000Z")
        self.assertEqual(d["downloads_paused"], 1); self.assertFalse(d["no_updates_earned"])
        for n in range(3):
            db.execute("INSERT INTO ownership_history VALUES(?,1,?,'2026-10-20T10:00:00.000Z')", (f"H{n}", "resume:" + retry.evidence(task, "school_request_failed", "x")))
        self.assertEqual(self.status()["paused_files"][0]["retry"], "you")   # three retries made: now the user decides
        db.execute("DELETE FROM ownership_history WHERE event_id IN ('H0','H1','H2')")
        db.execute("UPDATE attempts SET error_code='disk_limit' WHERE task_id=?", (task,))
        self.assertEqual(self.status()["paused_files"][0]["retry"], "you")   # a full disk needs a person
        res, source, check = db.execute("""SELECT r.resource_id, s.source_id, v.check_id FROM verification_tasks vt JOIN resources r ON r.resource_id=vt.resource_id
            JOIN sources s ON s.namespace=r.source_namespace JOIN verification_obligations v ON v.task_id=vt.task_id WHERE vt.task_id=?""", (task,)).fetchone()
        db.execute("INSERT INTO visibility_observations VALUES('VO9',?,?,?,'out_of_scope','x','2026-10-20T12:00:00.000Z')", (source, res, check))
        self.assertEqual(self.status()["paused_files"], [])   # a file the user blocked is not reported

    def test_a_file_blocked_since_the_last_check_is_not_reported(self):
        # 2026-12-04: the user blocked a broken Drive copy of EX3_Layout.ai; the report must not ask about it again
        # while waiting for the next Drive check to mark it out of scope.
        from coursesync.folders import decide
        db = self.c.l.db
        task, remote, source = db.execute("""SELECT vt.task_id, r.remote_resource_id, s.source_id FROM verification_tasks vt
            JOIN resources r ON r.resource_id=vt.resource_id JOIN sources s ON s.namespace=r.source_namespace LIMIT 1""").fetchone()
        db.execute("UPDATE tasks SET state='paused', blocked_reason='resource' WHERE task_id=?", (task,))
        self.assertEqual(len(self.status()["paused_files"]), 1)
        decide(self.c.l, source, remote, "block", "user", "broken copy; its PDF twin is read")
        r = self.status()
        self.assertEqual(r["paused_files"], [])
        self.assertEqual(next(s for s in r["sources"] if s["source_id"] == source)["downloads_paused"], 0)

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
