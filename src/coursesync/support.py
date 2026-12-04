"""`support-info`: a short summary a tester can paste into an issue or a message (M8, docs/TESTERS.md).

It says what was installed and how the last checks went, using only versions, yes/no answers, counts, dates, states and
the program's own reason codes. It never prints a course name or code, a source ID, a teacher, a file or folder name,
a path, an e-mail or the Windows user name: sources are numbered by kind (`school 1`, `drive 1`, `mail 1`).

It only reads. The database is opened read-only, nothing is created, and a part that cannot be read becomes
`{"problem": <reason code or error type>}` instead of stopping the command; error messages are never printed,
because they can contain paths.
"""
import ast
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from functools import lru_cache
from importlib import metadata
from pathlib import Path
from .common import Rejected, sha
from .tools import which

NAMES = {"courses.py"}   # course IDs and wiki folder names: from these files only the codes given to Rejected(...)
CODE = re.compile(r"[a-z][a-z0-9_]{1,63}")
HTTP = re.compile(r"(school_)?http_\d{3}")      # "school_http_" + status (school.py), "http_" + status
ADMISSION = "download_admission_"               # + a Rejected code (school_runtime.py, drive_runtime.py)
KINDS = {"polito_course": "school", "google_drive_folder": "drive", "polito_mail": "mail"}
NOTE = ("Safe to share: no course names or codes, teachers, file names, paths, e-mail or user name. "
        "Read it before you paste it; if you see anything personal, delete that line and tell us.")


@lru_cache(maxsize=1)
def known_codes():
    """Every lowercase word written as a text literal in the program's own source: its reason codes and categories.
    A value is printed only if it is one of these, so a name stored where a code should be can never pass."""
    found = set()
    for path in Path(__file__).resolve().parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if path.name in NAMES:
                is_code = isinstance(node, ast.Call) and getattr(node.func, "id", None) == "Rejected" and node.args
                node = node.args[0] if is_code else None
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and CODE.fullmatch(node.value):
                found.add(node.value)
    return frozenset(found)


def code(value):
    """A program reason code passes as it is; anything else (it could be a name) becomes 'other'."""
    if value is None:
        return None
    if not isinstance(value, str):
        return "other"
    if value in known_codes() or HTTP.fullmatch(value):
        return value
    if value.startswith(ADMISSION) and value[len(ADMISSION):] in known_codes():
        return value
    return "other"


def guarded(part):
    try:
        return part()
    except Rejected as e:
        return {"problem": code(e.code)}
    except Exception as e:   # the message may hold a path: only the error type is shown
        return {"problem": type(e).__name__}


def ascii_only(text):
    return text.isascii()


def git(root, *args):
    program = which("git")   # its full path: never a git.exe in the current folder
    if program is None:
        return None
    # --no-optional-locks: `git status` would otherwise refresh (write) .git/index
    done = subprocess.run([program, "--no-optional-locks", "-C", str(root), *args], capture_output=True, text=True, timeout=20,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return done.stdout.strip() if done.returncode == 0 else None


def version(root):
    if which("git") is None:
        return {"git_found": False}
    changed = git(root, "status", "--porcelain", "--untracked-files=no")
    return {"git_found": True, "commit": git(root, "rev-parse", "--short", "HEAD"),
            "commit_date": git(root, "log", "-1", "--format=%cs"),
            "on_main": git(root, "rev-parse", "--abbrev-ref", "HEAD") == "main",
            "program_files_changed": None if changed is None else len(changed.splitlines())}


def system():
    try:
        playwright = metadata.version("playwright")
    except metadata.PackageNotFoundError:
        playwright = None
    return {"windows": platform.system() == "Windows", "macos": platform.system() == "Darwin", "os_version": platform.version(),
            "python": platform.python_version(), "python_64bit": sys.maxsize > 2 ** 32,
            "in_venv": sys.prefix != sys.base_prefix, "playwright": playwright}


def folder(root):
    root = Path(root).resolve()
    synced = []
    for name in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        value = os.environ.get(name)
        if value and Path(value).is_absolute():
            synced.append(Path(value))
    from .system import app_data
    local = app_data()   # Windows: %LOCALAPPDATA%; macOS: ~/Library/Application Support
    local = str(local) if local else None
    return {"path_length": len(str(root)), "path_is_ascii": ascii_only(str(root)),
            "inside_onedrive": any(root.is_relative_to(p.resolve()) for p in synced if p.exists()),
            "localappdata_set": bool(local), "localappdata_is_ascii": ascii_only(local) if local else None,
            "free_disk_gb": round(shutil.disk_usage(root).free / 2 ** 30, 1)}


def tools():
    from .tools import TOOLS, find
    find.cache_clear()
    out = {}
    for name in TOOLS:
        try:
            out[name] = find(name) is not None
        except Rejected:
            out[name] = "env_points_nowhere"
    return out


def chrome():
    """Where Playwright's `channel="chrome"` looks (Windows; macOS: the app in /Applications); only whether it is there."""
    from .system import WINDOWS, app_data
    if WINDOWS:
        bases = [os.environ.get(k) for k in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)")]
        found = any(Path(b, "Google", "Chrome", "Application", "chrome.exe").is_file() for b in bases if b)
    else:
        found = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome").is_file()
    local = app_data()
    profile = local is not None and (local / "CourseSync" / "school-profile").is_dir()
    return {"chrome_found": found, "school_profile_exists": profile}


DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def day(value):
    """The date part of a stored time, or None: never any other text."""
    return value[:10] if isinstance(value, str) and DATE.match(value) else None


def items(value, kind=dict):
    return [x for x in value if isinstance(x, kind)] if isinstance(value, list) else []


def config(root):
    p = Path(root) / "config" / "sources.local.json"
    proposal = (Path(root) / "config" / "sources.proposed.local.json").is_file()
    if not p.is_file():
        return {"exists": False, "proposal_waiting": proposal}
    raw = p.read_bytes()
    out = {"exists": True, "placeholders": b"REPLACE_WITH_" in raw, "proposal_waiting": proposal,
           "mail_list_exists": (Path(root) / "config" / "mail.local.json").is_file(), "sha": sha(raw)}
    try:
        cfg = json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        return {**out, "problem": "invalid_json"}
    if not isinstance(cfg, dict):
        return {**out, "problem": "not_an_object"}
    courses, sources = items(cfg.get("courses")), items(cfg.get("sources"))
    kind = lambda s: KINDS.get(s.get("kind"), "other") if isinstance(s.get("kind"), str) else "other"
    out.update({"courses": len(courses), "course_parts": sum(1 for c in courses if c.get("parent_course_id")),
                "sources": dict(Counter(kind(s) for s in sources)),
                "drive_blocked_folders": [len(s["blocked_folders"]) if isinstance(s.get("blocked_folders"), list) else None
                                          for s in sources if kind(s) == "drive"]})
    return out


def runs(root):
    folder = Path(root) / "data" / "runs"
    if not folder.is_dir():
        return {"finished": 0, "active": False}
    done = []
    for p in folder.glob("RUN*.json"):
        try:
            record = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict):
            done.append(record)
    done.sort(key=lambda r: str(r.get("started_at")))
    last = [{"started": day(r.get("started_at")), "state": code(r.get("state")), "wiki_ok": bool(r.get("wiki_ok")),
             "report": bool(r.get("report"))} for r in done[-3:]]
    return {"finished": len(done), "active": (folder / "active.json").is_file(), "last": last}


