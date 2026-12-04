import argparse
import json
import sys
from pathlib import Path
from .common import Rejected, encoded, parse, uid, sha, now, Paths, timestamp
from .ledger import Ledger, restore, SCHEMA_VERSION
from .guard import Session, run_guard
from .storage import POLICY_BASIS, POLICY_REVISION, policy_for, preflight
import shutil


def local_import(root, config, source, remote, path, external=False):
    paths = Paths(root)
    p = paths.input(path, external=external)
    preflight(p.stat().st_size, shutil.disk_usage(paths.root).free)
    checksum = sha(p.read_bytes())
    with Session(root) as s:
        begin = s.submit("begin_run", configuration_ref=config, scope="M1 local file import", trigger="local_import")
        if begin["admission_state"] != "accepted": return begin
        candidate = s.submit("create_download", source_id=source, remote_resource_id=remote, display_name=p.name, input_revision="manual:" + checksum, observed_at=now(), queue_group="history")
        if candidate["admission_state"] != "accepted":
            s.submit("finish_run", scope_note="Rejected local candidate; no network operations")
            return candidate
        if candidate["task_state"] == "completed":
            result = {"reused": True, "task_id": candidate["task_id"]}
        else:
            task = candidate["task_id"]
            prepared = s.submit("prepare_attempt", task_id=task)
            if prepared["admission_state"] != "accepted":
                s.submit("finish_run", scope_note="Local import blocked before execution")
                return prepared
            attempt = prepared["attempt_id"]
            action = s.submit("start_attempt", attempt_id=attempt, kind="local", evidence="Explicit local file copy and verification")
            if action["admission_state"] != "accepted":
                s.submit("reconcile_attempt", attempt_id=attempt, evidence="No local copy started")
                s.submit("finish_run", scope_note="Local execution was not started")
                return action
            s.submit("end_action", action_id=action["action_id"], evidence="Input already acquired; no external action active")
            result = s.submit("register_download", task_id=task, attempt_id=attempt, path=str(p), external_input=external, download_complete=True, acquired_at=now(), expected_size=p.stat().st_size, expected_sha256=checksum, processing_policy=policy_for(p.name), policy_revision=POLICY_REVISION, policy_basis=POLICY_BASIS)
            if result["admission_state"] == "rejected":
                s.submit("fail_attempt", attempt_id=attempt, error_code=result["reason_code"], category="permanent", evidence="Local validation rejected; no action active")
        finish = s.submit("finish_run", scope_note="M1 local import only; reading/report remain pending")
        return {"import": result, "finish": finish}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="CourseSync local ledger and explicit manual M2 sessions; scheduling disabled")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("migrate")
    query = sub.add_parser("query")
    query.add_argument("--kind", default="summary", choices=("summary", "request", "run", "task", "attempt", "resource", "reading","check","collection_attempt"))
    query.add_argument("--ref")
    session = sub.add_parser("session", help="Hold this process open; send request paths one per stdin line")
    session.add_argument("--recovery-evidence")
    backup = sub.add_parser("backup"); backup.add_argument("path")
    restored = sub.add_parser("restore"); restored.add_argument("backup"); restored.add_argument("destination")
    imp = sub.add_parser("local-import")
    imp.add_argument("--config", required=True); imp.add_argument("--source", required=True); imp.add_argument("--remote-id", required=True); imp.add_argument("--file", required=True)
    imp.add_argument("--external-input", action="store_true")
    login = sub.add_parser("school-login", help="User signs in to a CourseSync-only visible Chrome profile")
    login.add_argument("--config", default="config/sources.local.json")
    login.add_argument("--source", required=True)
    login.add_argument("--timeout", type=int, default=600)
    school = sub.add_parser("school-check", help="Explicit manual school collection; never enables scheduling")
    school.add_argument("--config", default="config/sources.local.json")
    school.add_argument("--source", action="append", required=True)
    school.add_argument("--download-limit", type=int, default=1)
    school.add_argument("--download-id", action="append", default=[])
    school.add_argument("--resume-after-login")
    school.add_argument("--resume-reviewed", metavar="REASON", help="Resume sources paused by a non-login failure after the user confirmed the cause is fixed")
    attended = sub.add_parser("school-attended", help="The user signs in in one visible window; every school page is checked in it (D49)")
    attended.add_argument("--config", default="config/sources.local.json")
    attended.add_argument("--source", action="append", default=[], help="Default: every school page due today (run-sources)")
    attended.add_argument("--download-limit", type=int, default=100)
    attended.add_argument("--timeout", type=int, default=600, help="Seconds to wait for the sign-in")
    setup = sub.add_parser("school-setup", help="Find your courses on the portal and propose a config (one visible window; read-only towards the school)")
    setup.add_argument("--config", default="config/sources.local.json")
    setup.add_argument("--mail-config", default="config/mail.local.json")
    setup.add_argument("--timeout", type=int, default=600, help="Seconds to wait for the sign-in")
    drive = sub.add_parser("drive-check", help="Explicit manual public Drive collection and blob downloads")
    drive.add_argument("--config", default="config/sources.local.json")
    drive.add_argument("--source", required=True)
    drive.add_argument("--download-limit", type=int, default=1)
    drive.add_argument("--download-id", action="append", default=[])
    mail = sub.add_parser("mail-check", help="Teachers' mail from the PoliTo student inbox, read-only (D56); every mail source unless --source")
    mail.add_argument("--config", default="config/sources.local.json")
    mail.add_argument("--source", action="append", default=[])
    mail.add_argument("--resume-reviewed", metavar="REASON", help="Resume mail sources paused by a failure after its cause was fixed and reviewed")
    purge = sub.add_parser("purge-student-uploads", help="Delete student uploads collected by mistake from one blocked Drive folder; dry run unless --apply")
    purge.add_argument("--source", required=True); purge.add_argument("--folder", required=True)
    purge.add_argument("--apply", action="store_true", help="Actually delete (default: only show what would be deleted)")
    policies = sub.add_parser("revise-policies", help="Bring stored read/save-only policies up to the current rules; dry run unless --apply")
    policies.add_argument("--apply", action="store_true", help="Actually change the records (default: only show what would change)")
    cfgup = sub.add_parser("config-update", help="Accept a deliberate change to the config file; identity changes are refused; dry run unless --apply")
    cfgup.add_argument("--file", default="config/sources.local.json")
    cfgup.add_argument("--apply", action="store_true", help="Accept the change (default: only show what changed)")
    cfgup.add_argument("--accept-proposal", action="store_true",
                       help="Add the new courses and teachers from school-setup's newest proposal; nothing is removed; old files kept")
    dadd = sub.add_parser("drive-add", help="Add a public Google Drive folder with its hand-in folders blocked; dry run unless --apply")
    dadd.add_argument("--link", required=True, help="The folder's link (or its ID)")
    dadd.add_argument("--course", required=True, help="A course_id from the config's courses list")
    dadd.add_argument("--hand-in", action="append", default=[], help="A folder where students hand in work (never opened); repeat for each")
    dadd.add_argument("--no-hand-in", action="store_true", help="Say the folder has no hand-in folders")
    dadd.add_argument("--apply", action="store_true", help="Make the change (default: only show it)")
    for name, verb in (("teacher-add", "Add a teacher whose mail is kept"), ("teacher-remove", "Stop keeping a teacher's future mail")):
        tp = sub.add_parser(name, help=verb + " (config/mail.local.json); dry run unless --apply")
        tp.add_argument("--first", required=True); tp.add_argument("--last", required=True)
        tp.add_argument("--course", required=True, help="A course_id from the config's courses list")
        tp.add_argument("--apply", action="store_true", help="Make the change (default: only show it)")
    cadd = sub.add_parser("course-add", help="Add a course page school-setup missed; dry run unless --apply")
    cadd.add_argument("--code", required=True, help="The course code, like 01ABCDE")
    cadd.add_argument("--page", required=True, help="The course page's number (after to_inc= in its year dropdown)")
    cadd.add_argument("--name", required=True, help="The course's name")
    cadd.add_argument("--year", help="The academic year, like 2026/27 (default: the newest one of the config's active pages)")
    cadd.add_argument("--apply", action="store_true", help="Make the change (default: only show it)")
    srem = sub.add_parser("source-remove", help="Remove sources, only before the first run; dry run unless --apply")
    srem.add_argument("--source", action="append", default=[], help="A source_id; repeat for each")
    srem.add_argument("--all-mail", action="store_true", help="Every teachers' mail source (no mail kept)")
    srem.add_argument("--apply", action="store_true", help="Make the change (default: only show it)")
    retire = sub.add_parser("course-retire", help="Check a finished course's pages only once a week (its mail stays); dry run unless --apply")
    retire.add_argument("--course", required=True, help="A course_id from the config's courses list")
    retire.add_argument("--undo", action="store_true", help="Make the course active again")
    retire.add_argument("--date", help="The retirement day, YYYY-MM-DD (default: today)")
    retire.add_argument("--apply", action="store_true", help="Make the change (default: only show it)")
    mstop = sub.add_parser("mail-stop", help="Stop collecting teachers' e-mail (all, or one course's); dry run unless --apply")
    mstop.add_argument("--course", help="Only this course_id's mail (default: every course's)")
    mstop.add_argument("--undo", action="store_true", help="Collect the mail again")
    mstop.add_argument("--date", help="The day it stops, YYYY-MM-DD (default: today)")
    mstop.add_argument("--apply", action="store_true", help="Make the change (default: only show it)")
    folders = sub.add_parser("drive-folders", help="List held Drive folders and decisions; with --decide, record one (a single file can be blocked too)")
    folders.add_argument("--source", required=True); folders.add_argument("--folder")
    folders.add_argument("--decide", choices=("collect", "block")); folders.add_argument("--by", choices=("user", "claude"))
    folders.add_argument("--reason")
    clean = sub.add_parser("clean-staging", help="Delete temporary download copies that are already archived; dry run unless --apply")
    clean.add_argument("--apply", action="store_true", help="Actually delete (default: only show what would be deleted)")
    runsrc = sub.add_parser("run-sources", help="The sources a run checks today; retired courses once a week, stopped mail never (read-only)")
    runsrc.add_argument("--config", default="config/sources.local.json")
    sub.add_parser("check-tools", help="Check that Poppler and LibreOffice are installed and found (read-only)")
    sub.add_parser("setup-check", help="Is this computer and folder ready? Problems with a reason_code and how to fix each (read-only)")
    sub.add_parser("support-info", help="A summary to paste into a problem report: versions, counts, reason codes; no names or paths (read-only)")
    cc = sub.add_parser("copy-check", help="Find files that are page-for-page copies of files already read (same text and pictures) and give them a copy note instead of a second reading; dry run unless --apply")
    cc.add_argument("--apply", action="store_true", help="Write the copy notes (default: only list the copies)")
    rq = sub.add_parser("reading-queue", help="Readable file contents without a complete, valid note, most important first (read-only)")
    rq.add_argument("--limit", type=int, default=20, help="How many items to list (0 = all)")
    prep = sub.add_parser("prepare", help="Make readable copies of Word, PowerPoint, Excel and ZIP files in data/prepared/ (originals untouched)")
    prep.add_argument("--limit", type=int, help="Prepare at most this many files")
    prep.add_argument("--retry-problems", action="store_true", help="Try again files whose preparation failed before")
    prep.add_argument("--redo", action="append", default=[], help="Build the prepared copy of this content again (checksum start, at least 8 characters)")
    wc = sub.add_parser("wiki-check", help="Check every file note (header, page coverage, page references) and rebuild the wiki indexes; exit code 1 if a note fails")
    wc.add_argument("--no-write", action="store_true", help="Only check; do not rewrite the indexes")
    sub.add_parser("news-queue", help="Announcements that have no entry in their course's news.md yet, with their text (read-only)")
    wcm = sub.add_parser("wiki-commit", help="Commit every change in data/wiki to the wiki's own local Git repository (never pushed)")
    wcm.add_argument("--message", required=True)
    rs = sub.add_parser("run-start", help="Mark the start of a 'run CourseSync'; refuses while another recent run is active")
    rs.add_argument("--take-over", action="store_true", help="Replace an active run that is known to have stopped")
    re_ = sub.add_parser("run-end", help="Check the wiki, append log.md, commit the wiki and close the run")
    re_.add_argument("--state", required=True, choices=("completed", "partial")); re_.add_argument("--report")
    lib = sub.add_parser("library-build", help="Rebuild data/library/ (read-only hard links to the originals, by course and online folder)")
    lib.add_argument("--dry-run", action="store_true", help="Only show what would change")
    rst = sub.add_parser("report-status", help="The mechanical facts for the run report, as JSON (read-only)")
    rst.add_argument("--since", help="Report changes after this time (YYYY-MM-DDTHH:MM:SS.sssZ); default: the start of the previous run")
    rpub = sub.add_parser("report-publish", help="Check a written report's links and copy it to data/reports/LATEST.md")
    rpub.add_argument("--file", required=True)
    guard = sub.add_parser("_guard", help=argparse.SUPPRESS)
    guard.add_argument("--parent-pid", type=int, required=True); guard.add_argument("--parent-birth", required=True); guard.add_argument("--recovery-evidence")
    args = parser.parse_args()
    try:
        root = str(Paths(args.root).root)
        if args.command == "_guard":
            run_guard(root, args.parent_pid, args.parent_birth, args.recovery_evidence); return
        if args.command == "migrate":
            from .migration import migrate
            result=migrate(root)
        elif args.command == "query":
            l = Ledger(root)
            try: result = l.query(args.kind, args.ref)
            finally: l.close()
        elif args.command == "restore": result = restore(root, args.backup, args.destination)
        elif args.command == "local-import": result = local_import(root, args.config, args.source, args.remote_id, args.file, args.external_input)
        elif args.command == "drive-check":
            from .drive_runtime import drive_check
            result = drive_check(root, args.config, args.source, download_limit=args.download_limit, download_ids=args.download_id)
        elif args.command == "mail-check":
            from .mail_runtime import mail_check
            result = mail_check(root, args.config, args.source, resume_evidence=args.resume_reviewed)
        elif args.command == "purge-student-uploads":
            from .purge import purge_student_uploads
            result = purge_student_uploads(root, args.source, args.folder, apply=args.apply)
        elif args.command == "clean-staging":
            from .staging import clean_staging
            result = clean_staging(root, apply=args.apply)
        elif args.command == "drive-folders":
            from .folders import drive_folders
            if args.decide and not (args.folder and args.by and args.reason): raise Rejected("decision_needs_folder_by_and_reason")
            result = drive_folders(root, args.source, args.folder, args.decide, args.by, args.reason)
        elif args.command == "check-tools":
            from .tools import check_tools
            result = check_tools()
        elif args.command == "run-sources":
            from .retired import run_sources
            result = run_sources(root, args.config)
        elif args.command == "setup-check":
            from .setup_check import setup_check
            result = setup_check(root)
        elif args.command == "support-info":
            from .support import support_info
            result = support_info(root)
        elif args.command == "copy-check":
            from .copies import copy_check
            result = copy_check(root, apply=args.apply)
        elif args.command == "reading-queue":
            from .reading import reading_queue
            result = reading_queue(root, limit=args.limit or None)
        elif args.command == "wiki-check":
            from .wiki import wiki_check
            result = wiki_check(root, write=not args.no_write)
            print(encoded(result).decode())
            sys.exit(0 if result["ok"] else 1)
        elif args.command == "news-queue":
            from .pages import news_queue
            result = news_queue(root)
        elif args.command == "wiki-commit":
            from .runs import wiki_commit
            result = wiki_commit(root, args.message)
        elif args.command == "run-start":
            from .runs import run_start
            result = run_start(root, take_over=args.take_over)
        elif args.command == "run-end":
            from .runs import run_end
            result = run_end(root, args.state, report=args.report)
        elif args.command == "library-build":
            from .library import library_build
            result = library_build(root, apply=not args.dry_run)
        elif args.command == "report-status":
            from .report import report_status
            if args.since: timestamp(args.since)
            result = report_status(root, since=args.since)
        elif args.command == "report-publish":
            from .report import report_publish
            result = report_publish(root, args.file)
            print(encoded(result).decode())
            sys.exit(0 if result["published"] else 1)
        elif args.command == "prepare":
            from .prepare import prepare
            result = prepare(root, limit=args.limit, retry_problems=args.retry_problems, redo=args.redo)
        elif args.command == "config-update" and args.accept_proposal:
            from .semester import accept_proposal
            if args.file != "config/sources.local.json": raise Rejected("accept_proposal_uses_the_config_file")
            result = accept_proposal(root, apply=args.apply)
        elif args.command == "config-update":
            from .config_update import config_update
            result = config_update(root, args.file, apply=args.apply)
        elif args.command == "drive-add":
            from .edits import drive_add
            result = drive_add(root, args.link, args.course, args.hand_in, args.no_hand_in, apply=args.apply)
        elif args.command in ("teacher-add", "teacher-remove"):
            from .edits import teacher_add, teacher_remove
            result = (teacher_add if args.command == "teacher-add" else teacher_remove)(root, args.first, args.last, args.course, apply=args.apply)
        elif args.command == "course-add":
            from .edits import course_add
            result = course_add(root, args.code, args.page, args.name, args.year, apply=args.apply)
        elif args.command == "source-remove":
            from .edits import source_remove
            result = source_remove(root, args.source, args.all_mail, apply=args.apply)
        elif args.command == "course-retire":
            from .semester import course_retire
            result = course_retire(root, args.course, undo=args.undo, day=args.date, apply=args.apply)
        elif args.command == "mail-stop":
            from .semester import mail_stop
            result = mail_stop(root, args.course, undo=args.undo, day=args.date, apply=args.apply)
        elif args.command == "revise-policies":
            from .policies import revise_policies
            result = revise_policies(root, apply=args.apply)
        elif args.command == "school-login":
            from .school_runtime import school_login
            result = school_login(root, args.config, args.source, args.timeout)
        elif args.command == "school-check":
            from .school_runtime import school_check
            if not 0 <= args.download_limit <= 20000: raise Rejected("invalid_download_limit")
            if any(not x.isdecimal() for x in args.download_id): raise Rejected("invalid_school_id")
            result = school_check(root, args.config, args.source, download_limit=args.download_limit,
                download_ids=args.download_id, login_proof=args.resume_after_login, resume_evidence=args.resume_reviewed)
        elif args.command == "school-setup":
            from .school_setup import school_setup
            print(f"A Chrome window is opening: sign in to PoliTo there (up to {args.timeout // 60} min).", file=sys.stderr, flush=True)
            result = school_setup(root, args.config, args.mail_config, timeout=args.timeout)
        elif args.command == "school-attended":
            from .school_runtime import school_attended
            if not 0 <= args.download_limit <= 20000: raise Rejected("invalid_download_limit")
            # Never a window by surprise (D49); stderr, so stdout stays the one JSON answer.
            print(f"A Chrome window is opening: sign in to PoliTo there (up to {args.timeout // 60} min).", file=sys.stderr, flush=True)
            result = school_attended(root, args.config, args.source, download_limit=args.download_limit, timeout=args.timeout)
        else:
            with Session(root, getattr(args, "recovery_evidence", None)) as s:
                if args.command == "init":
                    if not s.ready["authorized"]: raise Rejected(s.ready["reason_code"])
                    result = {"initialized": True, "schema_version": SCHEMA_VERSION}
                elif args.command == "backup": result = s.call({"command": "backup", "path": args.path})
                else:
                    print(encoded(s.ready).decode(), flush=True)
                    for line in sys.stdin:
                        value = line.strip()
                        if value == ":query": result = s.call({"command": "query"})
                        elif value == ":next": result = s.call({"command": "next"})
                        else: result = s.submit_raw(Paths(root).input(value).read_bytes())
                        print(encoded(result).decode(), flush=True)
                    return
        print(encoded(result).decode())
    except Rejected as e:
        shown = {"ok": False, "reason_code": e.code}
        if e.code in ("tool_missing", "config_has_placeholders"): shown["detail"] = e.detail   # what to do (tools.py, school_setup.py); other details stay hidden
        print(encoded(shown).decode())
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print('{"ok":false,"reason_code":"storage_or_contract_error"}')
        sys.exit(3)


if __name__ == "__main__": main()
