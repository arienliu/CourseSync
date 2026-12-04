"""Mechanical checks of the wiki's file notes (docs/WIKI.md §2, decisions D20 and D24).

Claude writes the notes; this module decides whether a note is valid. A note is valid when its
header names a known readable file content, its *Page by page* section covers pages 1..N with no
gaps or overlaps, and its facts carry page references to pages that exist. A note that covers only
the first part of a long file is valid as `partial`; the file counts as read only when `complete`.
A copy note (`status: copy`, D82, written only by `copy-check`) counts as read while the full note it
links to is valid, complete and has as many pages (`link_copies`).
Nothing here changes a note.
"""
import json
import posixpath
import re
from datetime import date
from pathlib import Path
from . import courses

KINDS = ("assignment", "exam-info", "rules", "lecture", "reference", "admin", "other")
FIELDS = ("title", "course", "kind", "sha256", "source", "first_seen", "pages", "status", "summary")
SECTIONS = ("Summary", "Assignments and requirements", "Key concepts", "Page by page", "Doubts")
COPY_SECTIONS = ("Same as",)   # a copy note (D82)
SAME_AS = re.compile(r"^- \[[^\]]+\]\(([^)\s]+\.md)\) — \S")
CITED = ("Assignments and requirements", "Key concepts", "Doubts")   # every bullet needs a page reference
PART = 40   # pages per reader helper (D23)

NOTE_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*--([0-9a-f]{8})\.md$")
ENTRY = re.compile(r"^- p\. ?(\d+)(?: ?[-–] ?(\d+))? +[—–-] +\S")
# "p. 3" is always the file's own page (PDF page, slide, sheet). A book's printed page number is written
# "book p. 41" and is not a page reference of the file, so it is skipped.
REF = re.compile(r"(?<![Bb]ook )\bpp?\. ?(\d+)(?: ?[-–] ?(\d+))?")
NONE = re.compile(r"^- (none|nothing)\b", re.I)
DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
QUOTE = re.compile(r'"[^"]+"|“[^”]+”')


def header_value(raw):
    """A header value: a "quoted string" (JSON escapes) or plain text with any ` # comment` removed."""
    m = re.match(r'^("(?:[^"\\]|\\.)*")\s*(?:#.*)?$', raw)
    if m:
        return json.loads(m.group(1))
    return re.sub(r"\s+#.*$", "", raw).strip()