def database(root, config_sha=None):
    p = Path(root) / "data" / "state.sqlite3"
    if not p.is_file():
        return {"exists": False}
    db = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        out = {"exists": True, "schema": guarded(lambda: db.execute("PRAGMA user_version").fetchone()[0])}

        def registered():
            revisions = {r[0] for r in db.execute("SELECT DISTINCT configuration_revision FROM sources")}
            return {"config_registered": bool(revisions),
                    **({"config_file_matches_registered": config_sha in revisions} if config_sha and revisions else {})}
        out.update(guarded(registered))
        out["files_saved"] = guarded(lambda: db.execute("SELECT count(*) FROM resource_versions").fetchone()[0])

        def all_sources():
            numbers, found = Counter(), []
            for s in db.execute("SELECT source_id, kind, paused_reason FROM sources ORDER BY kind, source_id").fetchall():
                kind = KINDS.get(s["kind"], "other")
                numbers[kind] += 1
                label = f"{kind} {numbers[kind]}"
                found.append({"source": label, **guarded(lambda: source(db, s))})   # one bad source loses only itself
            return found
        out["sources"] = guarded(all_sources)
        return out
    finally:
        db.close()


def source(db, s):
    out = {"paused": code(s["paused_reason"])}
    check = db.execute("SELECT check_id, observed_from, scan_state, change_verification FROM source_checks "
                       "WHERE source_id=? ORDER BY observed_from DESC LIMIT 1", (s["source_id"],)).fetchone()
    if check is None:
        return {**out, "last_check": None}
    out.update({"last_check": day(check["observed_from"]), "list": code(check["scan_state"]),
                "verification": code(check["change_verification"])})
    # Only the gap's category and the collector's error code: a gap's `reference` can be a file or folder name.
    out["gaps"] = guarded(lambda: sorted({code(g[0]) for g in db.execute(
        "SELECT code FROM check_gaps WHERE check_id=? AND resolved=0", (check["check_id"],))}))
    out["error_codes"] = guarded(lambda: sorted({code(e[0]) for e in db.execute(
        "SELECT error_code FROM collection_attempts WHERE check_id=? AND error_code IS NOT NULL", (check["check_id"],))}))

    def paused_files():
        paused = Counter()
        for t in db.execute("SELECT t.task_id FROM tasks t JOIN candidates c ON c.candidate_id=t.download_candidate_id "
                            "WHERE t.stage='download' AND t.state='paused' AND c.source_id=?", (s["source_id"],)).fetchall():
            last = db.execute("SELECT error_code FROM attempts WHERE task_id=? ORDER BY attempt_seq DESC LIMIT 1",
                              (t["task_id"],)).fetchone()
            paused[code(last and last["error_code"]) or "unknown"] += 1
        return dict(sorted(paused.items()))
    out["paused_files"] = guarded(paused_files)
    return out


def support_info(root):
    """CLI entry."""
    cfg = guarded(lambda: config(root))
    return {"note": NOTE, "coursesync": guarded(lambda: version(root)), "system": guarded(system),
            "folder": guarded(lambda: folder(root)), "tools": guarded(tools), "browser": guarded(chrome),
            "config": {k: v for k, v in cfg.items() if k != "sha"},
            "runs": guarded(lambda: runs(root)),
            "database": guarded(lambda: database(root, cfg.get("sha")))}
