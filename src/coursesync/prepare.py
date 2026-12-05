"""Prepared copies for reading (M3 step 2, docs/WIKI.md §1.1).

Claude opens PDFs, images and text directly. Other readable formats get a prepared copy in
data/prepared/<sha256>/; the original is never touched (LibreOffice works on a verified copy):
- Word / PowerPoint -> document.pdf (LibreOffice), plus notes.md with speaker notes or comments;
- Excel -> sheets.md, one text table per non-empty sheet with cell addresses (read with the standard
  library: macros are never run);
- ZIP -> members/<sha256>.<ext>, only the readable members (PDF, image, text), also inside nested ZIPs;
- EPUB -> book.md, the chapters' text in the book's reading order, cut into parts of about one printed page
  (part N = p. N); read with the standard library as plain text, nothing in it is run;
- Illustrator (.ai) -> document.pdf, a verified copy, only when the file is PDF-compatible (D63);
- a PDF too big for the reader (over READER_MAX) -> document.pdf with every page as a picture (Poppler's
  pdftoppm), same pages, much smaller (D63);
- a file whose name has no known ending but whose first bytes show a PDF, JPEG or PNG (an e-mail attachment
  sent without ".pdf") -> document.pdf or picture.jpg / picture.png, a verified copy (D83).
Everything is built in a work folder and moved into place in one step, with manifest.json listing every
prepared file and its SHA-256. A folder without a manifest is an unfinished preparation.
"""
import hashlib
import json
import os
import re
import shutil
import posixpath
import signal
import subprocess
import zipfile
import zlib
from urllib.parse import unquote
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree
from .common import Rejected, encoded, member_paths, now, uid
from .storage import MAX_FILE, MAX_GENERATED, policy_for
from . import tools
from .system import WINDOWS, app_data

MANIFEST = "manifest.json"
LO_PROFILE = (app_data() or Path.home()) / "CourseSync" / "libreoffice-profile"   # system.py: Windows as before
NEEDS_PREPARE = ("word", "powerpoint", "excel", "zip", "epub", "illustrator", "large-pdf", "unnamed")
PAGE_PIXELS = 2000   # long side of a page picture in a smaller copy of a large PDF
PART_CHARS = 3000   # an EPUB has no fixed pages: about one printed page of text per part
MAX_XML = 100 * 1024**2
MAX_TEXT = 200 * 1024**2   # the most text one sheets.md or book.md may hold (review 2026-12-05: a 10 KB workbook made 200 MB)
MAX_MEMBERS = 300          # readable members prepared from one ZIP; the rest are listed as one problem
PRESENTATION = (".ppt", ".pptx", ".pps", ".ppsx", ".odp")
# Hidden slides are exported too, so the reader sees every slide and PDF page N is slide N (review 2026-12-05).
IMPRESS_PDF = 'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}'
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def file_sha(p):
    with p.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


# ---------- reading a finished preparation ----------

def load_manifest(paths, digest):
    p = paths.inside(f"data/prepared/{digest}/{MANIFEST}")
    if not p.is_file():
        return None
    manifest = json.loads(p.read_text(encoding="utf-8"))
    if manifest.get("sha256") != digest:
        raise Rejected("prepared_manifest_mismatch", digest)
    return manifest


def verified(paths, relative, expected):
    """The prepared file's path if it still has the recorded SHA-256, else None."""
    p = paths.inside(relative)
    return relative if p.is_file() and file_sha(p) == expected else None


def prepared(paths, digest, fmt, pages=None):
    """The prepared form of one content, or None if it has not been prepared (or was damaged).

    Returns {'open', 'pages', 'extra'} for Word/PowerPoint/Excel, {'members': [...]} for a ZIP,
    or {'problem': ...} when preparing it failed.
    """
    if pages is None:
        from .reading import pdf_pages as pages
    manifest = load_manifest(paths, digest)
    if manifest is None:
        return None
    if manifest.get("problem"):
        return {"problem": manifest["problem"]}
    if any(verified(paths, f["path"], f["sha256"]) is None for f in manifest["files"]):
        return None   # damaged or incomplete: prepare again
    if fmt == "zip":
        members = []
        for m in manifest["members"]:
            item = {"path": m["path"], "sha256": m["sha256"], "format": m["format"], "open": m.get("open"), "pages": None}
            if m.get("problem"):
                item["problem"] = m["problem"]
            elif m["format"] == "pdf":
                try: item["pages"] = pages(paths.inside(m["open"]))
                except Rejected as e: item["problem"] = e.code + (": " + e.detail if e.code == "tool_missing" else "")
            else:
                item["pages"] = 1
            members.append(item)
        return {"members": members}
    form = {"open": manifest["open"], "extra": manifest.get("extra")}
    try:
        picture = fmt == "unnamed" and not manifest["open"].endswith(".pdf")   # one picture: one unit (D83)
        form["pages"] = manifest["units"] if fmt in ("excel", "epub") or picture else pages(paths.inside(manifest["open"]))
    except Rejected as e:
        return {"problem": "tool_missing: " + e.detail if e.code == "tool_missing" else "prepared copy: " + e.code}
    return form