def split_note(text):
    """Split a note into (header, sections, errors). Sections map a `## ` title to its lines."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, {}, ["the note must start with a '---' header"]
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return {}, {}, ["the header has no closing '---'"]
    header, sections, errors = {}, {}, []
    for n, line in enumerate(lines[1:end], 2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([a-z_0-9]+):\s*(.*)$", line)
        if not m:
            errors.append(f"header line {n} is not 'key: value'"); continue
        if m.group(1) in header:
            errors.append(f"header field '{m.group(1)}' appears twice"); continue
        try:
            header[m.group(1)] = header_value(m.group(2))
        except ValueError:
            errors.append(f"header field '{m.group(1)}' has a broken quoted value")
    current = None
    for line in lines[end + 1:]:
        m = re.match(r"^## (.+?)\s*$", line)
        if m:
            current = m.group(1)
            if current in sections:
                errors.append(f"section '{current}' appears twice")
            sections[current] = []
        elif current is None:
            if line.strip():
                errors.append("text before the first '## ' section")
        else:
            sections[current].append(line)
    expected = COPY_SECTIONS if header.get("status") == "copy" else SECTIONS
    if list(sections) != list(expected):
        errors.append("sections must be exactly, in this order: " + " · ".join(expected) + f" (found: {' · '.join(sections) or 'none'})")
    return header, sections, errors


def ranges_text(pages):
    """[1,2,3,7] -> '1–3, 7'."""
    out, start = [], None
    for i, p in enumerate(pages):
        if start is None: start = p
        if i + 1 == len(pages) or pages[i + 1] != p + 1:
            out.append(str(start) if start == p else f"{start}–{p}"); start = None
    return ", ".join(out)


def coverage(lines, pages):
    """Check *Page by page*. Returns (covered_to, errors): covered_to = k when pages 1..k are covered exactly."""
    errors, seen = [], {}
    for line in lines:
        if not line.strip():
            continue
        m = ENTRY.match(line)
        if not m:
            errors.append(f"Page by page: not a '- p. N — text' line: {line[:60]!r}"); continue
        a = int(m.group(1)); b = int(m.group(2) or a)
        if b < a:
            errors.append(f"Page by page: backwards range p. {a}–{b}"); continue
        if pages and b > pages:
            errors.append(f"Page by page: p. {b} is beyond the last page ({pages})")
        for p in range(a, min(b, pages or b) + 1):
            if p in seen:
                errors.append(f"Page by page: p. {p} is covered twice"); break
            seen[p] = True
    covered_to = 0
    while covered_to + 1 in seen:
        covered_to += 1
    gaps = sorted(p for p in range(1, max(seen, default=0) + 1) if p not in seen)
    if gaps:
        errors.append(f"Page by page: pages {ranges_text(gaps)} are missing")
    return covered_to, errors


def check_text(text, name, folder, known, folders=None):
    """Check one note. `known` maps sha256 -> {'pages': int|None}. Returns a result dict."""
    errors = []
    m = NOTE_NAME.match(name)
    if not m:
        errors.append("file name must be '<short-name>--<first 8 of sha256>.md' (lowercase letters, digits, '-')")
    folders = folders or courses.DEFAULT.folders
    if folder not in folders:
        errors.append(f"note is not inside a course folder ({', '.join(folders)})")
    header, sections, problems = split_note(text)
    errors += problems
    for key in FIELDS:
        if not str(header.get(key, "")).strip():
            errors.append(f"header field '{key}' is missing or empty")
    errors += [f"unknown header field '{k}'" for k in header if k not in FIELDS]
    digest = str(header.get("sha256", ""))
    content = known.get(digest)
    if digest and not re.fullmatch("[0-9a-f]{64}", digest):
        errors.append("sha256 must be the full 64-character checksum")
    elif digest and m and digest[:8] != m.group(1):
        errors.append("the file name's checksum part does not match the header's sha256")
    elif digest and content is None:
        errors.append("sha256 is not a readable file content known to the ledger")
    pages = None
    if not re.fullmatch(r"[1-9]\d*", str(header.get("pages", ""))):
        errors.append("pages must be a whole number ≥ 1")
    else:
        pages = int(header["pages"])
        if content and content.get("pages") is None:
            errors.append(UNKNOWN_PAGES)
        elif content and content["pages"] != pages:
            errors.append(f"pages is {pages} but the file has {content['pages']}")
    if header.get("course") and header["course"] != folder:
        errors.append(f"course '{header['course']}' does not match the folder '{folder}'")
    if header.get("kind") and header["kind"] not in KINDS:
        errors.append("kind must be one of: " + ", ".join(KINDS))
    status = header.get("status")
    if status and status not in ("partial", "complete", "copy"):
        errors.append("status must be 'partial' or 'complete'")
    try:
        date.fromisoformat(str(header.get("first_seen", "")))
    except ValueError:
        if header.get("first_seen"): errors.append("first_seen must be a date YYYY-MM-DD")
    if status == "copy":   # D82: one link to the full note; link_copies checks what it points to
        lines = [l for l in sections.get("Same as", []) if l.strip()]
        found = SAME_AS.match(lines[0]) if len(lines) == 1 else None
        if not found:
            errors.append("Same as: exactly one line '- [title](path to the full note.md) — …'")
        return {"sha256": digest or None, "status": status, "pages": pages, "covered_to": pages or 0,
                "copy_of": found.group(1) if found else None, "valid": not errors, "complete": not errors, "errors": errors}
    covered_to, problems = coverage(sections.get("Page by page", []), pages)
    errors += problems
    for title in CITED:
        for line in sections.get(title, []):
            if line.startswith("- ") and not NONE.match(line) and not REF.search(line):
                errors.append(f"{title}: no page reference like (p. 3) in {line[:60]!r}")
    for title, lines in sections.items():
        for line in lines:
            for r in REF.finditer(line):
                last = int(r.group(2) or r.group(1))
                if covered_to and last > covered_to and title != "Page by page":
                    errors.append(f"{title}: p. {last} is not covered by Page by page")
            if "**deadline" in line.lower() and not QUOTE.search(line):
                errors.append(f"{title}: a deadline needs a short exact quote in \"…\": {line[:60]!r}")
            for y, mo, d in DATE.findall(line):
                try:
                    date(int(y), int(mo), int(d))
                except ValueError:
                    errors.append(f"{title}: {y}-{mo}-{d} is not a real date")
    complete = pages is not None and covered_to == pages
    if status == "complete" and not complete and pages:
        errors.append(f"status is complete but only pages 1–{covered_to} of {pages} are covered")
    if status == "partial" and complete:
        errors.append("all pages are covered: set status: complete and write the Summary")
    if status == "partial" and covered_to == 0 and not any("Page by page" in e for e in errors):
        errors.append("a partial note must cover at least its first part")
    if status == "complete" and not any(l.strip() for l in sections.get("Summary", [])):
        errors.append("Summary: a complete note needs a summary")
    return {"sha256": digest or None, "status": status, "pages": pages, "covered_to": covered_to,
            "valid": not errors, "complete": not errors and status == "complete", "errors": errors}


UNKNOWN_PAGES = "the page count of this content is unknown (run `prepare` first)"


def check_note(path, known, folders=None):
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return {"sha256": None, "status": None, "pages": None, "covered_to": 0, "valid": False, "complete": False,
                "errors": ["the note cannot be read as UTF-8 text"]}
    return check_text(text, path.name, path.parent.parent.name if path.parent.name == "files" else "", known, folders)


COPY_RECORDS = "data/indexes/copy-pairs"


def copy_records(paths):
    """D82: copy sha256 -> the sha256 whose pages copy-check found identical. Written only by copy-check, so a copy note
    nobody checked (written by hand, or its link changed) never counts. Derived data: if deleted, the copies are read."""
    folder, out = paths.inside(COPY_RECORDS), {}
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
            if f.stem == r["copy"]: out[r["copy"]] = r["target"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def copy_target(r):
    """The project path a copy note's link points to."""
    return posixpath.normpath(posixpath.join(posixpath.dirname(r["path"]), r["copy_of"]))


