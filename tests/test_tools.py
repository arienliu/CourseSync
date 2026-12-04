"""Poppler and LibreOffice: found in the usual places; a missing one stops the command and marks no file (tools.py)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync import prepare as prep, reading, tools, wiki
from coursesync.common import Rejected
import test_prepare
import test_reading

TEST_ROOT = ROOT / "data" / "m1-tests"
TEST_ROOT.mkdir(parents=True, exist_ok=True)
NO_ENV = {k: "" for k in ("COURSESYNC_PDFINFO", "COURSESYNC_PDFTOPPM", "COURSESYNC_PDFTOTEXT", "COURSESYNC_SOFFICE")}


class FindCase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="tools-", dir=TEST_ROOT))
        tools.find.cache_clear()
        self.addCleanup(tools.find.cache_clear)

    def tearDown(self):
        assert self.dir.resolve().is_relative_to(TEST_ROOT.resolve())
        shutil.rmtree(self.dir)

    def exe(self, *parts):
        p = self.dir.joinpath(*parts); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b"MZ")
        return str(p)

    def isolated(self, **env):
        """Nothing on the path, no install folder except those made in self.dir."""
        values = {**NO_ENV, "LOCALAPPDATA": str(self.dir / "local"), "ProgramFiles": str(self.dir / "pf"),
                  "ProgramFiles(x86)": str(self.dir / "pf86"), **env}
        return [patch.dict(os.environ, values), patch("shutil.which", return_value=None),
                patch.object(tools, "places", lambda name, real=tools.places: [p for p in real(name) if p.startswith(str(self.dir))])]

    def run_isolated(self, fn, **env):
        ctx = self.isolated(**env)
        for c in ctx: c.__enter__()
        try: return fn()
        finally:
            for c in reversed(ctx): c.__exit__(None, None, None)
            tools.find.cache_clear()

    @unittest.skipUnless(os.name == "nt", "Windows install folders and winget (macOS: test_system)")
    def test_winget_poppler_newest_version(self):
        self.exe("local", "Microsoft", "WinGet", "Packages", "oschwartz10612.Poppler_Source_x", "poppler-25.07.0", "Library", "bin", "pdfinfo.exe")
        new = self.exe("local", "Microsoft", "WinGet", "Packages", "oschwartz10612.Poppler_Source_x", "poppler-26.09.0", "Library", "bin", "pdfinfo.exe")
        self.assertEqual(self.run_isolated(lambda: tools.find("pdfinfo")), new)

    @unittest.skipUnless(os.name == "nt", "Windows install folders and winget (macOS: test_system)")
    def test_libreoffice_in_program_files(self):
        lo = self.exe("pf", "LibreOffice", "program", "soffice.com")
        self.assertEqual(self.run_isolated(lambda: tools.find("soffice")), lo)

    def test_environment_variable_wins_and_must_exist(self):
        mine = self.exe("custom", "pdfinfo.exe")
        self.assertEqual(self.run_isolated(lambda: tools.find("pdfinfo"), COURSESYNC_PDFINFO=mine), mine)
        with self.assertRaises(Rejected) as e:
            self.run_isolated(lambda: tools.find("pdfinfo"), COURSESYNC_PDFINFO=str(self.dir / "nothing.exe"))
        self.assertEqual(e.exception.code, "tool_missing")

    def test_pdftotext_next_to_the_pdfinfo_set_by_hand(self):
        info = self.exe("custom", tools.exe("pdfinfo")); text = self.exe("custom", tools.exe("pdftotext"))
        self.assertEqual(self.run_isolated(lambda: tools.find("pdftotext"), COURSESYNC_PDFINFO=info), text)
        mine = self.exe("other", tools.exe("pdftotext"))   # its own variable still wins
        self.assertEqual(self.run_isolated(lambda: tools.find("pdftotext"), COURSESYNC_PDFINFO=info, COURSESYNC_PDFTOTEXT=mine), mine)

    @unittest.skipUnless(os.name == "nt", "Windows install folders and winget (macOS: test_system)")
    def test_version_folders_sort_by_number(self):
        new = self.exe("local", "Microsoft", "WinGet", "Packages", "oschwartz10612.Poppler_Source_x", "poppler-25.07.0", "Library", "bin", "pdfinfo.exe")
        self.exe("local", "Microsoft", "WinGet", "Packages", "oschwartz10612.Poppler_Source_x", "poppler-9.0.0", "Library", "bin", "pdfinfo.exe")
        self.assertEqual(self.run_isolated(lambda: tools.find("pdfinfo")), new)   # as text, "9" would come after "2"
        self.assertGreater(tools.version_order("poppler-25.07.0"), tools.version_order("poppler-9.0.0"))

    def test_a_program_in_the_current_folder_is_never_chosen(self):
        here = self.dir / "cwd"; planted = Path(self.exe("cwd", tools.exe("pdfinfo"))); planted.chmod(0o755)
        empty = self.dir / "empty"; empty.mkdir()
        before = os.getcwd(); os.chdir(here)
        try:
            for path in (str(empty), os.curdir):   # Windows' own current-folder search, and "." written in PATH
                with patch.dict(os.environ, {**NO_ENV, "PATH": path}), patch.object(tools, "places", return_value=[]):
                    tools.find.cache_clear()
                    self.assertIsNone(tools.find("pdfinfo"), path)
        finally:
            os.chdir(before); tools.find.cache_clear()

    @unittest.skipUnless(os.name == "nt", "Windows install folders and winget (macOS: test_system)")
    def test_missing_tool_says_how_to_install(self):
        with self.assertRaises(Rejected) as e:
            self.run_isolated(lambda: tools.require("soffice"))
        self.assertEqual(e.exception.code, "tool_missing")
        self.assertIn("winget install --id TheDocumentFoundation.LibreOffice --exact", e.exception.detail)
        result = self.run_isolated(tools.check_tools)
        self.assertFalse(result["ok"])
        self.assertEqual(sorted(m["tool"] for m in result["missing"]), ["pdfinfo", "pdftoppm", "pdftotext", "soffice"])


def no_tool(*args, **kw):
    raise Rejected("tool_missing", "Poppler is not installed")


class MissingToolStopsCase(unittest.TestCase):
    def test_reading_queue_stops_and_wiki_check_reports_it_apart(self):
        q = test_reading.QueueCase("runTest"); q.setUp(); self.addCleanup(q.tearDown)
        q.c.l.db.commit()
        with self.assertRaises(Rejected) as e:
            reading.reading_queue(q.c.root, pages=no_tool)
        self.assertEqual(e.exception.code, "tool_missing")
        check = wiki.wiki_check(q.c.root, pages=no_tool, write=False)   # run-end and report-status still work
        self.assertFalse(check["ok"]); self.assertEqual(check["tool_missing"], "Poppler is not installed")
        self.assertEqual(check["could_not_read"], [])   # no file is blamed
        self.assertTrue(wiki.wiki_check(q.c.root, pages=q.fake_pages, write=False)["ok"])

    def test_good_notes_are_not_blamed_and_indexes_stay(self):
        q = test_reading.QueueCase("runTest"); q.setUp(); self.addCleanup(q.tearDown)
        q.c.l.db.commit()
        q.write_note("brief", test_reading.note(sha=q.sha["brief"]), "aud")
        good = wiki.wiki_check(q.c.root, pages=q.fake_pages)   # writes the indexes
        self.assertTrue(good["ok"], good); self.assertEqual((good["complete"], good["contents_read"]), (1, 1))
        index = q.c.root / "data/wiki/aud/index.md"; before = index.read_text(encoding="utf-8")
        check = wiki.wiki_check(q.c.root, pages=no_tool)   # as run-end calls it, with writing on
        self.assertFalse(check["ok"]); self.assertEqual(check["invalid"], []); self.assertEqual(check["unchecked_notes"], 1)
        self.assertEqual(check["indexes_written"], []); self.assertEqual(index.read_text(encoding="utf-8"), before)
        self.assertEqual(check["could_not_read"], [])

    def test_command_line_shows_what_to_install(self):
        q = test_reading.QueueCase("runTest"); q.setUp(); self.addCleanup(q.tearDown)
        q.c.l.db.commit()
        env = {**os.environ, "COURSESYNC_PDFINFO": str(TEST_ROOT / "no-such-pdfinfo.exe")}
        out = subprocess.run([sys.executable, str(ROOT / "scripts/coursesync.py"), "--root", str(q.c.root), "reading-queue"],
                             capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 2)
        shown = json.loads(out.stdout)
        self.assertEqual(shown["reason_code"], "tool_missing"); self.assertIn("COURSESYNC_PDFINFO", shown["detail"])

    def test_prepare_records_nothing_for_the_file(self):
        p = test_prepare.PrepareCase("runTest"); p.setUp(); self.addCleanup(p.tearDown)
        item = p.original(test_prepare.document(), ".docx", "brief.docx", "word")
        with self.assertRaises(Rejected) as e:
            prep.prepare_one(p.paths, item, no_tool)
        self.assertEqual(e.exception.code, "tool_missing")
        self.assertFalse((p.root / "data/prepared" / item["sha256"]).exists())   # tried again once the tool is installed


if __name__ == "__main__":
    unittest.main()