def pdftoppm(source, outdir):
    """Every page of a PDF as a JPEG picture (long side PAGE_PIXELS). Returns the pictures in page order."""
    try:
        out = subprocess.run([tools.require("pdftoppm"), "-jpeg", "-jpegopt", "quality=85", "-scale-to", str(PAGE_PIXELS), str(source),
                              str(Path(outdir) / "page")], capture_output=True, timeout=900)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Rejected("pdftoppm_failed", type(e).__name__) from None
    pictures = sorted(Path(outdir).glob("page-*.jpg"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
    if out.returncode != 0 or not pictures:
        raise Rejected("pdftoppm_failed", (out.stderr.decode(errors="replace").strip().splitlines() or ["no output"])[0][:120])
    return pictures


def jpeg_size(data):
    """(width, height, colour components) from a JPEG's frame header."""
    i = 2
    while i + 9 < len(data) and data[:2] == b"\xff\xd8":
        if data[i] != 0xFF: break
        marker, length = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big"), data[i + 9]
        i += 2 + length
    raise Rejected("bad_page_picture")


def pictures_pdf(pictures, out):
    """A plain PDF with one JPEG picture per page (written by hand: no extra library needed)."""
    kids = " ".join(f"{3 + 3 * k} 0 R" for k in range(len(pictures)))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Count {len(pictures)} /Kids [{kids}] >>".encode()]
    for k, picture in enumerate(pictures):
        data = Path(picture).read_bytes()
        w, h, parts = jpeg_size(data)
        space = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}.get(parts)
        if space is None: raise Rejected("bad_page_picture")
        pw, ph = w * 72 / 150, h * 72 / 150   # shown at 150 dpi
        draw = f"q {pw:.2f} 0 0 {ph:.2f} 0 0 cm /P Do Q".encode()
        objects += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw:.2f} {ph:.2f}] /Resources << /XObject << /P {5 + 3 * k} 0 R >> >>"
                    f" /Contents {4 + 3 * k} 0 R >>".encode(),
                    f"<< /Length {len(draw)} >>\nstream\n".encode() + draw + b"\nendstream",
                    f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace {space} /BitsPerComponent 8"
                    f" /Filter /DCTDecode /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream"]
    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    pdf += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    Path(out).write_bytes(bytes(pdf))
    return Path(out)


# ---------- converters ----------