def link_copies(results, recorded=None):
    """D82: a copy note counts only while the note it links to is a valid, complete full note of another content with
    as many pages, and (when `recorded` is given) copy-check recorded that pair. `results` carry `path` relative to the
    project (data/wiki/<course>/files/<name>.md)."""
    by_path = {r["path"]: r for r in results}
    for r in results:
        if r.get("status") != "copy" or not r["valid"]:
            continue
        target = copy_target(r)
        t = by_path.get(target)
        if t is None:
            problem = f"Same as: {r['copy_of']} is not a note in the wiki"
        elif not t["complete"] or t.get("status") != "complete":
            problem = "Same as: the note it links to is not a complete note (a copy note never links to another copy)"
        elif t["pages"] != r["pages"]:
            problem = f"Same as: the note it links to has {t['pages']} pages, this content {r['pages']}"
        elif t["sha256"] == r["sha256"]:
            problem = "Same as: the note it links to is for this same content"
        elif recorded is not None and recorded.get(r["sha256"]) != t["sha256"]:
            problem = "Same as: copy-check never found these pages identical (only `copy-check --apply` writes copy notes)"
        else:
            r["same_as"] = target; continue
        r.update(valid=False, complete=False, errors=[problem])
    return results


def note_files(wiki):
    """Every Markdown file in data/wiki/<course>/files/ (also misplaced or badly named ones)."""
    wiki = Path(wiki)
    return sorted(p for p in wiki.glob("*/files/*") if p.is_file()) if wiki.is_dir() else []


