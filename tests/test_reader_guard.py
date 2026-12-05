"""The course-reader's write guard (scripts/reader_guard.py, review 2026-12-05)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import reader_guard


class ReaderGuard(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp(prefix="guard-")).resolve()
        (self.project / "data/wiki/aud/files").mkdir(parents=True)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.project)

    def check(self, path, agent="course-reader", tool="Write"):
        event = {"agent_type": agent, "tool_name": tool, "tool_input": {"file_path": str(path)}, "cwd": str(self.project)}
        import contextlib, io
        with contextlib.redirect_stderr(io.StringIO()):
            return reader_guard.check(event, self.project)

    def test_only_a_note_in_a_course_files_folder(self):
        wiki = self.project / "data/wiki"
        self.assertEqual(self.check(wiki / "aud/files/brief--1a2b3c4d.md"), 0)
        self.assertEqual(self.check("data/wiki/studio-c/files/x--00000000.md"), 0)   # relative to the project
        for bad in (self.project / "src/coursesync/cli.py", self.project / ".claude/agents/course-reader.md",
                    wiki / ".git/hooks/pre-commit", wiki / "aud/index.md", wiki / "aud/files/x.py",
                    wiki / "aud/files/../../../src/x.md", wiki / "log.md", Path("C:/Windows/x.md"),
                    wiki / "aud/files/sub/x.md", wiki / ".git/files/x.md"):
            self.assertEqual(self.check(bad), 2, bad)

    def test_the_main_session_is_not_judged(self):
        self.assertEqual(self.check(self.project / "src/coursesync/cli.py", agent=None), 0)
        self.assertEqual(self.check(self.project / "src/coursesync/cli.py", agent="Explore"), 0)

    def test_run_as_a_hook(self):
        event = {"agent_type": "course-reader", "tool_input": {"file_path": str(self.project / "src/x.py")}}
        out = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/reader_guard.py")], input=json.dumps(event),
                             capture_output=True, text=True, env={"CLAUDE_PROJECT_DIR": str(self.project), "SYSTEMROOT": "C:\\Windows"})
        self.assertEqual(out.returncode, 2)
        self.assertIn("may write only its note", out.stderr)
        out = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/reader_guard.py")], input="not json",
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 2)   # unreadable: refused, never allowed


if __name__ == "__main__": unittest.main()