def stop_tree(proc):
    """Stop a program and the programs it started (soffice.com starts soffice.bin, which outlives a plain kill and
    keeps CourseSync's LibreOffice profile busy)."""
    try:
        if WINDOWS:
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
            subprocess.run([str(taskkill), "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    proc.kill()
    try: proc.wait(timeout=60)
    except subprocess.TimeoutExpired: pass


# CourseSync's own LibreOffice profile converts files from the internet: no macros ever run, and links to outside
# content are not followed while converting (review 2026-12-05).
LO_SETTINGS = (
    ("/org.openoffice.Office.Common/Security/Scripting", "DisableMacrosExecution", "true"),
    ("/org.openoffice.Office.Common/Security/Scripting", "MacroSecurityLevel", "3"),
    ("/org.openoffice.Office.Common/Security/Scripting", "BlockUntrustedRefererLinks", "true"),
)


def harden_profile(profile=None):
    """Put LO_SETTINGS into the profile's registrymodifications.xcu (made if missing); settings already there stay."""
    path = Path(profile or LO_PROFILE) / "user" / "registrymodifications.xcu"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.is_file() else (
        '<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
        'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n</oor:items>\n')
    missing = [f'<item oor:path="{where}"><prop oor:name="{name}" oor:op="fuse"><value>{value}</value></prop></item>\n'
               for where, name, value in LO_SETTINGS if f'oor:name="{name}"' not in text]
    if not missing:
        return
    if "</oor:items>" not in text:
        raise Rejected("libreoffice_profile_unreadable")
    part = path.with_name(path.name + ".part")
    part.write_text(text.replace("</oor:items>", "".join(missing) + "</oor:items>", 1), encoding="utf-8")
    part.replace(path)


def libreoffice(source, outdir, target="pdf"):
    """Convert one file with LibreOffice, headless, with CourseSync's own profile. Returns the new file.
    Its output is not read: with a pipe, Windows waited for soffice.bin to close it, so the 300 s limit never
    stopped a hung conversion (review 2026-12-05); now the whole program tree is stopped at the limit."""
    LO_PROFILE.mkdir(parents=True, exist_ok=True)
    harden_profile()
    convert_to = IMPRESS_PDF if target == "pdf" and Path(source).suffix.lower() in PRESENTATION else target
    args = [tools.require("soffice"), "--headless", "--norestore", "--nolockcheck", "--nodefault", "--nologo",
            "-env:UserInstallation=" + LO_PROFILE.as_uri(), "--convert-to", convert_to, "--outdir", str(outdir), str(source)]
    try:
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=not WINDOWS)
    except OSError as e:
        raise Rejected("libreoffice_failed", type(e).__name__) from None
    try:
        proc.wait(timeout=300)
    except subprocess.TimeoutExpired:
        stop_tree(proc)
        raise Rejected("libreoffice_failed", "TimeoutExpired") from None
    result = Path(outdir) / (Path(source).stem + "." + target)
    if not result.is_file() or result.stat().st_size == 0:
        raise Rejected("libreoffice_failed", "no output")
    return result


def xml(z, name):
    """Parse one XML part of an Office file. Refuses DOCTYPEs (entity tricks) and huge parts."""
    info = z.getinfo(name)
    if info.file_size > MAX_XML:
        raise Rejected("office_part_too_large", name)
    data = z.read(name)
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise Rejected("office_xml_doctype_refused", name)
    return ElementTree.fromstring(data)


def rels(z, part):
    """Relationship id -> target path (resolved inside the package) for one part."""
    folder, file = part.rsplit("/", 1) if "/" in part else ("", part)
    name = (folder + "/" if folder else "") + "_rels/" + file + ".rels"
    if name not in z.namelist():
        return {}
    out = {}
    for r in xml(z, name).findall("pr:Relationship", NS):
        target = r.get("Target", "")
        parts = (folder.split("/") if folder and not target.startswith("/") else []) + target.lstrip("/").split("/")
        stack = []
        for p in parts:
            if p == "..": stack and stack.pop()
            elif p and p != ".": stack.append(p)
        out[r.get("Id")] = ("/".join(stack), r.get("Type", ""))
    return out


def column_index(ref):
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def column_name(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26); s = chr(65 + r) + s
    return s


def cell_text(value):
    return value.replace("\r", " ").replace("\n", " ").strip()


def number_text(raw):
    """Excel stores 1.1 as '1.1000000000000001'; show the shortest form that means the same number."""
    try:
        f = float(raw)
    except ValueError:
        return raw
    return str(int(f)) if f.is_integer() and abs(f) < 1e15 else repr(f)


def excel_tables(path, name):
    """sheets.md text and the number of non-empty sheets (= units) of an .xlsx/.xlsm workbook."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in xml(z, "xl/sharedStrings.xml").findall("m:si", NS):
                # plain text <t>, or rich-text runs <r><t>; phonetic hints <rPh> are skipped
                shared.append("".join([t.text or "" for t in si.findall("m:t", NS)] + [t.text or "" for t in si.findall("m:r/m:t", NS)]))
        book = xml(z, "xl/workbook.xml")
        targets = rels(z, "xl/workbook.xml")
        sheets, empty = [], []
        budget = [MAX_TEXT]
        for s in book.findall("m:sheets/m:sheet", NS):
            target = targets.get(s.get("{%s}id" % NS["r"]), ("", ""))[0]
            if target not in names:
                continue   # a chart sheet or a missing part: no cells
            cells = {}
            for c in xml(z, target).iter("{%s}c" % NS["m"]):
                kind, v, f = c.get("t"), c.find("m:v", NS), c.find("m:f", NS)
                if kind == "inlineStr":
                    value = "".join(t.text or "" for t in c.iter("{%s}t" % NS["m"]))
                elif v is None or v.text is None:
                    value = ""
                elif kind == "s":
                    value = shared[int(v.text)]
                elif kind == "b":
                    value = "TRUE" if v.text == "1" else "FALSE"
                elif kind in (None, "n"):
                    value = number_text(v.text)
                else:
                    value = v.text
                if f is not None and f.text:
                    value = (value + " " if value else "") + "(=" + f.text + ")"
                if value.strip():
                    budget[0] -= len(value)
                    if budget[0] < 0:
                        raise Rejected("prepared_text_too_large")   # e.g. one long text repeated in every cell
                    ref = c.get("r")
                    cells[(int(re.search(r"\d+", ref).group(0)), column_index(ref))] = cell_text(value)
            title = s.get("name") + (" (hidden)" if s.get("state") in ("hidden", "veryHidden") else "")
            (sheets if cells else empty).append((title, cells))
        drawings = any(n.startswith(("xl/drawings/", "xl/charts/")) for n in names)
    out = [f"# {name} — sheets as text", "",
           "Prepared by CourseSync from the Excel file. Each non-empty sheet is one unit: sheet N = p. N.",
           "One line per row with only its filled cells: `- Row 4: A: text · C: 12`.",
           "Cells show their stored value; formulas follow in (=…). Dates may appear as Excel day numbers."]
    if drawings: out.append("The workbook also has charts or pictures, which are not shown here.")
    if empty: out.append("Empty sheets (not counted): " + ", ".join(t for t, _ in empty) + ".")
    for n, (title, cells) in enumerate(sheets, 1):
        out += ["", f"## Sheet {n} (p. {n}): {title}", ""]
        rows = {}
        for (row, col), value in sorted(cells.items()):
            rows.setdefault(row, []).append(f"{column_name(col)}: {value}")
        out += [f"- Row {row}: " + " · ".join(values) for row, values in rows.items()]
    return "\n".join(out) + "\n", len(sheets)


def paragraphs(element, ns):
    texts = []
    for p in element.iter("{%s}p" % NS[ns]):
        line = "".join(t.text or "" for t in p.iter("{%s}t" % NS[ns])).strip()
        if line: texts.append(line)
    return texts


def powerpoint_notes(path, name):
    """(notes.md text or None, hidden slide numbers) of a .pptx."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        order = rels(z, "ppt/presentation.xml")
        slides = [order[s.get("{%s}id" % NS["r"])][0] for s in xml(z, "ppt/presentation.xml").findall("p:sldIdLst/p:sldId", NS)]
        notes, hidden = [], []
        for n, slide in enumerate(slides, 1):
            if slide in names and xml(z, slide).get("show") == "0":
                hidden.append(n)
            for target, kind in rels(z, slide).values():
                if kind.endswith("/notesSlide") and target in names:
                    body = [sp for sp in xml(z, target).iter("{%s}sp" % NS["p"])
                            if any(ph.get("type") == "body" for ph in sp.iter("{%s}ph" % NS["p"]))]
                    text = [t for sp in body for t in paragraphs(sp, "a")]
                    if text: notes.append((n, text))
    if not notes and not hidden:
        return None, hidden
    out = [f"# {name} — speaker notes", "", "Prepared by CourseSync. Slide numbers are PowerPoint's."]
    if hidden:
        out.append("Hidden slides (in document.pdf too, so PDF page N is slide N; hidden when the teacher shows the deck): " + ", ".join(map(str, hidden)) + ".")
    for n, text in notes:
        out += ["", f"## Slide {n}", *text]
    return "\n".join(out) + "\n", hidden


def word_comments(path, name):
    """notes.md text with the document's comments (without author names), or None."""
    with zipfile.ZipFile(path) as z:
        if "word/comments.xml" not in z.namelist():
            return None
        comments = [" ".join(paragraphs(c, "w")) for c in xml(z, "word/comments.xml").findall("w:comment", NS)]
    comments = [c for c in comments if c]
    if not comments:
        return None
    return "\n".join([f"# {name} — comments", "", "Prepared by CourseSync. The page of each comment is not known.", ""]
                     + ["- " + c for c in comments]) + "\n"


# ---------- EPUB ----------

class _BookText(HTMLParser):
    """The text of one XHTML chapter: paragraphs, headings as '### …', printed page marks as '[book p. N]'."""
    BLOCK = {"p", "div", "br", "li", "tr", "blockquote", "section", "article", "table", "ul", "ol", "dd", "dt", "figcaption", "pre"}
    HEAD = {"h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "head", "svg"): self.skip += 1; return
        if tag in self.HEAD: self.parts.append("\n\n### ")
        elif tag in self.BLOCK: self.parts.append("\n\n")
        kind = (a.get("epub:type") or "") + " " + (a.get("role") or "")
        if "pagebreak" in kind:
            label = (a.get("title") or a.get("aria-label") or "").strip()
            if label: self.parts.append(f" [book p. {label}] ")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in ("script", "style", "head", "svg"): self.skip -= 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "svg"):
            self.skip = max(0, self.skip - 1); return
        if tag in self.HEAD or tag in self.BLOCK: self.parts.append("\n\n")

    def handle_data(self, data):
        if not self.skip: self.parts.append(data)


def chapter_paragraphs(data):
    p = _BookText()
    p.feed(data.decode("utf-8", errors="replace")); p.close()
    text = "".join(p.parts)
    return [" ".join(x.split()) for x in re.split(r"\n\s*\n", text) if x.strip()]


def paginate(paragraphs, size=PART_CHARS):
    """Parts of about `size` characters, cut between paragraphs (a very long paragraph between sentences)."""
    pieces = []
    for para in paragraphs:
        while len(para) > size:
            cut = para.rfind(". ", 0, size)
            cut = cut + 1 if cut > size // 3 else size
            pieces.append(para[:cut].strip()); para = para[cut:].strip()
        if para: pieces.append(para)
    parts, current, length = [], [], 0
    for piece in pieces:
        if current and length + len(piece) > size:
            parts.append(current); current, length = [], 0
        current.append(piece); length += len(piece) + 2
    if current: parts.append(current)
    return parts


def epub_text(path, name):
    """book.md text and its number of parts (= units) for an EPUB."""
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        member_paths(list(names))   # refuses absolute, '..' and other unsafe names
        container = xml(z, "META-INF/container.xml")
        rootfile = next((r.get("full-path") for r in container.iter() if r.tag.endswith("rootfile")), None)
        if not rootfile or rootfile not in names:
            raise Rejected("epub_package_missing")
        opf = xml(z, rootfile)
        base = rootfile.rsplit("/", 1)[0] + "/" if "/" in rootfile else ""
        items = {i.get("id"): (i.get("href"), i.get("media-type", "")) for i in opf.iter() if i.tag.endswith("}item")}
        refs = [r for r in opf.iter() if r.tag.endswith("}itemref")]
        # Reading order, then the parts outside it (linear="no": notes, answers), each once (review 2026-12-05: a
        # part listed 50 times made 50 copies, and non-linear parts were never read).
        spine = list(dict.fromkeys([r.get("idref") for r in refs if r.get("linear", "yes") != "no"]
                                   + [r.get("idref") for r in refs if r.get("linear", "yes") == "no"]))
        encrypted = set()
        if "META-INF/encryption.xml" in names:
            encrypted = {c.get("URI") for c in xml(z, "META-INF/encryption.xml").iter() if c.tag.endswith("}CipherReference")}
        title = next((t.text for t in opf.iter() if t.tag.endswith("}title") and t.text), None)
        paragraphs, chapters, size = [], 0, 0
        for idref in spine:
            href, kind = items.get(idref, (None, ""))
            if not href or "html" not in kind:
                continue
            # A link is relative to the package file and may be %-encoded ("../Text/ch%202.xhtml").
            part = posixpath.normpath(base + unquote(href.split("#")[0]))
            if part in encrypted or href in encrypted or unquote(href) in encrypted:
                raise Rejected("epub_drm_protected")   # copy-protected text cannot be read; never worked around
            if part not in names:
                raise Rejected("epub_part_missing", part)   # a chapter that cannot be found is never silently left out
            info = z.getinfo(part)
            if info.file_size > MAX_XML:
                raise Rejected("epub_part_too_large", part)
            found = chapter_paragraphs(z.read(part))
            size += sum(len(x) for x in found)
            if size > MAX_TEXT:
                raise Rejected("prepared_text_too_large")
            if found:
                chapters += 1; paragraphs += found
        pictures = any(n.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".svg")) for n in names)
    parts = paginate(paragraphs)
    if not parts:
        raise Rejected("epub_without_text")
    out = [f"# {name} — book text", "",
           "Prepared by CourseSync from the EPUB" + (f" \"{title}\"" if title else "") + f": {chapters} chapters in the book's reading order.",
           f"An EPUB has no fixed pages, so the text is cut into parts of about {PART_CHARS} characters (one printed page): part N = p. N.",
           "Chapter titles start with ###. Where the EPUB marks the printed book's pages, they appear as [book p. N]."]
    if pictures: out.append("The book's pictures are not shown here.")
    for n, part in enumerate(parts, 1):
        out += ["", f"## p. {n}", ""] + [x + "\n" for x in part]
    return "\n".join(out).rstrip("\n") + "\n", len(parts)


