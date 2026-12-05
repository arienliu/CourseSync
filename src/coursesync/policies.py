"""Bring stored file policies (read / save_only) up to date with the current rules in storage.py.

A version's policy is decided when it is first downloaded and then reused for the same content.
When the rules change (POLICY_REVISION), older records keep the old answer until this command
revises them. Only the policy fields change; files are never touched. Dry run unless apply=True;
every change is written to an immutable log with the old values.
"""
from .common import Paths, Rejected, uid, now, encoded
from .guard import Mutex
from .ledger import Ledger
from .storage import POLICY_BASIS, POLICY_REVISION, policy_for


def plan_policies(ledger):
    rows = ledger.db.execute("""SELECT v.version_id, v.processing_policy, v.policy_revision, v.policy_basis, r.display_name,
        (SELECT count(*) FROM reading_records x WHERE x.version_id=v.version_id) AS readings
        FROM resource_versions v JOIN resources r ON r.resource_id=v.resource_id
        WHERE v.version_id NOT IN (SELECT version_id FROM purges) ORDER BY r.display_name, v.version_id""")
    changes = []
    for row in rows:
        wanted = policy_for(row["display_name"])
        if wanted != row["processing_policy"]:
            changes.append({"version_id": row["version_id"], "name": row["display_name"], "old_policy": row["processing_policy"],
                "new_policy": wanted, "old_revision": row["policy_revision"], "old_basis": row["policy_basis"], "readings": row["readings"]})
    return changes


def apply_policies(ledger, paths, changes):
    if any(c["readings"] for c in changes):
        raise Rejected("policy_change_after_reading_started")  # never silently drop or invent reading progress
    basis = POLICY_BASIS + "; revised " + now()[:10] + " by revise-policies"
    if changes:   # the old values are logged before they change (review 2026-12-05), so a crash never loses them
        paths.immutable("data/logs/policy/" + uid("P") + ".json", encoded({"revision": POLICY_REVISION, "changes": changes, "recorded_at": now()}))
    try:
        ledger.db.execute("BEGIN IMMEDIATE")
        for c in changes:
            updated = ledger.db.execute("UPDATE resource_versions SET processing_policy=?, policy_revision=?, policy_basis=? WHERE version_id=? AND processing_policy=?",
                (c["new_policy"], POLICY_REVISION, basis, c["version_id"], c["old_policy"])).rowcount
            if updated != 1:
                raise Rejected("policy_changed_concurrently", c["version_id"])
        ledger.db.commit()
    except BaseException:
        ledger.db.rollback(); raise


def summary(changes, applied):
    counts = {}
    for c in changes:
        key = c["old_policy"] + " -> " + c["new_policy"]
        counts[key] = counts.get(key, 0) + 1
    return {"applied": applied, "revision": POLICY_REVISION, "changes": len(changes), "by_direction": counts,
            "examples": sorted({c["name"] for c in changes})[:10]}


def revise_policies(root, apply=False):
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
            raise Rejected("revision_requires_idle_ledger")
        changes = plan_policies(ledger)
        if apply:
            apply_policies(ledger, Paths(root), changes)
        return summary(changes, apply)
    finally:
        if ledger: ledger.close()
        mutex.close()
