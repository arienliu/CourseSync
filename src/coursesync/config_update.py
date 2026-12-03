"""Accept a deliberate change to config/sources.local.json (decision D29).

Every run compares the config's fingerprint with the accepted one and refuses if they differ, so a
config file can't silently change what a source is. This command is the deliberate way through:
settings may change; a source's *identity* may not, because that would re-label files already
collected. Dry run unless apply=True; every accepted change is logged with both fingerprints.
"""
from .common import Rejected, encoded, parse, sha, now, uid
from .guard import Mutex
from .ledger import Ledger

# What a source *is*. Changing any of these would re-home files already collected: add a new source instead.
IDENTITY = ("kind", "course_id", "folder_id", "course_code", "teaching_assignment_id", "academic_year", "mailbox")


def accepted_config(ledger):
    revisions = {r[0] for r in ledger.db.execute("SELECT DISTINCT configuration_revision FROM sources")}
    if len(revisions) != 1:
        raise Rejected("mixed_configuration_revisions")
    revision = revisions.pop()
    row = ledger.one("SELECT artifact_id FROM artifacts WHERE path=?", ("data/config/" + revision + ".json",))
    return revision, parse(ledger.verify_artifact(row[0]))


def plan_config(ledger, relative):
    raw = ledger.paths.input(relative).read_bytes()
    new = parse(raw)
    ledger.check_config_shape(new)
    revision, old = accepted_config(ledger)
    plan = {"config": relative, "old_revision": revision, "new_revision": sha(raw), "changed": sha(raw) != revision,
            "refused": [], "settings_changed": [], "sources_added": [], "courses_added": []}
    old_sources = {s["source_id"]: s for s in old["sources"]}
    new_sources = {s["source_id"]: s for s in new["sources"]}
    if len(new_sources) != len(new["sources"]):
        plan["refused"].append("duplicate source_id")
    for sid, before in old_sources.items():
        after = new_sources.get(sid)
        if after is None:
            plan["refused"].append(f"{sid}: source removed (sources can't be removed; files are linked to them)")
            continue
        for key in IDENTITY:
            if before.get(key) != after.get(key):
                plan["refused"].append(f"{sid}: identity field '{key}' changed ({before.get(key)!r} -> {after.get(key)!r})")
        for key in sorted(set(before) | set(after)):
            if key not in IDENTITY and before.get(key) != after.get(key):
                plan["settings_changed"].append(f"{sid}.{key}")
    plan["sources_added"] = sorted(set(new_sources) - set(old_sources))
    old_courses = {c["course_id"]: c for c in old["courses"]}
    for c in new["courses"]:
        before = old_courses.get(c["course_id"])
        if before is None:
            plan["courses_added"].append(c["course_id"])
        elif before.get("parent_course_id") != c.get("parent_course_id") or before["course_name"] != c["course_name"]:
            plan["refused"].append(f"course {c['course_id']}: name or parent changed")
    for cid in set(old_courses) - {c["course_id"] for c in new["courses"]}:
        plan["refused"].append(f"course {cid}: removed")
    for key in sorted(set(old) | set(new)):
        if key not in ("sources", "courses") and old.get(key) != new.get(key):
            plan["settings_changed"].append(key)
    return plan


def apply_config(ledger, plan):
    if plan["refused"]:
        raise Rejected("config_identity_change_refused", "; ".join(plan["refused"]))
    if not plan["changed"]:
        return {"applied": False, "reason": "unchanged"}
    try:
        ledger.db.execute("BEGIN IMMEDIATE")
        ledger.db.execute("UPDATE sources SET configuration_revision=? WHERE configuration_revision=?", (plan["new_revision"], plan["old_revision"]))
        snapshot = ledger.import_config(plan["config"])  # the normal path: registers new sources/courses, saves the snapshot
        ledger.db.commit()
    except BaseException:
        ledger.db.rollback(); raise
    ledger.paths.immutable("data/logs/config/" + uid("C") + ".json", encoded({**plan, "snapshot": snapshot, "recorded_at": now()}))
    return {"applied": True, **snapshot}


def config_update(root, relative, apply=False):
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
            raise Rejected("config_update_requires_idle_ledger")
        plan = plan_config(ledger, relative)
        result = apply_config(ledger, plan) if apply else {"applied": False}
        return {**plan, **result}
    finally:
        if ledger: ledger.close()
        mutex.close()
