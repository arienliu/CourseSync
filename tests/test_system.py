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

    def ps(self, returncode, stdout, stderr=""):
        return mock.patch.object(system.subprocess, "run", return_value=subprocess.CompletedProcess([], returncode, stdout, stderr))

    def test_process_birth_with_ps(self):
        no_proc = mock.patch.object(system.Path, "exists", return_value=False)   # a Mac has no /proc
        with no_proc, self.ps(0, "Ss   Thu Dec  3 08:06:01 2026\n") as run:
            self.assertEqual(system.unix_process_birth(123), "Thu Dec 3 08:06:01 2026")
            self.assertEqual(run.call_args.args[0], ["ps", "-o", "stat=", "-o", "lstart=", "-p", "123"])
            env = run.call_args.kwargs["env"]   # the same text whatever the user's language and time zone
            self.assertEqual((env["LC_ALL"], env["TZ"]), ("C", "UTC"))
        with no_proc, self.ps(1, ""):
            self.assertIsNone(system.unix_process_birth(123))   # gone
        with no_proc, self.ps(0, "Z    Thu Dec  3 08:06:01 2026\n"):
            self.assertIsNone(system.unix_process_birth(123))   # a zombie has ended
        for answer in ((1, "", "ps: Operation not permitted"), (0, "garbled"), (2, "")):
            with no_proc, self.ps(*answer), self.assertRaisesRegex(Rejected, "process_identity_unobservable"):
                system.unix_process_birth(123)   # ps could not look: never taken as "gone"
        with no_proc, mock.patch.object(system.subprocess, "run", side_effect=OSError):
            with self.assertRaisesRegex(Rejected, "process_identity_unobservable"):
                system.unix_process_birth(123)

    def test_the_school_profile_goes_to_application_support(self):
        from coursesync import school
        home = Path(tempfile.mkdtemp()).resolve()   # macOS: /var is a link to /private/var
        self.addCleanup(lambda: __import__("shutil").rmtree(home, ignore_errors=True))
        project = home / "CourseSync"; project.mkdir()
        with as_mac(), mock.patch.object(Path, "home", return_value=home):
            profile = school.profile_directory(project)
        self.assertEqual(profile, (home / "Library" / "Application Support" / "CourseSync" / "school-profile").resolve())


    def test_setup_check_on_a_mac(self):
        from coursesync import setup_check as sc, support
        home = Path(tempfile.mkdtemp()).resolve(); self.addCleanup(lambda: __import__("shutil").rmtree(home, ignore_errors=True))
        project = home / "Documents" / "CourseSync"; project.mkdir(parents=True)
        with as_mac(), mock.patch.object(Path, "home", return_value=home),                 mock.patch.object(support, "tools", return_value={"pdfinfo": False, "pdftoppm": False, "pdftotext": False, "soffice": True}),                 mock.patch.object(support, "chrome", return_value={"chrome_found": True, "school_profile_exists": False}):
            result = sc.setup_check(project)
        codes = {p["reason_code"] for p in result["problems"] + result["warnings"]}
        self.assertNotIn("system_not_supported", codes); self.assertNotIn("local_appdata_unavailable", codes)
        self.assertIn("maybe_synced_by_icloud", codes)
        self.assertEqual(result["missing_tools"], [{"package": "Poppler", "install": "brew install poppler", "brew_args": "poppler"}])
        with as_mac():
            self.assertEqual(system.venv_python(), ".venv/bin/python")   # what the fixes and "next" tell a Mac user


class MissingLedgerCase(unittest.TestCase):
    def test_collected_files_without_their_database_are_never_started_over(self):
        """Review 2026-12-05: a deleted or quarantined database made a new empty ledger beside the old files."""
        from coursesync.ledger import Ledger
        root = Path(tempfile.mkdtemp(prefix="ledger-"))
        try:
            (root / "data/originals/abc").mkdir(parents=True); (root / "data/originals/abc/original.pdf").write_bytes(b"%PDF-")
            with self.assertRaises(Rejected) as e:
                Ledger(root, initialize=True)
            self.assertEqual(e.exception.code, "ledger_missing_with_existing_data")
            self.assertFalse((root / "data/state.sqlite3").exists())
            from coursesync.guard import Session   # the guard says why, instead of a bare guard_start_failed
            with self.assertRaises(Rejected) as e:
                Session(root)
            self.assertEqual(e.exception.code, "ledger_missing_with_existing_data")
        finally:
            import shutil; shutil.rmtree(root)


@unittest.skipUnless(os.name == "nt", "Windows process handles")
class ProcessIdentityCase(unittest.TestCase):
    def test_no_running_process_blocks_recovery(self):
        """Review 2026-12-05: a protected process that reused an old guard's number made every start fail."""
        import csv, io
        from coursesync.guard import process_birth
        listing = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace").stdout
        for row in csv.reader(io.StringIO(listing)):
            if len(row) > 1 and row[1].isdecimal():
                process_birth(int(row[1]))   # never raises process_identity_unobservable
        self.assertTrue(process_birth(os.getpid()).isdecimal())   # our own process is always readable


if __name__ == "__main__": unittest.main()
