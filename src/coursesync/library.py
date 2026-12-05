"""The library: a readable view of the collected files (PRD R23, VISION 9 and 14, decision D25).

`library-build` rebuilds data/library/ from the ledger. Current files sit under their course in the
online folder structure; old versions and files removed online all go into one `_old_and_removed`
folder, named with course and date. Every entry is an NTFS **hard link** to the original — a second
name for the same file, so it takes no extra space — and is set read-only, which protects the original
too (it is the same file). Running it twice changes nothing. A file in the library that is not a link to
an original (something put there by hand) is never deleted; it is reported instead.
"""
import os
import re
import stat
from datetime import datetime
from pathlib import Path, PurePosixPath
from .common import Paths, Rejected, sha
from . import courses, reading

OLD = "_old_and_removed"
EXTENSION = {"application/pdf": ".pdf", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx"}
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
PART_MAX, PATH_MAX = 60, 180   # characters per name and per path inside data/library (full paths stay < 240)


def shorten(stem, keep, full):
    """'A very long name…' -> its first `keep` characters + '~' + 6 characters of its fingerprint (stable, unique)."""
    return stem[:keep].rstrip(". ") + "~" + sha(full.encode("utf-8"))[:6]


def clean(part):
    """A safe Windows file or folder name; a name longer than PART_MAX is shortened."""
    full = part
    part = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", part).strip().rstrip(". ") or "_"
    if part.split(".")[0].upper() in RESERVED:
        part = "_" + part
    if len(part) > PART_MAX:
        stem, ext = os.path.splitext(part)
        part = shorten(stem, PART_MAX - 10 - len(ext), full) + ext
    return part


def file_name(name, media_type):
    ext = EXTENSION.get(media_type)
    return name + ext if ext and not name.lower().endswith(ext) else name


def day(value):
    return value[:10]


def plan(db):
    """Every library entry: {'path': relative path in data/library, 'original', 'course', 'state', 'sha256', 'resource_id'}.

    state: 'current' (latest version, still online), 'old' (an earlier version) or 'removed' (no longer seen online)."""
    where = reading.placements(db)
    table = courses.of(db)
    last = {r["resource_id"]: r["state"] for r in db.execute("""SELECT resource_id, state FROM (SELECT resource_id, state,
        ROW_NUMBER() OVER (PARTITION BY resource_id ORDER BY recorded_at DESC, observation_id DESC) n FROM visibility_observations) WHERE n=1""")}
    rows = db.execute("""SELECT v.version_id, v.resource_id, v.local_version_seq, v.content_sha256, v.media_type, v.recorded_at,
            r.latest_saved_version_id, r.display_name, a.path, s.kind, s.course_id
        FROM resource_versions v JOIN resources r ON r.resource_id=v.resource_id JOIN artifacts a ON a.artifact_id=v.original_ref
        JOIN sources s ON s.namespace=r.source_namespace
        WHERE v.version_id NOT IN (SELECT version_id FROM purges) ORDER BY v.recorded_at, v.version_id""").fetchall()
    later = {}
    for row in rows:   # when the next version arrived: an old version is named after the day it was replaced
        later.setdefault(row["resource_id"], []).append(row["recorded_at"])
    out = []
    for row in rows:
        place = where.get(row["resource_id"], {"folder": "", "name": row["display_name"]})
        name = file_name(place["name"] or row["display_name"], row["media_type"])
        course = reading.course_for(row["course_id"], place["folder"], name, table)
        drive = table.drive_name(row["course_id"]) if row["kind"] == "google_drive_folder" else None
        top = drive or table.title(course)
        label = clean(drive or table.label(course))
        stem, ext = os.path.splitext(clean(name))
        if row["version_id"] != row["latest_saved_version_id"]:
            replaced = min(t for t in later[row["resource_id"]] if t > row["recorded_at"])
            state, path = "old", f"{OLD}/{label} - {stem} (version of {day(row['recorded_at'])}, replaced {day(replaced)}){ext}"
        elif last.get(row["resource_id"], "present") != "present":
            state, path = "removed", f"{OLD}/{label} - {stem} (removed online, saved {day(row['recorded_at'])}){ext}"
        else:
            parts = [clean(p) for p in place["folder"].split("/") if p]
            state, path = "current", "/".join([clean(top), *parts, clean(name)])
        out.append({"path": path, "original": row["path"], "course": course, "state": state, "version_id": row["version_id"],
                    "sha256": row["content_sha256"], "resource_id": row["resource_id"]})
    return unique(out)


def unique(entries):
    """Shorten over-long paths and number clashes: 'a.pdf', 'a (2).pdf'. Same input, same names (stable order)."""
    seen = set()
    for e in entries:
        path = PurePosixPath(e["path"])
        if len(e["path"]) > PATH_MAX:
            room = max(12, PATH_MAX - len(str(path.parent)) - len(path.suffix) - 9)
            path = path.with_name(shorten(path.stem, room, e["path"]) + path.suffix)
            # Deep folders with long names: shorten them too, deepest first, keeping the course folder (review 2026-12-05).
            parts = list(path.parts)
            for i in range(len(parts) - 2, 0, -1):
                if len(str(PurePosixPath(*parts))) <= PATH_MAX:
                    break
                if len(parts[i]) > 16:
                    parts[i] = shorten(parts[i], 9, "/".join(parts[:i + 1]))
            path = PurePosixPath(*parts)
        candidate, n = path, 1
        while str(candidate).casefold() in seen:
            n += 1
            candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        seen.add(str(candidate).casefold())
        e["path"] = str(candidate)
    return entries


def writable(p):
    os.chmod(p, stat.S_IREAD | stat.S_IWRITE)


def read_only(p):
    os.chmod(p, stat.S_IREAD)


def links_to(paths, original):
    """Library entries that are the same file as `original` (used before an original is deleted)."""
    library = paths.inside("data/library")
    if not library.is_dir():
        return []
    size = Path(original).stat().st_size
    return [p for p in library.rglob("*") if p.is_file() and p.stat().st_size == size and os.path.samefile(p, original)]


def build(paths, entries, apply=True):
    """Make data/library match `entries`. Returns what was added, kept, removed and left alone."""
    library = paths.inside("data/library")
    wanted = {library.joinpath(*PurePosixPath(e["path"]).parts): paths.inside(e["original"]) for e in entries}
    added, kept, removed, foreign, missing = [], 0, [], [], []
    originals = {o for o in wanted.values()}
    if library.is_dir():
        for p in sorted(x for x in library.rglob("*") if x.is_file()):
            target = wanted.get(p)
            if target is not None and target.exists() and os.path.samefile(p, target):
                kept += 1; continue
            if p.stat().st_nlink < 2:
                foreign.append(paths.rel(p)); continue   # not a link to an original: never deleted
            removed.append(paths.rel(p))
            if apply:
                writable(p); p.unlink()   # the original's read-only flag is set again below
    for p, original in wanted.items():
        if p.exists():
            continue
        if not original.is_file():
            missing.append(paths.rel(original)); continue
        added.append(paths.rel(p))
        if apply:
            p.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(original, p)
            except OSError as e:
                raise Rejected("hard_link_failed", f"{type(e).__name__}: {paths.rel(p)}") from None
    if apply:
        for original in originals:
            if original.is_file() and original.stat().st_mode & stat.S_IWRITE:
                read_only(original)
        if library.is_dir():
            for d in sorted((x for x in library.rglob("*") if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
                if not any(d.iterdir()):
                    d.rmdir()
    return {"added": added, "kept": kept, "removed": removed, "not_links_left_alone": foreign, "originals_missing": missing}


def library_build(root, apply=True):
    """CLI entry: rebuild data/library/ from the ledger. Reads the ledger, never changes it."""
    from .ledger import Ledger
    paths = Paths(root)
    ledger = Ledger(root)
    try:
        entries = plan(ledger.db)
    finally:
        ledger.close()
    result = build(paths, entries, apply)
    counts = {s: sum(1 for e in entries if e["state"] == s) for s in ("current", "old", "removed")}
    return {"applied": apply, "entries": len(entries), **counts, "added": len(result["added"]), "kept": result["kept"],
            "removed": len(result["removed"]), "not_links_left_alone": result["not_links_left_alone"],
            "originals_missing": result["originals_missing"]}
