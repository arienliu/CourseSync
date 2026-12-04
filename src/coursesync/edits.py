"""No hand-editing (M11, D76): the setup steps that used to mean editing JSON, as commands that check what they write.

`drive-add` adds a public Google Drive folder (a studio's) with its hand-in folders blocked, so other students' uploads
are never collected. `teacher-add` and `teacher-remove` change the teacher list (config/mail.local.json), whose mail
`mail-check` keeps. `course-add` adds a course page school-setup missed (confirmed by the first school-check), and `source-remove`
removes sources before the first run only (M11 step 4). All are dry runs unless `apply`; with it the old file is kept next to the new one, under the
project lock and with no run in progress (config_update.idle_ledger). Removing a teacher only stops future mail from
being kept: mail already saved stays.
"""
import copy
import os
import re
from datetime import date
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from .common import Paths, Rejected, parse, sha
from .config_update import change_config, idle_ledger, keep_and_write
from .mail import letters
from .retired import stopped_on
from .semester import CONFIG, MAIL_CONFIG, STOPPED_NOTE, encode, keep_mail_stopped

DRIVE_ID = re.compile(r"[A-Za-z0-9_-]{10,100}")
MAIL_TEMPLATE = "config/mail.example.json"


def folder_id(link):
    """The folder ID from a Drive link (…/drive/folders/<ID>, …/drive/u/0/folders/<ID>, open?id=<ID>) or a bare ID."""
    link = link.strip()
    if DRIVE_ID.fullmatch(link):
        return link
    parts = urlsplit(link)
    if parts.scheme != "https" or parts.hostname != "drive.google.com":
        raise Rejected("not_a_drive_folder_link")
    path = [p for p in parts.path.split("/") if p]
    query = parse_qs(parts.query)
    if "resourcekey" in query:
        raise Rejected("drive_folder_needs_a_resource_key")   # an older shared link: CourseSync can't list it yet
    if "folders" in path[:-1]:
        candidates = [path[path.index("folders") + 1]]
    elif path in (["open"], ["embeddedfolderview"]):
        candidates = query.get("id", [])
    else:
        candidates = []   # a file link (/file/d/…, /uc?id=…) is not a folder
    if len(candidates) != 1 or not DRIVE_ID.fullmatch(candidates[0]):
        raise Rejected("not_a_drive_folder_link")
    return candidates[0]


def drive_add(root, link, course, hand_in=(), no_hand_in=False, apply=False, config=CONFIG):
    """CLI entry."""
    hand_in = [h.strip() for h in hand_in]   # only the ends: the name must match the folder's real name exactly
    if bool(hand_in) == bool(no_hand_in):
        raise Rejected("say_the_hand_in_folders")   # name them, or say --no-hand-in: never "nothing blocked" by default
    if any(not h or "/" in h for h in hand_in) or len(set(hand_in)) != len(hand_in):
        raise Rejected("blocked_folders_invalid")
    fid = folder_id(link)
    raw = Paths(root).input(config).read_bytes()
    cfg = parse(raw)
    courses = {c["course_id"]: c for c in cfg["courses"]}
    if course not in courses:
        raise Rejected("unknown_course")
    drives = [s for s in cfg["sources"] if s["kind"] == "google_drive_folder"]
    if any(s.get("folder_id") == fid for s in drives):
        raise Rejected("drive_folder_already_added")
    if any(s["course_id"] == course for s in drives):
        raise Rejected("course_already_has_a_drive_folder")   # its files would share one library folder
    taken, sid, n = {s["source_id"] for s in cfg["sources"]}, f"drive_{course}", 1
    while sid in taken:
        n += 1; sid = f"drive_{course}_{n}"
    source = {"source_id": sid, "kind": "google_drive_folder", "enabled": False, "course_id": course,
              "course_name": courses[course]["course_name"], "academic_year": None, "folder_id": fid,
              "folder_url": f"https://drive.google.com/drive/folders/{fid}",
              "blocked_folders": [{"name": h, "must_exist": True} for h in hand_in],
              "course_mapping_status": "added_by_drive_add"}
    cfg["sources"].append(source)
    out = {"source_id": sid, "folder_id": fid, "course": course, "hand_in_folders_blocked": hand_in,
           "next": "drive-check --source " + sid + " (the first check lists the folder; new folders are held for you)"}
    with idle_ledger(root) as ledger:
        return {**out, **change_config(ledger, config, encode(cfg), sha(raw), apply, Paths(root))}


