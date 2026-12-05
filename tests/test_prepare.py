"""Prepared copies (M3 step 2): Office -> PDF, Excel -> text tables, ZIP -> readable members; originals untouched."""
import io
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Paths, Rejected, sha
from coursesync import prepare as prep
import test_m2 as fixtures

M = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def package(parts):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return buffer.getvalue()


def workbook():
    return package({
        "xl/workbook.xml": f'<workbook {M}><sheets><sheet name="Data" sheetId="1" r:id="rId1"/><sheet name="Blank" sheetId="2" r:id="rId2"/>'
                           f'<sheet name="Secret" sheetId="3" state="hidden" r:id="rId3"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships {REL}><Relationship Id="rId1" Type="x/worksheet" Target="worksheets/sheet1.xml"/>'
                                      f'<Relationship Id="rId2" Type="x/worksheet" Target="worksheets/sheet2.xml"/>'
                                      f'<Relationship Id="rId3" Type="x/worksheet" Target="/xl/worksheets/sheet3.xml"/></Relationships>',
        "xl/sharedStrings.xml": f'<sst {M}><si><t>Deadline</t></si><si><r><t>16 Oct</t></r><r><t> 23:59</t></r></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet {M}><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
                                    f'<row r="3"><c r="A3"><v>1.1000000000000001</v></c><c r="C3"><f>A3*2</f><v>4</v></c><c r="D3" t="b"><v>1</v></c></row></sheetData></worksheet>',
        "xl/worksheets/sheet2.xml": f'<worksheet {M}><sheetData/></worksheet>',
        "xl/worksheets/sheet3.xml": f'<worksheet {M}><sheetData><row r="1"><c r="B1" t="inlineStr"><is><t>a|b</t></is></c></row></sheetData></worksheet>'})


def slides():
    return package({
        "ppt/presentation.xml": f'<p:presentation {P}><p:sldIdLst><p:sldId id="256" r:id="rId2"/><p:sldId id="257" r:id="rId3"/></p:sldIdLst></p:presentation>',
        "ppt/_rels/presentation.xml.rels": f'<Relationships {REL}><Relationship Id="rId2" Type="x/slide" Target="slides/slide9.xml"/>'
                                           f'<Relationship Id="rId3" Type="x/slide" Target="slides/slide1.xml"/></Relationships>',
        "ppt/slides/slide9.xml": f'<p:sld {P}/>',
        "ppt/slides/slide1.xml": f'<p:sld {P} show="0"/>',
        "ppt/slides/_rels/slide9.xml.rels": f'<Relationships {REL}><Relationship Id="rId1" Type="x/notesSlide" Target="../notesSlides/notesSlide4.xml"/></Relationships>',
        "ppt/notesSlides/notesSlide4.xml": f'<p:notes {P}><p:cSld><p:spTree><p:sp><p:nvSpPr><p:nvPr><p:ph type="body"/></p:nvPr></p:nvSpPr>'
                                           f'<p:txBody><a:p><a:r><a:t>Hand in by Friday</a:t></a:r></a:p></p:txBody></p:sp>'
                                           f'<p:sp><p:nvSpPr><p:nvPr><p:ph type="sldNum"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>1</a:t></a:r></a:p></p:txBody></p:sp>'
                                           f'</p:spTree></p:cSld></p:notes>'})


def document():
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    return package({"word/document.xml": f"<w:document {W}/>",
                    "word/comments.xml": f'<w:comments {W}><w:comment w:author="Prof X"><w:p><w:r><w:t>Use A3 format</w:t></w:r></w:p></w:comment></w:comments>'})


def fake_convert(source, outdir, target="pdf"):
    out = Path(outdir) / (Path(source).stem + "." + target)
    out.write_bytes(fixtures.PDF); return out


class PrepareCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="prep-", dir=fixtures.TEST_ROOT)); self.paths = Paths(self.root)

    def tearDown(self):
        assert self.root.resolve().is_relative_to(fixtures.TEST_ROOT.resolve()); shutil.rmtree(self.root)

    def original(self, data, suffix, name, fmt):
        digest = sha(data)
        p = self.root / "data/originals" / digest / ("original" + suffix)
        p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
        return {"sha256": digest, "format": fmt, "name": name, "original": self.paths.rel(p)}

    def test_excel_tables(self):
        p = self.root / "book.xlsx"; p.write_bytes(workbook())
        text, units = prep.excel_tables(p, "book.xlsx")
        self.assertEqual(units, 2)
        self.assertIn("## Sheet 1 (p. 1): Data", text); self.assertIn("## Sheet 2 (p. 2): Secret (hidden)", text)
        self.assertIn("- Row 1: A: Deadline · C: 16 Oct 23:59\n", text)
        self.assertIn("- Row 3: A: 1.1 · C: 4 (=A3*2) · D: TRUE\n", text)
        self.assertIn("- Row 1: B: a|b\n", text); self.assertIn("Empty sheets (not counted): Blank.", text)

    def test_prepare_excel(self):
        item = self.original(workbook(), ".xlsx", "book.xlsx", "excel")
        m = prep.prepare_one(self.paths, item, fake_convert)
        self.assertIsNone(m["problem"]); self.assertEqual(m["units"], 2)
        folder = self.root / "data/prepared" / item["sha256"]
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["manifest.json", "sheets.md"])   # no copy of the original kept
        self.assertEqual(prep.prepared(self.paths, item["sha256"], "excel", lambda p: 99)["pages"], 2)
        self.assertEqual(sha((self.root / item["original"]).read_bytes()), item["sha256"])
        self.assertEqual([p.name for p in (self.root / "data/prepared").iterdir()], [item["sha256"]])   # no work folder left
        with self.assertRaises(Rejected): prep.prepare_one(self.paths, item, fake_convert)   # never rebuilt over a finished one

    def test_prepare_word_with_comments(self):
        item = self.original(document(), ".docx", "brief.docx", "word")
        m = prep.prepare_one(self.paths, item, fake_convert)
        self.assertEqual(m["open"], f"data/prepared/{item['sha256']}/document.pdf")
        notes = (self.root / m["extra"]).read_text(encoding="utf-8")
        self.assertIn("- Use A3 format", notes); self.assertNotIn("Prof X", notes)
        self.assertEqual(prep.prepared(self.paths, item["sha256"], "word", lambda p: 4), {"open": m["open"], "extra": m["extra"], "pages": 4})

    def test_pdf_compatible_illustrator_file_becomes_a_pdf_copy(self):
        item = self.original(fixtures.PDF, ".ai", "EX3_Layout.ai", "illustrator")
        m = prep.prepare_one(self.paths, item, fake_convert)
        self.assertIsNone(m["problem"]); self.assertEqual(m["open"], f"data/prepared/{item['sha256']}/document.pdf")
        self.assertEqual((self.root / m["open"]).read_bytes(), fixtures.PDF)
        other = self.original(b"%!PS-Adobe-3.0 old Illustrator\n", ".ai", "old.ai", "illustrator")
        self.assertEqual(prep.prepare_one(self.paths, other, fake_convert)["problem"], "could not prepare: illustrator_not_pdf_compatible")

    def test_a_file_without_a_name_ending_is_read_by_its_first_bytes(self):
        """D83, real 2026-12-04: two e-mail attachments named without ".pdf" / ".jpg" (sent as octet-stream)."""
        pdf = self.original(fixtures.PDF, ".bin", "2026-11-09 book", "unnamed")
        m = prep.prepare_one(self.paths, pdf, fake_convert)
        self.assertIsNone(m["problem"]); self.assertEqual(m["open"], f"data/prepared/{pdf['sha256']}/document.pdf")
        self.assertEqual((self.root / m["open"]).read_bytes(), fixtures.PDF)
        self.assertEqual(prep.prepared(self.paths, pdf["sha256"], "unnamed", lambda p: 3)["pages"], 3)
        jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 20 + b"\xff\xd9"
        photo = self.original(jpeg, ".bin", "2026-11-11 objects", "unnamed")
        m = prep.prepare_one(self.paths, photo, fake_convert)
        self.assertEqual(m["open"], f"data/prepared/{photo['sha256']}/picture.jpg"); self.assertEqual(m["units"], 1)
        self.assertEqual(prep.prepared(self.paths, photo["sha256"], "unnamed", lambda p: 1 / 0)["pages"], 1)   # a picture: no pdfinfo
        png = self.original(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16, ".bin", "scan", "unnamed")
        self.assertTrue(prep.prepare_one(self.paths, png, fake_convert)["open"].endswith("/picture.png"))
        other = self.original(b"GIF89a....", ".bin", "anim", "unnamed")   # never guessed: only PDF, JPEG and PNG
        self.assertEqual(prep.prepare_one(self.paths, other, fake_convert)["problem"], "could not prepare: unknown_file_signature")
        self.assertEqual(sha((self.root / pdf["original"]).read_bytes()), pdf["sha256"])   # the original is untouched
        odd = self.original(fixtures.PDF + b"%odd\n", ".bin", 'Scan 12.11 v2?"*', "unnamed")   # a "name ending" Windows refuses
        self.assertIsNone(prep.prepare_one(self.paths, odd, fake_convert)["problem"])
        from coursesync import reading
        big = self.original(fixtures.PDF + b"%big\n", ".bin", "big", "unnamed")
        limit, reading.READER_MAX = reading.READER_MAX, 10
        try:
            self.assertEqual(prep.prepare_one(self.paths, big, fake_convert)["problem"], "could not prepare: unnamed_pdf_over_100_mb")
        finally:
            reading.READER_MAX = limit

    def test_large_pdf_becomes_a_smaller_copy_with_the_same_pages(self):
        item = self.original(fixtures.PDF, ".pdf", "HMA images 09.pdf", "large-pdf")
        # a JPEG frame header is all pictures_pdf needs: 300 x 200 pixels, 3 colours
        picture = b"\xff\xd8\xff\xc0\x00\x11\x08\x00\xc8\x01\x2c\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01\xff\xd9"
        def render(source, outdir):
            out = [Path(outdir) / f"page-{n}.jpg" for n in (1, 2)]
            for p in out: p.write_bytes(picture)
            return out
        m = prep.prepare_one(self.paths, item, fake_convert, render)
        self.assertIsNone(m["problem"])
        folder = self.root / "data/prepared" / item["sha256"]
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["document.pdf", "manifest.json"])   # pictures not kept
        pdf = (folder / "document.pdf").read_bytes()
        self.assertTrue(pdf.startswith(b"%PDF-1.4")); self.assertIn(b"/Count 2", pdf); self.assertIn(b"/Width 300 /Height 200", pdf)
        from coursesync.reading import pdf_pages
        from coursesync.tools import find
        if find("pdfinfo"):
            self.assertEqual(pdf_pages(folder / "document.pdf"), 2)   # Poppler opens the hand-written PDF

    def test_powerpoint_notes_follow_slide_order(self):
        p = self.root / "talk.pptx"; p.write_bytes(slides())
        text, hidden = prep.powerpoint_notes(p, "talk.pptx")
        self.assertEqual(hidden, [2]); self.assertIn("## Slide 1\nHand in by Friday", text); self.assertNotIn("\n1\n", text)

    def test_zip_members(self):
        inner = package({"map.pdf": fixtures.PDF.replace(b"%%EOF", b"% inner\n%%EOF")})
        data = package({"docs/legend.pdf": fixtures.PDF, "style.qml": "<qgis/>", "data.gpkg": "x", "notes.txt": "hello",
                        "nested.zip": inner, "brief.docx": document()})
        item = self.original(data, ".zip", "layers.zip", "zip")
        m = prep.prepare_one(self.paths, item, fake_convert)
        got = {x["path"]: x for x in m["members"]}
        self.assertEqual(sorted(got), ["brief.docx", "docs/legend.pdf", "nested.zip/map.pdf", "notes.txt"])
        self.assertEqual(got["docs/legend.pdf"]["sha256"], sha(fixtures.PDF))
        self.assertEqual(got["brief.docx"]["problem"], "word file inside a ZIP is not prepared yet")
        form = prep.prepared(self.paths, item["sha256"], "zip", lambda p: 1)
        self.assertEqual(len(form["members"]), 4)
        self.assertTrue((self.root / got["nested.zip/map.pdf"]["open"]).is_file())

    def test_an_unsafe_member_name_is_that_members_problem(self):
        """Review 2026-12-05: one odd name used to refuse the whole ZIP; the other files are read now."""
        item = self.original(package({"../evil.pdf": fixtures.PDF, "good.pdf": fixtures.PDF + b" ",
                                      "__MACOSX/._good.pdf": b"mac details", "._x.pdf": b"mac details"}), ".zip", "bad.zip", "zip")
        m = prep.prepare_one(self.paths, item, fake_convert)
        self.assertIsNone(m["problem"])
        got = {x["path"]: x for x in m["members"]}
        self.assertEqual(sorted(got), ["../evil.pdf", "good.pdf"])   # the Mac's hidden detail files are skipped
        self.assertEqual(got["../evil.pdf"]["problem"], "unsafe or repeated name inside the ZIP")
        self.assertIsNone(got["../evil.pdf"]["sha256"])
        self.assertFalse((self.root / "data/evil.pdf").exists())

    def test_a_zip_of_thousands_of_files_is_capped(self):
        files = {f"q{n}.txt": f"answer {n}".encode() for n in range(12)}
        item = self.original(package(files), ".zip", "many.zip", "zip")
        old = prep.MAX_MEMBERS; prep.MAX_MEMBERS = 5
        try: m = prep.prepare_one(self.paths, item, fake_convert)
        finally: prep.MAX_MEMBERS = old
        ready = [x for x in m["members"] if x["sha256"]]
        self.assertEqual(len(ready), 5)
        self.assertIn("the other 7 are not prepared", m["members"][-1]["problem"])

    def test_a_damaged_zip_member_is_this_files_problem(self):
        data = bytearray(package({"a.pdf": fixtures.PDF * 50}))
        for magic, at in ((b"PK\x03\x04", 8), (b"PK\x01\x02", 10)):   # say "Deflate64" (method 9): NotImplementedError
            i = data.index(magic); data[i + at:i + at + 2] = (9).to_bytes(2, "little")
        item = self.original(bytes(data), ".zip", "damaged.zip", "zip")
        m = prep.prepare_one(self.paths, item, fake_convert)
        self.assertTrue(m["problem"].startswith("could not prepare: "), m["problem"])

    def test_a_workbook_that_makes_too_much_text_is_refused(self):
        item = self.original(workbook(), ".xlsx", "book.xlsx", "excel")
        old = prep.MAX_TEXT; prep.MAX_TEXT = 5
        try: m = prep.prepare_one(self.paths, item, fake_convert)
        finally: prep.MAX_TEXT = old
        self.assertEqual(m["problem"], "could not prepare: prepared_text_too_large")

    def test_slides_are_converted_with_their_hidden_slides(self):
        from unittest.mock import patch
        calls = []
        class Proc:
            pid = 1
            def __init__(self, args, **kw): calls.append(args); Path(args[-2], Path(args[-1]).stem + ".pdf").write_bytes(fixtures.PDF)
            def wait(self, timeout=None): return 0
        src = self.root / "deck.pptx"; src.write_bytes(slides())
        with patch.object(prep.tools, "require", return_value="soffice"), patch.object(prep.subprocess, "Popen", Proc), \
                patch.object(prep, "LO_PROFILE", self.root / "lo-profile"):
            prep.libreoffice(src, self.root)
            prep.libreoffice(self.root / "deck.docx", self.root) if (self.root / "deck.docx").write_bytes(b"x") else None
        self.assertIn(prep.IMPRESS_PDF, calls[0])
        settings = (self.root / "lo-profile/user/registrymodifications.xcu").read_text(encoding="utf-8")
        self.assertIn('oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value>', settings)   # no macros, ever
        prep.harden_profile(self.root / "lo-profile")
        self.assertEqual((self.root / "lo-profile/user/registrymodifications.xcu").read_text(encoding="utf-8"), settings)   # once
        self.assertIn("pdf", calls[1]); self.assertNotIn(prep.IMPRESS_PDF, calls[1])

    def test_changed_original_is_refused(self):
        item = self.original(workbook(), ".xlsx", "book.xlsx", "excel")
        (self.root / item["original"]).write_bytes(b"other bytes")
        self.assertEqual(prep.prepare_one(self.paths, item, fake_convert)["problem"], "could not prepare: original_changed_or_damaged: " + item["sha256"])

    def test_conversion_failure_is_recorded(self):
        def broken(source, outdir, target="pdf"): raise Rejected("libreoffice_failed", "no output")
        item = self.original(document(), ".docx", "brief.docx", "word")
        m = prep.prepare_one(self.paths, item, broken)
        self.assertEqual(m["problem"], "could not prepare: libreoffice_failed: no output"); self.assertEqual(m["files"], [])

    def test_doctype_is_refused(self):
        bad = package({"xl/workbook.xml": '<!DOCTYPE x [<!ENTITY a "aaaa">]><workbook/>'})
        item = self.original(bad, ".xlsx", "bad.xlsx", "excel")
        self.assertEqual(prep.prepare_one(self.paths, item, fake_convert)["problem"], "could not prepare: office_xml_doctype_refused: xl/workbook.xml")

    def test_command_prepares_once_and_redo_rebuilds(self):
        from unittest.mock import patch
        item = {**self.original(workbook(), ".xlsx", "book.xlsx", "excel"), "tier": 1}
        class NoLedger:
            def __init__(self, root): pass
            def close(self): pass
        with patch("coursesync.ledger.Ledger", NoLedger), patch("coursesync.reading.catalog", lambda *a, **k: {item["sha256"]: item}):
            first = prep.prepare(self.root, convert=fake_convert)
            self.assertEqual([x["units"] for x in first["prepared"]], [2])
            self.assertEqual(prep.prepare(self.root, convert=fake_convert)["prepared"], [])   # finished: left alone
            manifest = self.root / "data/prepared" / item["sha256"] / "manifest.json"
            manifest.write_bytes(manifest.read_bytes().replace(b'"units":2', b'"units":7'))   # mark the old build
            again = prep.prepare(self.root, redo=[item["sha256"][:8]], convert=fake_convert)
            self.assertEqual(len(again["prepared"]), 1); self.assertIn(b'"units":2', manifest.read_bytes())
            with self.assertRaises(Rejected): prep.prepare(self.root, redo=["abc"], convert=fake_convert)
            def no_tool(name): raise Rejected("tool_missing", "LibreOffice is not installed")
            with patch("coursesync.tools.require", no_tool), self.assertRaises(Rejected) as e:
                prep.prepare(self.root, redo=[item["sha256"][:8]])   # the real converter, missing on this computer
            self.assertEqual(e.exception.code, "tool_missing"); self.assertTrue(manifest.is_file())   # the good copy is kept

    def test_redoing_a_large_pdf_needs_only_poppler(self):
        """Review 2026-12-04: a large PDF's smaller copy is made with pdftoppm alone; LibreOffice is not asked for."""
        from unittest.mock import patch
        item = {**self.original(fixtures.PDF, ".pdf", "big.pdf", "large-pdf"), "tier": 1}
        (self.root / "data/prepared" / item["sha256"]).mkdir(parents=True)
        asked = []
        class NoLedger:
            def __init__(self, root): pass
            def close(self): pass
        with patch("coursesync.ledger.Ledger", NoLedger), patch("coursesync.reading.catalog", lambda *a, **k: {item["sha256"]: item}),                 patch("coursesync.tools.require", asked.append),                 patch("coursesync.prepare.prepare_one", lambda paths, i, convert: {"problem": "stopped here", "units": 0, "members": []}):
            prep.prepare(self.root, redo=[item["sha256"][:8]])
        self.assertEqual(asked, ["pdftoppm"])

    def test_damaged_prepared_copy_is_not_trusted(self):
        item = self.original(workbook(), ".xlsx", "book.xlsx", "excel")
        prep.prepare_one(self.paths, item, fake_convert)
        (self.root / "data/prepared" / item["sha256"] / "sheets.md").write_text("changed", encoding="utf-8")
        self.assertIsNone(prep.prepared(self.paths, item["sha256"], "excel"))


if __name__ == "__main__": unittest.main()
