"""A new semester (M10 step 2, D73): the user's two wishes as two commands, so nobody edits JSON by hand.

`course-retire --course <id>` marks a finished course's school pages and Drive folders as retired (checked once a week,
retired.py); `--undo` makes them active again. A course with modules (like a studio) retires all its modules.

`mail-stop` (D81) stops collecting teachers' mail: every mail source, or one course's with `--course`, gets the
setting `stopped` (retired.py) and is no longer checked; the mail already saved stays. `--undo` resumes it. Before the
first run, `source-remove --all-mail` is the cleaner way (no mail source at all); after it, sources can't be removed.

`config-update --accept-proposal` adds what `school-setup` found: the courses and sources in its proposed config that
the config does not have yet, and the teachers in its proposed teacher list that the list does not have yet. It only
adds: nothing in the config is removed or changed, so a retirement or a setting made after the proposal stays.

Both are dry runs unless `--apply`. With `--apply` the old file is kept next to the new one (config_update.change_config);
the config change is accepted exactly like `config-update --apply`. Proposal files are left as they are.
"""
import json
import re
from datetime import date
from pathlib import Path
from .common import Paths, Rejected, parse, sha
from .config_update import change_config, idle_ledger, keep_and_write, place
from .mail import letters
from .retired import retired_on, stopped_on

CONFIG = "config/sources.local.json"
MAIL_CONFIG = "config/mail.local.json"
RETIRABLE = ("polito_course", "google_drive_folder")


