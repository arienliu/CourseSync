"""Remove temporary download copies that are already safely archived (ROADMAP M2.5 step 6).

Every download lands in data/staging/<attempt>/ first, is verified, then archived under data/originals/.
The staging copy is then a duplicate. A copy is deleted only if an archived original with the same
SHA-256 exists and is re-verified now, and its download attempt is finished. Anything else is kept and
listed. Dry run unless apply=True; every deletion is logged. The ledger is not changed.
"""
import hashlib
from .common import Paths, Rejected, uid, now, encoded


def plan_staging(ledger, paths):
    staging = paths.inside("data/staging")
    if not staging.is_dir():
        return {"delete": [], "keep": []}
    active = {r[0] for r in ledger.db.execute("SELECT attempt_id FROM attempts WHERE state IN ('prepared','running','unknown')")}
    originals = {}
    for row in ledger.db.execute("SELECT artifact_id, sha256 FROM artifacts WHERE kind='original'"):
        originals.setdefault(row[1], []).append(row[0])
    verified = {}
    delete, keep = [], []
    for p in sorted(x for x in staging.rglob("*") if x.is_file()):
        relative = paths.rel(p)
        attempt = p.relative_to(staging).parts[0]
        with p.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        item = {"path": relative, "size": p.stat().st_size, "sha256": digest, "attempt": attempt}
        if attempt in active:
            keep.append({**item, "why": "download attempt still active"}); continue
        if digest not in verified:
            verified[digest] = None
            for ref in originals.get(digest, []):
                try:
                    ledger.verify_artifact(ref)   # re-reads the archived original and checks size + SHA-256
                    verified[digest] = ledger.one("SELECT path FROM artifacts WHERE artifact_id=?", (ref,))[0]; break
                except (Rejected, OSError):
                    continue
        if verified[digest]:
            delete.append({**item, "original": verified[digest]})
        else:
            keep.append({**item, "why": "no verified archived original with the same content"})
    return {"delete": delete, "keep": keep}


def summary(plan, applied):
    return {"applied": applied, "delete_files": len(plan["delete"]), "delete_bytes": sum(x["size"] for x in plan["delete"]),
            "keep_files": len(plan["keep"]), "keep": plan["keep"][:20]}


def apply_staging(paths, plan):
    # The log comes first (review 2026-12-05): a crash halfway through deleting still leaves the list of what was planned.
    paths.immutable("data/logs/staging/" + uid("S") + ".json", encoded({**summary(plan, True), "to_delete": plan["delete"], "recorded_at": now()}))
    for item in plan["delete"]:
        p = paths.inside(item["path"])
        if p.is_file():
            p.unlink()
        if p.parent.is_dir() and not any(p.parent.iterdir()):
            p.parent.rmdir()
    staging = paths.inside("data/staging")
    for folder in (staging.iterdir() if staging.is_dir() else ()):
        if folder.is_dir() and not any(folder.iterdir()):   # left by attempts that failed before writing a file
            folder.rmdir()
    return summary(plan, True)


def clean_staging(root, apply=False):
    """CLI entry: needs the project lock and an idle ledger (no run in progress)."""
    from .guard import Mutex
    from .ledger import Ledger
    mutex = Mutex(root)
    if not mutex.acquired:
        mutex.close()
        raise Rejected("project_mutex_busy")
    ledger = None
    try:
        ledger = Ledger(root)
        owner = ledger.one("SELECT normal_closed FROM ownership", required=False)
        if owner and not owner["normal_closed"]:
            raise Rejected("staging_cleanup_requires_idle_ledger")
        paths = Paths(root)
        plan = plan_staging(ledger, paths)
        return apply_staging(paths, plan) if apply else summary(plan, False)
    finally:
        if ledger: ledger.close()
        mutex.close()
