"""Trusted manual school coordinator. Holds the M1 guard throughout collection."""
import re
import sqlite3
import time
from contextlib import ExitStack, closing
from pathlib import Path

from .common import Paths, Rejected, encoded, parse, sha, now, timestamp
from . import retry
from .collectors import make_manifest
from .guard import Session
from .school import SchoolBrowser, settings_for, RELOGIN
from .storage import POLICY_BASIS, POLICY_REVISION, policy_for

NAVIGATION_FAILED = "school_navigation_failed"
AUTO_SIGN_IN_SECONDS = 60   # the visible window usually signs in by itself within ~20 s (TESTING 2026-10-20, 2026-10-23)
SMALL_FILE_BYTES = 20 * 1024 * 1024   # downloads up to this size go first on every page (D60)


def accepted(result):
    if result.get("admission_state") == "rejected":
        raise Rejected(result["reason_code"])
    return result


def read_rows(root, sql, args=()):
    with closing(sqlite3.connect('file:' + str(Paths(root).inside('data/state.sqlite3')) + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(sql, args)]


def school_login(root, configuration_ref, source_id, timeout=600):
    settings = settings_for(root, configuration_ref, source_id)
    with SchoolBrowser(root, headless=False) as browser:
        proof = browser.login(settings, timeout)
    proof["configuration_sha256"] = sha(Paths(root).input(configuration_ref).read_bytes())
    data = encoded(proof)
    path = Paths(root).immutable("data/collection/login/" + sha(data) + ".json", data)
    return {"school_login": "verified", "proof_path": str(path), "source_id": source_id}


def collect_school(session, root, configuration_ref, source_id, browser, deadline):
    settings = settings_for(root, configuration_ref, source_id)
    check = accepted(session.submit("begin_check", source_id=source_id))
    attempt = accepted(session.submit("start_collection", check_id=check["check_id"], kind="browser",
        evidence="Explicit manual school collection through CourseSync dedicated Chrome profile; no authentication export"))
    try:
        def save_raw(raw):
            Paths(root).immutable("data/collection/raw/" + sha(raw) + ".json", raw)
        collection, downloads, heads = browser.collect(settings, save_raw, deadline)
        raw = encoded(make_manifest(collection, check, attempt))
        path = Paths(root).immutable("data/collection/input/" + sha(raw) + ".json", raw)
        result = accepted(session.submit("import_inventory", check_id=check["check_id"],
            collection_attempt_id=attempt["collection_attempt_id"], manifest_path=str(path),
            manifest_sha256=sha(raw), action_end_evidence="All synchronous school listing, HEAD and notice reads returned; no request remains active"))
        result.pop("admitted_resources", None)
        return {"collection": result, "downloads": downloads, "heads": heads}
    except (Rejected, OSError, ValueError, TypeError, KeyError) as error:
        code = error.code if isinstance(error, Rejected) else "school_collection_contract_error"
        getattr(browser, "close", lambda: None)()
        # An unreachable portal (e.g. night maintenance) is temporary: retried next run, paused only after
        # three failed runs (finish_run). Anything else unexpected still pauses the source until reviewed.
        # Review 2026-12-05: a timed-out request, a busy server (429/5xx) or a listing cut by the time budget is
        # temporary too, as the guide says ("the next run tries again").
        temporary = code in (NAVIGATION_FAILED, "school_collection_budget") or retry.temporary(code)
        category = "authentication" if code == RELOGIN else "temporary" if temporary else "capability"
        failure = accepted(session.submit("fail_collection", check_id=check["check_id"],
            collection_attempt_id=attempt["collection_attempt_id"], error_code=code,
            category=category,
            action_end_evidence="Synchronous school collection returned without admission; active request context closed or responses disposed"))
        return {"collection": failure, "downloads": {}, "heads": {}, "error": code,
                "sign_in_page": getattr(browser, "sign_in_page", None),
                "navigation_error": getattr(browser, "navigation_error", None)}


def download_school(session, root, collected, browser, limit=1, selected_ids=(), deadline=None, band=None):
    """band: None for every due file, "small" or "large" for one side of SMALL_FILE_BYTES (D60)."""
    check_id = collected["collection"]["check_id"]
    rows = read_rows(root, """SELECT DISTINCT v.task_id,r.resource_id,r.remote_resource_id,r.display_name,
        t.state,t.blocked_reason FROM verification_obligations v JOIN resources r ON r.resource_id=v.resource_id
        JOIN tasks t ON t.task_id=v.task_id WHERE v.check_id=? AND v.state='pending'
        ORDER BY r.remote_resource_id""", (check_id,))
    results = []
    for row in rows:
        if len(results) >= limit or (deadline is not None and time.monotonic() >= deadline): break
        remote = row["remote_resource_id"]
        if selected_ids and remote not in selected_ids: continue
        head = collected["heads"].get(remote)
        if not head or head["status"] != 200 or head["content_length"] is None: continue
        if band and (head["content_length"] > SMALL_FILE_BYTES) != (band == "large"): continue
        if row["state"] == "paused":
            old = read_rows(root, retry.LAST_ATTEMPT, (row["task_id"],))
            if old and old[0]["error_code"] in retry.NATIVE:
                evidence = "New dedicated program context returned authenticated listing and current HEAD 200; resume original native-transfer-blocked task only"
            elif retry.due(old[0] if old else None, read_rows(root, *retry.retries_of(row["task_id"]))[0]["n"]):
                evidence = retry.evidence(row["task_id"], old[0]["error_code"], "current HEAD 200")
            else:
                continue
            accepted(session.submit("resume_task", task_id=row["task_id"], evidence=evidence))
        prepared = session.submit("prepare_attempt", task_id=row["task_id"])
        if prepared.get("admission_state") == "rejected":
            results.append({"remote_id": remote, "state": "blocked", "reason_code": prepared["reason_code"]})
            continue
        attempt_id = prepared["attempt_id"]
        action = session.submit("start_attempt", attempt_id=attempt_id, kind="download",
            evidence="Program GET through school-only Chrome context into exact attempt staging directory")
        if action.get("admission_state") == "rejected":
            accepted(session.submit("reconcile_attempt", attempt_id=attempt_id, evidence="Program GET was not started"))
            results.append({"remote_id": remote, "state": "blocked", "reason_code": action["reason_code"]})
            continue
        try:
            suffix = Path(row["display_name"]).suffix.lower()
            if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix): suffix = ".bin"
            destination = Paths(root).inside("data/staging/" + attempt_id + "/original" + suffix)
            receipt = browser.download(collected["downloads"][remote], destination, head)
        except (Rejected, OSError, ValueError) as error:
            code = error.code if isinstance(error, Rejected) else "school_download_storage_error"
            accepted(session.submit("end_action", action_id=action["action_id"], evidence="Synchronous program GET ended without accepted file; context closed or response disposed"))
            accepted(session.submit("fail_attempt", attempt_id=attempt_id, error_code=code,
                category="authentication" if code == RELOGIN else "resource", evidence="Program download failed; no retry in this check"))
            results.append({"remote_id": remote, "state": "failed", "reason_code": code})
            if code in (RELOGIN, "school_request_failed"): break
            continue
        accepted(session.submit("end_action", action_id=action["action_id"], evidence="GET returned, response disposed, exact staging file fsynced; no action active"))
        prior = read_rows(root, "SELECT processing_policy,policy_revision,policy_basis FROM resource_versions WHERE resource_id=? AND content_sha256=?", (row["resource_id"], receipt["sha256"]))
        policy = prior[0] if prior else {"processing_policy": policy_for(row["display_name"]),
            "policy_revision": POLICY_REVISION, "policy_basis": POLICY_BASIS}
        try:
            registered = session.submit("register_download", task_id=row["task_id"], attempt_id=attempt_id,
                path=receipt["path"], external_input=False, download_complete=True,
                acquired_at=receipt["acquired_at"], expected_size=receipt["size"],
                expected_sha256=receipt["sha256"], **policy)
        except Rejected as error:
            # A guard error may precede commit or follow a committed receipt.
            # Query first: never fail a committed download or leave an ended
            # transfer's still-running attempt hidden until finish_run.
            saved = read_rows(root, """SELECT c.body FROM receipts c JOIN requests q ON q.request_id=c.request_id
                WHERE q.operation='register_download' AND q.attempt_id=? AND c.admission_state='accepted'
                ORDER BY c.recorded_at DESC LIMIT 1""", (attempt_id,))
            if saved:
                registered = parse(saved[0]["body"].encode("utf-8"))
                if registered.get("sha256") != receipt["sha256"] or registered.get("acquired_at") != receipt["acquired_at"]:
                    raise Rejected("download_receipt_identity_conflict")
            else:
                current = session.call({"command": "query", "kind": "attempt", "ref": attempt_id})
                if not current or current["state"] != "running": raise
                code = "download_admission_" + error.code
                accepted(session.submit("fail_attempt", attempt_id=attempt_id, error_code=code,
                    category="resource", evidence="GET ended and no committed admission receipt exists; retained staging requires local review"))
                results.append({"remote_id": remote, "attempt_id": attempt_id, "state": "failed", "reason_code": code})
                continue
        if registered.get("admission_state") == "rejected":
            accepted(session.submit("fail_attempt", attempt_id=attempt_id, error_code=registered["reason_code"], category="resource", evidence="M1 passive file validation rejected program output; GET is ended"))
        results.append({"remote_id": remote, "attempt_id": attempt_id, "receipt": registered})
    return results


