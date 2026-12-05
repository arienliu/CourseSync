"""Accept a deliberate change to config/sources.local.json (decision D29).

Every run compares the config's fingerprint with the accepted one and refuses if they differ, so a
config file can't silently change what a source is. This command is the deliberate way through:
settings may change; a source's *identity* may not, because that would re-label files already
collected. Dry run unless apply=True; every accepted change is logged with both fingerprints.
"""
import os
from contextlib import contextmanager
from types import SimpleNamespace
from .common import Paths, Rejected, encoded, parse, sha, now, uid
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


def place(source):
    """What a source collects from: one school page, one Drive folder, one course's teachers' mail."""
    kind = source.get("kind")
    if kind == "polito_course":
        return ("school page", source.get("course_code"), str(source.get("teaching_assignment_id")), source.get("academic_year"))
    if kind == "google_drive_folder":
        return ("Drive folder", source.get("folder_id"))
    if kind == "polito_mail":
        return ("e-mail of course", source.get("course_id"))
    return None


def duplicates(new, known=()):
    """Review 2026-12-04: a new source (one whose source_id is not in `known`) that collects from the same place as
    another source would download everything twice under two names. Returns the refusal lines."""
    seen, out = {}, []
    for s in new["sources"]:
        key = place(s)
        if key is None:
            continue
        other = seen.setdefault(key, s["source_id"])
        if other != s["source_id"] and not (other in known and s["source_id"] in known):
            out.append(f"{s['source_id']}: the same {key[0]} as {other} ({', '.join(map(str, key[1:]))})")
    return out


def plan_config(ledger, relative, raw=None):
    """What accepting the file `relative` would change; `raw` plans bytes not written yet (change_config)."""
    raw = ledger.paths.input(relative).read_bytes() if raw is None else raw
    new = parse(raw)
    ledger.check_config_shape(new)
    revision, old = accepted_config(ledger)
    plan = {"config": relative, "old_revision": revision, "new_revision": sha(raw), "changed": sha(raw) != revision,
            "refused": [], "settings_changed": [], "sources_added": [], "courses_added": []}
    old_sources = {s["source_id"]: s for s in old["sources"]}
    new_sources = {s["source_id"]: s for s in new["sources"]}
    if len(new_sources) != len(new["sources"]):
        plan["refused"].append("duplicate source_id")
    plan["refused"] += duplicates(new, old_sources)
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
        else:   # wiki folder, prefix, hints, teaching_unit: shown like a source's settings (review 2026-12-04)
            plan["settings_changed"] += [f"course {c['course_id']}.{k}" for k in sorted(set(before) | set(c)) if before.get(k) != c.get(k)]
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


def kept_name(relative, stamp):
    """config/sources.local.json -> config/sources.old-20261204T091500.local.json (still ignored by Git)."""
    return relative[:-len(".local.json")] + f".old-{stamp}.local.json" if relative.endswith(".local.json") \
        else relative + f".old-{stamp}"


def keep_and_write(paths, relative, new_bytes):
    """Keep the current file as a NEW file next to it, then put `new_bytes` in its place in one step.
    Returns (the kept file's name, a function that puts the old bytes back)."""
    target = paths.inside(relative)
    old = target.read_bytes()
    stamp = now().replace("-", "").replace(":", "")[:15]
    for n in range(1, 100):
        kept = kept_name(relative, stamp + ("" if n == 1 else f"-{n}"))
        try:
            with paths.inside(kept).open("xb") as stream:   # never replaces a file
                stream.write(old); stream.flush(); os.fsync(stream.fileno())   # on disk before the new file replaces it
            break
        except FileExistsError:
            continue
    else:
        raise Rejected("no_free_file_name")

    def put(data):
        part = paths.inside(relative + ".part")
        with part.open("wb") as stream:
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        part.replace(target)   # atomic on the same disk: the file is always either the old or the new one
    put(new_bytes)
    return kept, lambda: put(old)


@contextmanager
def idle_ledger(root):
    """The ledger under the project lock, with no run in progress (needed to change the config or the teacher list).
    Yields None before the first run, when there is no ledger yet (the config is then not recorded anywhere)."""
    from .runs import active_run
    mutex = Mutex(root)
    if not mutex.acquired:
        mutex.close()
        raise Rejected("project_mutex_busy")
    ledger = None
    try:
        if active_run(Paths(root)):
            raise Rejected("config_update_requires_idle_ledger")
        if not Paths(root).inside("data/state.sqlite3").exists():
            yield None
            return
        ledger = Ledger(root)
        owner = ledger.one("SELECT normal_closed FROM ownership", required=False)
        if owner and not owner["normal_closed"]:
            raise Rejected("config_update_requires_idle_ledger")
        yield ledger
    finally:
        if ledger: ledger.close()
        mutex.close()


