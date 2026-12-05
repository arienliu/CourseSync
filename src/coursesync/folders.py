"""Held Drive folders and the decisions about them (PRD R8-R9, decision D30).

A new top-level folder (or, D64, a new folder at any depth with a hand-in name) is listed but not
opened, and a folder that gains HOLD_BATCH or more new files in one check (or, D64, GROUP_WORK_FILES
or more named like group work) has those files listed but not downloaded. Claude or the user then decides:
`collect` (a trusted teacher folder: opened, no batch check inside it) or `block` (never opened).
A single file can also be blocked (e.g. a sheet listing classmates' names): listed, never downloaded.
Decisions are rows in `folder_decisions`; only the newest row per folder counts.
"""
from .common import Rejected, now, uid, text, blocked_rules, HOLD_BATCH
from .courses import registered

def current_decisions(db, source_id):
    """folder_id -> newest decision row, as a dict."""
    rows = db.execute("""SELECT * FROM folder_decisions WHERE source_id=? ORDER BY recorded_at, decision_id""", (source_id,))
    latest = {}
    for row in rows:
        latest[row["folder_id"]] = dict(row)
    return latest


def known_remote_ids(db, source_id):
    """Every file and folder ID seen in any earlier check of this source."""
    return {r[0] for r in db.execute("""SELECT DISTINCT r.remote_resource_id FROM remote_observations o
        JOIN resources r ON r.resource_id=o.resource_id JOIN source_checks c ON c.check_id=o.check_id WHERE c.source_id=?""", (source_id,))}


def waiting(db, source_id):
    """IDs held by any check and not decided yet (review 2026-12-05): a held folder, and the files that were new in a
    held batch. They were listed, so known_remote_ids has them; they must still count as new, or the next check
    would open the folder or download the files without anyone deciding."""
    decided = set(current_decisions(db, source_id))
    out = set()
    for code, ref, check_id, start in db.execute("""SELECT g.code, g.reference, g.check_id, c.observed_from FROM check_gaps g
            JOIN source_checks c ON c.check_id=g.check_id WHERE c.source_id=? AND g.code IN ('folder_held','files_held')""", (source_id,)):
        if ref in decided:
            continue
        if code == "folder_held":
            out.add(ref)
            continue
        out |= {r[0] for r in db.execute("""SELECT r.remote_resource_id FROM remote_observations o JOIN resources r ON r.resource_id=o.resource_id
            WHERE o.check_id=? AND o.parent_remote_id=? AND o.kind='file' AND NOT EXISTS (SELECT 1 FROM remote_observations p
            JOIN source_checks q ON q.check_id=p.check_id WHERE p.resource_id=o.resource_id AND q.source_id=? AND q.observed_from<?)""",
            (check_id, ref, source_id, start))}
    return out


def blocked_folders(db, source_id):
    """{name: must_exist} of a Drive source's hand-in folders, from the registered config (M7 step 2)."""
    matches = [s for s in (registered(db) or {}).get("sources", []) if s.get("source_id") == source_id]
    if len(matches) != 1:
        raise Rejected("blocked_folders_missing", source_id)
    return blocked_rules(matches[0])


def builtin_blocked_ids(db, source_id):
    return {r[0] for r in db.execute("SELECT remote_folder_id FROM scope_resolutions WHERE source_id=?", (source_id,))}


def held(db, source_id):
    """What the latest check of the source is holding back, with names for deciding."""
    check = db.execute("SELECT check_id FROM source_checks WHERE source_id=? ORDER BY observed_from DESC LIMIT 1", (source_id,)).fetchone()
    if not check:
        return []
    out = []
    for gap in db.execute("SELECT code, reference FROM check_gaps WHERE check_id=? AND resolved=0 AND code IN ('folder_held','files_held')", (check[0],)):
        name = db.execute("""SELECT o.display_name FROM remote_observations o JOIN resources r ON r.resource_id=o.resource_id
            WHERE r.remote_resource_id=? ORDER BY o.observed_at DESC LIMIT 1""", (gap[1],)).fetchone()
        item = {"kind": gap[0], "folder_id": gap[1], "folder_name": name[0] if name else None}
        if gap[0] == "files_held":
            item["files"] = [r[0] for r in db.execute("""SELECT o.display_name FROM remote_observations o
                WHERE o.check_id=? AND o.parent_remote_id=? AND o.kind='file' ORDER BY o.display_name""", (check[0], gap[1]))]
        out.append(item)
    return out


def decide(ledger, source_id, folder_id, decision, decided_by, reason):
    if decision not in ("collect", "block"): raise Rejected("invalid_folder_decision")
    if decided_by not in ("user", "claude"): raise Rejected("invalid_decider")
    text(reason)
    row = ledger.one("""SELECT o.display_name, o.kind FROM remote_observations o JOIN resources r ON r.resource_id=o.resource_id
        JOIN resource_sources s ON s.resource_id=r.resource_id WHERE s.source_id=? AND r.remote_resource_id=?
        ORDER BY o.observed_at DESC LIMIT 1""", (source_id, folder_id), False)
    if not row or row["kind"] not in ("folder", "file"):
        raise Rejected("unknown_drive_folder", folder_id)
    if row["kind"] == "file" and decision != "block":
        raise Rejected("files_can_only_be_blocked")  # a file is collected by default; a decision can only exclude it
    if decision == "collect" and (folder_id in builtin_blocked_ids(ledger.db, source_id) or row["display_name"] in blocked_folders(ledger.db, source_id)):
        raise Rejected("builtin_block_cannot_be_lifted", row["display_name"])
    ledger.db.execute("INSERT INTO folder_decisions VALUES(?,?,?,?,?,?,?,?)",
        (uid("FD"), source_id, folder_id, row["display_name"], decision, decided_by, reason, now()))
    return {"folder_id": folder_id, "folder_name": row["display_name"], "decision": decision, "decided_by": decided_by}


def drive_folders(root, source_id, folder_id=None, decision=None, decided_by=None, reason=None):
    """CLI entry. Without a decision: list what is held and past decisions."""
    from .guard import Mutex    # imported here: guard -> service -> inventory -> folders would be circular
    from .ledger import Ledger
    mutex = Mutex(root)
    if not mutex.acquired:
        mutex.close()
        raise Rejected("project_mutex_busy")
    ledger = None
    try:
        ledger = Ledger(root)
        result = {}
        if decision:
            result["recorded"] = decide(ledger, source_id, folder_id, decision, decided_by, reason)
        result["held"] = held(ledger.db, source_id)
        result["decisions"] = list(current_decisions(ledger.db, source_id).values())
        return result
    finally:
        if ledger: ledger.close()
        mutex.close()
