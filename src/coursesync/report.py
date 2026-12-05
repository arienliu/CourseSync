"""The run report (docs/WIKI.md §5, PRD R21): mechanical facts for Claude, and publishing the written report.

`report-status` collects everything that has one right answer — which sources were checked and how
completely, what files and announcements are new, changed or removed since the previous run, what is
held, the wiki's state, the backlog and the deadlines of the next 14 days — as JSON. Claude writes the
report around these facts. `report-publish` checks the report's links and copies it, byte for byte,
to data/reports/LATEST.md. Nothing here changes the ledger or the wiki.
"""
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from .common import Paths, Rejected, timestamp
from . import courses, pages, retired, retry, wiki

WINDOW = 14   # days of "Coming up"
REPORT_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{4}\.md$")


def local(value):
    return timestamp(value).astimezone().strftime("%Y-%m-%d %H:%M") if value else None


def source_status(db, source, run_started, since, table=None, configured=None, today=None):
    """One source: was it checked in this run, how completely, and what changed since `since`.
    `configured` is the source as the registered configuration has it (for `retired`, M10)."""
    check = db.execute("SELECT * FROM source_checks WHERE source_id=? ORDER BY observed_from DESC LIMIT 1", (source["source_id"],)).fetchone()
    table = table or courses.of(db)
    course = table.folder(source["course_id"])
    out = {"source_id": source["source_id"], "course": course,
           "name": table.drive_name(source["course_id"]) if source["kind"] == "google_drive_folder"
           else table.title(course) + (" — e-mail" if source["kind"] == "polito_mail" else ""),
           "paused_reason": source["paused_reason"],
           "last_check": local(check["observed_from"]) if check else None,
           "checked_in_this_run": bool(check and run_started and check["observed_from"] >= run_started)}
    # M10: a retired source is checked once a week. Whether today was its day is decided by its last check before this
    # run, so a source checked in this run still counts as due. One not due today is not "not checked" (never partial).
    configured, today = configured or {}, today or date.today()
    # Only a complete check counts, so a failed weekly check is due again the next day (CLAUDE.md rule 2).
    before = db.execute("SELECT max(observed_from) FROM source_checks WHERE source_id=? AND scan_state='complete'"
                        + (" AND observed_from<?" if run_started else ""),
                        (source["source_id"],) + ((run_started,) if run_started else ())).fetchone()[0]
    out["retired"] = configured.get("retired") if retired.is_retired(configured, today) else None
    out["stopped"] = configured.get("stopped") if retired.is_stopped(configured, today) else None   # D81: never "not checked"
    out["due_today"] = retired.due(configured, retired.local_day(before), today)
    # M10, R2: a course whose semester and exam session are over is suggested for retiring (never retired by itself).
    over = None if out["retired"] or configured.get("retired") else retired.finished_on(configured)
    out["retire_suggestion"] = {"course_id": source["course_id"], "over_since": over.isoformat()} if over and over <= today else None
    due_ok = False
    if check:
        gaps = sorted({g[0] for g in db.execute("SELECT code FROM check_gaps WHERE check_id=? AND resolved=0", (check["check_id"],))})
        out.update(scan=check["scan_state"], change_verification=check["change_verification"], gaps=gaps)
        # Every byte re-check that was due in this check (changed HEAD, 7-day rotation, new file) succeeded.
        open_tasks = [r[0] for r in db.execute("""SELECT t.state FROM verification_obligations v JOIN tasks t ON t.task_id=v.task_id
            WHERE v.check_id=? AND v.state!='satisfied'""", (check["check_id"],))]
        due_ok = not open_tasks
        # Files still due in this check (out of time or download limit; the next check goes on), not counting paused ones.
        out["downloads_waiting"] = len(open_tasks) - open_tasks.count("paused")
    else:
        out.update(scan=None, change_verification=None, gaps=[], downloads_waiting=0)
    # D69: every paused download of the source, also one the latest check had no reason to look at again.
    out["downloads_paused"] = len(paused_tasks(db, source))
    counts = {"new": 0, "changed": 0, "removed": 0, "news": 0}
    if since:
        for seq, n in db.execute("""SELECT v.local_version_seq=1, count(*) FROM resource_versions v JOIN resources r ON r.resource_id=v.resource_id
                WHERE r.source_namespace=? AND v.recorded_at>? AND v.version_id NOT IN (SELECT version_id FROM purges) GROUP BY 1""",
                (source["namespace"], since)):
            counts["new" if seq else "changed"] = n
        mine = {r[0] for r in db.execute("SELECT resource_id FROM resources WHERE source_namespace=?", (source["namespace"],))}
        counts["removed"] = sum(1 for r in removed_since(db, since) if r["resource_id"] in mine)
        counts["news"] = db.execute("""SELECT count(*) FROM announcement_revisions ar JOIN resources r ON r.resource_id=ar.resource_id
                WHERE r.source_namespace=? AND ar.first_seen>?""", (source["namespace"], since)).fetchone()[0]
    out.update(counts)
    # "No updates" must be earned (CLAUDE.md rule 3): checked now, full list, every required check done, nothing new, changed,
    # removed or announced since the previous run. The first report has no previous run to compare with, so it earns nothing.
    # School files whose HEAD values (size, Last-Modified, ETag) are unchanged count as checked; their bytes are re-checked
    # every 7 days, and any HEAD change triggers a download (D42). The ledger still records such a check as 'partial'.
    verified = out["change_verification"] == "complete" or (out["change_verification"] == "partial" and not out["gaps"] and due_ok)
    out["verified_by"] = ("bytes" if out["change_verification"] == "complete" else "head") if verified else None
    out["no_updates_earned"] = bool(since and out["checked_in_this_run"] and out["scan"] == "complete"
                                    and verified and not any(counts.values()) and not out["downloads_paused"])
    return out