def unrecorded_change(paths, relative, new_bytes, based_on, apply):
    """Before the first run nothing has recorded the config, so there is nothing to accept: the new file is checked
    like every run checks it and written (the old one kept); the first run records it."""
    old = paths.input(relative).read_bytes()
    if sha(old) != based_on:
        raise Rejected("config_changed_meanwhile")
    Ledger.check_config_shape(SimpleNamespace(paths=paths), parse(new_bytes))
    twice = duplicates(parse(new_bytes), {s["source_id"] for s in parse(old)["sources"]})
    if twice:
        raise Rejected("source_already_listed", "; ".join(twice))
    out = {"config": relative, "recorded_by_a_run": False, "changed": new_bytes != old, "applied": False}
    if apply and out["changed"]:
        out["old_file_kept_as"], _ = keep_and_write(paths, relative, new_bytes)
        out["applied"] = True
    return out


def change_config(ledger, relative, new_bytes, based_on, apply=False, paths=None):
    """Plan, and with `apply` make, a change to the config file that the program itself writes (course-retire,
    --accept-proposal); the caller holds `idle_ledger`. `based_on` is the fingerprint of the bytes the change was made
    from: the file must still be exactly that, and be the accepted config. The old file is kept next to it, the new one
    is written and accepted like `config-update --apply`. If accepting fails before the ledger changed, the old bytes
    go back; if the ledger already took the new config, the new file stays, so the two always agree.
    `ledger` None (or a ledger no run has registered a config in): see unrecorded_change; `paths` is then needed."""
    if ledger is None or not ledger.db.execute("SELECT 1 FROM sources LIMIT 1").fetchone():
        return unrecorded_change(paths or ledger.paths, relative, new_bytes, based_on, apply)
    revision, accepted = accepted_config(ledger)
    current = sha(ledger.paths.input(relative).read_bytes())
    if current != revision:
        raise Rejected("config_has_unaccepted_changes")   # accept or undo the hand edit first (config-update)
    if current != based_on:
        raise Rejected("config_changed_meanwhile")         # someone changed it since it was read: run the command again
    twice = duplicates(parse(new_bytes), {s["source_id"] for s in accepted["sources"]})
    if twice:
        raise Rejected("source_already_listed", "; ".join(twice))   # the command added a page, folder or mail already there
    plan = plan_config(ledger, relative, new_bytes)
    if plan["refused"]:
        raise Rejected("config_identity_change_refused", "; ".join(plan["refused"]))
    if not apply or not plan["changed"]:
        return {**plan, "applied": False}
    kept, undo = keep_and_write(ledger.paths, relative, new_bytes)
    try:
        result = apply_config(ledger, plan)
    except BaseException as error:
        if accepted_config(ledger)[0] == plan["new_revision"]:
            raise   # the ledger took the new config (only the log failed): the new file must stay
        try:
            undo()
        except OSError as restore:
            # The file has the new bytes, the ledger the old ones: `config-update --apply` accepts the file as it is,
            # or the kept old file can be copied back.
            raise Rejected("config_file_not_restored", f"{type(restore).__name__}; old file kept as {kept}") from error
        raise
    return {**plan, **result, "old_file_kept_as": kept}


def config_update(root, relative, apply=False):
    """CLI entry: needs the project lock and an idle ledger (no run in progress)."""
    mutex = Mutex(root)
    if not mutex.acquired:
        mutex.close()
        raise Rejected("project_mutex_busy")
    ledger = None
    # Review 2026-12-05: before the first run there is nothing to accept; the first run records the config as it is.
    first = {"recorded_by_a_run": False, "applied": False,
             "note": "No run has recorded a course list yet: the first run takes it as it is, so nothing needs accepting"}
    try:
        try:
            ledger = Ledger(root)
        except Rejected as e:
            if e.code != "ledger_not_initialized":
                raise
            originals = Paths(root).inside("data/originals")
            if originals.is_dir() and any(originals.iterdir()):
                raise Rejected("ledger_missing_with_existing_data") from None
            return first
        owner = ledger.one("SELECT normal_closed FROM ownership", required=False)
        if owner and not owner["normal_closed"]:
            raise Rejected("config_update_requires_idle_ledger")
        if ledger.one("SELECT 1 FROM sources LIMIT 1", required=False) is None:
            return first
        plan = plan_config(ledger, relative)
        result = apply_config(ledger, plan) if apply else {"applied": False}
        return {**plan, **result}
    finally:
        if ledger: ledger.close()
        mutex.close()
