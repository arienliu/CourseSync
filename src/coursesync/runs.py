"""One "run CourseSync" from start to end (docs/DAILY_RUN.md), the wiki's own Git history and log.md.

A run spans many commands (school-check, drive-check, prepare, wiki-check, ...). Each of those takes
the project mutex for itself, so the run as a whole is marked by a small file, data/runs/active.json
(decision D38). `run-start` refuses while a recent run is active; `run-end` appends one entry to
data/wiki/log.md, commits the wiki to its local Git repository and closes the run record.
Run records are program data in data/runs/; nothing here touches the ledger.
"""
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from .common import Paths, Rejected, now, uid, timestamp, text

STALE = timedelta(hours=12)   # an active run older than this was stopped without run-end
AUTHOR = ["-c", "user.name=CourseSync", "-c", "user.email=coursesync@localhost", "-c", "core.autocrlf=false",
          "-c", "core.quotepath=false", "-c", "commit.gpgsign=false",
          # Review 2026-12-05: the wiki holds text written from course files, so no program its repository could name
          # ever runs: no hooks (a folder that does not exist) and no file-system monitor.
          "-c", "core.hooksPath=" + os.devnull, "-c", "core.fsmonitor=false"]


# ---------- the wiki's own Git repository (never pushed) ----------

def git(wiki, *args, check=True):
    """Git on data/wiki only: --git-dir and --work-tree are explicit, so the project repository is never touched."""
    if not (wiki / ".git").is_dir():
        raise Rejected("wiki_repository_missing")
    out = subprocess.run(["git", "--git-dir", str(wiki / ".git"), "--work-tree", str(wiki), *AUTHOR, *args],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if check and out.returncode != 0:
        raise Rejected("wiki_git_failed", (out.stderr.strip().splitlines() or [""])[-1][:160])
    return out.stdout


def wiki_repository(paths):
    """Create the wiki's repository on first use; refuse if it ever gets a remote (the wiki is private)."""
    wiki = paths.inside("data/wiki")
    wiki.mkdir(parents=True, exist_ok=True)
    if not (wiki / ".git").is_dir():
        out = subprocess.run(["git", "init", "-q", "-b", "main", str(wiki)], capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            raise Rejected("wiki_git_failed", out.stderr.strip()[:160])
    if git(wiki, "remote").strip():
        raise Rejected("wiki_repository_has_a_remote")
    return wiki


def pending_changes(wiki):
    """Files changed since the last wiki commit: [(status, path)] with status A, M or D."""
    git(wiki, "add", "-A")
    lines = git(wiki, "diff", "--cached", "--name-status", "--no-renames").splitlines()
    return [(l.split("\t", 1)[0][0], l.split("\t", 1)[1]) for l in lines if "\t" in l]


def wiki_commit(root, message):
    """CLI entry: commit every wiki change. Returns the commit and what it changed (empty if nothing changed)."""
    from .common import text
    text(message)
    wiki = wiki_repository(Paths(root))
    changes = pending_changes(wiki)
    if not changes:
        return {"committed": False, "changes": []}
    git(wiki, "commit", "-q", "-m", message)
    return {"committed": True, "commit": git(wiki, "rev-parse", "--short", "HEAD").strip(),
            "changes": [{"status": s, "path": p} for s, p in changes]}


# ---------- log.md (append-only, written only here) ----------

LOG_HEAD = "# CourseSync wiki — log\n\nOne entry per run, newest last. Written by `run-end`; never edited.\n"


def log_entry(run, changes, check, report):
    notes = [p for s, p in changes if "/files/" in p and s == "A"]
    edited = [p for s, p in changes if "/files/" in p and s != "A"]
    pages = [p for s, p in changes if "/files/" not in p and p != "log.md"]
    local = timestamp(run["started_at"]).astimezone().strftime("%Y-%m-%d %H:%M")
    lines = [f"## {local} — run {run['run_id']} ({run['state']})",
             f"- Notes added: {len(notes)}" + (" — " + ", ".join(Path(p).name for p in notes) if notes else ""),
             f"- Pages updated: {', '.join(pages) if pages else 'none'}"]
    if edited:
        lines.append(f"- Notes changed or removed (visible in the wiki's Git history): {', '.join(edited)}")
    problems = [f"{x['path']} fails wiki-check" for x in check.get("invalid", []) + check.get("pages_invalid", [])]
    conflicts = check.get("conflicts", [])
    lines.append(f"- Conflicts: {', '.join(conflicts) if conflicts else 'none'}")
    lines.append(f"- Problems: {'; '.join(problems) if problems else 'none'}")
    lines.append(f"- Report: {report or 'none'}")
    return "\n" + "\n".join(lines) + "\n"


def append_log(wiki, entry):
    log = wiki / "log.md"
    with log.open("a", encoding="utf-8", newline="\n") as f:
        if log.stat().st_size == 0:
            f.write(LOG_HEAD)
        f.write(entry)


# ---------- run-start / run-end ----------

def runs_folder(paths):
    folder = paths.inside("data/runs")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def write_json(path, data, new=False):
    """Write in one step, on disk before it counts (review 2026-12-05: a power cut could leave an empty marker).
    `new`: the file must not exist yet, so two runs starting at the same moment never both win."""
    temp = path.with_name(path.name + "." + uid("T") + ".part")
    with temp.open("w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n"); f.flush(); os.fsync(f.fileno())
    try:
        if new:
            try:
                os.link(temp, path)
            except FileExistsError:
                raise Rejected("run_already_active", "another run started at the same moment") from None
            except OSError:   # a drive without hard links (exFAT): the plain way
                if path.exists():
                    raise Rejected("run_already_active", "another run started at the same moment") from None
                temp.replace(path)
        else:
            temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def finished_runs(folder):
    out = []
    for p in folder.glob("RUN*.json"):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda r: r["started_at"])


UNREADABLE = "2000-01-01T00:00:00.000Z"


def active_run(paths):
    """The active run, or None. A marker that can't be read (a power cut while writing) counts as a stopped run, so
    the next run-start replaces it instead of failing until someone deletes it by hand."""
    p = runs_folder(paths) / "active.json"
    if not p.is_file():
        return None
    try:
        run = json.loads(p.read_text(encoding="utf-8"))
        timestamp(run["started_at"]); text(run["run_id"])
        return run
    except (OSError, ValueError, KeyError, TypeError, Rejected):
        return {"run_id": "RUN-unreadable", "started_at": UNREADABLE, "state": "active", "unreadable": True}


def run_start(root, take_over=False, clock=now):
    """CLI entry: mark the start of a run. `since` is when the previous completed (or partial) run ended (None the first
    time): the report covers what was recorded after it, so nothing the previous report already listed comes back.
    A take-over continues the abandoned run's work: `window_from` keeps its start, so its checks count for this run."""
    paths = Paths(root)
    folder = runs_folder(paths)
    current, at = active_run(paths), clock()
    abandoned, window_from = None, at
    if current:
        age = timestamp(at) - timestamp(current["started_at"])
        if age < STALE and not take_over:
            raise Rejected("run_already_active", f"{current['run_id']} started {current['started_at']}")
        abandoned = {**current, "state": "abandoned", "ended_at": at,
                     "note": "replaced by a new run" + (" (take-over)" if take_over and age < STALE else " after 12 hours")}
        write_json(folder / f"{current['run_id']}.json", abandoned)
        if age < STALE:
            window_from = current.get("window_from", current["started_at"])
    done = [r for r in finished_runs(folder) if r["state"] in ("completed", "partial")]
    run = {"run_id": uid("RUN"), "started_at": at, "window_from": window_from,
           "since": (done[-1].get("ended_at") or done[-1]["started_at"]) if done else None,
           "previous_report": done[-1].get("report") if done else None, "state": "active"}
    write_json(folder / "active.json", run, new=current is None)
    return {"run": run, "abandoned": abandoned}


def run_end(root, state, report=None, pages=None, clock=now):
    """CLI entry: check the wiki, add the log entry, commit the wiki, close the run record."""
    from .wiki import wiki_check
    if state not in ("completed", "partial"):
        raise Rejected("invalid_run_state")
    paths = Paths(root)
    folder = runs_folder(paths)
    run = active_run(paths)
    if run is None or run.get("unreadable"):
        raise Rejected("no_active_run")   # an unreadable marker: run-start replaces it
    if report and not paths.inside(report).is_file():
        raise Rejected("report_not_found", report)
    check = wiki_check(root, pages=pages)
    wiki = wiki_repository(paths)
    changes = pending_changes(wiki)
    run = {**run, "state": state, "ended_at": clock(), "report": report,
           "wiki_ok": check["ok"], "notes_added": sum(1 for s, p in changes if "/files/" in p and s == "A")}
    log = wiki / "log.md"
    if not (log.is_file() and f"— run {run['run_id']} (" in log.read_text(encoding="utf-8")):
        append_log(wiki, log_entry(run, changes, check, report))   # run-end again after a failed commit: still one entry
    committed = wiki_commit(root, f"Run {run['run_id']} ({state})")
    run["wiki_commit"] = committed.get("commit")
    write_json(folder / f"{run['run_id']}.json", run)
    (folder / "active.json").unlink()
    return {"run": run, "wiki_check_ok": check["ok"], "wiki_changes": len(committed["changes"])}
