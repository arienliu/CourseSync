"""mail-check (D56): one browser for the inbox; each course's mail source is its own check in the ledger."""
import hashlib
import re
import time
from datetime import date
from pathlib import Path

from .common import Paths, Rejected, encoded, now, parse, sha
from .collectors import make_manifest
from .drive_runtime import accepted, admit_download, read_rows
from .guard import Session
from .retired import is_stopped
from .mail import MAIL_HOST, browser_class, build_collection, collecting, mail_settings, mail_sources, scan_inbox, teacher_list
from .storage import POLICY_BASIS, POLICY_REVISION, policy_for

RELOGIN = "school_needs_relogin"


def collect_mail(session, root, configuration_ref, source_id, browser, cfg, cfg_sha, today):
    settings = mail_settings(root, configuration_ref, source_id)
    check = accepted(session.submit("begin_check", source_id=source_id))
    attempt = accepted(session.submit("start_collection", check_id=check["check_id"], kind="browser",
        evidence="mail-check (D56): read-only webmail list and raw-source fetch through the dedicated school profile; nothing opened, sent, moved or flagged"))
    paths = Paths(root)
    try:
        if not browser.signed_in:
            browser.open_inbox(cfg)
        sources = parse(paths.input(configuration_ref).read_bytes())["sources"]
        kept, raws, terminal, gaps, stats = scan_inbox(browser.list_page, browser.fetch, collecting(cfg, sources, today),
                                                       settings["course_id"], today)
        observed = now()
        for raw in raws.values():   # the teacher's mail exactly as received, kept as evidence (rule 1)
            paths.immutable("data/collection/raw/" + sha(raw) + ".eml", raw)
        identity = {"mailbox": MAIL_HOST, "evidence": encoded({"teacher_list_sha256": cfg_sha, "collect_from": cfg["collect_from"],
            "course_id": settings["course_id"], "pages": stats["pages"], "rows": stats["rows"]}).decode()}
        collection, data = build_collection(kept, observed, terminal, gaps, identity)
        raw = encoded(make_manifest(collection, check, attempt))
        path = paths.immutable("data/collection/input/" + sha(raw) + ".json", raw)
        result = accepted(session.submit("import_inventory", check_id=check["check_id"],
            collection_attempt_id=attempt["collection_attempt_id"], manifest_path=str(path), manifest_sha256=sha(raw),
            action_end_evidence="Synchronous webmail list and raw-source requests returned; responses disposed; nothing changed in the inbox"))
        result.pop("admitted_resources", None)
        return {"collection": result, "data": data, "stats": stats}
    except (Rejected, OSError, ValueError, TypeError, KeyError) as error:
        code = error.code if isinstance(error, Rejected) else "mail_collection_contract_error"
        category = "authentication" if code == RELOGIN else "temporary" if code in ("mail_navigation_failed", "mail_request_failed", "mail_list_not_loaded") else "capability"
        failure = accepted(session.submit("fail_collection", check_id=check["check_id"],
            collection_attempt_id=attempt["collection_attempt_id"], error_code=code, category=category,
            action_end_evidence="Webmail collection ended without admission; no request remains active"))
        return {"collection": failure, "data": {}, "error": code, "sign_in_page": browser.sign_in_page,
                "navigation_error": browser.navigation_error}


