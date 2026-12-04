"""No hand-editing (M11, D76): the setup steps that used to mean editing JSON, as commands that check what they write.

`drive-add` adds a public Google Drive folder (a studio's) with its hand-in folders blocked, so other students' uploads
are never collected. `teacher-add` and `teacher-remove` change the teacher list (config/mail.local.json), whose mail
`mail-check` keeps. All three are dry runs unless `apply`; with it the old file is kept next to the new one, under the
project lock and with no run in progress (config_update.idle_ledger). Removing a teacher only stops future mail from
being kept: mail already saved stays.
"""
import copy
import os
import re
from datetime import date
from urllib.parse import parse_qs, urlsplit
from .common import Paths, Rejected, parse, sha
from .config_update import change_config, idle_ledger, keep_and_write
from .mail import letters
from .semester import CONFIG, MAIL_CONFIG, encode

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
    if course not in {c["course_id"] for c in cfg["courses"]}:
        raise Rejected("unknown_course")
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
        # A teacher's mail is kept only for a course with a mail source (mail.scan_inbox): add one if it has none.
        if not remove and not any(s["kind"] == "polito_mail" and s["course_id"] == course for s in cfg["sources"]):
            taken, sid, n = {s["source_id"] for s in cfg["sources"]}, f"mail_{course}", 1
            while sid in taken:
                n += 1; sid = f"mail_{course}_{n}"
            cfg["sources"].append({"source_id": sid, "kind": "polito_mail", "enabled": False, "course_id": course,
                                   "mailbox": "mail.studenti.polito.it", "teacher_list": mail_config,
                                   "note": "Teachers' mail for this course from the PoliTo student inbox, read-only (D56)"})
            out["mail_source_added"] = sid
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


def teacher_add(root, first, last, course, apply=False, config=CONFIG, mail_config=MAIL_CONFIG,
                basis="added by the user with teacher-add"):
    """CLI entry."""
    return change_teachers(root, first, last, course, False, apply, config, mail_config, basis)


def teacher_remove(root, first, last, course, apply=False, config=CONFIG, mail_config=MAIL_CONFIG):
    """CLI entry."""
    return change_teachers(root, first, last, course, True, apply, config, mail_config, None)