def next_part(covered_to, pages):
    """The page range the next reader helper should read."""
    return [covered_to + 1, min(covered_to + PART, pages)] if pages and covered_to < pages else None


# ---------- wiki-check: every note, plus the generated indexes (docs/WIKI.md §4) ----------

GENERATED = "Generated by `wiki-check` from the notes' headers — do not edit by hand."


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def check_all(paths, contents, folders=None):
    """Check every note file. A second valid note for the same content is an error."""
    results, seen = [], {}
    for p in note_files(paths.inside("data/wiki")):
        r = {**check_note(p, contents, folders), "path": paths.rel(p), "course": p.parent.parent.name}
        r["old"] = bool(contents.get(r["sha256"], {}).get("old"))
        if r["valid"]:
            header, _, _ = split_note(p.read_text(encoding="utf-8"))
            r["header"] = header
        results.append(r)
    recorded = copy_records(paths)
    link_copies(results, recorded)
    # A second note for a content is an error; a full note keeps its place before a copy note (D82).
    for r in sorted((r for r in results if r["valid"]), key=lambda r: (r.get("status") == "copy", r["path"])):
        if r["sha256"] in seen:
            r.update(valid=False, complete=False, errors=[f"another note already covers this content: {seen[r['sha256']]}"])
        else:
            seen[r["sha256"]] = r["path"]
    return link_copies(results, recorded)   # again: a copy whose full note just lost its place no longer counts


def course_index(course, notes, waiting, problems, table=None):
    table = table or courses.DEFAULT
    name, exam = table.title(course), table.exam(course)
    done = sum(1 for n in notes if n["complete"] and not n.get("old"))
    old = sum(1 for n in notes if n.get("old"))
    lines = [f"# {name} — file notes", "", GENERATED, "",
             f"Final exam: **{exam}**. Files read: **{done}**; partly read: {len(notes) - done}; waiting: {waiting}"
             + (f"; could not be read: {problems}" if problems else "") + (f"; notes on old versions: {old}" if old else "") + ".", ""]
    if notes:
        lines += ["| First seen | Kind | Title | Summary | Pages | Status |", "| --- | --- | --- | --- | --- | --- |"]
        for n in sorted(notes, key=lambda n: (n["header"]["first_seen"], n["header"]["title"].lower())):
            h = n["header"]; link = n["path"].split(f"data/wiki/{course}/", 1)[1]
            status = (f"same as [{cell(n['header']['title'])}]({posixpath.relpath(n['same_as'], f'data/wiki/{course}')})" if n.get("same_as")
                      else "complete" if n["complete"] else f"partial (p. 1–{n['covered_to']})") + (" · old version" if n.get("old") else "")
            lines.append(f"| {h['first_seen']} | {h['kind']} | [{cell(h['title'])}]({link}) | {cell(h['summary'])} | {h['pages']} | {status} |")
    else:
        lines.append("No notes yet.")
    return "\n".join(lines) + "\n"