def teacher_key(t):
    return letters(t.get("first", "")), letters(t.get("last", "")), t.get("course_id")


def change_teachers(root, first, last, course, remove, apply, config, mail_config, basis):
    paths = Paths(root)
    first, last = " ".join((first or "").split()), " ".join((last or "").split())
    if len(letters(first)) < 2 or len(letters(last)) < 2:
        raise Rejected("invalid_mail_teacher")   # as mail-check requires: a first and a last name of 2+ letters each
    raw = paths.input(config).read_bytes()
    cfg = parse(raw)
    if not remove and course not in {c["course_id"] for c in cfg["courses"]}:
        raise Rejected("unknown_course")   # removing is allowed for a course source-remove took away
    with idle_ledger(root) as ledger:
        exists = paths.inside(mail_config).is_file()
        if exists:
            mail = parse(paths.input(mail_config).read_bytes())
        elif remove:
            raise Rejected("teacher_not_found")
        else:   # the first teacher: the list starts from the example, collecting from today
            mail = {k: v for k, v in copy.deepcopy(parse(paths.input(MAIL_TEMPLATE).read_bytes())).items() if k != "catch_up"}
            mail.update(collect_from=date.today().isoformat(), teachers=[])
        entry = {"first": first, "last": last, "course_id": course}
        matches = [t for t in mail["teachers"] if teacher_key(t) == teacher_key(entry)]
        if remove:
            if not matches:
                raise Rejected("teacher_not_found")
            mail["teachers"] = [t for t in mail["teachers"] if teacher_key(t) != teacher_key(entry)]
            if not mail["teachers"]:
                raise Rejected("teacher_list_would_be_empty")   # mail-check needs at least one teacher
            changed = matches
        else:
            if matches:
                return {"teacher": entry, "action": "add", "applied": False, "reason": "already_on_the_list"}
            changed = [{**entry, "basis": basis}]
            mail["teachers"].append(changed[0])
        out = {"teacher": entry, "action": "remove" if remove else "add", "entries": changed, "applied": False,
               "teachers_after": len(mail["teachers"])}
        if remove:
            out["note"] = "only future mail from them stops being kept; mail already saved stays"
        elif any(s["kind"] == "polito_mail" and s["course_id"] == course and stopped_on(s) for s in cfg["sources"]):
            out["note"] = STOPPED_NOTE   # D81: the teacher is listed, but this course's mail is not collected
        # A teacher's mail is kept only for a course with a mail source (mail.scan_inbox): add one if it has none.
        if not remove and not any(s["kind"] == "polito_mail" and s["course_id"] == course for s in cfg["sources"]):
            before = [dict(s) for s in cfg["sources"]]
            taken, sid, n = {s["source_id"] for s in cfg["sources"]}, f"mail_{course}", 1
            while sid in taken:
                n += 1; sid = f"mail_{course}_{n}"
            cfg["sources"].append({"source_id": sid, "kind": "polito_mail", "enabled": False, "course_id": course,
                                   "mailbox": "mail.studenti.polito.it", "teacher_list": mail_config,
                                   "note": "Teachers' mail for this course from the PoliTo student inbox, read-only (D56)"})
            out["mail_source_added"] = sid
            if keep_mail_stopped(before, cfg):
                out.update(mail_added_stopped=[sid], note=STOPPED_NOTE)
            out["config"] = change_config(ledger, config, encode(cfg), sha(raw), apply, paths)   # checked first, then written
        if apply:
            try:
                if exists:
                    out["old_file_kept_as"], _ = keep_and_write(paths, mail_config, encode(mail))
                else:
                    new_file(paths, mail_config, encode(mail))
            except OSError as error:
                if out.get("config", {}).get("applied"):   # half of it went through: running it again finishes it
                    raise Rejected("config_added_but_teacher_list_not_written", type(error).__name__) from error
                raise
            out["applied"] = True
        return out


