"""Delete student uploads that were collected by mistake (PRD R10, decision D19).

The only place where the program deletes archived originals. It works on one blocked Drive
folder at a time (built-in block, or blocked by a `drive-folders` decision, D64), is a dry run unless asked to apply, records every deletion in the `purges`
table first and deletes files after, so an interrupted purge is finished by running it again.
Files are never opened or read; only their size and checksum are used.
"""
import hashlib
from .common import Paths, Rejected, uid, now, encoded
from .folders import blocked_folders, builtin_blocked_ids, current_decisions
from .guard import Mutex
from .ledger import Ledger
from .library import links_to, writable

REASON = "Student upload inside a blocked Drive folder, downloaded by mistake (PRD R10, decision D19)"


def latest_observations(db, source_id):
    """Each resource of the source as last seen: remote id, kind, parent folder, name."""
    rows = db.execute("""SELECT r.resource_id, r.remote_resource_id, o.kind, o.parent_remote_id, o.display_name, o.observed_at
        FROM resources r JOIN resource_sources s ON s.resource_id=r.resource_id
        JOIN remote_observations o ON o.resource_id=r.resource_id
        WHERE s.source_id=? ORDER BY o.observed_at, o.observation_id""", (source_id,))
    latest = {}
    for row in rows:
        latest[row["resource_id"]] = dict(row)
    return list(latest.values())


def plan_purge(ledger, paths, source_id, folder_id):
    """Work out what a purge of `folder_id` would delete. Changes nothing."""
    seen = latest_observations(ledger.db, source_id)
    top = [o for o in seen if o["remote_resource_id"] == folder_id and o["kind"] == "folder"]
    if len(top) != 1:
        raise Rejected("unknown_drive_folder", folder_id)
    # Blocked = a built-in block, or the newest `drive-folders` decision for this folder is "block" (D64).
    decision = current_decisions(ledger.db, source_id).get(folder_id)
    if top[0]["display_name"] not in blocked_folders(ledger.db, source_id) and folder_id not in builtin_blocked_ids(ledger.db, source_id) and not (decision and decision["decision"] == "block"):
        raise Rejected("folder_not_blocked", top[0]["display_name"])
    folders = {folder_id}
    while True:
        more = {o["remote_resource_id"] for o in seen if o["kind"] == "folder" and o["parent_remote_id"] in folders}
        if more <= folders:
            break
        folders |= more
    files = {o["resource_id"]: o for o in seen if o["kind"] == "file" and o["parent_remote_id"] in folders}
    versions = []
    if files:
        marks = ",".join("?" * len(files))
        versions = [dict(r) for r in ledger.db.execute(f"""SELECT v.version_id, v.resource_id, v.content_sha256, v.original_ref, a.path, a.size
            FROM resource_versions v JOIN artifacts a ON a.artifact_id=v.original_ref
            WHERE v.resource_id IN ({marks}) ORDER BY a.path""", tuple(files))]
    purge_ids = {v["version_id"] for v in versions}
    done = {r[0] for r in ledger.db.execute("SELECT version_id FROM purges")}
    for v in versions:
        # Each file has its own archived original (service.py: the archive path includes the file's remote id), so
        # only a version sharing this very original keeps it (review 2026-12-05: matching on content kept a student
        # upload whenever a teacher had posted the same bytes, which protected nothing).
        others = ledger.db.execute("SELECT version_id FROM resource_versions WHERE original_ref=?", (v["original_ref"],)).fetchall()
        v["keep_original"] = any(o[0] not in purge_ids for o in others)
        # The prepared copies (data/prepared/<sha256>/: a converted PDF, a ZIP's files) are shared by content: they go
        # too, unless a file that stays has the same content (R10: "originals and any temporary copies").
        same = ledger.db.execute("SELECT version_id FROM resource_versions WHERE content_sha256=?", (v["content_sha256"],)).fetchall()
        v["content_kept"] = any(o[0] not in purge_ids for o in same)   # a file that stays has these bytes too
        prepared = f"data/prepared/{v['content_sha256']}"
        v["prepared"] = prepared if not v["content_kept"] and paths.inside(prepared).is_dir() else None
        v["name"] = files[v["resource_id"]]["display_name"]
        v["already_recorded"] = v["version_id"] in done
        v["staging"] = []
    by_hash = {}
    for v in versions:
        if not v["keep_original"] and not v["content_kept"]:   # staging copies are found by content, like prepared ones
            by_hash.setdefault((v["size"], v["content_sha256"]), []).append(v)
    sizes = {k[0] for k in by_hash}
    staging = paths.inside("data/staging")
    if staging.is_dir() and sizes:
        for p in sorted(x for x in staging.rglob("*") if x.is_file()):
            size = p.stat().st_size
            if size not in sizes:
                continue
            with p.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            for v in by_hash.get((size, digest), []):
                v["staging"].append(paths.rel(p))
    return {"source_id": source_id, "folder_id": folder_id, "folder_name": top[0]["display_name"],
            "folders": sorted(folders), "files": len(files), "versions": versions}