# ---------- making a preparation ----------

def copy_verified(source, destination, digest):
    shutil.copyfile(source, destination)
    if file_sha(destination) != digest:
        raise Rejected("original_changed_or_damaged", digest)


def unpack(zpath, work, rel, prefix="", depth=0, budget=None):
    """Readable members of a ZIP (and of ZIPs inside it, two levels deep) -> manifest member entries."""
    from .reading import file_format, DIRECT
    budget = budget if budget is not None else [MAX_GENERATED]
    members = []
    from .reading import READER_MAX
    with zipfile.ZipFile(zpath) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        seen, ready, over = set(), 0, 0
        for i in infos:
            name = prefix + i.filename
            parts = i.filename.replace("\\", "/").split("/")
            if parts[0] == "__MACOSX" or parts[-1].startswith("._"):
                continue   # a Mac's hidden copy of the file's details, not course material
            fmt = file_format(i.filename, None)
            if policy_for(i.filename) == "save_only" or fmt == "unsupported":
                continue   # not readable: saved inside the ZIP, never read (SOURCES.md §6)
            entry = {"path": name, "format": fmt, "sha256": None, "size": i.file_size}
            try:   # an odd name ("Icon\r", "Q?.pdf") is this member's problem, not the whole ZIP's (review 2026-12-05)
                key = member_paths([i.filename])[0].casefold()   # refuses absolute, '..' and other unsafe names
                unsafe = key in seen; seen.add(key)
            except Rejected:
                unsafe = True
            if ready >= MAX_MEMBERS and not unsafe:
                over += 1; continue
            if unsafe:
                entry["problem"] = "unsafe or repeated name inside the ZIP"
            elif i.flag_bits & 1:
                entry["problem"] = "password-protected member"
            elif i.file_size > MAX_FILE or i.file_size > budget[0]:
                entry["problem"] = "member too large"
            elif fmt == "zip" and depth >= 2:
                entry["problem"] = "ZIP nested too deep"
            elif fmt not in DIRECT and fmt != "zip":
                entry["problem"] = f"{fmt} file inside a ZIP is not prepared yet"
            elif fmt == "pdf" and i.file_size > READER_MAX:
                entry["problem"] = "PDF over 100 MB inside a ZIP"
            if "problem" in entry:
                members.append(entry); continue
            ready += 1
            budget[0] -= i.file_size
            temp = work / ("part-" + uid("M"))
            with z.open(i) as src, temp.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            if temp.stat().st_size != i.file_size:
                raise Rejected("zip_member_size_mismatch", name)
            digest = file_sha(temp)
            if fmt == "zip":
                members += unpack(temp, work, rel, name + "/", depth + 1, budget)
                temp.unlink(); continue
            final = work / "members" / (digest + Path(i.filename).suffix.lower())
            final.parent.mkdir(exist_ok=True)
            if final.exists(): temp.unlink()
            else: temp.rename(final)
            members.append({**entry, "sha256": digest, "open": rel + "/members/" + final.name})
    if over:   # a ZIP of thousands of small files must not become thousands of reading jobs
        members.append({"path": prefix + f"({over} more files)", "format": "zip", "sha256": None, "size": 0,
                        "problem": f"more than {MAX_MEMBERS} readable files in one ZIP: the other {over} are not prepared"})
    return members


