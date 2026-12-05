"""Runs, log.md and the wiki's own Git history (M4 steps 2 and 6)."""
import json
import stat
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import runs
from coursesync.common import Rejected
import test_reading
from test_reading import note


class RunCase(unittest.TestCase):
    def setUp(self):
        self.q = test_reading.QueueCase("runTest"); self.q.setUp()
        self.root = self.q.c.root
        self.wiki = self.root / "data/wiki"
        self.times = iter(f"2026-10-2{d}T0{h}:00:00.000Z" for d in range(1, 10) for h in range(1, 10))

    def tearDown(self):
        for f in self.wiki.rglob("*"):   # Git keeps its objects read-only
            if f.is_file(): f.chmod(stat.S_IWRITE | stat.S_IREAD)
        self.q.tearDown()

    def clock(self): return next(self.times)

    def test_wiki_commit_is_private_and_idempotent(self):
        self.q.write_note("brief", note(sha=self.q.sha["brief"]), "aud")
        r = runs.wiki_commit(self.root, "First")
        self.assertTrue(r["committed"]); self.assertTrue((self.wiki / ".git").is_dir())
        self.assertEqual([c["status"] for c in r["changes"]], ["A"])
        self.assertEqual(runs.wiki_commit(self.root, "Again"), {"committed": False, "changes": []})
        subprocess.run(["git", "--git-dir", str(self.wiki / ".git"), "remote", "add", "origin", "https://example.org/x.git"], check=True)
        with self.assertRaises(Rejected) as e:
            runs.wiki_commit(self.root, "Third")
        self.assertEqual(e.exception.code, "wiki_repository_has_a_remote")

    def test_one_run_at_a_time(self):
        first = runs.run_start(self.root, clock=self.clock)["run"]
        self.assertIsNone(first["since"])
        with self.assertRaises(Rejected) as e:
            runs.run_start(self.root, clock=self.clock)
        self.assertEqual(e.exception.code, "run_already_active")
        second = runs.run_start(self.root, take_over=True, clock=self.clock)
        self.assertEqual(second["abandoned"]["state"], "abandoned")
        record = json.loads((self.root / f"data/runs/{first['run_id']}.json").read_text(encoding="utf-8"))
        self.assertEqual(record["state"], "abandoned")

    def test_since_is_previous_end_and_take_over_keeps_window(self):
        # Found 2026-10-23: items collected during the previous run were reported again (since = its start), and a
        # take-over did not count the abandoned run's checks.
        at = lambda t: (lambda: t)
        runs.run_start(self.root, clock=at("2026-10-22T14:52:00.000Z"))
        runs.run_end(self.root, "completed", pages=self.q.fake_pages, clock=at("2026-10-22T15:12:00.000Z"))
        stopped = runs.run_start(self.root, clock=at("2026-10-22T22:58:00.000Z"))["run"]
        self.assertEqual(stopped["since"], "2026-10-22T15:12:00.000Z")   # the previous run's end, not its start
        self.assertEqual(stopped["window_from"], "2026-10-22T22:58:00.000Z")
        taken = runs.run_start(self.root, take_over=True, clock=at("2026-10-22T23:25:00.000Z"))["run"]
        self.assertEqual((taken["window_from"], taken["since"]), ("2026-10-22T22:58:00.000Z", "2026-10-22T15:12:00.000Z"))
        later = runs.run_start(self.root, clock=at("2026-10-23T12:00:00.000Z"))["run"]   # 12 h later: stale, not continued
        self.assertEqual(later["window_from"], "2026-10-23T12:00:00.000Z")

    def test_stale_run_is_replaced(self):
        runs.run_start(self.root, clock=lambda: "2026-10-21T01:00:00.000Z")
        r = runs.run_start(self.root, clock=lambda: "2026-10-21T13:30:00.000Z")
        self.assertIn("after 12 hours", r["abandoned"]["note"])

    def test_run_end_logs_and_commits(self):
        first = runs.run_start(self.root, clock=self.clock)["run"]
        self.q.write_note("brief", note(sha=self.q.sha["brief"]), "aud")
        report = self.root / "data/reports/2026-10-21_0100.md"; report.parent.mkdir(parents=True); report.write_text("# R\n", encoding="utf-8")
        end = runs.run_end(self.root, "completed", report="data/reports/2026-10-21_0100.md", pages=self.q.fake_pages, clock=self.clock)
        self.assertEqual((end["run"]["notes_added"], end["wiki_check_ok"]), (1, True))
        self.assertFalse((self.root / "data/runs/active.json").exists())
        log = (self.wiki / "log.md").read_text(encoding="utf-8")
        self.assertTrue(log.startswith("# CourseSync wiki — log"))
        self.assertIn(f"run {first['run_id']} (completed)", log)
        self.assertIn(f"- Notes added: 1 — x--{self.q.sha['brief'][:8]}.md", log)
        self.assertIn("- Report: data/reports/2026-10-21_0100.md", log)
        self.assertEqual(runs.pending_changes(self.wiki), [])   # everything, log.md included, is committed
        second = runs.run_start(self.root, clock=self.clock)["run"]
        self.assertEqual((second["since"], second["previous_report"]), (end["run"]["ended_at"], "data/reports/2026-10-21_0100.md"))
        runs.run_end(self.root, "partial", pages=self.q.fake_pages, clock=self.clock)
        log = (self.wiki / "log.md").read_text(encoding="utf-8")
        self.assertEqual(log.count("## "), 2); self.assertIn("(partial)\n- Notes added: 0\n", log)

    def test_an_unreadable_marker_is_a_stopped_run(self):
        """Review 2026-12-05: a power cut while writing active.json blocked run-start and run-end until fixed by hand."""
        (self.root / "data/runs").mkdir(parents=True, exist_ok=True)
        (self.root / "data/runs/active.json").write_bytes(b"")
        with self.assertRaises(Rejected) as e:
            runs.run_end(self.root, "completed", pages=self.q.fake_pages)
        self.assertEqual(e.exception.code, "no_active_run")
        r = runs.run_start(self.root, clock=self.clock)
        self.assertEqual(r["abandoned"]["run_id"], "RUN-unreadable")
        self.assertEqual(json.loads((self.root / "data/runs/active.json").read_text(encoding="utf-8"))["run_id"], r["run"]["run_id"])
        self.assertEqual(list((self.root / "data/runs").glob("*.part")), [])

    def test_run_end_again_after_a_failed_commit_logs_once(self):
        first = runs.run_start(self.root, clock=self.clock)["run"]
        with unittest.mock.patch.object(runs, "wiki_commit", side_effect=Rejected("wiki_git_failed", "index.lock")):
            with self.assertRaises(Rejected):
                runs.run_end(self.root, "completed", pages=self.q.fake_pages, clock=self.clock)
        runs.run_end(self.root, "completed", pages=self.q.fake_pages, clock=self.clock)
        log = (self.wiki / "log.md").read_text(encoding="utf-8")
        self.assertEqual(log.count(f"run {first['run_id']} ("), 1)

    def test_wiki_git_runs_no_hooks(self):
        """Review 2026-12-05: text from course files lives in the wiki; a hook in its repository must never run."""
        runs.wiki_commit(self.root, "First") if self.q.write_note("brief", note(sha=self.q.sha["brief"]), "aud") else None
        hook = self.wiki / ".git/hooks/pre-commit"; hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("#!/bin/sh\necho ran > \"$GIT_DIR/../hook-ran.txt\"\nexit 1\n", encoding="utf-8"); hook.chmod(0o755)
        self.q.write_note("l1", note(sha=self.q.sha["l1"], course="statistics"), "statistics")
        self.assertTrue(runs.wiki_commit(self.root, "Second")["committed"])   # a hook that fails would have stopped it
        self.assertFalse((self.wiki / "hook-ran.txt").exists())

    def test_run_end_needs_an_active_run(self):
        with self.assertRaises(Rejected) as e:
            runs.run_end(self.root, "completed", pages=self.q.fake_pages)
        self.assertEqual(e.exception.code, "no_active_run")


if __name__ == "__main__": unittest.main()
