"""Explicit manual Drive collection and bounded anonymous blob acquisition."""
import hashlib
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .common import Paths, Rejected, encoded, now, parse, sha, blocked_rules
from . import retry
from .folders import builtin_blocked_ids, current_decisions, known_remote_ids, waiting
from .collectors import ID, collect_public_drive, make_manifest
from .guard import Session
from .storage import POLICY_BASIS, POLICY_REVISION, policy_for
from .transport import GOOGLE_HOSTS, Transport


def accepted(result):
    if result.get("admission_state") == "rejected": raise Rejected(result["reason_code"])
    return result


def read_rows(root, sql, args=()):
    with closing(sqlite3.connect("file:" + str(Paths(root).inside("data/state.sqlite3")) + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(sql, args).fetchall()]


def folder_context(root, source_id):
    """What the collector needs to hold new folders: IDs seen before, and the decisions made (R8)."""
    with closing(sqlite3.connect("file:" + str(Paths(root).inside("data/state.sqlite3")) + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        decisions = current_decisions(db, source_id)
        return {"known": known_remote_ids(db, source_id) - waiting(db, source_id),   # held, undecided: still new
                "blocked": builtin_blocked_ids(db, source_id) | {f for f, d in decisions.items() if d["decision"] == "block"},
                "trusted": {f for f, d in decisions.items() if d["decision"] == "collect"},
                # Approved by Claude from a name a classmate may have chosen: opened, but its batches still checked.
                "checked": {f for f, d in decisions.items() if d["decision"] == "collect" and d["decided_by"] != "user"},
                "resolved": {r[0] for r in db.execute("SELECT relative_path FROM scope_resolutions WHERE source_id=?", (source_id,))},
                "revision": (db.execute("SELECT configuration_revision FROM sources WHERE source_id=?", (source_id,)).fetchone() or [None])[0]}


def settings_for(root, configuration_ref, source_id, revision=None):
    raw = Paths(root).input(configuration_ref).read_bytes()
    if revision is not None and sha(raw) != revision:
        raise Rejected("configuration_changed_during_run")   # the file must be the registered one (its blocked folders)
    cfg = parse(raw)
    matches = [s for s in cfg["sources"] if s["source_id"] == source_id]
    if len(matches) != 1 or matches[0].get("kind") != "google_drive_folder":
        raise Rejected("drive_source_selection_required")
    if not ID.fullmatch(matches[0].get("folder_id", "")): raise Rejected("invalid_drive_id")
    blocked_rules(matches[0])   # its hand-in folders must be declared (M7 step 2)
    return matches[0]


def collect_drive(session, root, configuration_ref, source_id, deadline, transport=None):
    settings = settings_for(root, configuration_ref, source_id, folder_context(root, source_id)["revision"])
    check = accepted(session.submit("begin_check", source_id=source_id))
    attempt = accepted(session.submit("start_collection", check_id=check["check_id"], kind="public_drive",
        evidence="Explicit manual anonymous HTTPS Drive enumeration; no browser credentials"))
    context = folder_context(root, source_id)
    paths = Paths(root)
    try:
        until = datetime.now(timezone.utc) + timedelta(seconds=max(0, deadline - time.monotonic()))
        def save_raw(folder, raw): paths.immutable("data/collection/raw/" + sha(raw) + ".html", raw)
        collection, downloads = collect_public_drive(settings, now, save_raw, transport=transport, deadline=until,
            excluded_ids=context["blocked"], known_ids=context["known"], trusted_ids=context["trusted"], resolved_names=context["resolved"], checked_ids=context["checked"])
        raw = encoded(make_manifest(collection, check, attempt))
        path = paths.immutable("data/collection/input/" + sha(raw) + ".json", raw)
        links = paths.immutable("data/collection/input/" + sha(raw) + "-downloads.json", encoded(downloads))
        result = accepted(session.submit("import_inventory", check_id=check["check_id"],
            collection_attempt_id=attempt["collection_attempt_id"], manifest_path=str(path), manifest_sha256=sha(raw),
            action_end_evidence="Synchronous anonymous enumeration returned; all responses closed; excluded descendants never requested"))
        result.pop("admitted_resources", None)
        held = {g["reference"] for g in collection["gaps"] if g["code"] == "files_held"}
        return {"collection": result, "downloads": downloads, "download_map": str(links), "held_folders": held, "known": context["known"]}
    except (Rejected, OSError, ValueError, TypeError, KeyError) as error:
        code = error.code if isinstance(error, Rejected) else "drive_collection_contract_error"
        result = accepted(session.submit("fail_collection", check_id=check["check_id"],
            collection_attempt_id=attempt["collection_attempt_id"], category="capability", error_code=code,
            action_end_evidence="Synchronous anonymous enumeration ended without accepted manifest; all responses closed"))
        return {"collection": result, "downloads": {}, "error": code}


def admit_download(session, root, task_id, attempt_id, receipt, policy):
    try:
        return session.submit("register_download", task_id=task_id, attempt_id=attempt_id,
            path=receipt["path"], external_input=False, download_complete=True, acquired_at=receipt["acquired_at"],
            expected_size=receipt["size"], expected_sha256=receipt["sha256"], **policy)
    except Rejected as error:
        saved = read_rows(root, """SELECT c.body FROM receipts c JOIN requests q ON q.request_id=c.request_id
            WHERE q.operation='register_download' AND q.attempt_id=? AND c.admission_state='accepted'
            ORDER BY c.recorded_at DESC LIMIT 1""", (attempt_id,))
        if saved:
            registered = parse(saved[0]["body"].encode("utf-8"))
            if registered.get("sha256") != receipt["sha256"] or registered.get("acquired_at") != receipt["acquired_at"]:
                raise Rejected("download_receipt_identity_conflict")
            return registered
        current = session.call({"command": "query", "kind": "attempt", "ref": attempt_id})
        if not current or current["state"] != "running": raise
        code = "download_admission_" + error.code
        accepted(session.submit("fail_attempt", attempt_id=attempt_id, category="resource", error_code=code,
            evidence="Transfer ended without a committed admission receipt; exact staging retained for local review"))
        return {"admission_state": "rejected", "reason_code": code, "attempt_settled": True}


def download_drive(session, root, collected, limit=1, selected_ids=(), transport=None, deadline=None, progress=None, clock=now):
    transport = transport or Transport(GOOGLE_HOSTS)
    rows = read_rows(root, """SELECT v.task_id,r.resource_id,r.remote_resource_id,r.display_name,c.metadata,t.state,
        (SELECT o.parent_remote_id FROM remote_observations o WHERE o.resource_id=r.resource_id AND o.check_id=v.check_id
         ORDER BY o.observed_at DESC LIMIT 1) AS parent
        FROM verification_obligations v JOIN resources r ON r.resource_id=v.resource_id
        JOIN obligation_context c ON c.obligation_id=v.obligation_id JOIN tasks t ON t.task_id=v.task_id
        WHERE v.check_id=? AND v.state='pending' AND c.method IN('weak_reacquire','strong_checksum')
        ORDER BY r.remote_resource_id""", (collected["collection"]["check_id"],))
    results = []
    for row in rows:
        if len(results) >= limit or (deadline is not None and time.monotonic() >= deadline): break
        remote = row["remote_resource_id"]
        if selected_ids and remote not in selected_ids: continue
        if row["state"] in ("waiting", "interrupted"): continue
        # New files in a held batch wait for a decision (R9); files known from before still re-download.
        if row["parent"] in collected.get("held_folders", ()) and remote not in collected.get("known", ()): continue
        url = collected["downloads"].get(remote)
        if not isinstance(url, str): continue
        if row["state"] == "paused":
            old = read_rows(root, retry.LAST_ATTEMPT, (row["task_id"],))
            if not retry.due(old[0] if old else None, read_rows(root, *retry.retries_of(row["task_id"]))[0]["n"], clock()): continue
            accepted(session.submit("resume_task", task_id=row["task_id"],
                evidence=retry.evidence(row["task_id"], old[0]["error_code"], "listed again now")))
        prepared = session.submit("prepare_attempt", task_id=row["task_id"])
        if prepared.get("admission_state") == "rejected":
            outcome = {"remote_id": remote, "state": "blocked", "reason_code": prepared["reason_code"]}
            results.append(outcome)
            if progress: progress(outcome)
            continue
        attempt_id = prepared["attempt_id"]
        action = session.submit("start_attempt", attempt_id=attempt_id, kind="download",
            evidence="Anonymous bounded Drive GET into exact attempt staging; no browser or authentication store")
        if action.get("admission_state") == "rejected":
            accepted(session.submit("reconcile_attempt", attempt_id=attempt_id, evidence="Anonymous GET never started"))
            outcome = {"remote_id": remote, "state": "blocked", "reason_code": action["reason_code"]}
            results.append(outcome)
            if progress: progress(outcome)
            continue
        try:
            exported = re.search(r"/export\?format=([a-z]+)$", url)
            suffix = "." + exported.group(1) if exported else Path(row["display_name"]).suffix.lower()
            if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix): suffix = ".bin"
            destination = Paths(root).inside("data/staging/" + attempt_id + "/original" + suffix)
            expected = parse(row["metadata"].encode("utf-8")).get("size")
            receipt = transport.download(url, destination, expected_size=expected)
            with destination.open("rb") as stream: checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            receipt = {**receipt, "sha256": checksum, "acquired_at": clock()}
        except (Rejected, OSError, ValueError, TypeError) as error:
            code = error.code if isinstance(error, Rejected) else "drive_download_storage_error"
            accepted(session.submit("end_action", action_id=action["action_id"], evidence="Synchronous anonymous GET ended; response closed; no network action remains"))
            accepted(session.submit("fail_attempt", attempt_id=attempt_id, error_code=code, category="resource",
                evidence="Drive acquisition failed; no automatic retry; candidate retained and other files continue"))
            outcome = {"remote_id": remote, "attempt_id": attempt_id, "state": "failed", "reason_code": code}
            results.append(outcome)
            if progress: progress(outcome)
            continue
        accepted(session.submit("end_action", action_id=action["action_id"], evidence="Anonymous GET returned and exact staging fsynced; response closed"))
        prior = read_rows(root, "SELECT processing_policy,policy_revision,policy_basis FROM resource_versions WHERE resource_id=? AND content_sha256=?", (row["resource_id"], checksum))
        policy = prior[0] if prior else {"processing_policy": policy_for(row["display_name"]),
            "policy_revision": POLICY_REVISION, "policy_basis": POLICY_BASIS}
        registered = admit_download(session, root, row["task_id"], attempt_id, receipt, policy)
        if registered.get("admission_state") == "rejected" and not registered.get("attempt_settled"):
            accepted(session.submit("fail_attempt", attempt_id=attempt_id, error_code=registered["reason_code"], category="resource",
                evidence="Passive M1 validation rejected candidate; transfer ended; original failure retained"))
        outcome = {"remote_id": remote, "attempt_id": attempt_id, "receipt": registered}
        results.append(outcome)
        if progress: progress(outcome)
    return results


def drive_check(root, configuration_ref, source_id, *, download_limit=1, download_ids=(), progress=None):
    settings_for(root, configuration_ref, source_id)
    if type(download_limit) is not int or not 0 <= download_limit <= 20000: raise Rejected("invalid_download_limit")
    if any(not isinstance(x, str) or not ID.fullmatch(x) for x in download_ids): raise Rejected("invalid_drive_id")
    deadline = time.monotonic() + 24 * 60
    with Session(root) as session:
        begin = accepted(session.submit("begin_run", configuration_ref=configuration_ref, trigger="manual",
            scope="Explicit manual public Drive enumeration and bounded blob downloads; native revision/export gaps retained", source_ids=[source_id]))
        collected = collect_drive(session, root, configuration_ref, source_id, deadline)
        if progress: progress({"collection": collected["collection"]})
        downloads = [] if collected.get("error") else download_drive(session, root, collected, download_limit,
            download_ids, deadline=deadline, progress=progress)
        finish = accepted(session.submit("finish_run", scope_note="M2 Drive blobs only; native source revision/exports and M3/M4 remain pending. No scheduling, push or browser credential access."))
    result = {"run_id": begin["run_id"], "source_id": source_id, "collection": collected["collection"],
        "downloads": downloads, "state": finish["state"], "scope": "M2 acquisition status only; not M4 report or LATEST publication"}
    path = Paths(root).immutable("data/logs/drive/" + begin["run_id"] + "/result.json", encoded(result))
    return {**result, "status_path": str(path)}