def new_file(paths, relative, data):
    """Write a file that must not exist yet: whole (written and flushed first), and never over an existing one."""
    part, target = paths.inside(relative + ".part"), paths.inside(relative)
    with part.open("wb") as stream:
        stream.write(data); stream.flush(); os.fsync(stream.fileno())
    try:
        part.rename(target)   # Windows refuses if the target exists
    except FileExistsError:
        part.unlink(missing_ok=True); raise


def course_add(root, code, page, name, year=None, apply=False, config=CONFIG, mail_config=MAIL_CONFIG):
    """CLI entry: a course page school-setup missed (or every page, when school-setup can't read the portal). Built like
    school-setup builds a page it found, but not confirmed: the first school-check opens it and stops before any
    download unless the page shows this code and number (source_identity_mismatch)."""
    from .ledger import Ledger
    from urllib.parse import urlencode
    from .school import PORTAL
    from .school_setup import CODE, TEMPLATE, YEAR, propose, unique
    code, page, name = (code or "").strip(), str(page or "").strip(), " ".join((name or "").split())
    if not CODE.fullmatch(code):
        raise Rejected("invalid_course_code")        # like 01ABCDE: the code on the course page
    if not (page.isdecimal() and len(page) <= 12):
        raise Rejected("invalid_course_page_number")   # the number after to_inc= (GETTING_STARTED §3)
    if not 2 <= len(name) <= 80:
        raise Rejected("invalid_course_name")
    paths = Paths(root)
    with idle_ledger(root) as ledger:
        exists = paths.inside(config).is_file()
        if not exists and ledger is not None:
            raise Rejected("config_missing")   # a ledger without its config: restore the config first
        raw = paths.input(config).read_bytes() if exists else None
        existing = parse(raw) if exists else None
        pages = [s for s in (existing or {"sources": []})["sources"] if s.get("kind") == "polito_course"]
        if any(s.get("course_code") == code and str(s.get("teaching_assignment_id")) == page for s in pages):
            raise Rejected("course_page_already_added")
        # The default year: the newest one a page that is not retired has (after a new semester, not last year's).
        years = [s["academic_year"] for s in pages if s.get("academic_year") and not s.get("retired")]
        year = (year or "").strip() or max(years, default="")
        if not YEAR.fullmatch(year):
            raise Rejected("say_the_academic_year")   # like 2026/27
        parents = {c["course_id"]: c.get("parent_course_id") for c in (existing or {"courses": []})["courses"]}
        same = sorted({s["course_id"] for s in pages if s.get("course_code") == code and parents.get(s["course_id"]) is None})
        if same:
            # Another page of a course already on the list as one course (not made of modules): it joins that course,
            # instead of school-setup's module layout, which would put a new parent course beside the existing one.
            cfg = copy.deepcopy(existing)
            sid = unique(f"polito_{same[0]}_{year.replace('/', '_')}", {s["source_id"] for s in cfg["sources"]})
            cfg["sources"].append({"source_id": sid, "kind": "polito_course", "enabled": False, "course_id": same[0],
                "course_code": code, "course_name": name, "academic_year": year,
                "course_entry_url": PORTAL + "sviluppo.chiama_materia?" + urlencode({"incarico": page}),
                "teaching_assignment_id": page, "sections": ["news", "material"]})
            added, stopped = [{"course_id": same[0], "source_id": sid}], []   # a second page: no new mail source
        else:
            found = [{"code": code, "number": page, "year": year, "heading_name": name, "listed_name": name, "letters": None,
                      "teachers": [], "has_modules": False, "teaching_period": None}]
            template = parse(paths.input(TEMPLATE).read_bytes()) if existing is None else None   # only for a new config
            before = [dict(s) for s in (existing or {"sources": []})["sources"]]
            cfg, added, _ = propose(found, existing, template, with_mail=paths.inside(mail_config).is_file())
            stopped = keep_mail_stopped(before, cfg)
        for s in cfg["sources"]:
            if s["source_id"] == added[0]["source_id"]:
                s["course_mapping_status"] = "added_by_course_add"   # not confirmed yet: the first school-check does it
        if existing is None:
            cfg["configuration_status"] = "written_by_course_add"
        out = {"course_id": added[0]["course_id"], "source_id": added[0]["source_id"], "code": code, "page": page,
               "academic_year": year, "sources_added": [s["source_id"] for s in cfg["sources"]
                                                        if s["source_id"] not in {x["source_id"] for x in (existing or {"sources": []})["sources"]}],
               "next": "the first school-check confirms the page shows this code and number; add its teachers with teacher-add",
               **({"mail_added_stopped": stopped, "mail_note": STOPPED_NOTE} if stopped else {})}
        if existing is not None:
            return {**out, **change_config(ledger, config, encode(cfg), sha(raw), apply, paths)}
        Ledger.check_config_shape(SimpleNamespace(paths=paths), cfg)   # checked like every run checks it
        out.update(config=config, recorded_by_a_run=False, changed=True, applied=False)
        if apply:
            new_file(paths, config, encode(cfg)); out["applied"] = True
        return out


