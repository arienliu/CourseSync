"""What differs between Windows and macOS (M12, D79): where CourseSync keeps its own files outside the project, how a
process is recognised again, and where the outside tools are.

Windows is the tested system and behaves exactly as before. The macOS parts are written from Apple's and the tools'
documentation and are **not yet tested on a Mac** (ROADMAP M12): until a Mac user has tried them, a problem there is
reported, not guessed around. Other systems (Linux) keep the development fallbacks they had.
"""
import os
import subprocess
import sys
from pathlib import Path
from .common import Rejected

WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"


def name():
    return "windows" if WINDOWS else "macos" if MAC else "other"


def app_data():
    """The folder for programs' own data: %LOCALAPPDATA% on Windows, ~/Library/Application Support on macOS
    ($XDG_DATA_HOME or ~/.local/share elsewhere). None when Windows does not say (no LOCALAPPDATA)."""
    if WINDOWS:
        local = os.environ.get("LOCALAPPDATA")
        return Path(local) if local and Path(local).is_absolute() else None
    if MAC:
        return Path.home() / "Library" / "Application Support"
    xdg = os.environ.get("XDG_DATA_HOME")
    return Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local" / "share"


def unix_process_birth(pid):
    """A process's start, so a later process with the same number is not taken for it; None if it is gone.
    Linux: /proc (as before). macOS: `ps -o lstart=` (to the second, in the C locale so the text never changes)."""
    if Path("/proc/self/stat").exists():
        try:
            return Path(f"/proc/{int(pid)}/stat").read_text().split()[21]
        except FileNotFoundError:
            return None
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))], capture_output=True, text=True, timeout=10,
                             env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        raise Rejected("process_identity_unobservable") from None
    started = " ".join(out.stdout.split())
    if out.returncode != 0 or not started:
        return None   # ps answers 1 and nothing when there is no such process
    return started


def new_window():
    """What the user opens after installing a tool, so the new path is seen."""
    return "a new PowerShell window" if WINDOWS else "a new Terminal window"