def download_due(session, root, listed, browser_for, download_limit, download_ids, deadline):
    """D60: runs after every page is listed. Small files from every page first, then the big ones, so one
    page's big archives cannot use up the run's time before the other pages are even opened (2026-11-12..15).
    listed: [(source, collected)] for the pages listed without error. browser_for() gives a usable browser,
    or None when there is none left. Returns ({source: downloads}, stop reason or None)."""
    done = {source: [] for source, _ in listed}
    for band in ("small", "large"):
        for source, collected in listed:
            left = download_limit - len(done[source])
            if left <= 0 or not collected.get("heads"): continue   # a page with no files has nothing to fetch
            browser = browser_for()
            if browser is None: return done, "school_window_closed"
            got = download_school(session, root, collected, browser, left, download_ids, deadline, band)
            done[source] += got
            if any(x.get("reason_code") == RELOGIN for x in got): return done, RELOGIN
    return done, None


def collect_source(session, root, configuration_ref, source, download_limit, download_ids, deadline):
    """One school page in a hidden browser: list it, then download what is due (school_check passes 0: D60)."""
    with SchoolBrowser(root) as browser:
        collected = collect_school(session, root, configuration_ref, source, browser, deadline)
        downloads = [] if collected.get("error") else download_school(session, root, collected,
            browser, download_limit, download_ids, deadline)
    return collected, downloads