def source_remove(root, sources=(), all_mail=False, apply=False, config=CONFIG, mail_config=MAIL_CONFIG):
    """CLI entry: remove sources, only before the first run records the config (after it a source is never removed;
    course-retire checks a finished course's pages once a week instead). A course left with no source goes too."""
    paths = Paths(root)
    with idle_ledger(root) as ledger:
        if ledger is not None and ledger.db.execute("SELECT 1 FROM sources LIMIT 1").fetchone():
            raise Rejected("sources_cannot_be_removed_after_the_first_run")
        raw = paths.input(config).read_bytes()
        cfg = parse(raw)
        ids = {s.strip() for s in sources}
        if all_mail:
            ids |= {s["source_id"] for s in cfg["sources"] if s["kind"] == "polito_mail"}
        if not ids:
            raise Rejected("say_which_sources")
        unknown = sorted(ids - {s["source_id"] for s in cfg["sources"]})
        if unknown:
            raise Rejected("unknown_source", ", ".join(unknown))
        cfg["sources"] = [s for s in cfg["sources"] if s["source_id"] not in ids]
        used = {s["course_id"] for s in cfg["sources"]}
        parents = {c.get("parent_course_id") for c in cfg["courses"] if c["course_id"] in used}
        gone = [c["course_id"] for c in cfg["courses"] if c["course_id"] not in used | parents]
        cfg["courses"] = [c for c in cfg["courses"] if c["course_id"] not in gone]
        out = {"sources_removed": sorted(ids), "courses_removed": gone}
        if gone and paths.inside(mail_config).is_file():   # their teachers stay listed: mail-check files mail by first entry
            left = [f"{t['first']} {t['last']} ({t['course_id']})" for t in parse(paths.input(mail_config).read_bytes())["teachers"]
                    if t.get("course_id") in gone]
            if left:
                out["teachers_of_removed_courses"] = left
                out["next"] = "remove each of them with teacher-remove --first … --last … --course …"
        return {**out, **change_config(ledger, config, encode(cfg), sha(raw), apply, paths)}


def teacher_add(root, first, last, course, apply=False, config=CONFIG, mail_config=MAIL_CONFIG,
                basis="added by the user with teacher-add"):
    """CLI entry."""
    return change_teachers(root, first, last, course, False, apply, config, mail_config, basis)


def teacher_remove(root, first, last, course, apply=False, config=CONFIG, mail_config=MAIL_CONFIG):
    """CLI entry."""
    return change_teachers(root, first, last, course, True, apply, config, mail_config, None)
