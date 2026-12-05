"""Passive validation and immutable storage. Does not download or render."""
import shutil
import zipfile
import plistlib
from xml.parsers.expat import ExpatError
from pathlib import Path
from .common import Rejected, digest, sha

MAX_FILE = 500 * 1024**2
RESOURCE_POLICY_REF = "m1-policy-2-file-500MiB"
MIN_FREE = 5 * 1024**3
MAX_GENERATED = 2 * 1024**3
SAVE_ONLY = set("dwg dxf ctb pc3 shx e57 gpkg qgs qgz qml qlr tif tiff tfw prj db ttf otf woff woff2 lst fmp indd idml mp4 webloc".split())
# Bump the revision whenever the rules change; `revise-policies` brings older records up to date.
POLICY_REVISION = "storage-v0.11"
POLICY_BASIS = "docs/SOURCES.md#6-file-policies; by original file name; GIS rasters (TIF), backup files (*~) and font metadata are save-only"


def policy_for(name):
    """'save_only' or 'read' for a file, judged by its ORIGINAL name (staging names may end in .bin)."""
    suffix = Path(name).suffix.lower().lstrip(".")
    return "save_only" if suffix in SAVE_ONLY or suffix.endswith("~") else "read"


def preflight(size, free, copies=2):
    if size > MAX_FILE:
        raise Rejected("file_limit")
    if free - size * copies < MIN_FREE:
        raise Rejected("disk_limit")


CONTROL = set(range(32)) - {9, 10, 12, 13}   # bytes no text file holds (tab, line feed, form feed, return are fine)


def is_text(data):
    """UTF-8, UTF-16 with its byte-order mark, or the older Windows encoding (cp1252) that AutoCAD's DXF and Notepad's
    'ANSI' still write (review 2026-12-05: such a file was refused, so the course file never arrived)."""
    unicode = ("utf-8-sig", "utf-16") if data.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig",)
    for encoding in unicode:   # accepted as before, stray control bytes included (a teacher's CTR .txt has a NUL)
        try:
            data.decode(encoding)
            return True
        except UnicodeError:
            continue
    try:   # cp1252 decodes almost any bytes, so only text without control bytes counts
        return not any(ord(ch) in CONTROL for ch in data.decode("cp1252"))
    except UnicodeError:
        return False


def validate_file(path, expected_size=None, expected_sha256=None):
    size = path.stat().st_size
    preflight(size, shutil.disk_usage(path.parent).free, copies=0)
    if size == 0:
        raise Rejected("empty_file")
    if expected_size is not None and expected_size != size:
        raise Rejected("size_mismatch")
    data = path.read_bytes()
    if len(data) != size or path.stat().st_size != size:
        raise Rejected("file_changed_during_validation")
    checksum = sha(data)
    if expected_sha256 is not None and digest(expected_sha256) != checksum:
        raise Rejected("sha256_mismatch")
    suffix = path.suffix.lower()
    lead = data[:1024].lstrip().lower()
    if lead.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        raise Rejected("html_instead_of_file")
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
            raise Rejected("invalid_pdf_signature_or_trailer")
        media, extension = "application/pdf", ".pdf"
    elif suffix in (".zip", ".docx", ".pptx", ".xlsx", ".xlsm", ".qgz", ".idml"):
        if not zipfile.is_zipfile(path):
            raise Rejected("invalid_zip_signature")
        media, extension = "application/zip", suffix
    elif suffix == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise Rejected("invalid_image_signature")
        media, extension = "image/png", ".png"
    elif suffix in (".jpg", ".jpeg"):
        if not data.startswith(b"\xff\xd8\xff"):
            raise Rejected("invalid_image_signature")
        media, extension = "image/jpeg", ".jpg"
    elif suffix == ".mp4":
        if data[4:8] != b"ftyp":
            raise Rejected("invalid_video_signature")
        media, extension = "video/mp4", ".mp4"
    elif suffix == ".dwg":
        if not data.startswith(b"AC10"):
            raise Rejected("invalid_dwg_signature")
        media, extension = "application/octet-stream", ".dwg"
    elif suffix == ".webloc":
        # macOS web links are binary or XML property lists. Preserve original
        # bytes; validating a saved link must never follow or execute its URL.
        try:
            link = plistlib.loads(data)
        except (plistlib.InvalidFileException, ExpatError, ValueError, TypeError, OverflowError, RecursionError):
            raise Rejected("invalid_webloc_container") from None
        if not isinstance(link, dict) or not isinstance(link.get("URL"), str) or not link["URL"].strip():
            raise Rejected("invalid_webloc_url")
        media, extension = "application/x-plist", ".webloc"
    elif suffix in (".txt", ".md", ".json", ".qml", ".qgs", ".prj", ".tfw", ".dxf"):
        if not (suffix == ".dxf" and data.startswith(b"AutoCAD Binary DXF")) and not is_text(data):
            raise Rejected("invalid_text_encoding")
        media, extension = "text/plain", suffix
    else:
        # Unsupported formats remain read/pending; no claim of full parser support.
        media, extension = "application/octet-stream", ".bin"
    return data, checksum, media, extension