def sign_in_visibly(session, root, configuration_ref, source):
    """Open the dedicated profile in a visible window and wait for it to sign in by itself (nobody types anything).
    On success the source paused by the failed hidden check is resumed with the new proof."""
    try:
        proof = school_login(root, configuration_ref, source, timeout=AUTO_SIGN_IN_SECONDS)
    except Rejected as error:
        return {"state": "failed", "reason_code": error.code}
    accepted(session.submit("resume_source", source_id=source,
        evidence="Visible window of the dedicated profile signed in by itself, no input; proof " + proof["proof_path"]))
    wait_for_retry(root, source)
    return {"state": "signed_in", "proof_path": proof["proof_path"]}


def wait_for_retry(root, source, *, clock=now, sleep=time.sleep):
    """Sleep until the ledger allows the next collection of this source. inventory.fail_collection sets retry_at
    10 s after a source's very first attempt and 30 s after later ones; a fixed 11 s pause got retry_wait (2026-10-27)."""
    rows = read_rows(root, """SELECT a.retry_at FROM collection_attempts a JOIN collection_tasks t
        ON t.collection_task_id=a.collection_task_id WHERE t.source_id=? ORDER BY a.started_at DESC LIMIT 1""", (source,))
    if rows and rows[0]["retry_at"]:
        sleep(max(0.0, (timestamp(rows[0]["retry_at"]) - timestamp(clock())).total_seconds()) + 1)