def prepare_one(paths, item, convert=libreoffice, render=pdftoppm):
    """Build data/prepared/<sha256>/ for one catalog item. Returns its manifest."""
    digest, fmt, name = item["sha256"], item["format"], item["name"]
    rel = f"data/prepared/{digest}"
    final, work = paths.inside(rel), paths.inside(f"data/prepared/.work-{uid('W')}")
    work.mkdir(parents=True)
    manifest = {"sha256": digest, "format": fmt, "name": name, "prepared_at": now(), "problem": None,
                "open": None, "extra": None, "units": None, "members": [], "files": []}
    try:
        source = paths.inside(item["original"])
        suffix = Path(name).suffix.lower() or source.suffix.lower()
        try:
            if fmt == "zip":
                manifest["tool"] = "python zipfile"
                manifest["members"] = unpack(source, work, rel)
            else:
                copy = work / ("input" + ("" if fmt == "unnamed" else suffix))   # an unnamed file's "ending" may be anything
                copy_verified(source, copy, digest)
                if fmt == "illustrator":
                    manifest["tool"] = "verified copy (the .ai file is PDF-compatible)"
                    with copy.open("rb") as f:
                        if f.read(5) != b"%PDF-":
                            raise Rejected("illustrator_not_pdf_compatible")
                    copy.rename(work / "document.pdf"); manifest["open"] = rel + "/document.pdf"
                elif fmt == "unnamed":
                    from .reading import READER_MAX, sniff
                    kind = sniff(copy)
                    if kind is None:
                        raise Rejected("unknown_file_signature")
                    if kind == "pdf" and copy.stat().st_size > READER_MAX:
                        raise Rejected("unnamed_pdf_over_100_mb")   # rare; said, never guessed
                    manifest["tool"] = f"verified copy (no usable name ending; the first bytes show a {kind.upper()})"
                    target = "document.pdf" if kind == "pdf" else "picture." + kind
                    copy.rename(work / target); manifest["open"] = rel + "/" + target
                    if kind != "pdf": manifest["units"] = 1
                elif fmt == "large-pdf":
                    manifest["tool"] = f"Poppler pdftoppm -> JPEG pages (long side {PAGE_PIXELS} px) -> PDF"
                    pictures = render(copy, work)
                    pictures_pdf(pictures, work / "document.pdf"); manifest["open"] = rel + "/document.pdf"
                    for picture in pictures: Path(picture).unlink()
                elif fmt == "epub":
                    manifest["tool"] = "python zipfile + html.parser"
                    text, manifest["units"] = epub_text(copy, name)
                    (work / "book.md").write_text(text, encoding="utf-8"); manifest["open"] = rel + "/book.md"
                elif fmt == "excel":
                    manifest["tool"] = "python zipfile + xml"
                    if suffix not in (".xlsx", ".xlsm"):
                        copy = convert(copy, work, "xlsx"); manifest["tool"] = "LibreOffice -> xlsx, then python"
                    text, manifest["units"] = excel_tables(copy, name)
                    if not manifest["units"]:
                        raise Rejected("no_non_empty_sheets")
                    (work / "sheets.md").write_text(text, encoding="utf-8"); manifest["open"] = rel + "/sheets.md"
                else:
                    manifest["tool"] = "LibreOffice -> pdf"
                    convert(copy, work, "pdf").rename(work / "document.pdf"); manifest["open"] = rel + "/document.pdf"
                    extra = None
                    if suffix in (".pptx", ".ppsx"):
                        extra, manifest["hidden_slides"] = powerpoint_notes(copy, name)
                    elif suffix == ".docx":
                        extra = word_comments(copy, name)
                    if extra:
                        (work / "notes.md").write_text(extra, encoding="utf-8"); manifest["extra"] = rel + "/notes.md"
                for p in work.glob("input*"):
                    p.unlink()   # the copy of the original is not kept
        # zlib.error, EOFError, NotImplementedError (e.g. Deflate64), RuntimeError (encrypted): a damaged or unusual
        # file is that file's problem, never a crash of the whole command (review 2026-12-05).
        except (Rejected, zipfile.BadZipFile, ElementTree.ParseError, KeyError, ValueError, IndexError, TypeError, AttributeError,
                zlib.error, EOFError, NotImplementedError, RuntimeError) as e:
            if isinstance(e, Rejected) and e.code == "tool_missing":
                raise   # a missing LibreOffice/Poppler is the computer's problem: never recorded as this file's
            code = e.code + (": " + e.detail if getattr(e, "detail", "") else "") if isinstance(e, Rejected) else type(e).__name__
            manifest.update(problem="could not prepare: " + code, open=None, extra=None, units=None, members=[])
            for p in list(work.iterdir()):
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in sorted(x for x in work.rglob("*") if x.is_file()):
            manifest["files"].append({"path": rel + "/" + p.relative_to(work).as_posix(), "sha256": file_sha(p), "size": p.stat().st_size})
        (work / MANIFEST).write_bytes(encoded(manifest))
        if final.exists():
            if (final / MANIFEST).is_file():
                raise Rejected("already_prepared", digest)
            shutil.rmtree(final)   # an unfinished earlier preparation (no manifest): our own leftovers
        work.rename(final)
    finally:
        if work.exists(): shutil.rmtree(work)
    return manifest


