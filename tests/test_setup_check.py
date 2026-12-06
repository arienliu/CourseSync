"""`setup-check` (M9 step 1): each problem a new computer can have gives a reason code and a fix."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import setup_check as sc
import json
import subprocess

GOOD_FOLDER = {"path_length": 14, "path_is_ascii": True, "inside_onedrive": False, "localappdata_set": True,
               "localappdata_is_ascii": True, "free_disk_gb": 120.0}
ALL_TOOLS = {"pdfinfo": True, "pdftoppm": True, "pdftotext": True, "soffice": True}


class SetupCheckCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="setup-check-")).resolve()   # macOS: /var is a link
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.folder, self.tools, self.chrome, self.profile = dict(GOOD_FOLDER), dict(ALL_TOOLS), True, True
        for target, value in ((sc.support, "folder"), (sc.support, "tools"), (sc.support, "chrome")):
            patch = mock.patch.object(target, value, side_effect=self.fake(value))
            patch.start(); self.addCleanup(patch.stop)
        which = mock.patch.object(sc.shutil, "which", return_value="git.exe"); which.start(); self.addCleanup(which.stop)

    def fake(self, name):
        return {"folder": lambda root: self.folder, "tools": lambda: self.tools,
                "chrome": lambda: {"chrome_found": self.chrome, "school_profile_exists": self.profile}}[name]

    def check(self):
        return sc.setup_check(self.root)

    def codes(self, key="problems"):
        return [p["reason_code"] for p in self.check()[key]]

    def test_a_ready_computer(self):
        out = self.check()
        self.assertTrue(out["ok"]); self.assertEqual(out["problems"], []); self.assertEqual(out["missing_tools"], [])
        self.assertIn("school-setup", out["next"])
        (self.root / "config").mkdir()
        (self.root / "config/sources.local.json").write_text('{"x": "REPLACE_WITH_ID"}', encoding="utf-8")
        self.assertIn("school-setup", self.check()["next"])   # an unfinished course list is not "ready"
        (self.root / "config/sources.local.json").write_text("{}", encoding="utf-8")
        self.assertIn("run CourseSync", self.check()["next"])
        self.profile = False   # review 2026-12-05: the remembered sign-in (guide step 4) comes before "ready"
        self.assertIn("school-login --source", self.check()["next"])

    @unittest.skipUnless(os.name == "nt", "winget (macOS: test_system)")
    def test_missing_tools_are_listed_once_per_package(self):
        self.tools = {"pdfinfo": False, "pdftoppm": False, "pdftotext": False, "soffice": False}
        out = self.check()
        self.assertFalse(out["ok"])
        self.assertEqual([(m["package"], m["winget_id"]) for m in out["missing_tools"]],
                         [("Poppler", "oschwartz10612.Poppler"), ("LibreOffice", "TheDocumentFoundation.LibreOffice")])
        self.assertEqual(self.codes(), ["tool_missing", "tool_missing"])
        self.assertIn("winget install --id oschwartz10612.Poppler --exact", out["problems"][0]["fix"])

    def test_a_tool_variable_pointing_nowhere(self):
        self.tools["soffice"] = "env_points_nowhere"
        out = self.check()
        self.assertEqual(out["missing_tools"], []); self.assertIn("COURSESYNC_SOFFICE", out["problems"][0]["fix"])

    @unittest.skipUnless(os.name == "nt", "Windows paths")
    def test_folder_problems(self):
        self.folder["inside_onedrive"] = True
        self.assertEqual(self.codes(), ["synced_folder"])
        self.folder["inside_onedrive"] = False
        for synced in (r"C:\Users\x\Dropbox\CourseSync", r"C:\Users\x\OneDrive - Politecnico\CourseSync",
                       r"G:\My Drive\CourseSync"):
            self.assertEqual([p["reason_code"] for p in sc.setup_check(synced)["problems"]], ["synced_folder"], synced)
        self.assertEqual(sc.setup_check(r"D:\boxes\CourseSync")["problems"], [])
        self.folder["path_length"] = 50
        self.assertEqual(self.codes(), []); self.assertEqual(self.codes("warnings"), ["folder_path_long"])
        self.folder["path_length"] = 51
        self.assertEqual(self.codes(), ["folder_path_too_long"])
        self.folder.update(path_length=14, path_is_ascii=False, localappdata_is_ascii=False, free_disk_gb=3.0)
        self.assertEqual(self.codes(), [])
        self.assertEqual(self.codes("warnings"), ["folder_path_not_ascii", "user_folder_not_ascii", "low_disk_space"])
        self.folder["localappdata_set"] = False
        self.assertEqual(self.codes(), ["local_appdata_unavailable"])

    def test_chrome_git_and_python(self):
        self.chrome = False
        self.assertEqual(self.codes(), ["chrome_not_found"])
        self.chrome = True
        with mock.patch.object(sc.shutil, "which", return_value=None):
            self.assertEqual(self.codes(), []); self.assertIn("git_not_found", self.codes("warnings"))
        with mock.patch.object(sc.sys, "version_info", (3, 11, 9)):
            self.assertEqual(self.codes(), ["python_too_old"])
        with mock.patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
            self.assertEqual(self.codes(), ["playwright_not_installed"])

    def test_the_command_setup_ps1_reads(self):
        # setup.ps1 needs: exit code 0 even with problems, one line of ASCII JSON with these keys.
        root = Path(__file__).resolve().parents[1]
        done = subprocess.run([sys.executable, str(root / "scripts/coursesync.py"), "--root", str(self.root), "setup-check"],
                              capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = done.stdout.decode("ascii").strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue({"ok", "problems", "warnings", "missing_tools", "next"} <= set(json.loads(lines[0])))

    def test_every_reason_code_is_explained_in_both_guides(self):
        import re
        root = Path(__file__).resolve().parents[1]
        codes = set(re.findall(r'problem\("([a-z_]+)"', Path(sc.__file__).read_text(encoding="utf-8")))
        script = (root / "scripts/setup.ps1").read_text(encoding="ascii")   # ASCII only: PowerShell 5.1 (see its header)
        codes |= set(re.findall(r'Stop-Setup "([a-z_]+)"', script))
        mac = (root / "scripts/setup.sh").read_text(encoding="utf-8")   # M12: the macOS setup's own codes too
        codes |= set(re.findall(r'stop_setup "([a-z_]+)"', mac))
        self.assertIn("brew_not_found", codes)
        self.assertGreaterEqual(len(codes), 20)
        for guide in ("GETTING_STARTED.md", "GETTING_STARTED.zh-CN.md", "GETTING_STARTED.it.md"):
            text = (root / "docs" / guide).read_text(encoding="utf-8")
            section = text[text.index("## 11."):]
            self.assertEqual(sorted(c for c in codes if f"`{c}`" not in section), [], guide)


if __name__ == "__main__":
    unittest.main()