def school_check(root, configuration_ref, source_ids, *, download_limit=1, download_ids=(), login_proof=None, resume_evidence=None):
    if not source_ids or len(set(source_ids)) != len(source_ids): raise Rejected("school_source_selection_required")
    for source in source_ids: settings_for(root, configuration_ref, source)
    proof = None
    if login_proof:
        proof = parse(Paths(root).input(login_proof).read_bytes())
        if (proof.get("school_login") != "verified" or proof.get("source_id") not in source_ids or
            proof.get("configuration_sha256") != sha(Paths(root).input(configuration_ref).read_bytes()) or
            not 0 <= (timestamp(now()) - timestamp(proof["verified_at"])).total_seconds() <= 3600):
            raise Rejected("school_login_proof_invalid_or_old")
    deadline = time.monotonic() + 24 * 60
    outcomes, warnings = [], []
    with Session(root) as session:
        begin = accepted(session.submit("begin_run", configuration_ref=configuration_ref,
            trigger="manual", scope="Explicit manual program school inventory, current HEAD and bounded downloads", source_ids=source_ids))
        if proof:
            accepted(session.submit("resume_source", source_id=proof["source_id"],
                evidence="Fresh school-login verified exact configured identity and JSON array; proof " + str(login_proof)))
        if resume_evidence:
            # The user confirmed that the cause of a non-login pause is fixed (DAILY_RUN §4); no effect on unpaused sources.
            for source in source_ids:
                accepted(session.submit("resume_source", source_id=source, evidence="Reviewed by the user: " + resume_evidence))
        auto_sign_in, listed = None, []
        for source in source_ids:   # first every page's list and news, downloads after (D60)
            if warnings:  # One expired shared session must not cause six login attempts.
                outcomes.append({"source_id": source, "state": "skipped", "reason_code": RELOGIN})
                continue
            outcome = {"source_id": source}
            try:
                collected, downloads = collect_source(session, root, configuration_ref, source, 0, download_ids, deadline)
                if collected.get("error") == RELOGIN and auto_sign_in is None:
                    # The hidden browser stops at the sign-in page while a visible window of the same profile signs in
                    # by itself (2026-10-20, 2026-10-23): try that once per check, then retry this source.
                    outcome["sign_in_page"] = collected.get("sign_in_page")
                    auto_sign_in = sign_in_visibly(session, root, configuration_ref, source)
                    outcome["auto_sign_in"] = auto_sign_in
                    if auto_sign_in["state"] == "signed_in":
                        collected, downloads = collect_source(session, root, configuration_ref, source, 0, download_ids, deadline)
                if collected.get("error") == RELOGIN:
                    warnings.append("学校需要重新登录：运行 school-login；本轮不重试。")
                if collected.get("navigation_error"):
                    outcome["navigation_error"] = collected["navigation_error"]
                outcomes.append({**outcome, "collection": collected["collection"], "downloads": downloads})
                if not collected.get("error"): listed.append((source, collected))
            except Rejected as error:   # keeps what happened before, e.g. the stuck page and the sign-in try
                outcomes.append({**outcome, "state": "blocked", "reason_code": error.code})
        if listed and download_limit and not warnings:
            with ExitStack() as stack:
                browsers, opened = [], []
                entry = settings_for(root, configuration_ref, listed[0][0])["course_entry_url"]
                def browser_for():   # a failed request closes the browser (_request): the next page gets a new one
                    if not browsers or browsers[-1].context is None:
                        browser = stack.enter_context(SchoolBrowser(root))
                        # The file server answers 403 to a browser that has not opened a course page yet
                        # (seen 2026-11-16: every download of the first D60 run failed so).
                        try:
                            browser._goto(entry)
                        except Rejected as error:
                            opened.append(error.code); browser.close(); return None
                        browsers.append(browser)
                    return browsers[-1]
                done, stop = download_due(session, root, listed, browser_for, download_limit, download_ids, deadline)
            for outcome in outcomes:
                if outcome["source_id"] in done: outcome["downloads"] += done[outcome["source_id"]]
            if stop == RELOGIN or opened[-1:] == [RELOGIN]:
                warnings.append("学校需要重新登录：运行 school-login；本轮不重试。")
            elif opened:
                warnings.append("The school page for the downloads did not open (" + opened[-1] + "): the remaining files were not downloaded; the next run tries again.")
        finish = accepted(session.submit("finish_run", scope_note="; ".join(warnings) or
            "Manual school collection only; see per-source check and pending obligations. Reading/report phases remain pending; no scheduling or push."))
    result = {"run_id": begin["run_id"], "warnings": warnings, "sources": outcomes, "state": finish["state"],
              "scope": "M2 collection status only; not M4 report or LATEST publication"}
    return save_result(root, result, "# M2 学校手动采集状态")


def save_result(root, result, title):
    """The run's result.json and a short status.md in data/logs/school/<run>/."""
    paths, run_id = Paths(root), result["run_id"]
    paths.immutable("data/logs/school/" + run_id + "/result.json", encoded(result))
    lines = result["warnings"] + [title, "", "运行：" + run_id, "状态：partial；阅读与正式报告尚未完成。", ""]
    for outcome in result["sources"]:
        lines.append("- " + outcome["source_id"] + "：" + outcome.get("state", outcome.get("collection", {}).get("scan_state", "见回执"))
                     + (" — browser error " + outcome["navigation_error"]["error"] if outcome.get("navigation_error") else ""))
    status = paths.immutable("data/logs/school/" + run_id + "/status.md", ("\r\n".join(lines) + "\r\n").encode("utf-8"))
    return {**result, "status_path": str(status)}


