"""D82: a near-copy (other bytes, every page the same text and picture) of a file already read gets a copy note instead
of a second reading. The copy note counts only while the full note it links to is complete."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import copies, reading, tools, wiki
from coursesync.common import Paths
import test_reading

A = "ab12cd34" + "0" * 56
B = "cd34ef56" + "1" * 56
C = "ef560011" + "2" * 56


def copy_text(sha=B, pages=3, line="- [Exercise 2 brief](../../aud/files/x--ab12cd34.md) — every page has the same text and picture"):
    return "\n".join(["---", 'title: "Exercise 2 brief"', "course: statistics", "kind: assignment", f"sha256: {sha}",
                      'source: "Drive · copy.pdf"', "first_seen: 2026-10-20", f"pages: {pages}", "status: copy",
                      'summary: "Same text and pictures as \\"Exercise 2 brief\\" on all 3 pages; read there."', "---", "",
                      "## Same as", line, ""])


def result(text, name, folder, known):
    return {**wiki.check_text(text, name, folder, known), "path": f"data/wiki/{folder}/files/{name}"}


class CopyNoteCase(unittest.TestCase):
    known = {A: {"pages": 3}, B: {"pages": 3}, C: {"pages": 3}}

    def full(self, **kw):
        return result(test_reading.note(sha=A, **kw), "x--ab12cd34.md", "aud", self.known)

    def copy(self, **kw):
        return result(copy_text(**kw), f"y--{kw.get('sha', B)[:8]}.md", "statistics", self.known)

    def test_a_copy_counts_while_its_full_note_is_complete(self):
        full, copy = self.full(), self.copy()
        self.assertTrue(copy["valid"], copy["errors"]); self.assertEqual(copy["copy_of"], "../../aud/files/x--ab12cd34.md")
        wiki.link_copies([full, copy])
        self.assertTrue(copy["complete"]); self.assertEqual(copy["same_as"], "data/wiki/aud/files/x--ab12cd34.md")
        self.assertEqual(copy["covered_to"], 3)   # every page is covered, by the note of an identical page

    def test_what_a_copy_cannot_link_to(self):
        cases = [
            ([], "is not a note in the wiki"),
            ([self.full(status="partial", by_page=["- p. 1 — Title."], assignments=["- None."])], "not a complete note"),
            ([{**self.full(), "pages": 4}], "has 4 pages, this content 3"),   # (as if the full note's content had 4)
        ]
        for others, error in cases:
            copy = self.copy()
            wiki.link_copies(others + [copy])
            self.assertFalse(copy["complete"]); self.assertIn(error, copy["errors"][0])
        chain = self.copy(sha=C, line="- [Copy](y--cd34ef56.md) — every page has the same text and picture")
        first = self.copy()
        wiki.link_copies([self.full(), first, chain])
        self.assertTrue(first["complete"]); self.assertFalse(chain["complete"])   # never a copy of a copy
        self_link = result(copy_text(sha=A, line="- [Me](x--ab12cd34.md) — same").replace("course: statistics", "course: aud"), "z--ab12cd34.md", "aud", self.known)
        wiki.link_copies([self.full(), self_link])
        self.assertIn("this same content", self_link["errors"][0])

    def test_the_program_s_own_copy_note_passes_with_any_title(self):
        for title in ("Lab [2] brief", 'A "quoted" title', "Esercitazione 3 — città # 1"):
            content = {"pages": 3, "course": "statistics", "source": 'Drive · "x" [1].pdf', "first_seen": "2026-10-20"}
            text = copies.copy_note(content, B, "data/wiki/aud/files/x--ab12cd34.md", {"title": title, "kind": "lecture"}, "2026-12-04")
            copy = result(text, "y--cd34ef56.md", "statistics", self.known)
            self.assertTrue(copy["valid"], (title, copy["errors"]))
            wiki.link_copies([self.full(), copy]); self.assertTrue(copy["complete"], title)
            header, _, _ = wiki.split_note(text); self.assertEqual(header["title"], title)

    def test_the_copy_note_shape(self):
        two = copy_text(line="- [A](a.md) — same\n- [B](b.md) — same")
        self.assertIn("exactly one line", wiki.check_text(two, "y--cd34ef56.md", "statistics", self.known)["errors"][0])
        bad = copy_text().replace("## Same as", "## Summary")
        self.assertTrue(any("sections must be exactly" in e for e in wiki.check_text(bad, "y--cd34ef56.md", "statistics", self.known)["errors"]))
        full_sections = test_reading.note(sha=B).replace("status: complete", "status: copy")
        self.assertFalse(wiki.check_text(full_sections, "y--cd34ef56.md", "aud", self.known)["valid"])


class FakePrints:
    def __init__(self, pairs): self.pairs, self.asked = pairs, []

    def same(self, a, b):
        self.asked.append((a, b)); return frozenset((a, b)) in self.pairs


class CopyCheckCase(unittest.TestCase):
    """The reading fixture: a 3-page brief (read), a lecture made to have 3 pages too, a 120-page book."""

    def setUp(self):
        self.q = test_reading.QueueCase("runTest"); self.q.setUp()
        self.q.pages["lecture"] = 3
        self.root, self.sha = self.q.c.root, self.q.sha
        self.q.write_note("brief", test_reading.note(sha=self.sha["brief"]), "aud")
        self.prints = FakePrints({frozenset((self.sha["brief"], self.sha["l1"]))})

    def tearDown(self): self.q.tearDown()

    def check(self, apply=False):
        return copies.copy_check(self.root, apply=apply, pages=self.q.fake_pages, prints=self.prints)

    def test_a_copy_is_written_once_and_counts_as_read(self):
        dry = self.check()
        self.assertEqual(dry["compared"], 1)   # the book has no read content with 120 pages: never compared
        self.assertEqual([(c["sha256"], c["same_as"]) for c in dry["copies"]],
                         [(self.sha["l1"], f"data/wiki/aud/files/x--{self.sha['brief'][:8]}.md")])
        note = self.root / dry["copies"][0]["note"]
        self.assertFalse(note.exists()); self.assertFalse(dry["applied"])   # a dry run writes nothing
        done = self.check(apply=True)
        self.assertEqual(done["written"], [dry["copies"][0]["note"]]); self.assertTrue(note.is_file())
        _, items, read, _ = self.q.run_queue()
        self.assertEqual(read, 2); self.assertNotIn("Lecture1.pdf", [i["name"] for i in items])
        r = wiki.wiki_check(self.root, pages=self.q.fake_pages)
        self.assertTrue(r["ok"], r["invalid"]); self.assertEqual(r["contents_read"], 2)
        index = (self.root / "data/wiki/statistics/index.md").read_text(encoding="utf-8")
        self.assertIn(f"same as [Exercise 2 brief](../aud/files/x--{self.sha['brief'][:8]}.md)", index)
        again = self.check(apply=True)   # it has a note now: nothing to compare, nothing written
        self.assertEqual((again["compared"], again["written"]), (0, []))

    def test_a_copy_note_nobody_checked_never_counts(self):
        """Review 2026-12-04: only copy-check writes copy notes. One written by hand (or kept after its record is gone)
        is not "read"; the queue asks for a full note; copy-check compares it again and records it only if it matches."""
        brief_note = f"data/wiki/aud/files/x--{self.sha['brief'][:8]}.md"
        contents = self.q.run_queue()[0]
        header, _, _ = wiki.split_note((self.root / brief_note).read_text(encoding="utf-8"))
        name = f"data/wiki/statistics/files/{reading.slug('Lecture1.pdf')}--{self.sha['l1'][:8]}.md"
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_text(copies.copy_note(contents[self.sha["l1"]], self.sha["l1"], brief_note, header, "2026-12-04"), encoding="utf-8")
        _, items, read, _ = self.q.run_queue()
        lecture = next(i for i in items if i["name"] == "Lecture1.pdf")
        self.assertEqual((read, lecture["state"], lecture["read_pages"]), (1, "invalid", [1, 3]))
        self.assertIn(reading.COPY_BROKEN, lecture["errors"])   # replace it with a full note, never re-point the link
        self.assertFalse(wiki.wiki_check(self.root, pages=self.q.fake_pages, write=False)["ok"])
        self.prints.pairs = set()   # the pages differ: nothing is recorded, it stays unread
        self.assertEqual(self.check(apply=True)["not_copies"], [name])
        self.assertEqual(self.q.run_queue()[2], 1)
        self.prints.pairs = {frozenset((self.sha["brief"], self.sha["l1"]))}   # they match: recorded, now it counts
        self.assertEqual(self.check(apply=True)["recorded"], [name])
        self.assertEqual(self.q.run_queue()[2], 2)
        (self.root / wiki.COPY_RECORDS / f"{self.sha['l1']}.json").unlink()   # the record is gone: read it again
        self.assertEqual(self.q.run_queue()[2], 1)

    def test_a_copy_of_an_old_version_counts_in_the_reading_queue(self):
        """Real run 2026-12-04: the Drive replaced a file already read by a near-copy. Its full note now belongs to the
        older version; reading-queue must still accept the copy note, as wiki-check does."""
        self.check(apply=True)
        db = self.q.c.l.db   # the brief (and its same-bytes copy) change on the Drive: the read content becomes old (D1, D61)
        for remote in ("brief", "copy"):
            old = db.execute("SELECT v.* FROM resource_versions v JOIN resources r ON r.latest_saved_version_id=v.version_id WHERE r.remote_resource_id=?", (remote,)).fetchone()
            new = test_reading.uid("V")
            db.execute("INSERT INTO resource_versions SELECT ?, resource_id, 2, ?, original_ref, media_type, processing_policy, policy_revision,"
                       " policy_basis, source_version_label, '2026-10-20T10:00:00.000Z' FROM resource_versions WHERE version_id=?", (new, "f" * 64, old["version_id"]))
            db.execute("UPDATE resources SET latest_saved_version_id=? WHERE latest_saved_version_id=?", (new, old["version_id"]))
        db.commit()
        q = reading.reading_queue(self.root, limit=None, pages=self.q.fake_pages)
        self.assertNotIn("Lecture1.pdf", [i["name"] for i in q["items"]], q["items"])
        self.assertNotIn(self.sha["brief"], [i["sha256"] for i in q["items"]])   # the old version is still not reading work
        r = wiki.wiki_check(self.root, pages=self.q.fake_pages, write=False)
        self.assertTrue(r["ok"], r["invalid"])

    def test_a_course_page_cites_the_full_note_not_the_copy(self):
        self.check(apply=True)
        copy = f"files/{reading.slug('Lecture1.pdf')}--{self.sha['l1'][:8]}.md"
        page = self.root / "data/wiki/statistics/topics.md"
        page.write_text(f"# Statistics — Topics\n\n## Lecture 1\n- Layers and scale ([lecture p. 2]({copy}))\n", encoding="utf-8")
        r = wiki.wiki_check(self.root, pages=self.q.fake_pages, write=False)
        self.assertTrue(any("link to a copy note" in e for x in r["pages_invalid"] for e in x["errors"]), r["pages_invalid"])

    def test_a_full_note_keeps_its_place_before_a_copy(self):
        self.check(apply=True)
        full = self.q.write_note("l1", test_reading.note(sha=self.sha["l1"], course="statistics"), "statistics")
        self.assertGreater(full.name, f"{reading.slug('Lecture1.pdf')}--")   # the full note sorts after the copy by name…
        r = wiki.wiki_check(self.root, pages=self.q.fake_pages, write=False)
        errors = {x["path"]: x["errors"] for x in r["invalid"]}
        self.assertEqual(list(errors), [f"data/wiki/statistics/files/{reading.slug('Lecture1.pdf')}--{self.sha['l1'][:8]}.md"])
        self.assertIn("another note already covers this content", errors[list(errors)[0]][0])   # …the copy is the extra one

    def test_no_copy_when_any_page_differs(self):
        self.prints.pairs = set()
        out = self.check(apply=True)
        self.assertEqual((out["compared"], out["copies"], out["written"]), (1, [], []))
        _, items, _, _ = self.q.run_queue()
        self.assertIn("Lecture1.pdf", [i["name"] for i in items])   # read as usual

    def test_the_copy_falls_back_to_reading_when_its_full_note_breaks(self):
        self.check(apply=True)
        self.q.write_note("brief", test_reading.note(sha=self.sha["brief"], by_page=["- p. 1 — Only one."]), "aud")
        _, items, read, _ = self.q.run_queue()
        self.assertEqual(read, 0); self.assertIn("Lecture1.pdf", [i["name"] for i in items])
        r = wiki.wiki_check(self.root, pages=self.q.fake_pages, write=False)
        self.assertTrue(any("not a complete note" in e for x in r["invalid"] for e in x["errors"]))


def pdf(text, line=False, producer="A"):
    """A one-page PDF with a line of text (and a drawn line); `producer` changes the bytes only."""
    content = f"BT /F1 24 Tf 72 700 Td ({text}) Tj ET" + (" 72 600 m 400 600 l 4 w S" if line else "")
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Producer ({producer}) >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out)); out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


@unittest.skipUnless(all(tools.find(t) for t in ("pdftotext", "pdftoppm")), "Poppler is not installed")
class PopplerCase(unittest.TestCase):
    """The real comparison, with Poppler, on small made-up PDFs."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve(); self.addCleanup(shutil.rmtree, self.root, True)
        files = {"a": pdf("Exercise 2: due 16/10"), "b": pdf("Exercise 2: due 16/10", producer="B"),
                 "date": pdf("Exercise 2: due 18/10"), "drawn": pdf("Exercise 2: due 16/10", line=True)}
        for name, data in files.items():
            (self.root / f"{name}.pdf").write_bytes(data)
        self.assertNotEqual(files["a"], files["b"])
        self.prints = copies.Prints(Paths(self.root), {n: {"open": f"{n}.pdf", "pages": 1} for n in files})

    def test_same_pages_other_bytes(self):
        self.assertTrue(self.prints.same("a", "b"))
        self.assertTrue((self.root / copies.PRINTS / "a.json").is_file())   # kept: rendered once
        self.assertEqual(list((self.root / "data/staging").iterdir()), [])   # no pictures left behind

    def test_a_changed_date_or_drawing_is_not_a_copy(self):
        self.assertFalse(self.prints.same("a", "date"))
        self.assertFalse(self.prints.same("a", "drawn"))   # same text, the picture differs
        self.assertEqual(self.prints.text("a"), self.prints.text("drawn"))

    def test_changed_speaker_notes_are_not_a_copy(self):
        notes = self.root / "a-notes.md"; notes.write_text("Slide 1: remember the 16/10 deadline", encoding="utf-8")
        other = self.root / "b-notes.md"; other.write_text("Slide 1:  remember the 16/10 deadline\n", encoding="utf-8")
        self.prints.contents["a"]["extra"] = "a-notes.md"
        self.assertFalse(self.prints.same("a", "b"))       # only one of them has notes
        self.prints.contents["b"]["extra"] = "b-notes.md"
        self.assertTrue(self.prints.same("a", "b"))        # the same notes (spaces aside)
        other.write_text("Slide 1: remember the 18/10 deadline", encoding="utf-8")
        self.assertFalse(self.prints.same("a", "b"))
        # The title line names the file: the same notes under two file names are still the same (review 2026-12-05).
        notes.write_text("# Lecture 3.pptx — speaker notes\nSlide 1: remember the 18/10 deadline", encoding="utf-8")
        other.write_text("# Lecture 3 (copy).pptx — speaker notes\nSlide 1: remember the 18/10 deadline", encoding="utf-8")
        self.assertTrue(self.prints.same("a", "b"))

    def test_prints_are_made_again_when_the_pdf_changes(self):
        self.prints.text("a")
        stored = json.loads((self.root / copies.PRINTS / "a.json").read_text(encoding="utf-8"))
        self.assertEqual((stored["pages"], len(stored["pdf_sha256"]), "failed" in stored), (1, 64, False))
        (self.root / "a.pdf").write_bytes(pdf("Exercise 2: due 18/10"))
        fresh = copies.Prints(Paths(self.root), self.prints.contents)
        self.assertFalse(fresh.same("a", "b"))   # the old prints of a.pdf are not reused

    def test_a_wrong_page_count_is_never_a_copy(self):
        self.assertIsNone(copies.text_prints(self.root / "a.pdf", 2))


if __name__ == "__main__": unittest.main()
