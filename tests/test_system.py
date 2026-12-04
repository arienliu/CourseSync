"""M12 step 1: what differs between Windows and macOS (system.py). The Windows side is the real one on this computer;
the macOS side is run here with the system switched and `ps` faked, so a Mac user is still needed to confirm it."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import system, tools
from coursesync.common import Rejected


def as_mac():
    return mock.patch.multiple(system, WINDOWS=False, MAC=True)


class WindowsCase(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_windows_is_unchanged(self):
        self.assertEqual(system.app_data(), Path(os.environ["LOCALAPPDATA"]))
        self.assertEqual(tools.exe("pdfinfo"), "pdfinfo.exe"); self.assertEqual(tools.exe("soffice"), "soffice.com")
        self.assertIn("winget", tools.install("soffice"))
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "relative\\path"}):
            self.assertIsNone(system.app_data())   # school.profile_directory then stops with local_appdata_unavailable


class MacCase(unittest.TestCase):
    def test_app_data_and_tools(self):
        with as_mac(), mock.patch.object(Path, "home", return_value=Path("/Users/student")):
            self.assertEqual(system.app_data(), Path("/Users/student/Library/Application Support"))
            self.assertEqual(system.new_window(), "a new Terminal window")
            self.assertEqual((tools.exe("pdfinfo"), tools.exe("soffice")), ("pdfinfo", "soffice"))
            self.assertEqual(tools.install("pdftoppm"), "brew install poppler")
            self.assertEqual(tools.places("pdfinfo"), [os.path.join("/opt/homebrew/bin", "pdfinfo"), os.path.join("/usr/local/bin", "pdfinfo")])
            self.assertEqual(tools.places("soffice")[0], os.path.join("/Applications", "LibreOffice.app", "Contents", "MacOS", "soffice"))

    def test_a_missing_tool_says_how_to_install_it_on_a_mac(self):
        tools.find.cache_clear(); self.addCleanup(tools.find.cache_clear)
        with as_mac(), mock.patch.object(tools.shutil, "which", return_value=None), \
                mock.patch.object(tools, "mac_places", return_value=[]), mock.patch.dict(os.environ, {"COURSESYNC_SOFFICE": ""}):
            with self.assertRaises(Rejected) as e:
                tools.require("soffice")
        self.assertIn("brew install --cask libreoffice , open a new Terminal window", e.exception.detail)

    def ps(self, returncode, stdout):
        return mock.patch.object(system.subprocess, "run", return_value=subprocess.CompletedProcess([], returncode, stdout, ""))

    def test_process_birth_with_ps(self):
        no_proc = mock.patch.object(system.Path, "exists", return_value=False)   # a Mac has no /proc
        with no_proc, self.ps(0, "Thu Dec  3 09:06:01 2026\n") as run:
            self.assertEqual(system.unix_process_birth(123), "Thu Dec 3 09:06:01 2026")
            self.assertEqual(run.call_args.args[0], ["ps", "-o", "lstart=", "-p", "123"])
            self.assertEqual(run.call_args.kwargs["env"]["LC_ALL"], "C")   # the same text whatever the user's language
        with no_proc, self.ps(1, ""):
            self.assertIsNone(system.unix_process_birth(123))   # gone
        with no_proc, mock.patch.object(system.subprocess, "run", side_effect=OSError):
            with self.assertRaisesRegex(Rejected, "process_identity_unobservable"):
                system.unix_process_birth(123)

    def test_the_school_profile_goes_to_application_support(self):
        from coursesync import school
        home = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(home, ignore_errors=True))
        project = home / "CourseSync"; project.mkdir()
        with as_mac(), mock.patch.object(Path, "home", return_value=home):
            profile = school.profile_directory(project)
        self.assertEqual(profile, (home / "Library" / "Application Support" / "CourseSync" / "school-profile").resolve())


if __name__ == "__main__": unittest.main()