def school_sources(root, configuration_ref):
    """Every school page due today, in the configuration's order: retired pages only once a week (M10, retired.py)."""
    from .retired import run_sources
    return run_sources(root, configuration_ref)["school"]


def school_attended(root, configuration_ref, source_ids=(), *, download_limit=100, timeout=600):
    """D49: the user signs in in one visible window, then every page is checked in that same window.
    The sign-in at idp.polito.it lasts only while the window is open (D48), so nothing here opens a second one."""
    if not source_ids and not (source_ids := school_sources(root, configuration_ref)):
        if not any(s["kind"] == "polito_course" for s in parse(Paths(root).input(configuration_ref).read_bytes())["sources"]):
            raise Rejected("school_source_selection_required")   # no school page in the configuration at all
        raise Rejected("no_school_page_due_today")   # every page is retired and was checked less than a week ago
    source_ids = list(source_ids)
    if len(set(source_ids)) != len(source_ids): raise Rejected("school_source_selection_required")
    settings = [settings_for(root, configuration_ref, source) for source in source_ids]
    outcomes, warnings, stopped = [], [], None
    with SchoolBrowser(root, headless=False) as browser:
        proof = browser.login(settings[0], timeout, sign_on=True)
        proof["configuration_sha256"] = sha(Paths(root).input(configuration_ref).read_bytes())
        data = encoded(proof)
        proof_path = str(Paths(root).immutable("data/collection/login/" + sha(data) + ".json", data))
        deadline = time.monotonic() + 24 * 60
        with Session(root) as session:
            begin = accepted(session.submit("begin_run", configuration_ref=configuration_ref, trigger="manual",
                scope="Attended school run (D49): the user signed in in one visible window; inventory, current HEAD and bounded downloads",
                source_ids=source_ids))
            for source in source_ids:
                # The user's own sign-in is the review (D49); no effect on unpaused sources.
                accepted(session.submit("resume_source", source_id=source,
                    evidence="Attended run (D49): the user signed in in this window; proof " + proof_path))
            listed = []
            for source in source_ids:   # first every page's list and news, downloads after (D60)
                if stopped:
                    outcomes.append({"source_id": source, "state": "skipped", "reason_code": stopped})
                    continue
                try:
                    collected = collect_school(session, root, configuration_ref, source, browser, deadline)
                except Rejected as error:
                    outcomes.append({"source_id": source, "state": "blocked", "reason_code": error.code})
                    continue
                outcome = {"source_id": source, "collection": collected["collection"], "downloads": []}
                for key in ("sign_in_page", "navigation_error"):
                    if collected.get(key): outcome[key] = collected[key]
                outcomes.append(outcome)
                if not collected.get("error"): listed.append((source, collected))
                if collected.get("error") == RELOGIN:
                    stopped = RELOGIN
                    warnings.append("The school sign-in ended during the attended run: the remaining school pages were not checked.")
                elif browser.context is None:   # a failed page or request closes the window (collect_school, _request)
                    stopped = "school_attended_window_closed"
                    warnings.append("A school page failed and closed the window: the remaining school pages were not checked.")
            if listed and download_limit and not stopped:
                done, stop = download_due(session, root, listed, lambda: browser if browser.context is not None else None,
                    download_limit, (), deadline)
                for outcome in outcomes:
                    if outcome["source_id"] in done: outcome["downloads"] += done[outcome["source_id"]]
                if stop == RELOGIN:
                    warnings.append("The school sign-in ended during the downloads: the remaining files were not downloaded; the next run tries again.")
                elif stop:
                    warnings.append("A download failed and closed the window: the remaining files were not downloaded; the next run tries again.")
            finish = accepted(session.submit("finish_run", scope_note="; ".join(warnings) or
                "Attended school collection only (D49); reading and report are separate steps."))
    result = {"run_id": begin["run_id"], "warnings": warnings, "sources": outcomes, "state": finish["state"],
              "proof_path": proof_path, "scope": "Attended school collection (D49); not the report"}
    return save_result(root, result, "# Attended school run (D49)")
