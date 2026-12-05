"""Near-copies (D82): a file whose every page has the same text and the same picture as a file already read needs no
second reading.

Exact copies (the same bytes) already share one note, because a note belongs to a content (its SHA-256). A near-copy
has other bytes but the same pages: a new export of an unchanged Google document, the same slides posted twice, a
re-saved PDF. On the author's semester that was 225 pages read twice.

`copy-check` compares each content still waiting to be read with every content that has a complete note and the same
number of pages. Two pages are the same only when both hold:
- the text (Poppler's `pdftotext`, spaces normalised) is identical, and
- the picture (Poppler's `pdftoppm`, greyscale, 50 dpi) is identical pixel for pixel, at the same size.
Text first, because it is fast; pictures only when every page's text matched. A Word or PowerPoint file's speaker
notes, hidden slides and comments (prepare's `notes.md`, read with the PDF) must be the same text too, or both absent.
Anything less than all of it equal means "read it": a changed date, a changed drawing, a changed speaker note or a
page without text that looks different is never skipped.

A match gets a **copy note** (docs/WIKI.md §2.4): the usual header with `status: copy`, and one section, *Same as*, that
links to the full note. `wiki-check` counts it as read only while that note is valid, complete and has as many pages
(CLAUDE.md rule 2: every page is covered, by the note of an identical page). Only the program writes copy notes.
Contents that are not PDFs once prepared (images, text, Excel sheets, books) are not compared: they are read as usual.

The page prints are kept in `data/indexes/page-prints/<sha256>.json` (derived data, rebuilt if deleted), so each
content is rendered at most once. They record the SHA-256 of the PDF they came from and its page count, and are made
again when either differs (a prepared PDF rebuilt by a newer LibreOffice). A failure (Poppler could not read or render
it, or took too long) is never kept: the file is read as usual, and the next run tries again.
"""
import hashlib
import json
import posixpath
import re
import subprocess
import tempfile
from datetime import date
from pathlib import Path
from . import courses, reading, tools, wiki
from .common import Paths

DPI = 50
METHOD = 1                                  # bump when the comparison changes: old prints are then ignored
PRINTS = "data/indexes/page-prints"
TIMEOUT = 600


def comparable(content):
    """Only contents that open as a PDF (a PDF, or a prepared Word or PowerPoint file) with a known page count."""
    return bool(content.get("pages")) and not content.get("problem") and str(content.get("open") or "").lower().endswith(".pdf")