def removed_since(db, since):
    """Resources with saved, kept files whose newest visibility is 'not observed', first seen missing after `since`."""
    rows = db.execute("""SELECT o.resource_id, o.state, o.recorded_at FROM visibility_observations o
        JOIN resources r ON r.resource_id=o.resource_id
        WHERE r.latest_saved_version_id IS NOT NULL AND r.latest_saved_version_id NOT IN (SELECT version_id FROM purges)
        ORDER BY o.recorded_at, o.observation_id""").fetchall()
    history = {}
    for row in rows:
        history.setdefault(row["resource_id"], []).append((row["state"], row["recorded_at"]))
    out = []
    for resource, seen in history.items():
        if seen[-1][0] == "present":
            continue
        gone = next(t for i, (s, t) in enumerate(seen) if s != "present" and all(x != "present" for x, _ in seen[i:]))
        if not since or gone > since:
            out.append({"resource_id": resource, "since": gone})
    return out


def paused_tasks(db, source):
    """D69: the paused download task of each of a source's files (its current one), leaving out files the user or the
    rules put out of scope (blocked files, purged student uploads) — also a file blocked since the last check."""
    from .folders import current_decisions
    blocked = {k for k, d in current_decisions(db, source["source_id"]).items() if d.get("decision") == "block"}
    rows = db.execute("""SELECT r.display_name, r.remote_resource_id, r.latest_saved_version_id, t.task_id FROM verification_tasks vt
        JOIN tasks t ON t.task_id=vt.task_id JOIN resources r ON r.resource_id=vt.resource_id
        WHERE r.source_namespace=? AND t.state='paused' AND coalesce((SELECT o.state FROM visibility_observations o
            WHERE o.resource_id=r.resource_id ORDER BY o.recorded_at DESC, o.rowid DESC LIMIT 1), '')!='out_of_scope'
        ORDER BY r.display_name""", (source["namespace"],)).fetchall()
    return [r for r in rows if r["remote_resource_id"] not in blocked]