def encode(cfg):
    return (json.dumps(cfg, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def course_retire(root, course, undo=False, day=None, apply=False, config=CONFIG):
    """CLI entry."""
    raw = Paths(root).input(config).read_bytes()
    cfg = parse(raw)
    if course not in {c["course_id"] for c in cfg["courses"]}:
        raise Rejected("unknown_course")
    family = {course} | {c["course_id"] for c in cfg["courses"] if c.get("parent_course_id") == course}
    targets = [s for s in cfg["sources"] if s["course_id"] in family and s["kind"] in RETIRABLE]
    if not targets:
        raise Rejected("course_has_no_school_or_drive_source")
    day = retired_on({"retired": day or date.today().isoformat()}).isoformat()   # well-formed, written as YYYY-MM-DD
    changed = []
    for s in targets:
        if undo and "retired" in s:
            del s["retired"]; changed.append(s["source_id"])
        elif not undo and not (s.get("retired") and retired_on(s) <= date.fromisoformat(day)):
            s["retired"] = day; changed.append(s["source_id"])   # an earlier (or the same) retirement day is kept
    out = {"course": course, "action": "undo" if undo else "retire", "day": None if undo else day,
           "sources_changed": changed, "mail_stays_active": [s["source_id"] for s in cfg["sources"]
                                                             if s["course_id"] in family and s["kind"] == "polito_mail"]}
    if not changed:
        return {**out, "applied": False, "reason": "nothing_to_change"}
    with idle_ledger(root) as ledger:
        return {**out, **change_config(ledger, config, encode(cfg), sha(raw), apply, Paths(root))}


def mail_stop(root, course=None, undo=False, day=None, apply=False, config=CONFIG):
    """CLI entry: stop (or with undo, resume) collecting teachers' mail, for every course or one course and its modules."""
    raw = Paths(root).input(config).read_bytes()
    cfg = parse(raw)
    if course is not None and course not in {c["course_id"] for c in cfg["courses"]}:
        raise Rejected("unknown_course")
    family = None if course is None else {course} | {c["course_id"] for c in cfg["courses"] if c.get("parent_course_id") == course}
    targets = [s for s in cfg["sources"] if s["kind"] == "polito_mail" and (family is None or s["course_id"] in family)]
    if not targets:
        raise Rejected("no_mail_source")
    day = stopped_on({"kind": "polito_mail", "stopped": day or date.today().isoformat()}).isoformat()   # well-formed
    changed = []
    for s in targets:
        if undo and "stopped" in s:
            del s["stopped"]; changed.append(s["source_id"])
        elif not undo and not (s.get("stopped") and stopped_on(s) <= date.fromisoformat(day)):
            s["stopped"] = day; changed.append(s["source_id"])   # an earlier (or the same) stop day is kept
    out = {"course": course or "all", "action": "undo" if undo else "stop", "day": None if undo else day,
           "sources_changed": changed, "mail_already_saved_stays": True}
    if not changed:
        return {**out, "applied": False, "reason": "nothing_to_change"}
    with idle_ledger(root) as ledger:
        return {**out, **change_config(ledger, config, encode(cfg), sha(raw), apply, Paths(root))}


def keep_mail_stopped(before, cfg):
    """D81: when the user stopped every mail source, a mail source added later (school-setup's next proposal, course-add,
    teacher-add) starts stopped too, from the latest stop day: "stop collecting e-mail" also covers courses added later.
    `before` is the config's sources before the change. Returns the source_ids it stopped."""
    days = [s.get("stopped") for s in before if s["kind"] == "polito_mail"]
    if not days or not all(days):
        return []
    known, day, stopped = {s["source_id"] for s in before}, max(days), []
    for s in cfg["sources"]:
        if s["kind"] == "polito_mail" and s["source_id"] not in known and "stopped" not in s:
            s["stopped"] = day; stopped.append(s["source_id"])
    return stopped


STOPPED_NOTE = "e-mail is stopped (mail-stop); mail-stop --course <id> --undo collects a course's mail again"


def latest(paths, proposed):
    """The newest proposal school-setup wrote: config/x.proposed.local.json, -2, -3 … (school_setup.names). Newest by
    time written, then by number (school-setup reuses a free name, so the highest number is not always the newest)."""
    folder = paths.inside(proposed).parent
    stem = re.escape(proposed.rsplit("/", 1)[-1][:-len(".local.json")])
    found = []
    for f in folder.glob("*.local.json"):
        m = re.fullmatch(stem + r"(?:-(\d+))?\.local\.json", f.name)
        if m:
            found.append((f.stat().st_mtime_ns, int(m.group(1) or 1), proposed.rsplit("/", 1)[0] + "/" + f.name))
    return max(found)[2] if found else None


def name(t):
    return f"{t.get('first', '')} {t.get('last', '')} ({t.get('course_id')})"


def kept_versions(paths, relative):
    """The older copies keep_and_write kept of a config file (config/sources.old-<stamp>.local.json), parsed; unreadable ones skipped."""
    from .config_update import kept_name
    pattern = Path(kept_name(relative, "*")).name
    out = []
    for p in sorted(paths.inside(relative).parent.glob(pattern)):
        try:
            out.append(parse(p.read_bytes()))
        except (OSError, ValueError, Rejected):
            continue
    return out


def accept_proposal(root, apply=False, config=CONFIG, mail_config=MAIL_CONFIG):
    """CLI entry: add what school-setup's newest proposals have and the config and teacher list don't."""
    from .school_setup import MAIL_PROPOSED, PROPOSED
    paths = Paths(root)
    proposal, mail_proposal = latest(paths, PROPOSED), latest(paths, MAIL_PROPOSED)
    if proposal is None and mail_proposal is None:
        raise Rejected("no_proposal_found")   # run school-setup first
    out = {"proposal": proposal, "mail_proposal": mail_proposal, "courses_added": [], "sources_added": [],
           "teachers_added": [], "applied": False}
    with idle_ledger(root) as ledger:   # the config and the teacher list change under one lock, with no run going on
        raw = paths.input(config).read_bytes()
        cfg = parse(raw)
        if proposal:
            before = [dict(s) for s in cfg["sources"]]
            new = parse(paths.input(proposal).read_bytes())
            courses = {c["course_id"] for c in cfg["courses"]}
            sources = {s["source_id"] for s in cfg["sources"]}
            for c in new["courses"]:
                if c["course_id"] not in courses:
                    cfg["courses"].append(c); out["courses_added"].append(c["course_id"])
            current = {s["source_id"]: s for s in cfg["sources"]}
            # Review 2026-12-04: a proposal is a whole config. What the user took out since (source-remove, all e-mail)
            # must not come back with it: a source an older kept copy of the config had is not added again, and with
            # no e-mail source left (source-remove --all-mail) no e-mail source is added (teacher-add opts back in).
            # Review 2026-12-05: compared by the place a source collects from too, not only its ID: a proposal that names
            # the same page or folder with another ID neither brings a removed one back nor lists it twice.
            places = {place(s) for s in cfg["sources"]} - {None}
            kept = [s for old in kept_versions(paths, config) for s in old.get("sources", [])]
            removed = {s["source_id"] for s in kept} - sources
            removed_places = {place(s) for s in kept} - places - {None}
            no_mail = not any(s.get("kind") == "polito_mail" for s in cfg["sources"])
            for s in new["sources"]:
                if s["source_id"] not in sources:
                    if place(s) in places:
                        out.setdefault("already_listed", []).append(s["source_id"]); continue
                    if s["source_id"] in removed or place(s) in removed_places:
                        out.setdefault("removed_not_added_again", []).append(s["source_id"]); continue
                    if s.get("kind") == "polito_mail" and no_mail:
                        out.setdefault("mail_not_added", []).append(s["source_id"]); continue
                    cfg["sources"].append(s); out["sources_added"].append(s["source_id"])
                    continue
                # M10: the one setting a proposal may add to a page already in the config, when it has none yet.
                same = current[s["source_id"]]
                if s.get("teaching_period") and "teaching_period" not in same and same.get("kind") == "polito_course" \
                        and all(same.get(k) == s.get(k) for k in ("course_code", "teaching_assignment_id", "academic_year")):
                    same["teaching_period"] = s["teaching_period"]; out.setdefault("periods_added", []).append(s["source_id"])
            # A new course left with no source (its pages were skipped above) is not added either, as source-remove does.
            used = {s["course_id"] for s in cfg["sources"]}
            used |= {c["parent_course_id"] for c in cfg["courses"] if c["course_id"] in used}
            cfg["courses"] = [c for c in cfg["courses"] if c["course_id"] in courses or c["course_id"] in used]
            out["courses_added"] = [c for c in out["courses_added"] if c in used]
            stopped = keep_mail_stopped(before, cfg)
            if stopped:
                out.update(mail_added_stopped=stopped, mail_note=STOPPED_NOTE)
            if out["sources_added"] or out["courses_added"] or out.get("periods_added"):
                # Checks the whole new config and refuses any clash before anything is written, teachers included.
                plan = change_config(ledger, config, encode(cfg), sha(raw), apply, paths)
                out.update(applied=plan["applied"], plan=plan)

        if mail_proposal and paths.inside(mail_config).is_file():
            mail, new = parse(paths.input(mail_config).read_bytes()), parse(paths.input(mail_proposal).read_bytes())
            known = {c["course_id"] for c in cfg["courses"]}   # including the courses just added
            key = lambda t: (letters(t.get("first", "") + t.get("last", "")), t.get("course_id"))   # as school-setup compares
            have = {key(t) for t in mail["teachers"]}
            gone = {key(t) for old in kept_versions(paths, mail_config) for t in old.get("teachers", [])} - have   # teacher-remove
            for t in new.get("teachers", []):
                if key(t) in have:
                    continue
                if key(t) in gone:
                    out.setdefault("removed_not_added_again", []).append(name(t)); continue
                if t.get("course_id") not in known:   # a course the config doesn't have: its mail would match nothing
                    out.setdefault("teachers_skipped", []).append(name(t))
                    continue
                mail["teachers"].append(t); have.add(key(t)); out["teachers_added"].append(name(t))
            if out["teachers_added"] and apply:
                # The teacher list is not part of the ledger's config; it is read at each mail check (mail.teacher_list).
                try:
                    out["mail_old_file_kept_as"], _ = keep_and_write(paths, mail_config, encode(mail))
                except OSError as error:
                    if out["applied"]:   # say plainly that half of it went through; running it again adds the rest
                        raise Rejected("config_added_but_teacher_list_not_written", type(error).__name__) from error
                    raise
                out["applied"] = True
    if not (out["sources_added"] or out["courses_added"] or out["teachers_added"] or out.get("periods_added")):
        out["reason"] = "nothing_new"
    return out
