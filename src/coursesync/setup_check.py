"""`setup-check`: is this computer and folder ready for CourseSync? (M9, docs/GETTING_STARTED.md step 2)

`scripts/setup.ps1` (Windows) and `scripts/setup.sh` (macOS) run it after installing the package; anyone can run it any time. It only reads. Each problem has a
`reason_code` (explained in the guide's §11) and a `fix`: the exact step or command that solves it. `problems` stop
the setup; `warnings` don't, but say what may go wrong later. `missing_tools` lists the packages the setup script may
offer to install (winget on Windows, Homebrew on macOS: M12, untested on a Mac). It uses the same probes as `support-info` (support.py), so both always agree.
"""
import shutil
import sys
from pathlib import Path
from . import support
from . import system
from .tools import TOOLS, install

SHORT_PATH = 30     # the guide's advice: CourseSync's own file names are long, and paths over 240 characters are refused
LONG_PATH = 50      # beyond this, deep course folders hit the 240-character limit (review 2026-12-05: the deepest
                    # paths CourseSync writes need a project folder of at most about 52 characters)
LOW_DISK_GB = 10    # a semester's files are a few gigabytes
# Folder names that sync tools use. Python does not see OneDrive's placeholder folders as links (checked on Windows 11),
# so a synced folder is recognised by the OneDrive variables (support.folder) and by these names in the path.
SYNCED = ("onedrive", "dropbox", "google drive", "googledrive", "my drive", "icloud drive", "iclouddrive",
          "mobile documents")   # macOS keeps iCloud Drive in ~/Library/Mobile Documents
MOVE = "Clone CourseSync again into a short local folder such as D:\\CourseSync or C:\\CourseSync (guide step 1)"
MAC_MOVE = "Clone CourseSync again into the shortest local folder you can, such as ~/CourseSync (guide step 1)"
SETUP = "the setup script"


def problem(code, fix):
    return {"reason_code": code, "fix": fix}


def setup_check(root):
    """CLI entry."""
    problems, warnings = [], []
    root = Path(root)

    move = MOVE if system.WINDOWS else MAC_MOVE
    if not (system.WINDOWS or system.MAC):
        problems.append(problem("system_not_supported", "CourseSync runs on Windows 10/11 and macOS (not yet tested on a Mac)"))
    if sys.version_info < (3, 12):
        problems.append(problem("python_too_old", ("Install Python 3.12 or newer from python.org (tick 'Add python.exe to "
                                                   "PATH')" if system.WINDOWS else "Install Python 3.12 or newer (brew install "
                                                   "python@3.13, or from python.org)") + ", delete the .venv folder, and run setup again"))
    if sys.prefix == sys.base_prefix:
        warnings.append(problem("not_in_venv", f"Run CourseSync with {system.venv_python()} ({SETUP} creates it)"))

    folder = support.folder(root)
    names = [part.lower() for part in Path(root).parts]
    synced = any(n in SYNCED or n.startswith("onedrive - ") for n in names)
    if folder["inside_onedrive"] or synced:
        problems.append(problem("synced_folder", move + "; not inside OneDrive, Dropbox, Google Drive or another synced folder"))
    if system.MAC and any(Path(root).resolve().is_relative_to((Path.home() / d).resolve()) for d in ("Desktop", "Documents")):
        warnings.append(problem("maybe_synced_by_icloud", "iCloud's 'Desktop & Documents' may sync this folder; " + move))
    if folder["path_length"] > LONG_PATH:
        problems.append(problem("folder_path_too_long", move))
    elif folder["path_length"] > SHORT_PATH:
        warnings.append(problem("folder_path_long", "Long course folder names may not fit; " + move))
    if not folder["path_is_ascii"]:
        warnings.append(problem("folder_path_not_ascii", "Letters with accents in the folder path may cause problems; " + move))
    if not folder["localappdata_set"]:
        problems.append(problem("local_appdata_unavailable", "Windows did not say where app data goes (LOCALAPPDATA); "
                                                             "run setup from a normal PowerShell window, not as another user"))
    elif not folder["localappdata_is_ascii"]:
        warnings.append(problem("user_folder_not_ascii", "Your Windows user folder has letters with accents; if signing in "
                                                         "to the school fails, report it with support-info"))
    if folder["free_disk_gb"] < LOW_DISK_GB:
        warnings.append(problem("low_disk_space", f"Only {folder['free_disk_gb']} GB free; a semester's files can take "
                                                  "several GB"))

    try:
        import playwright.sync_api  # noqa: F401  (only whether it can be imported)
    except ImportError:
        problems.append(problem("playwright_not_installed", f"{system.venv_python()} -m pip install -r requirements.txt"))
    chrome = support.chrome()
    if not chrome["chrome_found"]:
        problems.append(problem("chrome_not_found", "Install Google Chrome from https://www.google.com/chrome/ in the normal way"))
    if shutil.which("git") is None:
        warnings.append(problem("git_not_found", "Install Git (https://git-scm.com/download/win) to update CourseSync later"
                                if system.WINDOWS else "Install Git (xcode-select --install) to update CourseSync later"))

    found = support.tools()
    missing = []
    for name, spec in TOOLS.items():
        if found[name] == "env_points_nowhere":
            problems.append(problem("tool_missing", f"{spec['env']} points to a file that does not exist; fix or remove it"))
        elif not found[name] and spec["package"] not in [m["package"] for m in missing]:
            command = install(name)
            entry = {"package": spec["package"], "install": command}
            if system.WINDOWS:
                entry["winget_id"] = command.split("--id ")[1].split()[0]   # setup.ps1 installs with winget
            else:
                entry["brew_args"] = command.removeprefix("brew install ")   # setup.sh installs with Homebrew
            missing.append(entry)
            problems.append(problem("tool_missing", command + " , then run setup again"))

    config = root / "config" / "sources.local.json"
    if problems:
        step = "fix the problems above, then run setup again"
    elif not (config.is_file() and b"REPLACE_WITH_" not in config.read_bytes()):   # no finished course list yet
        step = f"find your courses: {system.venv_python()} scripts/coursesync.py school-setup (guide step 3)"
    elif not chrome.get("school_profile_exists"):   # review 2026-12-05: "ready" came before the remembered sign-in
        step = (f"remember your school sign-in: {system.venv_python()} scripts/coursesync.py school-login --source "
                "<any polito_… ID from your course list> (guide step 4)")
    else:
        step = "ready: say 'run CourseSync' in Claude Code"
    return {"ok": not problems, "problems": problems, "warnings": warnings, "missing_tools": missing, "next": step}