def paused_files(db, sources, table, stopped=frozenset()):
    """D69: every paused download: what, how many tries and the last one, why, whether an older copy is saved, and
    whether the program tries again by itself ("retry": "next check") or a person must decide ("you"). A source in
    `stopped` (mail the user stopped, D81) has no next check: always "you"."""
    out = []
    for s in sources:
        for row in paused_tasks(db, s):
            last = db.execute(retry.LAST_ATTEMPT, (row["task_id"],)).fetchone()
            last = dict(last) if last else None
            sql, args = retry.retries_of(row["task_id"])
            again = retry.retryable(last, db.execute(sql, args).fetchone()[0]) or bool(
                last and s["kind"] == "polito_course" and last["error_code"] in retry.NATIVE)
            out.append({"source_id": s["source_id"], "course": table.folder(s["course_id"]), "name": row["display_name"],
                        "saved_before": row["latest_saved_version_id"] is not None, "error_code": last and last["error_code"],
                        "tries": db.execute("SELECT count(*) FROM attempts WHERE task_id=?", (row["task_id"],)).fetchone()[0],
                        "last_try": local(last and last["ended_at"]), "retry": "next check" if again and s["source_id"] not in stopped else "you"})
    return out


def note_for(paths, course, digest):
    hits = sorted(paths.inside(f"data/wiki/{course}").glob(f"files/*--{digest[:8]}.md")) if digest else []
    return paths.rel(hits[0]) if hits else None


def coming_up(rows, today, days=WINDOW):
    """Deadlines from the assignments pages in the next `days` days. A day without a year is listed, marked as such."""
    end = today + timedelta(days=days)
    out = []
    for course, items in rows.items():
        for r in items:
            for value in r["due"]:
                when, day_month = pages.due_date(value)
                if when is not None:
                    if today <= when.date() <= end and not r["status"].startswith("passed"):   # also "passed · changed"
                        out.append({"date": when.date().isoformat(), "course": course, "id": r["id"], "task": r["task"], "due": value,
                                    "status": r["status"], "year_stated": True})
                elif day_month:
                    guess = None
                    for year in (today.year, today.year + 1):   # in December, "5 Jan" is next year's (review 2026-12-05)
                        try:
                            guess = date(year, *day_month)
                        except ValueError:
                            continue   # 29 Feb in a year without it
                        if guess >= today:
                            break
                    if guess is None:
                        continue
                    if today <= guess <= end:   # only to place it in the list; the report must say "year not stated"
                        out.append({"date": guess.isoformat(), "course": course, "id": r["id"], "task": r["task"], "due": value,
                                    "status": r["status"], "year_stated": False})
    return sorted(out, key=lambda x: (x["date"], x["course"], x["id"]))