def summary(plan, applied):
    v = plan["versions"]
    return {"applied": applied, "source_id": plan["source_id"], "folder_id": plan["folder_id"], "folder_name": plan["folder_name"],
            "folders": len(plan["folders"]), "files": plan["files"], "versions": len(v),
            "originals_to_delete": sum(1 for x in v if not x["keep_original"]),
            "originals_kept_shared": sum(1 for x in v if x["keep_original"]),
            "bytes": sum(x["size"] for x in v if not x["keep_original"]),
            "staging_copies": sum(len(x["staging"]) for x in v),
            "prepared_copies": len({x["prepared"] for x in v if x.get("prepared")}),
            "already_recorded": sum(1 for x in v if x["already_recorded"]),
            "examples": [x["name"] for x in v[:5]]}


def apply_purge(ledger, paths, plan):
    """Record, then delete. Safe to run again: recorded versions are skipped, leftover files removed."""
    try:
        ledger.db.execute("BEGIN IMMEDIATE")
        for v in plan["versions"]:
            if v["already_recorded"]:
                continue
            ledger.db.execute("INSERT INTO purges VALUES(?,?,?,?,?,?,?,?,?,?)", (uid("P"), v["resource_id"], v["version_id"],
                v["original_ref"], v["content_sha256"], 0 if v["keep_original"] else 1, len(v["staging"]),
                plan["folder_id"], REASON, now()))
        ledger.db.commit()
    except BaseException:
        ledger.db.rollback(); raise
    for v in plan["versions"]:
        targets = list(v["staging"]) + ([] if v["keep_original"] else [v["path"]])
        for relative in targets:
            p = paths.inside(relative)
            if p.is_file():
                if not relative.startswith("data/staging/"):
                    # The library holds read-only hard links to originals (D25): remove those names too,
                    # or the bytes would stay on disk; then clear the read-only flag so the original can go.
                    for link in links_to(paths, p):
                        writable(link); link.unlink()
                    writable(p)
                p.unlink()
            if relative.startswith("data/staging/") and p.parent.is_dir() and not any(p.parent.iterdir()):
                p.parent.rmdir()
    for prepared in sorted({v["prepared"] for v in plan["versions"] if v.get("prepared")}):
        folder = paths.inside(prepared)
        if folder.is_dir():
            for p in sorted(folder.rglob("*"), reverse=True):   # files first, then their folders
                writable(p) if p.is_file() else None
                p.unlink() if p.is_file() else p.rmdir()
            folder.rmdir()
    left = [v["path"] for v in plan["versions"] if not v["keep_original"] and paths.inside(v["path"]).exists()]
    left += [v["prepared"] for v in plan["versions"] if v.get("prepared") and paths.inside(v["prepared"]).exists()]
    left += [s for v in plan["versions"] for s in v["staging"] if paths.inside(s).exists()]
    if left:
        raise Rejected("purge_incomplete", str(len(left)))
    result = summary(plan, True)
    paths.immutable("data/logs/purge/" + uid("P") + ".json", encoded({**result, "recorded_at": now()}))
    return result


def purge_student_uploads(root, source_id, folder_id, apply=False):
    """CLI entry: needs the project lock and an idle ledger (no run in progress)."""
    mutex = Mutex(root)
    if not mutex.acquired:
        mutex.close()
        raise Rejected("project_mutex_busy")
    ledger = None
    try:
        ledger = Ledger(root)
        owner = ledger.one("SELECT normal_closed FROM ownership", required=False)
        if owner and not owner["normal_closed"]:
            raise Rejected("purge_requires_idle_ledger")
        paths = Paths(root)
        plan = plan_purge(ledger, paths, source_id, folder_id)
        return apply_purge(ledger, paths, plan) if apply else summary(plan, False)
    finally:
        if ledger: ledger.close()
        mutex.close()
