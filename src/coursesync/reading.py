"""The reading queue (M3 step 1, docs/WIKI.md §1.2, PRD R13 and R16).

Lists every readable file content (policy `read`, not purged, latest version of its file) that has no
complete, valid note yet, most important first, with the pages the next reader helper should read.
Read status comes only from the notes (D24). This module reads the ledger and the disk; it changes nothing.
"""
import re
import subprocess
import unicodedata
from pathlib import Path
from .common import Paths, Rejected
from . import courses, tools, wiki

# Material first seen on or after this day is "new" and goes before the backlog (R16).
BACKLOG_BEFORE = "2026-10-21"
FORMATS = {"pdf": "pdf", "png": "image", "jpg": "image", "jpeg": "image", "txt": "text", "md": "text", "csv": "text",
           "doc": "word", "docx": "word", "odt": "word", "rtf": "word", "ppt": "powerpoint", "pptx": "powerpoint",
           "odp": "powerpoint", "xls": "excel", "xlsx": "excel", "xlsm": "excel", "ods": "excel", "zip": "zip", "epub": "epub",
           "ai": "illustrator"}   # Illustrator: readable when PDF-compatible, through `prepare` (D63)
DIRECT = ("pdf", "image", "text")   # Claude opens these as they are; the others need `prepare`
READER_MAX = 100 * 1024**2   # a bigger PDF is too big for the reader: `prepare` makes a smaller copy (D63)
# Reading order (SOURCES.md §6): 1 assignments, exams and course rules · 2 lectures · 3 everything else · 4 reference books.
TIERS = {1: "assignment, exam or rules", 2: "lecture", 3: "other", 4: "reference"}
LOW = re.compile(r"scores|verbale|students")   # past exam results: personal data, read last before references
REFERENCE = re.compile(r"reference|readings|\bbooks?\b")
ASSIGNMENT = re.compile(r"exerci[sz]e|execise|assignment|practice ?\d|brief|instruction|guideline|guide|template|rules"
                        r"|syllabus|timetable|exam|booklet|practicalities|deadline|deliver|introduc")
LECTURE = re.compile(r"lecture|lesson|week|slides|(^|[^a-z])l\d")


def tier(folder, name):
    text = (folder + "/" + name).lower()
    if LOW.search(text): return 3
    if REFERENCE.search(text) or text.endswith(".epub"): return 4   # an e-book is a reference book (2026-11-05)
    if ASSIGNMENT.search(text): return 1
    if LECTURE.search(text): return 2
    return 3


def course_for(course_id, folder, name, table=None):
    """The wiki folder of a file (courses.py). A shared course's material goes to the part its names point to."""
    return (table or courses.DEFAULT).course_for(course_id, folder, name)


def file_format(name, media_type):
    if media_type == "application/pdf": return "pdf"   # also Google Docs/Slides exports, which have no extension
    return FORMATS.get(Path(name).suffix.lower().lstrip("."), "unsupported")


# D83: a file whose name says nothing (an e-mail attachment without ".pdf" or ".jpg", sent as "octet-stream") is
# recognised by its first bytes. Only these three: anything else stays "unsupported format".
SIGNATURES = ((b"%PDF-", "pdf"), (b"\xff\xd8\xff", "jpg"), (b"\x89PNG\r\n\x1a\n", "png"))


def sniff(path):
    """'pdf', 'jpg' or 'png' when the file starts with that format's signature, else None."""
    with open(path, "rb") as f:
        head = f.read(8)
    return next((kind for magic, kind in SIGNATURES if head.startswith(magic)), None)


def slug(name):
    stem = Path(name).stem if Path(name).suffix.lower().lstrip(".") in FORMATS else name
    text = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:50].strip("-") or "file"