def prepare(root, limit=None, retry_problems=False, redo=(), convert=libreoffice):
    """CLI entry: prepare every Word, PowerPoint, Excel and ZIP content that needs it.

    `redo` lists checksum beginnings (≥ 8 characters) whose prepared copy is built again, e.g. after a
    converter was improved. Only data/prepared/<sha256>/ of a known content is replaced; originals never.
    """
    from .common import Paths
    from .guard import Mutex
    from .ledger import Ledger
    from .reading import catalog
    mutex = Mutex(root)
    if not mutex.acquired:
        mutex.close()
        raise Rejected("project_mutex_busy")
    try:
        paths = Paths(root)
        ledger = Ledger(root)
        try:
            contents = catalog(ledger, paths, pages=lambda p: 1, prepared=prepared)
        finally:
            ledger.close()
        todo, again = [], set()
        for prefix in redo:
            hits = [d for d, i in contents.items() if d.startswith(prefix) and i["format"] in NEEDS_PREPARE and not i.get("parent")]
            if len(prefix) < 8 or len(hits) != 1:
                raise Rejected("redo_needs_one_known_content", prefix)
            again.add(hits[0])
        for item in contents.values():
            if item["format"] not in NEEDS_PREPARE or item.get("parent"):
                continue
            if item["sha256"] in again:
                todo.append({**item, "redo": True}); continue
            manifest = load_manifest(paths, item["sha256"])
            if manifest is None or (retry_problems and manifest.get("problem")):
                todo.append(item)
            elif not manifest.get("problem") and prepared(paths, item["sha256"], item["format"], lambda p: 1) is None:
                todo.append({**item, "damaged": True})
        todo.sort(key=lambda i: (i["tier"], i["name"]))
        done, problems = [], []
        for item in todo[:limit]:
            if item.get("damaged"):
                problems.append({"sha256": item["sha256"], "name": item["name"], "problem": "prepared copy damaged; not replaced automatically"}); continue
            old = paths.inside(f"data/prepared/{item['sha256']}")
            if item.get("redo") or (retry_problems and (old / MANIFEST).is_file() and load_manifest(paths, item["sha256"]).get("problem")):
                if old.exists():
                    # never delete a good prepared copy that this computer cannot rebuild ("unnamed" and "illustrator" need no tool;
                    # a large PDF needs only Poppler)
                    if convert is libreoffice and item["format"] == "large-pdf":
                        tools.require("pdftoppm")
                    elif convert is libreoffice and item["format"] not in ("unnamed", "illustrator"):
                        tools.require("soffice"); tools.require("pdftoppm")
                    shutil.rmtree(old)
            m = prepare_one(paths, item, convert)
            row = {"sha256": item["sha256"], "name": item["name"], "format": item["format"]}
            if m["problem"]: problems.append({**row, "problem": m["problem"]})
            else: done.append({**row, "units": m["units"], "members": len([x for x in m["members"] if not x.get("problem")]),
                               "member_problems": [x["path"] + ": " + x["problem"] for x in m["members"] if x.get("problem")]})
        return {"prepared": done, "problems": problems, "still_to_prepare": max(0, len(todo) - len(todo[:limit]))}
    finally:
        mutex.close()
