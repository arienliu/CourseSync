"""The outside programs CourseSync needs, and where to find them (docs/GETTING_STARTED.md step 2).

- Poppler: `pdfinfo` counts a PDF's pages (the reading queue); `pdftoppm` turns a too-big PDF into pictures (prepare);
  `pdftotext` and `pdftoppm` compare pages to find near-copies of files already read (copy-check, D82).
- LibreOffice: `soffice` converts Word, PowerPoint and old Excel files (prepare).

Each is looked for, in this order: its environment variable (COURSESYNC_PDFINFO, …), the folder of another Poppler
program whose variable is set (Poppler ships them together), the system path (never the current folder), then the usual
install folders (winget's Poppler folder, Program Files, and `D:\\Apps`, where the author keeps them: to be dropped once the
author's computer sets COURSESYNC_SOFFICE instead). A missing tool stops the command with `tool_missing` and the
install command; it is never recorded as a file that could not be read. `check-tools` lists what was found.
"""
import glob
import os
import re
import shutil
from functools import lru_cache
from pathlib import Path
from . import system
from .common import Rejected

# Windows looks in the current folder before the path; a program planted there must never be run (also for `git`).
os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")

POPPLER = "winget install --id oschwartz10612.Poppler --exact"
LIBREOFFICE = "winget install --id TheDocumentFoundation.LibreOffice --exact"
TOOLS = {
    "pdfinfo": {"env": "COURSESYNC_PDFINFO", "exe": "pdfinfo.exe", "package": "Poppler", "install": POPPLER},
    "pdftoppm": {"env": "COURSESYNC_PDFTOPPM", "exe": "pdftoppm.exe", "package": "Poppler", "install": POPPLER},
    "pdftotext": {"env": "COURSESYNC_PDFTOTEXT", "exe": "pdftotext.exe", "package": "Poppler", "install": POPPLER},
    "soffice": {"env": "COURSESYNC_SOFFICE", "exe": "soffice.com", "package": "LibreOffice", "install": LIBREOFFICE},
}
# macOS (M12, untested on a Mac): Homebrew installs Poppler's programs and LibreOffice's app.
MAC_INSTALL = {"Poppler": "brew install poppler", "LibreOffice": "brew install --cask libreoffice"}


def exe(name):
    """The program's file name: `pdfinfo.exe` on Windows, `pdfinfo` on macOS."""
    return TOOLS[name]["exe"] if system.WINDOWS else TOOLS[name]["exe"].split(".")[0]


def install(name):
    """The command that installs the tool on this system."""
    package = TOOLS[name]["package"]
    return TOOLS[name]["install"] if system.WINDOWS else MAC_INSTALL[package]


def mac_places(name):
    """Homebrew's folders (Apple silicon, then Intel) and the LibreOffice app, in the system or the user's Applications."""
    if TOOLS[name]["package"] == "Poppler":
        return [os.path.join(base, exe(name)) for base in ("/opt/homebrew/bin", "/usr/local/bin")]
    return [os.path.join(apps, "LibreOffice.app", "Contents", "MacOS", "soffice")
            for apps in ("/Applications", os.path.join(str(Path.home()), "Applications"))]


def places(name):
    """Glob patterns of the usual install folders, most likely first."""
    if not system.WINDOWS:
        return mac_places(name)
    exe = TOOLS[name]["exe"]
    local = os.environ.get("LOCALAPPDATA", "")
    program_files = [p for p in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), r"C:\Program Files") if p]
    if TOOLS[name]["package"] == "Poppler":
        found = ([os.path.join(local, "Microsoft", "WinGet", "Links", exe),
                  os.path.join(local, "Microsoft", "WinGet", "Packages", "oschwartz10612.Poppler_*", "poppler-*", "Library", "bin", exe)]
                 if local else [])
        for pf in program_files:   # winget run as administrator installs for all users, under Program Files\WinGet
            found += [os.path.join(pf, "WinGet", "Links", exe),
                      os.path.join(pf, "WinGet", "Packages", "oschwartz10612.Poppler_*", "poppler-*", "Library", "bin", exe),
                      os.path.join(pf, "poppler*", "Library", "bin", exe), os.path.join(pf, "poppler*", "bin", exe)]
        return found + [os.path.join(r"D:\Apps\Poppler", "poppler-*", "Library", "bin", exe)]   # the author's folder (see the docstring)
    return [os.path.join(pf, "LibreOffice", "program", exe) for pf in program_files] + [os.path.join(r"D:\Apps\LibreOffice", "program", exe)]


def which(program):
    """The program on the system path, or None; never one in the current folder (it could have been put there)."""
    found = shutil.which(program)
    if found and Path(found).resolve().parent == Path.cwd().resolve():
        return None
    return found


def version_order(path):
    """Sort key that reads numbers as numbers: poppler-25.07.0 is newer than poppler-9.0.0."""
    return [(0, int(part)) if part.isdigit() else (1, part.lower()) for part in re.split(r"(\d+)", path)]


@lru_cache(maxsize=None)
def find(name):
    """The tool's path, or None. A set environment variable must point to a file (no silent fallback)."""
    spec = TOOLS[name]
    chosen = os.environ.get(spec["env"])
    if chosen:
        if not Path(chosen).is_file():
            raise Rejected("tool_missing", f"{spec['env']} is set to {chosen}, which does not exist")
        return chosen
    for other, spec_other in TOOLS.items():   # e.g. pdftotext next to the pdfinfo that COURSESYNC_PDFINFO points to
        set_to = os.environ.get(spec_other["env"])
        if other != name and spec_other["package"] == spec["package"] and set_to and Path(set_to).is_file():
            sibling = Path(set_to).parent / exe(name)
            if sibling.is_file():
                return str(sibling)
    on_path = which(exe(name))
    if on_path:
        return on_path
    for pattern in places(name):
        hits = sorted(glob.glob(pattern), key=version_order, reverse=True)   # newest version folder first
        if hits and Path(hits[0]).is_file():
            return hits[0]
    return None


def require(name):
    """The tool's path; if it is not installed, stop with the install command."""
    path = find(name)
    if path is None:
        spec = TOOLS[name]
        raise Rejected("tool_missing", f"{spec['package']} is not installed ({exe(name)} not found). Install it with: "
                                       f"{install(name)} , open {system.new_window()}, then run check-tools")
    return path


def check_tools():
    """CLI entry: which tools were found, and how to install the missing ones."""
    find.cache_clear()
    found, missing = {}, []
    for name, spec in TOOLS.items():
        try:
            found[name] = find(name)
        except Rejected as e:
            found[name] = None; missing.append({"tool": name, "problem": e.detail}); continue
        if found[name] is None:
            missing.append({"tool": name, "package": spec["package"], "install": install(name)})
    return {"ok": not missing, "found": found, "missing": missing}