def save_attachments(session, root, collected, clock=now):
    """Attachments come out of the mail already fetched: nothing more is downloaded. Size and SHA-256 are checked
    by register_download like any download (rule 2)."""
    rows = read_rows(root, """SELECT v.task_id,r.resource_id,r.remote_resource_id,r.display_name,t.state
        FROM verification_obligations v JOIN resources r ON r.resource_id=v.resource_id JOIN tasks t ON t.task_id=v.task_id
        WHERE v.check_id=? AND v.state='pending' ORDER BY r.remote_resource_id""", (collected["collection"]["check_id"],))
    results = []
    for row in rows:
        remote = row["remote_resource_id"]
        data = collected["data"].get(remote)
        if data is None or row["state"] in ("paused", "waiting", "interrupted"): continue
        prepared = session.submit("prepare_attempt", task_id=row["task_id"])
        if prepared.get("admission_state") == "rejected":
            results.append({"remote_id": remote, "state": "blocked", "reason_code": prepared["reason_code"]}); continue
        attempt_id = prepared["attempt_id"]
        action = session.submit("start_attempt", attempt_id=attempt_id, kind="download",
            evidence="Attachment bytes taken from the raw mail already fetched in this check; no network request")
        if action.get("admission_state") == "rejected":
            accepted(session.submit("reconcile_attempt", attempt_id=attempt_id, evidence="Attachment copy never started"))
            results.append({"remote_id": remote, "state": "blocked", "reason_code": action["reason_code"]}); continue
        try:
            suffix = Path(row["display_name"]).suffix.lower()
            if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix): suffix = ".bin"
            destination = Paths(root).inside("data/staging/" + attempt_id + "/original" + suffix)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with open(destination, "xb") as stream:
                stream.write(data); stream.flush()
                import os; os.fsync(stream.fileno())
            receipt = {"path": str(destination), "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "acquired_at": clock()}
        except OSError:
            accepted(session.submit("end_action", action_id=action["action_id"], evidence="Local attachment copy ended; no network action"))
            accepted(session.submit("fail_attempt", attempt_id=attempt_id, error_code="mail_attachment_storage_error", category="resource",
                evidence="Attachment could not be written to staging; mail kept as evidence"))
            results.append({"remote_id": remote, "state": "failed", "reason_code": "mail_attachment_storage_error"}); continue
        accepted(session.submit("end_action", action_id=action["action_id"], evidence="Attachment written to exact staging and fsynced; no network action"))
        prior = read_rows(root, "SELECT processing_policy,policy_revision,policy_basis FROM resource_versions WHERE resource_id=? AND content_sha256=?",
                          (row["resource_id"], receipt["sha256"]))
        policy = prior[0] if prior else {"processing_policy": policy_for(row["display_name"]),
            "policy_revision": POLICY_REVISION, "policy_basis": POLICY_BASIS}
        registered = admit_download(session, root, row["task_id"], attempt_id, receipt, policy)
        if registered.get("admission_state") == "rejected" and not registered.get("attempt_settled"):
            accepted(session.submit("fail_attempt", attempt_id=attempt_id, error_code=registered["reason_code"], category="resource",
                evidence="Passive validation rejected the attachment copy"))
        results.append({"remote_id": remote, "attempt_id": attempt_id, "receipt": registered})
    return results


def mail_check(root, configuration_ref, source_ids=(), *, today=None, browser_factory=None, mail_config=None, resume_evidence=None):
    """Check the inbox for every (or the given) mail source. Read-only in the inbox (VISION 44)."""
    today = today or date.today()
    if not source_ids and not mail_sources(root, configuration_ref, today) and mail_sources(root, configuration_ref, date.min):
        raise Rejected("all_mail_stopped")   # every mail source was stopped by the user (D81): nothing to check
    source_ids = list(source_ids) or mail_sources(root, configuration_ref, today)
    if not source_ids or len(set(source_ids)) != len(source_ids): raise Rejected("mail_source_selection_required")
    for source in source_ids:
        if is_stopped(mail_settings(root, configuration_ref, source), today):
            raise Rejected("mail_source_stopped", source)   # the user stopped it (D81); mail-stop --undo resumes it
    cfg, cfg_sha = teacher_list(root, *([mail_config] if mail_config else []))
    factory = browser_factory or (lambda: browser_class()(root))
    outcomes, warnings, stopped, webmail = [], [], None, None
    with Session(root) as session:
        begin = accepted(session.submit("begin_run", configuration_ref=configuration_ref, trigger="manual",
            scope="mail-check (D56): teachers' mail from the PoliTo student inbox, read-only", source_ids=source_ids))
        if resume_evidence:
            # The cause of a pause was fixed and reviewed (as school-check --resume-reviewed); no effect on unpaused sources.
            for source in source_ids:
                accepted(session.submit("resume_source", source_id=source, evidence="Reviewed: " + resume_evidence))
        with factory() as browser:
            # All mail sources read the same inbox. It is opened once, before any source's check starts, so a
            # webmail-wide problem is not charged to (and does not pause) one mailbox after another (D62).
            try:
                browser.open_inbox(cfg)
            except Rejected as error:
                stopped = error.code
                webmail = {"host": MAIL_HOST, "state": "blocked", "reason_code": error.code,
                           **{k: getattr(browser, k) for k in ("sign_in_page", "navigation_error") if getattr(browser, k, None)}}
                warnings.append("The webmail needs the PoliTo sign-in again: run school-login, then mail-check." if error.code == RELOGIN else
                                "The webmail could not be opened (" + error.code + "): no mail source was checked; the next run tries again.")
            for source in source_ids:
                if stopped:
                    outcomes.append({"source_id": source, "state": "skipped", "reason_code": stopped}); continue
                try:
                    collected = collect_mail(session, root, configuration_ref, source, browser, cfg, cfg_sha, today)
                    saved = [] if collected.get("error") else save_attachments(session, root, collected)
                except Rejected as error:
                    outcomes.append({"source_id": source, "state": "blocked", "reason_code": error.code}); continue
                outcome = {"source_id": source, "collection": collected["collection"], "attachments": saved,
                           "stats": {k: v for k, v in collected.get("stats", {}).items() if k != "unread_fetched"}}
                for key in ("sign_in_page", "navigation_error"):
                    if collected.get(key): outcome[key] = collected[key]
                if collected.get("error") == RELOGIN:
                    stopped = RELOGIN
                    warnings.append("The webmail needs the PoliTo sign-in again: run school-login, then mail-check.")
                elif collected.get("error"):
                    stopped = collected["error"]
                    warnings.append("The webmail could not be read (" + collected["error"] + "): the remaining mail sources were not checked.")
                else:
                    turned = browser.still_unread(collected["stats"]["unread_fetched"])
                    if turned:
                        stopped = "mail_marked_read"
                        outcome["marked_read"] = len(turned)
                        warnings.append(f"{len(turned)} mail(s) showed as read after fetching: mail-check stopped (VISION 44). Mark them unread in the webmail if you want.")
                outcomes.append(outcome)
        finish = accepted(session.submit("finish_run", scope_note="; ".join(warnings) or
            "mail-check only (D56); reading and report are separate steps."))
    result = {"run_id": begin["run_id"], "warnings": warnings, "sources": outcomes, "state": finish["state"],
              **({"webmail": webmail} if webmail else {}),
              "scope": "mail-check (D56); not the report"}
    path = Paths(root).immutable("data/logs/mail/" + begin["run_id"] + "/result.json", encoded(result))
    return {**result, "status_path": str(path)}