def top_index(rows, pages=None, table=None):
    table = table or courses.DEFAULT
    lines = ["# CourseSync wiki", "", GENERATED, "Rules for notes and pages: `docs/WIKI.md`.", "",
             "| Course | Final exam | Files read | Partly read | Waiting | Could not read | Pages |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for course, (done, partial, waiting, problems) in rows.items():
        name, exam = table.title(course), table.exam(course)
        links = " · ".join(f"[{p.removesuffix('.md')}]({course}/{p})" for p in (pages or {}).get(course, ())) or "—"
        lines.append(f"| [{name}]({course}/index.md) | {exam} | {done} | {partial} | {waiting} | {problems} | {links} |")
    total = [sum(r[i] for r in rows.values()) for i in range(4)]
    lines += ["", f"Total: {total[0]} read, {total[1]} partly read, {total[2]} waiting, {total[3]} could not be read."]
    return "\n".join(lines) + "\n"


def write_if_changed(p, text):
    """Generated files are rewritten only when their content changes (running twice changes nothing)."""
    if p.is_file() and p.read_text(encoding="utf-8") == text:
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    temp = p.with_name(p.name + ".part")
    temp.write_text(text, encoding="utf-8")
    temp.replace(p)
    return True


def wiki_check(root, pages=None, write=True, now=None, details=False):
    """CLI entry: check all notes, then rebuild INDEX.md and <course>/index.md. Reads the ledger, never changes it."""
    from .common import Paths
    from .ledger import Ledger
    from .prepare import prepared
    from . import reading
    from . import pages as course_pages
    paths = Paths(root)
    ledger = Ledger(root)
    try:
        contents = reading.catalog(ledger, paths, pages or reading.pdf_pages, prepared, old=True)
        announcements = course_pages.announcements(ledger.db)
        table = courses.of(ledger.db)
    finally:
        ledger.close()
    COURSES = table.folders
    results = check_all(paths, contents, COURSES)
    # Poppler/LibreOffice missing (tools.py): page counts of those contents cannot be checked. Their notes are not judged
    # (neither invalid nor counted as read) and no generated file is rewritten, so nothing is dropped from the indexes.
    blocked = {d for d, c in contents.items() if str(c.get("problem", "")).startswith("tool_missing")}
    unchecked = []
    for r in results:
        if r["sha256"] in blocked:
            r["errors"] = [e for e in r["errors"] if e != UNKNOWN_PAGES]
            if not r["errors"]: unchecked.append(r["path"])
    write = write and not blocked
    checked = course_pages.check_pages(paths, results, announcements, now=now, write=write, table=table)
    states = {r["sha256"]: r for r in results if r["valid"]}
    items, done, problems = reading.queue(contents, states, COURSES)
    problems, tool_missing = reading.split_tool_missing(problems)
    rows, written = {}, []
    for course in COURSES:
        notes = [r for r in results if r["valid"] and r["course"] == course]
        waiting = sum(1 for i in items if i["course"] == course and i["state"] != "partial")
        bad = sum(1 for p in problems if p["course"] == course)
        rows[course] = (sum(1 for n in notes if n["complete"] and not n["old"]), sum(1 for n in notes if not n["complete"] and not n["old"]), waiting, bad)
        if write and write_if_changed(paths.inside(f"data/wiki/{course}/index.md"), course_index(course, notes, waiting, bad, table)):
            written.append(f"data/wiki/{course}/index.md")
    present = {c: [p for p in course_pages.PAGES if paths.inside(f"data/wiki/{c}/{p}").is_file()] for c in COURSES}
    if write and write_if_changed(paths.inside("data/wiki/INDEX.md"), top_index(rows, present, table)):
        written.append("data/wiki/INDEX.md")
    stray = [paths.rel(p) for p in paths.inside("data/wiki").glob("*") if p.is_dir() and p.name not in COURSES and not p.name.startswith(".")] \
        if paths.inside("data/wiki").is_dir() else []
    invalid = [{"path": r["path"], "errors": r["errors"]} for r in results if not r["valid"] and r["path"] not in unchecked]
    return {"ok": not invalid and not stray and not checked["invalid"] and not tool_missing, "tool_missing": tool_missing, "unchecked_notes": len(unchecked), "notes": len(results), "complete": sum(1 for r in results if r["complete"]),
            "partial": sum(1 for r in results if r["valid"] and not r["complete"]), "invalid": invalid,
            "unknown_folders": stray, "contents_read": done, "contents_waiting": len(items),
            "could_not_read": problems, "indexes_written": written + checked["tables_written"],
            "pages_invalid": checked["invalid"], "news_waiting": len(checked["news_waiting"]), "lint": checked["lint"],
            "conflicts": [f"{c}: {r['id']}" for c, rows in checked["assignments"].items() for r in rows if r["status"].startswith("conflict")],
            **({"assignments": checked["assignments"], "partial_notes": [r for r in results if r["valid"] and not r["complete"]]} if details else {})}