def pdf_pages(path):
    """Exact page count with Poppler's pdfinfo (it only reads the file)."""
    try:
        out = subprocess.run([tools.require("pdfinfo"), str(path)], capture_output=True, text=True, errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Rejected("pdfinfo_failed", type(e).__name__) from None
    m = re.search(r"^Pages:\s+(\d+)\s*$", out.stdout, re.M)
    if out.returncode != 0 or not m or int(m.group(1)) < 1:
        raise Rejected("could_not_open_pdf", (out.stderr.strip().splitlines() or ["no page count"])[0][:120])
    return int(m.group(1))


def placements(db):
    """Where each resource was last seen: source kind, course and online folder path."""
    latest = {}
    for o in db.execute("""SELECT o.resource_id, o.kind, o.parent_remote_id, o.display_name, r.remote_resource_id, r.source_namespace
            FROM remote_observations o JOIN resources r ON r.resource_id=o.resource_id ORDER BY o.observed_at, o.observation_id"""):
        latest[o["resource_id"]] = dict(o)
    folders = {(o["source_namespace"], o["remote_resource_id"]): o for o in latest.values() if o["kind"] == "folder"}
    def path(o):
        parts, parent, seen = [], o["parent_remote_id"], set()
        while (o["source_namespace"], parent) in folders and parent not in seen:
            seen.add(parent); f = folders[(o["source_namespace"], parent)]
            parts.append(f["display_name"]); parent = f["parent_remote_id"]
        return "/".join(reversed(parts))
    return {rid: {"folder": path(o), "name": o["display_name"]} for rid, o in latest.items()}


def catalog(ledger, paths, pages=pdf_pages, prepared=None, old=False):
    """Every readable file content: sha256 -> what the queue and wiki-check need to know about it.

    With `old=True` the older versions of changed files are included too, marked `old` (D1, D61): their notes
    stay valid, but the queue never asks to read them.

    `prepared(paths, sha256, format)` (from prepare.py) returns the prepared form of a Word, PowerPoint,
    Excel or ZIP file, or None if it has not been prepared yet.
    """
    where = placements(ledger.db)
    table = courses.of(ledger.db)
    order = {c: i for i, c in enumerate(table.folders)}
    rows = ledger.db.execute("""SELECT v.content_sha256 AS sha256, v.media_type, v.recorded_at, r.resource_id, r.display_name,
            a.path, s.kind AS source_kind, s.course_id, r.latest_saved_version_id=v.version_id AS latest
        FROM resource_versions v JOIN resources r ON r.resource_id=v.resource_id
        JOIN artifacts a ON a.artifact_id=v.original_ref JOIN sources s ON s.namespace=r.source_namespace
        WHERE v.processing_policy='read' AND v.version_id NOT IN (SELECT version_id FROM purges)
            AND (r.latest_saved_version_id=v.version_id OR ?)""", (1 if old else 0,)).fetchall()
    contents = {}
    for row in rows:
        place = where.get(row["resource_id"], {"folder": "", "name": row["display_name"]})
        name = place["name"] or row["display_name"]
        here = {"course": course_for(row["course_id"], place["folder"], name, table), "tier": tier(place["folder"], name), "name": name,
                "source": {"google_drive_folder": "Drive", "polito_mail": "E-mail"}.get(row["source_kind"], "School") + " · " + "/".join(x for x in (place["folder"], name) if x)}
        fmt = file_format(name, row["media_type"])
        if fmt == "unsupported" and row["path"].lower().endswith(".xlsx"):
            fmt = "excel"   # a Google Sheets export is named "Budget" but stored as a checked .xlsx (review 2026-12-05)
        item = contents.setdefault(row["sha256"], {"sha256": row["sha256"], "format": fmt,
                                                   "original": row["path"], "first_seen": row["recorded_at"][:10], "places": [], "old": True})
        item["first_seen"] = min(item["first_seen"], row["recorded_at"][:10])
        item["old"] = item["old"] and not row["latest"]   # old only if no file has this content as its latest version
        item["places"].append(here)
    result = {}
    for digest, item in contents.items():
        item["places"].sort(key=lambda p: (p["tier"], order[p["course"]], p["source"]))
        best = item["places"][0]
        item.update(course=best["course"], tier=best["tier"], name=best["name"], source=best["source"],
                    open=item["original"], pages=None, problem=None, parent=None)
        if digest in result:   # a ZIP member seen earlier has the same bytes: old only if old in both (review 2026-12-05)
            item["old"] = item["old"] and result[digest].get("old", True)
        result[digest] = item
        fmt = item["format"]
        if fmt == "unsupported":
            try:
                if sniff(paths.inside(item["original"])):
                    fmt = item["format"] = "unnamed"   # read through `prepare`'s correctly named copy (D83)
            except OSError as e:   # missing or locked: this file's problem, never the whole command's
                item["problem"] = "could not open the original: " + type(e).__name__; continue
        try:
            if fmt == "pdf" and paths.inside(item["original"]).stat().st_size > READER_MAX:
                fmt = item["format"] = "large-pdf"
        except OSError as e:   # missing original (an old version too): this file's problem, never the whole command's
            item["problem"] = "could not open the original: " + type(e).__name__; continue
        if fmt == "unsupported":
            item["problem"] = "unsupported format"
        elif fmt == "pdf":
            try: item["pages"] = pages(paths.inside(item["original"]))
            except Rejected as e: item["problem"] = e.code + (": " + e.detail if e.detail else "")   # tool_missing: see split_tool_missing
        elif fmt in ("image", "text"):
            item["pages"] = 1
        else:
            form = prepared(paths, digest, fmt, pages) if prepared else None
            if form is None:
                item["problem"] = "needs prepare"
            elif form.get("problem"):
                item["problem"] = form["problem"]
            elif fmt == "zip":
                item["members"] = []
                for m in form["members"]:
                    member = {"sha256": m["sha256"], "format": m["format"], "original": item["original"], "first_seen": item["first_seen"],
                              "places": item["places"], "course": item["course"], "tier": item["tier"], "name": Path(m["path"]).name,
                              "source": item["source"] + " → " + m["path"], "open": m["open"], "pages": m["pages"],
                              "problem": m.get("problem"), "parent": digest, "old": item["old"]}
                    # A member with a problem has no content checksum: each gets its own key, or all of them
                    # would share None and only one would ever be reported (review 2026-12-05).
                    key = m["sha256"] or f"{digest}:{m['path']}"
                    item["members"].append(key)
                    if key in result:   # also in another ZIP: old only if old in both (an old ZIP's members are not new work)
                        result[key]["old"] = result[key].get("old", False) and item["old"]
                    else:
                        result[key] = member
            else:
                item["open"], item["pages"] = form["open"], form["pages"]
                if form.get("extra"): item["extra"] = form["extra"]
    return result


def note_states(paths, contents, folders=None):
    """sha256 -> best note found for it: {'path', 'complete', 'valid', 'covered_to', 'errors'}."""
    states, rank = {}, lambda s: (s["complete"], s["valid"], s["covered_to"])
    # The same check as wiki-check (duplicates, copy notes through their full note, D82): the two never disagree.
    for state in wiki.check_all(paths, contents, folders):
        digest = state["sha256"]
        if digest in contents and (digest not in states or rank(state) > rank(states[digest])):
            states[digest] = state
    return states


COPY_BROKEN = ("this copy note no longer counts: replace the whole file with a full note (status partial or complete), "
               "reading from p. 1; never edit or re-point its link (only copy-check writes copy notes)")


def queue(contents, states, folders=None):
    """Order the contents that still need reading. Returns (items, done, problems)."""
    items, done, problems = [], 0, []
    for digest, c in contents.items():
        if c["format"] == "zip" and c.get("members") is not None:
            continue   # a ZIP is read through its members
        if c.get("old"):
            continue   # an older version keeps its note but is never new reading work (D61)
        note = states.get(digest)
        if note and note["complete"]:
            done += 1; continue
        if c["problem"]:
            problems.append({"sha256": digest, "course": c["course"], "source": c["source"], "problem": c["problem"]}); continue
        covered = note["covered_to"] if note and note["valid"] else 0
        state = "waiting" if not note else ("partial" if note["valid"] else "invalid")
        item = {"sha256": digest, "course": c["course"], "tier": c["tier"], "priority": TIERS[c["tier"]], "name": c["name"],
                "source": c["source"], "format": c["format"], "open": c["open"], "pages": c["pages"], "first_seen": c["first_seen"],
                "state": state, "read_pages": wiki.next_part(covered, c["pages"]),
                "note": note["path"] if note else f"data/wiki/{c['course']}/files/{slug(c['name'])}--{digest[:8]}.md"}
        if c.get("extra"): item["extra"] = c["extra"]
        if len(c["places"]) > 1: item["also_at"] = [p["source"] for p in c["places"][1:]]
        if state == "invalid":
            item["errors"] = note["errors"]
            if note.get("status") == "copy":   # D82: never repaired by hand; it becomes a full note
                item["errors"] = item["errors"] + [COPY_BROKEN]
        items.append(item)
    started = {"invalid": 0, "partial": 1, "waiting": 2}
    order = {c: i for i, c in enumerate(folders or courses.DEFAULT.folders)}
    # A new reference book (tier 4) waits with the backlog: a whole book must not take a daily run's reading budget.
    items.sort(key=lambda i: (started[i["state"]], i["first_seen"] < BACKLOG_BEFORE or i["tier"] == 4, i["tier"], i["pages"], order.get(i["course"], len(order)), i["name"]))
    return items, done, problems


def split_tool_missing(problems):
    """(problems of the files themselves, the missing-tool message or None). A missing Poppler or LibreOffice is the
    computer's problem: it is never reported as a file that could not be read (tools.py)."""
    tool = [p["problem"] for p in problems if p["problem"].startswith("tool_missing")]
    return [p for p in problems if not p["problem"].startswith("tool_missing")], (tool[0].split(": ", 1)[-1] if tool else None)


def reading_queue(root, limit=20, pages=pdf_pages):
    """CLI entry: the queue and its totals. Read-only."""
    from .ledger import Ledger
    from .prepare import prepared
    paths = Paths(root)
    ledger = Ledger(root)
    try:
        # Older versions too (queue() never lists them): a copy note may link to the note of one (D82).
        contents = catalog(ledger, paths, pages, prepared, old=True)
        folders = courses.of(ledger.db).folders
    finally:
        ledger.close()
    items, done, problems = queue(contents, note_states(paths, contents, folders), folders)
    problems, tool = split_tool_missing(problems)
    if tool:
        raise Rejected("tool_missing", tool)   # stop: reading needs it (GETTING_STARTED step 2)
    waiting_pages = sum(i["pages"] - (i["read_pages"][0] - 1) for i in items)
    return {"contents": done + len(items) + len(problems), "done": done, "waiting": len(items), "pages_waiting": waiting_pages,
            "problems": problems, "items": items if limit is None else items[:limit]}