def run(args):
    try:
        done = subprocess.run(args, capture_output=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def text_prints(pdf, pages):
    """One hash per page of its text, spaces normalised; None when Poppler can't read it or the page count differs."""
    out = run([tools.require("pdftotext"), "-enc", "UTF-8", str(pdf), "-"])
    if out is None:
        return None
    parts = out.decode("utf-8", "replace").split("\f")
    if parts and not parts[-1].strip():
        parts = parts[:-1]   # pdftotext ends every page with a form feed
    if len(parts) != pages:
        return None
    return [hashlib.sha256(re.sub(r"\s+", " ", p).strip().encode("utf-8")).hexdigest() for p in parts]


def pgm(data):
    """A binary greyscale picture (P5) as (width, height, pixels)."""
    fields, i = [], 0
    while len(fields) < 4:
        while data[i:i + 1].isspace():
            i += 1
        j = i
        while j < len(data) and not data[j:j + 1].isspace():
            j += 1
        fields.append(data[i:j]); i = j
    if fields[0] != b"P5" or int(fields[3]) > 255:
        raise ValueError("not an 8-bit greyscale picture")
    width, height = int(fields[1]), int(fields[2])
    pixels = data[i + 1:i + 1 + width * height]
    if len(pixels) != width * height:
        raise ValueError("picture cut short")
    return width, height, pixels


def picture_prints(pdf, pages, work):
    """One hash per page of its picture (size and every pixel); None when it can't be rendered in full."""
    stem = Path(work) / "page"
    if run([tools.require("pdftoppm"), "-gray", "-r", str(DPI), str(pdf), str(stem)]) is None:
        return None
    files = sorted(Path(work).glob("page-*.pgm"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
    if len(files) != pages:
        return None
    out = []
    for f in files:
        try:
            width, height, pixels = pgm(f.read_bytes())
        except (ValueError, IndexError):
            return None
        out.append(hashlib.sha256(f"{width}x{height}\n".encode() + pixels).hexdigest())
    return out


class Prints:
    """Page prints of contents, computed when first needed and kept in data/indexes/page-prints."""

    def __init__(self, paths, contents):
        self.paths, self.contents, self.memory = paths, contents, {}

    def file(self, digest):
        return self.paths.inside(f"{PRINTS}/{digest}.json")

    def load(self, digest):
        if digest not in self.memory:
            c = self.contents[digest]
            pdf = self.paths.inside(c["open"])
            made_from = {"method": METHOD, "dpi": DPI, "pages": c["pages"], "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest()}
            stored = None
            if self.file(digest).is_file():
                try:
                    stored = json.loads(self.file(digest).read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    stored = None
            if not isinstance(stored, dict) or any(stored.get(k) != v for k, v in made_from.items()):
                stored = {**made_from, "text": None, "pictures": None}
            stored["failed"] = False   # failures live only in memory: the next run tries again
            self.memory[digest] = stored
        return self.memory[digest]

    def save(self, digest, stored):
        target = self.file(digest)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".part")
        temp.write_text(json.dumps({k: v for k, v in stored.items() if k != "failed"}), encoding="utf-8")
        temp.replace(target)   # derived data: replaced when it gains its pictures

    def text(self, digest):
        stored = self.load(digest)
        if stored["text"] is None and not stored["failed"]:
            c = self.contents[digest]
            stored["text"] = text_prints(self.paths.inside(c["open"]), c["pages"])
            stored["failed"] = stored["text"] is None
            if not stored["failed"]:
                self.save(digest, stored)
        return stored["text"]

    def pictures(self, digest):
        stored = self.load(digest)
        if stored["pictures"] is None and not stored["failed"]:
            c = self.contents[digest]
            staging = self.paths.inside("data/staging"); staging.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=staging) as work:   # inside data/: course pictures never leave it
                stored["pictures"] = picture_prints(self.paths.inside(c["open"]), c["pages"], work)
            stored["failed"] = stored["pictures"] is None
            if not stored["failed"]:
                self.save(digest, stored)
        return stored["pictures"]

    def extra(self, digest):
        """The speaker notes, hidden slides or comments prepare found (notes.md), spaces normalised; None if there are none."""
        extra = self.contents[digest].get("extra")
        if not extra:
            return None
        # Without its first line "# <file name> — speaker notes": the same slides posted under two names are still
        # the same (review 2026-12-05).
        text = self.paths.inside(extra).read_text(encoding="utf-8")
        if text.startswith("# "):
            text = text.split("\n", 1)[1] if "\n" in text else ""
        return re.sub(r"\s+", " ", text).strip()

    def same(self, a, b):
        """Every page of a and b has the same text and the same picture, and their notes.md (if any) the same text.
        A file that can't be opened is never the same: it is read as usual, and the rest of copy-check goes on."""
        try:
            return self.compare(a, b)
        except (OSError, UnicodeError):
            return False

    def compare(self, a, b):
        if self.extra(a) != self.extra(b):
            return False
        ta, tb = self.text(a), self.text(b)
        if ta is None or tb is None or ta != tb:
            return False
        pa, pb = self.pictures(a), self.pictures(b)
        return pa is not None and pa == pb


def record(paths, digest, target, day):
    """The proof that copy-check found these pages identical (wiki.copy_records): without it a copy note never counts."""
    folder = paths.inside(wiki.COPY_RECORDS); folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{digest}.json"; temp = f.with_name(f.name + ".part")
    temp.write_text(json.dumps({"copy": digest, "target": target, "checked": day, "method": METHOD, "dpi": DPI}), encoding="utf-8")
    temp.replace(f)


def link(from_course, to_path):
    """The relative link from data/wiki/<from_course>/files/ to a note at data/wiki/<course>/files/<name>."""
    return posixpath.relpath(to_path, f"data/wiki/{from_course}/files")


def copy_note(content, digest, target, target_header, day):
    pages = content["pages"]
    title = target_header["title"]
    return "\n".join([
        "---",
        f"title: {json.dumps(title, ensure_ascii=False)}",
        f"course: {content['course']}",
        f"kind: {target_header['kind']}",
        f"sha256: {digest}",
        f"source: {json.dumps(content['source'], ensure_ascii=False)}",
        f"first_seen: {content['first_seen']}",
        f"pages: {pages}",
        "status: copy",
        "summary: " + json.dumps(f"Same text and pictures as \"{title}\" on all {pages} pages; read there.", ensure_ascii=False),
        "---",
        "",
        "## Same as",
        f"- [full note]({link(content['course'], target)}) — every page has the same text and picture as "
        f"{json.dumps(title, ensure_ascii=False)} (checked by `copy-check` on {day}, pictures at {DPI} dpi)",
        "",
    ])


def copy_check(root, apply=False, pages=None, prints=None, today=None):
    """CLI entry: find waiting contents that are near-copies of contents already read; with apply, write their copy notes."""
    from .ledger import Ledger
    from .prepare import prepared
    paths = Paths(root)
    ledger = Ledger(root)
    try:
        contents = reading.catalog(ledger, paths, pages or reading.pdf_pages, prepared, old=True)
        folders = courses.of(ledger.db).folders
    finally:
        ledger.close()
    found = reading.note_states(paths, contents, folders)
    prints = prints or Prints(paths, contents)
    # Targets: contents with a complete, full note (never another copy note) that can be compared.
    targets = {}
    for digest, note in found.items():
        if note["complete"] and note.get("status") == "complete" and comparable(contents[digest]):
            targets.setdefault(contents[digest]["pages"], []).append(digest)
    waiting = [d for d, c in contents.items() if not c.get("old") and d not in found and comparable(c)
               and not (c["format"] == "zip" and c.get("members") is not None)]
    out = {"compared": 0, "copies": [], "applied": False, "written": []}
    day = (today or date.today()).isoformat()
    # A copy note without copy-check's record (written before records existed, or not by copy-check): compare its pages
    # again; with apply, record it when they match. Otherwise it stays invalid and the file goes back to the reading queue.
    recorded, by_path = wiki.copy_records(paths), {n["path"]: d for d, n in found.items()}
    for digest, note in sorted(found.items()):
        if note.get("status") != "copy" or recorded.get(digest) or not note.get("copy_of") or not comparable(contents[digest]):
            continue
        target = by_path.get(wiki.copy_target(note))
        if target is None or not (found[target]["complete"] and found[target].get("status") == "complete") \
                or target == digest or contents[target]["pages"] != contents[digest]["pages"] or not comparable(contents[target]):
            continue
        out["compared"] += 1
        if prints.same(digest, target):
            out.setdefault("recorded", []).append(note["path"])
            if apply: record(paths, digest, target, day)
        else:
            out.setdefault("not_copies", []).append(note["path"])   # the reading queue asks for a full note
    for digest in sorted(waiting, key=lambda d: (contents[d]["course"], contents[d]["name"])):
        candidates = sorted(t for t in targets.get(contents[digest]["pages"], []) if t != digest)
        if not candidates:
            continue
        out["compared"] += 1
        match = next((t for t in candidates if prints.same(digest, t)), None)
        if match is None:
            continue
        c, note = contents[digest], found[match]
        header, _, _ = wiki.split_note(paths.inside(note["path"]).read_text(encoding="utf-8"))
        target_path = note["path"]
        entry = {"sha256": digest, "course": c["course"], "name": c["name"], "pages": c["pages"], "same_as": target_path,
                 "note": f"data/wiki/{c['course']}/files/{reading.slug(c['name'])}--{digest[:8]}.md"}
        out["copies"].append(entry)
        if apply:
            p = paths.inside(entry["note"])
            p.parent.mkdir(parents=True, exist_ok=True)
            try:
                with open(p, "x", encoding="utf-8", newline="\n") as f:   # never replaces a note (CLAUDE.md rule 1)
                    f.write(copy_note(c, digest, target_path, header, day))
            except FileExistsError:
                out.setdefault("not_written", []).append({"note": entry["note"], "reason_code": "note_already_exists"}); continue
            record(paths, digest, match, day)
            out["written"].append(entry["note"])
    out["applied"] = bool(apply and (out["written"] or out.get("recorded")))
    if out["applied"]:
        out["next"] = "run wiki-check: it counts each copy note as read while the note it points to is complete"
    return out
