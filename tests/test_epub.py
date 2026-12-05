"""EPUB e-books (2026-11-05): prepared as book.md in reading order, about one printed page per part."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Paths, sha
from coursesync import prepare as prep
from coursesync import reading
import test_m2 as fixtures
from test_prepare import package

CONTAINER = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
             '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')


def opf(spine):
    items = "".join(f'<item id="{i}" href="{h}" media-type="application/xhtml+xml"/>' for i, h in spine)
    refs = "".join(f'<itemref idref="{i}"/>' for i, _ in spine)
    return (f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:title>Seeing Like a Test</dc:title></metadata><manifest>{items}'
            f'<item id="cover" href="cover.jpg" media-type="image/jpeg"/></manifest><spine>{refs}</spine></package>')


def chapter(title, paragraphs, page=None):
    mark = f'<span epub:type="pagebreak" title="{page}"/>' if page else ""
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return (f'<?xml version="1.0"?><!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
            f'<head><title>x</title><style>p {{ color: red }}</style></head><body>{mark}<h1>{title}</h1>{body}'
            f'<script>alert("never run")</script></body></html>')


def book(chapters=None, extra=None):
    chapters = chapters or [("c2", "ch2.xhtml", chapter("Chapter Two", ["Second chapter text."])),
                            ("c1", "ch1.xhtml", chapter("Chapter One", ["Cities are &amp; remain plural.", "A second paragraph."], page=41))]
    order = sorted(chapters, key=lambda c: c[0])   # spine order c1, c2 (not the order in the ZIP)
    parts = {"mimetype": "application/epub+zip", "META-INF/container.xml": CONTAINER,
             "OEBPS/content.opf": opf([(i, h) for i, h, _ in order]), "OEBPS/cover.jpg": b"\xff\xd8 jpeg"}
    parts.update({"OEBPS/" + h: d for _, h, d in chapters})
    parts.update(extra or {})
    return package(parts)


class Epub(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="epub-", dir=fixtures.TEST_ROOT)); self.paths = Paths(self.root)

    def tearDown(self):
        assert self.root.resolve().is_relative_to(fixtures.TEST_ROOT.resolve()); shutil.rmtree(self.root)

    def original(self, data):
        digest = sha(data)
        p = self.root / "data/originals" / digest / "original.epub"
        p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
        return {"sha256": digest, "format": "epub", "name": "Book.epub", "original": self.paths.rel(p)}

    def test_text_follows_the_spine_with_headings_and_book_pages(self):
        p = self.root / "b.epub"; p.write_bytes(book())
        text, units = prep.epub_text(p, "Book.epub")
        self.assertEqual(units, 1)
        self.assertIn('"Seeing Like a Test": 2 chapters', text); self.assertIn("pictures are not shown", text)
        self.assertLess(text.index("Chapter One"), text.index("Chapter Two"))
        self.assertIn("[book p. 41]", text); self.assertIn("### Chapter One", text)
        self.assertIn("Cities are & remain plural.", text)
        self.assertNotIn("never run", text); self.assertNotIn("color: red", text)

    def test_long_book_is_cut_into_numbered_parts(self):
        sentence = "This sentence is about urban life. " * 40          # ~1,400 characters per paragraph
        p = self.root / "b.epub"
        p.write_bytes(book([("c1", "ch1.xhtml", chapter("One", [sentence] * 10))]))
        text, units = prep.epub_text(p, "Book.epub")
        self.assertGreaterEqual(units, 5)
        for n in range(1, units + 1): self.assertIn(f"\n## p. {n}\n", text)
        sizes = [len(x) for x in text.split("\n## p. ")[1:]]
        self.assertTrue(all(s < prep.PART_CHARS + 200 for s in sizes), sizes)

    def test_prepare_one_writes_book_md(self):
        item = self.original(book())
        m = prep.prepare_one(self.paths, item, None)
        self.assertIsNone(m["problem"]); self.assertEqual(m["units"], 1); self.assertTrue(m["open"].endswith("/book.md"))
        folder = self.root / "data/prepared" / item["sha256"]
        self.assertEqual(sorted(x.name for x in folder.iterdir()), ["book.md", "manifest.json"])   # no copy of the original kept
        self.assertEqual(prep.prepared(self.paths, item["sha256"], "epub", lambda p: 99)["pages"], 1)

    def test_drm_protected_book_is_a_problem_not_garbage(self):
        enc = ('<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
               '<enc:EncryptedData><enc:CipherData><enc:CipherReference URI="OEBPS/ch1.xhtml"/></enc:CipherData></enc:EncryptedData></encryption>')
        m = prep.prepare_one(self.paths, self.original(book(extra={"META-INF/encryption.xml": enc})), None)
        self.assertEqual(m["problem"], "could not prepare: epub_drm_protected")

    def test_book_without_text_is_a_problem(self):
        m = prep.prepare_one(self.paths, self.original(book([("c1", "ch1.xhtml", "<html><body><img src='a.png'/></body></html>")])), None)
        self.assertEqual(m["problem"], "could not prepare: epub_without_text")

    def test_epub_is_a_reference_book_and_waits_with_the_backlog(self):
        self.assertEqual(reading.file_format("Book.epub", "application/octet-stream"), "epub")
        self.assertEqual(reading.tier("E-mail", "2026-11-05 Rossi - Reading the City.epub"), 4)
        def content(name, tier, pages):
            return {"format": "pdf", "problem": None, "course": "up", "tier": tier, "name": name, "source": "x", "open": "x",
                    "pages": pages, "first_seen": "2026-11-05", "places": [{}]}
        items, _, _ = reading.queue({"a" * 64: content("book.epub", 4, 150), "b" * 64: content("old brief.pdf", 1, 3)}, {})
        self.assertEqual([i["name"] for i in items], ["old brief.pdf", "book.epub"])

class EpubReview(unittest.TestCase):
    """Review 2026-12-05: links relative to the package, %-encoded names, repeated and non-linear parts."""
    def text(self, opf_xml, parts):
        files = {"mimetype": "application/epub+zip", "META-INF/container.xml": CONTAINER, "OEBPS/content.opf": opf_xml}
        files.update(parts)
        root = Path(tempfile.mkdtemp(prefix="epub-", dir=fixtures.TEST_ROOT))
        try:
            p = root / "b.epub"; p.write_bytes(package(files))
            return prep.epub_text(p, "Book.epub")
        finally:
            shutil.rmtree(root)

    def test_every_part_is_found_once(self):
        items = ('<item id="a" href="../Text/ch%201.xhtml" media-type="application/xhtml+xml"/>'
                 '<item id="b" href="answers.xhtml" media-type="application/xhtml+xml"/>')
        refs = '<itemref idref="a"/><itemref idref="b" linear="no"/><itemref idref="a"/>'
        package_xml = f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><manifest>{items}</manifest><spine>{refs}</spine></package>'
        text, units = self.text(package_xml, {"Text/ch 1.xhtml": chapter("One", ["Deadline is 20 Jan."]),
                                              "OEBPS/answers.xhtml": chapter("Answers", ["Answer key."])})
        self.assertEqual(text.count("Deadline is 20 Jan."), 1)
        self.assertIn("Answer key.", text)
        self.assertIn("2 chapters", text)

    def test_a_missing_part_is_refused_not_skipped(self):
        items = '<item id="a" href="gone.xhtml" media-type="application/xhtml+xml"/>'
        package_xml = f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><manifest>{items}</manifest><spine><itemref idref="a"/></spine></package>'
        with self.assertRaisesRegex(prep.Rejected, "epub_part_missing"):
            self.text(package_xml, {})


if __name__ == "__main__": unittest.main()