def report_status(root, since=None, now=None, pdf_pages=None):
    """CLI entry: the facts for the report, as JSON. Read-only."""
    from .folders import held
    from .ledger import Ledger
    from .library import plan as library_plan
    from .runs import active_run, pending_changes
    paths = Paths(root)
    run = active_run(paths)
    since = since or (run or {}).get("since")
    moment = now or datetime.now()
    check = wiki.wiki_check(root, pages=pdf_pages, write=False, now=moment, details=True)
    ledger = Ledger(root)
    try:
        db = ledger.db
        table = courses.of(db)
        window = run and run.get("window_from", run["started_at"])   # a take-over also counts the abandoned run's checks
        all_sources = db.execute("SELECT * FROM sources ORDER BY rowid").fetchall()
        configured = {s["source_id"]: s for s in (courses.registered(db) or {"sources": []})["sources"]}
        today = retired.local_day(window) if window else moment.date()   # the run's day, as run-sources saw it at the start
        sources = [source_status(db, s, window, since, table, configured.get(s["source_id"]), today) for s in all_sources]
        paused = paused_files(db, all_sources, table, {s["source_id"] for s in sources if s["stopped"]})
        held_items = [{**h, "source_id": s["source_id"]} for s in db.execute("SELECT source_id FROM sources WHERE kind='google_drive_folder'")
                      for h in held(db, s["source_id"])]
        library = {e["version_id"]: e for e in library_plan(db)}
        files = []
        if since:
            for v in db.execute("""SELECT v.version_id, v.local_version_seq, v.content_sha256, v.processing_policy, v.recorded_at
                    FROM resource_versions v WHERE v.recorded_at>? AND v.version_id NOT IN (SELECT version_id FROM purges)
                    ORDER BY v.recorded_at""", (since,)):
                e = library.get(v["version_id"], {})
                files.append({"change": "new" if v["local_version_seq"] == 1 else "changed", "course": e.get("course"),
                              "name": Path(e["path"]).name if e else None,
                              "library": "data/library/" + e["path"] if e else None, "policy": v["processing_policy"],
                              "note": note_for(paths, e.get("course"), v["content_sha256"]) if e else None, "saved": local(v["recorded_at"])})
        by_resource = {e["resource_id"]: e for e in library.values() if e["state"] == "removed"}
        removed = [{"course": by_resource[r["resource_id"]]["course"], "library": "data/library/" + by_resource[r["resource_id"]]["path"],
                    "missing_since": local(r["since"])} for r in removed_since(db, since) if r["resource_id"] in by_resource]
        news = [a for a in pages.announcements(db) if not since or a["first_seen"] > since]
        total = db.execute("SELECT count(*) FROM resource_versions WHERE version_id NOT IN (SELECT version_id FROM purges)").fetchone()[0]
    finally:
        ledger.close()
    written = set()
    for course in table.folders:
        p = paths.inside(f"data/wiki/{course}/news.md")
        if p.is_file():
            written |= pages.anchors_of(p, {})
    notes_added = []
    if paths.inside("data/wiki/.git").is_dir():
        notes_added = [f"data/wiki/{p}" for s, p in pending_changes(paths.inside("data/wiki")) if s == "A" and "/files/" in p]
    stamp = moment.strftime("%Y-%m-%d_%H%M")
    return {
        "generated_at": moment.strftime("%Y-%m-%d %H:%M"), "report_file": f"data/reports/{stamp}.md",
        "run": run and {"run_id": run["run_id"], "started_at": local(run["started_at"])},
        "since": local(since), "first_report": since is None, "previous_report": (run or {}).get("previous_report"),
        "sources": sources, "held_drive_items": held_items, "paused_files": paused,
        "files": files, "files_saved_in_total": total, "removed_online": removed,
        "announcements": [{"course": a["course"], "date": a["date"], "edited": a["edited"], "anchor": a["anchor"],
                           "news_entry": f"data/wiki/{a['course']}/news.md#{a['anchor']}" if a["anchor"] in written else None} for a in news],
        "wiki": {"ok": check["ok"], "invalid_notes": check["invalid"], "invalid_pages": check["pages_invalid"],
                 "news_waiting": check["news_waiting"], "lint": check["lint"], "conflicts": check["conflicts"],
                 "notes_added_this_run": notes_added,
                 "partial_notes": [{"path": n["path"], "covered_to": n["covered_to"], "pages": n["pages"]} for n in check["partial_notes"]]},
        "backlog": {"read": check["contents_read"], "waiting": check["contents_waiting"], "could_not_read": check["could_not_read"],
                    "tool_missing": check["tool_missing"]},
        "coming_up": coming_up(check["assignments"], moment.date()),
        "unclear_open": [{"course": c, "id": r["id"], "task": r["task"], "due": " / ".join(r["due"]) or "not stated"}
                         for c, rows in check["assignments"].items() for r in rows if r["status"].startswith("unclear")],
    }


def report_publish(root, file):
    """CLI entry: check the written report's links, then copy it byte for byte to data/reports/LATEST.md."""
    paths = Paths(root)
    report = paths.inside(file)
    if report.parent != paths.inside("data/reports") or not REPORT_NAME.match(report.name):
        raise Rejected("report_name_must_be_data/reports/YYYY-MM-DD_HHMM.md")
    if not report.is_file():
        raise Rejected("report_not_found", file)
    raw = report.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        raise Rejected("report_is_not_utf8") from None
    if not text.startswith("# CourseSync report"):
        raise Rejected("report_must_start_with_title", "# CourseSync report · <date>")
    errors, ctx = [], {"notes": None}
    for n, line in enumerate(text.splitlines(), 1):
        problems, _ = pages.check_links(line, report, paths.inside("data"), ctx)
        errors += [f"line {n}: {p}" for p in problems]
    if errors:
        return {"published": False, "errors": errors}
    latest = report.with_name("LATEST.md")
    temp = latest.with_name("LATEST.md.part")
    temp.write_bytes(raw)
    temp.replace(latest)
    return {"published": True, "report": paths.rel(report), "latest": paths.rel(latest), "bytes": len(raw)}
