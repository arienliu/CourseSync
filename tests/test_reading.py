"""Reading queue and note checks (M3 steps 1 and 4): what still needs reading, and when a note counts."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Paths, Rejected, uid
from coursesync.collectors import batch, entry
from coursesync import reading, wiki
import test_m2 as fixtures
import test_drive_runtime

SHA = "ab12cd34" + "0" * 56


def note(pages=3, status="complete", by_page=None, assignments=None, sha=SHA, course="aud", extra_header="", summary="A brief."):
    by_page = by_page if by_page is not None else ["- p. 1 — Title and task.", "- p. 2–3 — Rules; nothing else."]
    assignments = assignments if assignments is not None else ['- **Deadline:** 2026-10-16 23:59 — "Deadline: 16/10 h 23.59" (p. 1).']
    return "\n".join(["---", "title: Exercise 2 brief", f"course: {course}", "kind: assignment   # comment is fine",
                      f"sha256: {sha}", 'source: "Drive · 01_Information/brief.pdf"', "first_seen: 2026-10-12",
                      f"pages: {pages}", f"status: {status}", f"summary: {summary}", *([extra_header] if extra_header else []), "---", "",
                      "## Summary", "What it is.", "", "## Assignments and requirements", *assignments, "",
                      "## Key concepts", "- Layers and scale (p. 2–3).", "", "## Page by page", *by_page, "",
                      "## Doubts", "- None.", ""])


def check(text, known=None, name="brief--ab12cd34.md", folder="aud"):
    return wiki.check_text(text, name, folder, known if known is not None else {SHA: {"pages": 3}})


class NoteCheckCase(unittest.TestCase):
    def test_good_note_is_complete(self):
        r = check(note())
        self.assertEqual(r["errors"], []); self.assertTrue(r["complete"]); self.assertEqual(r["covered_to"], 3)

    def test_gap_is_reported(self):
        r = check(note(by_page=["- p. 1 — Title.", "- p. 3 — End."]))
        self.assertFalse(r["valid"]); self.assertIn("Page by page: pages 2 are missing", r["errors"])

    def test_overlap_is_reported(self):
        r = check(note(by_page=["- p. 1–2 — Title.", "- p. 2–3 — End."]))
        self.assertIn("Page by page: p. 2 is covered twice", r["errors"])

    def test_beyond_last_page(self):
        r = check(note(by_page=["- p. 1–4 — All."]))
        self.assertIn("Page by page: p. 4 is beyond the last page (3)", r["errors"])

    def test_fact_without_page_reference(self):
        r = check(note(assignments=["- **Task:** group site analysis."]))
        self.assertTrue(any("no page reference" in e for e in r["errors"]))

    def test_none_needs_no_reference(self):
        self.assertTrue(check(note(assignments=["- None found."]))["valid"])

    def test_deadline_needs_quote(self):
        r = check(note(assignments=["- **Deadline:** 2026-10-16 (p. 1)."]))
        self.assertTrue(any("exact quote" in e for e in r["errors"]))

    def test_impossible_date(self):
        r = check(note(assignments=['- **Deadline:** 2026-02-30 — "30 Feb" (p. 1).']))
        self.assertTrue(any("not a real date" in e for e in r["errors"]))

    def test_wrong_page_count(self):
        r = check(note(), known={SHA: {"pages": 5}})
        self.assertIn("pages is 3 but the file has 5", r["errors"])

    def test_unknown_content(self):
        r = check(note(), known={})
        self.assertIn("sha256 is not a readable file content known to the ledger", r["errors"])

    def test_name_must_match_checksum(self):
        r = check(note(), name="brief--ffffffff.md")
        self.assertIn("the file name's checksum part does not match the header's sha256", r["errors"])

    def test_course_must_match_folder(self):
        r = check(note(course="up"))
        self.assertTrue(any("does not match the folder" in e for e in r["errors"]))

    def test_unknown_header_field(self):
        self.assertIn("unknown header field 'owner'", check(note(extra_header="owner: me"))["errors"])

    def test_missing_section(self):
        r = check(note().replace("## Doubts\n- None.\n", ""))
        self.assertTrue(any(e.startswith("sections must be exactly") for e in r["errors"]))

    def test_complete_with_missing_pages(self):
        r = check(note(by_page=["- p. 1–2 — Start."], assignments=["- None."]))
        self.assertIn("status is complete but only pages 1–2 of 3 are covered", r["errors"])

    def test_partial_note_and_next_part(self):
        r = check(note(pages=100, status="partial", by_page=["- p. 1–40 — First part."], assignments=["- None."]).replace("(p. 2–3)", "(p. 2)"),
                  known={SHA: {"pages": 100}})
        self.assertEqual(r["errors"], []); self.assertFalse(r["complete"])
        self.assertEqual(wiki.next_part(r["covered_to"], 100), [41, 80])
        self.assertEqual(wiki.next_part(80, 100), [81, 100])

    def test_reference_beyond_covered_part(self):
        r = check(note(pages=100, status="partial", by_page=["- p. 1–40 — First part."], assignments=["- Something (p. 55)."]),
                  known={SHA: {"pages": 100}})
        self.assertIn("Assignments and requirements: p. 55 is not covered by Page by page", r["errors"])

    def test_printed_book_pages_are_not_file_pages(self):
        self.assertTrue(check(note(assignments=["- Alberti's façades, book pp. 28–41 (p. 3)."]))["valid"])
        r = check(note(assignments=["- Alberti's façades, book pp. 28–41."]))
        self.assertTrue(any("no page reference" in e for e in r["errors"]))   # a printed page alone is not enough

    def test_partial_with_everything_covered(self):
        r = check(note(status="partial"))
        self.assertIn("all pages are covered: set status: complete and write the Summary", r["errors"])


class TierAndCourseCase(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(reading.tier("EXERCISE 1_AUD (INDIVIDUAL)", "brief.pdf"), 1)
        self.assertEqual(reading.tier("LECTURES", "L1_AUD.pdf"), 2)
        self.assertEqual(reading.tier("", "2026 HMA week 1 Intro and Florence.pdf"), 2)
        self.assertEqual(reading.tier("", "BP1_00_Introduction_2026-27.pdf"), 1)
        self.assertEqual(reading.tier("REFERENCES", "guiding_principles.pdf"), 4)   # reference wins over "guid"
        self.assertEqual(reading.tier("EXAMS_2024-25-26", "2025-01-17_SCORES.pdf"), 3)   # past results: personal data, late
        self.assertEqual(reading.tier("2_LIGHTING", "1-Fundamentals.pdf"), 3)
        self.assertEqual(reading.tier("PRACTICE 3", "Exercise3_Slide_CloudCompare.pdf"), 1)
        self.assertEqual(reading.tier("PRACTICE 1", "3X3_PRIOCCA_REPORT.pdf"), 1)   # only the folder says it
        self.assertEqual(reading.tier("Lectures", "Lecture 2 - Urbanism as a practice.pdf"), 2)

    def test_drive_course_hints(self):
        self.assertEqual(reading.course_for("studio_c", "01_Information/LECTURES/Lectures_PSM", "x.pdf"), "statistics")
        self.assertEqual(reading.course_for("studio_c", "01_Information/LECTURES/Lectures_AUD", "L2 AUD_EG.pdf"), "aud")
        self.assertEqual(reading.course_for("studio_c", "01_Information/BOOKLET", "Booklet.pdf"), "studio-c")
        self.assertEqual(reading.course_for("building_physics_1", "AUD", "x.pdf"), "physics")
        with self.assertRaises(Rejected): reading.course_for("unknown", "", "x.pdf")

    def test_slug(self):
        self.assertEqual(reading.slug("F56 IV SE_Ciriè_25000_1966.jpg"), "f56-iv-se-cirie-25000-1966")
        self.assertEqual(reading.slug("20261007_CAT_Template"), "20261007-cat-template")
        self.assertEqual(reading.slug("???.pdf"), "file")


class QueueCase(unittest.TestCase):
    """A fake Drive collection: a brief, a lecture, a reference book, a duplicate and a save-only file."""
    def setUp(self):
        self.d = test_drive_runtime.DriveRuntimeCase("runTest"); self.d.setUp(); self.c = self.d.c
        files = [entry("info", "01_Information", "folder", "root"), entry("ex", "EXERCISE 1_AUD", "folder", "info"),
                 entry("lec", "Lectures_PSM", "folder", "info"), entry("ref", "REFERENCES", "folder", "info"),
                 entry("brief", "brief.pdf", "file", "ex"), entry("l1", "Lecture1.pdf", "file", "lec"),
                 entry("book", "book.pdf", "file", "ref"), entry("copy", "brief copy.pdf", "file", "info"),
                 entry("style", "style.qml", "file", "info")]
        body = lambda tag: fixtures.PDF.replace(b"%%EOF", b"% " + tag + b"\n%%EOF")
        contents = {"brief": body(b"brief"), "l1": body(b"lecture"), "book": body(b"book"), "copy": body(b"brief"), "style": b"<qgis/>\n"}
        c = self.c
        parents = {"root": None, "info": "root", "ex": "info", "lec": "info", "ref": "info"}
        batches = [batch(folder, parent, c.time, [e for e in files if e["parent_id"] == folder] + ([entry("delivery", "02_Deliveries", "folder", "root")] if folder == "root" else []), "fixture closed")
                   for folder, parent in parents.items()]
        result = c.import_(batches, check=c.check(c.drive), identity={"folder_id": "root", "evidence": "fixture"})
        self.assertEqual(result["admission_state"], "accepted", result)
        collected = {"collection": result, "downloads": {f["remote_id"]: "https://drive.google.com/uc?id=" + f["remote_id"] for f in files if f["kind"] == "file"}}
        transport, _ = self.d.transport(contents)
        self.d.run_downloads(collected, transport, limit=10)
        self.paths = Paths(self.c.root)
        self.pages = {"brief": 3, "lecture": 50, "book": 120}
        self.sha = {k: self.c.l.one("SELECT v.content_sha256 FROM resource_versions v JOIN resources r ON r.resource_id=v.resource_id WHERE r.remote_resource_id=?", (k,))[0]
                    for k in ("brief", "l1", "book")}

    def tearDown(self): self.d.tearDown()

    def fake_pages(self, path):
        data = path.read_bytes()
        return next(n for tag, n in self.pages.items() if tag.encode() in data)

    def run_queue(self):
        contents = reading.catalog(self.c.l, self.paths, self.fake_pages)
        return contents, *reading.queue(contents, reading.note_states(self.paths, contents))

    def write_note(self, key, text, course):
        p = self.c.root / f"data/wiki/{course}/files/x--{self.sha[key][:8]}.md"
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
        return p

    def test_order_courses_and_duplicates(self):
        contents, items, done, problems = self.run_queue()
        self.assertEqual(len(contents), 3)   # duplicate stored once, save-only left out
        self.assertEqual([(i["name"], i["course"], i["tier"]) for i in items],
                         [("brief.pdf", "aud", 1), ("Lecture1.pdf", "statistics", 2), ("book.pdf", "studio-c", 4)])
        self.assertEqual(items[0]["also_at"], ["Drive · 01_Information/brief copy.pdf"])
        self.assertEqual(items[0]["source"], "Drive · 01_Information/EXERCISE 1_AUD/brief.pdf")
        self.assertEqual(items[2]["read_pages"], [1, 40])
        self.assertEqual((done, problems), (0, []))

    def test_complete_note_counts_as_read(self):
        self.write_note("brief", note(sha=self.sha["brief"]), "aud")
        _, items, done, _ = self.run_queue()
        self.assertEqual(done, 1); self.assertNotIn("brief.pdf", [i["name"] for i in items])

    def test_partial_note_goes_first_with_next_part(self):
        text = note(pages=120, status="partial", sha=self.sha["book"], course="studio-c", by_page=["- p. 1–40 — Part one."],
                    assignments=["- None."]).replace("(p. 2–3)", "(p. 2)")
        self.write_note("book", text, "studio-c")
        _, items, _, _ = self.run_queue()
        self.assertEqual((items[0]["name"], items[0]["state"], items[0]["read_pages"]), ("book.pdf", "partial", [41, 80]))

    def test_invalid_note_is_listed_with_errors(self):
        self.write_note("brief", note(sha=self.sha["brief"], by_page=["- p. 1 — Only one."]), "aud")
        _, items, done, _ = self.run_queue()
        self.assertEqual(done, 0); self.assertEqual(items[0]["state"], "invalid")
        self.assertIn("status is complete but only pages 1–1 of 3 are covered", items[0]["errors"])

    def test_wiki_check_builds_indexes_once(self):
        self.write_note("brief", note(sha=self.sha["brief"]), "aud")
        r = wiki.wiki_check(self.c.root, pages=self.fake_pages)
        self.assertTrue(r["ok"]); self.assertEqual((r["complete"], r["contents_read"], r["contents_waiting"]), (1, 1, 2))
        index = (self.c.root / "data/wiki/aud/index.md").read_text(encoding="utf-8")
        self.assertIn(f"| 2026-10-12 | assignment | [Exercise 2 brief](files/x--{self.sha['brief'][:8]}.md) | A brief. | 3 | complete |", index)
        top = (self.c.root / "data/wiki/INDEX.md").read_text(encoding="utf-8")
        self.assertIn("| [Architectural and Urban Design (Studio C)](aud/index.md) | Design work | 1 | 0 | 0 | 0 |", top)
        self.assertIn("| [Probability and Statistics (Studio C)](statistics/index.md) | Project-based | 0 | 0 | 1 | 0 |", top)
        self.assertEqual(wiki.wiki_check(self.c.root, pages=self.fake_pages)["indexes_written"], [])   # running twice changes nothing

    def test_wiki_check_reports_bad_and_duplicate_notes(self):
        self.write_note("brief", note(sha=self.sha["brief"]), "aud")
        twin = self.c.root / f"data/wiki/aud/files/y--{self.sha['brief'][:8]}.md"
        twin.write_text(note(sha=self.sha["brief"]), encoding="utf-8")
        self.write_note("l1", note(sha=self.sha["l1"], course="statistics"), "statistics")   # wrong page count (50)
        r = wiki.wiki_check(self.c.root, pages=self.fake_pages, write=False)
        self.assertFalse(r["ok"]); self.assertEqual(r["indexes_written"], [])
        errors = {x["path"]: x["errors"] for x in r["invalid"]}
        self.assertEqual(len(errors), 2)
        self.assertEqual(errors[f"data/wiki/aud/files/y--{self.sha['brief'][:8]}.md"],
                         [f"another note already covers this content: data/wiki/aud/files/x--{self.sha['brief'][:8]}.md"])
        self.assertIn("pages is 3 but the file has 50", errors[f"data/wiki/statistics/files/x--{self.sha['l1'][:8]}.md"])

    def test_note_on_an_old_version_stays_valid_and_is_not_reading_work(self):
        self.write_note("l1", note(pages=50, sha=self.sha["l1"], course="statistics", by_page=["- p. 1–50 — All of it."]), "statistics")
        db = self.c.l.db   # the teacher changes the lecture: a new version becomes the latest (D1, D61)
        old = db.execute("SELECT v.* FROM resource_versions v JOIN resources r ON r.latest_saved_version_id=v.version_id WHERE r.remote_resource_id='l1'").fetchone()
        new = uid("V")
        db.execute("INSERT INTO resource_versions SELECT ?, resource_id, 2, ?, original_ref, media_type, processing_policy, policy_revision,"
                   " policy_basis, source_version_label, '2026-10-20T10:00:00.000Z' FROM resource_versions WHERE version_id=?", (new, "f" * 64, old["version_id"]))
        db.execute("UPDATE resources SET latest_saved_version_id=? WHERE latest_saved_version_id=?", (new, old["version_id"]))
        db.commit()
        _, items, done, _ = self.run_queue()   # the old version is not in the queue; the new one waits
        self.assertEqual((done, [i["sha256"] for i in items if i["name"] == "Lecture1.pdf"]), (0, ["f" * 64]))
        r = wiki.wiki_check(self.c.root, pages=self.fake_pages)
        self.assertTrue(r["ok"], r["invalid"]); self.assertEqual((r["complete"], r["contents_read"]), (1, 0))
        index = (self.c.root / "data/wiki/statistics/index.md").read_text(encoding="utf-8")
        self.assertIn("| 50 | complete · old version |", index)
        self.assertIn("Files read: **0**", index); self.assertIn("notes on old versions: 1", index)

    def test_a_name_without_an_ending_is_recognised_by_its_bytes(self):
        """D83: a readable file named without '.pdf' waits for `prepare` instead of being 'unsupported format'."""
        db = self.c.l.db
        db.execute("UPDATE resources SET display_name='Lecture1' WHERE remote_resource_id='l1'")
        db.execute("UPDATE resource_versions SET media_type='application/octet-stream' WHERE content_sha256=?", (self.sha["l1"],))
        db.execute("UPDATE remote_observations SET display_name='Lecture1' WHERE resource_id=(SELECT resource_id FROM resources WHERE remote_resource_id='l1')")
        db.commit()
        contents, items, _, problems = self.run_queue()
        lecture = contents[self.sha["l1"]]
        self.assertEqual((lecture["name"], lecture["format"], lecture["problem"]), ("Lecture1", "unnamed", "needs prepare"))
        from coursesync import prepare
        m = prepare.prepare_one(self.paths, lecture, convert=None)   # a verified copy: no converter is used
        self.assertEqual(m["open"], f"data/prepared/{self.sha['l1']}/document.pdf")
        contents = reading.catalog(self.c.l, self.paths, self.fake_pages, prepare.prepared)
        items, _, _ = reading.queue(contents, reading.note_states(self.paths, contents))
        item = next(i for i in items if i["sha256"] == self.sha["l1"])
        self.assertEqual((item["format"], item["open"], item["pages"]), ("unnamed", m["open"], 50))   # read like any PDF
        original = self.c.root / lecture["original"]
        original.chmod(0o644); original.write_bytes(b"GIF89a, not one of the three")   # (test only: originals are never changed)
        again = reading.catalog(self.c.l, self.paths, self.fake_pages)[self.sha["l1"]]
        self.assertEqual((again["format"], again["problem"]), ("unsupported", "unsupported format"))   # never guessed
        original.unlink()
        gone = reading.catalog(self.c.l, self.paths, self.fake_pages)[self.sha["l1"]]
        self.assertEqual(gone["problem"], "could not open the original: FileNotFoundError")   # this file only, not the command

    def test_files_of_an_old_zip_are_not_new_reading_work(self):
        """Review 2026-12-04: reading-queue loads old versions (D82 fix); a replaced ZIP's members are old too, unless
        the current ZIP has the same member."""
        db = self.c.l.db
        rid = db.execute("SELECT resource_id FROM resources WHERE remote_resource_id='l1'").fetchone()[0]
        db.execute("UPDATE resources SET display_name='maps.zip' WHERE resource_id=?", (rid,))
        db.execute("UPDATE remote_observations SET display_name='maps.zip' WHERE resource_id=?", (rid,))
        db.execute("UPDATE resource_versions SET media_type='application/zip' WHERE content_sha256=?", (self.sha["l1"],))
        old = db.execute("SELECT * FROM resource_versions WHERE resource_id=?", (rid,)).fetchone()
        new = uid("V")
        db.execute("INSERT INTO resource_versions SELECT ?, resource_id, 2, ?, original_ref, media_type, processing_policy, policy_revision,"
                   " policy_basis, source_version_label, '2026-10-20T10:00:00.000Z' FROM resource_versions WHERE version_id=?", (new, "f" * 64, old["version_id"]))
        db.execute("UPDATE resources SET latest_saved_version_id=? WHERE resource_id=?", (new, rid))
        db.commit()
        kept, dropped = "a" * 64, "b" * 64
        member = lambda s, n: {"path": n, "sha256": s, "format": "pdf", "open": "data/prepared/x/" + n, "pages": 2}
        def prepared(paths, digest, fmt, pages=None):
            if fmt != "zip": return None
            return {"members": [member(kept, "kept.pdf"), member(dropped, "dropped.pdf")] if digest == self.sha["l1"] else [member(kept, "kept.pdf")]}
        contents = reading.catalog(self.c.l, self.paths, self.fake_pages, prepared, old=True)
        self.assertEqual((contents[kept]["old"], contents[dropped]["old"]), (False, True))
        items, _, _ = reading.queue(contents, {})
        names = [i["name"] for i in items]
        self.assertIn("kept.pdf", names); self.assertNotIn("dropped.pdf", names)

    def test_every_problem_member_of_a_zip_is_reported(self):
        """Review 2026-12-05: problem members have no checksum and all shared the key None: only one was reported."""
        db = self.c.l.db
        rid = db.execute("SELECT resource_id FROM resources WHERE remote_resource_id='l1'").fetchone()[0]
        db.execute("UPDATE resources SET display_name='maps.zip' WHERE resource_id=?", (rid,))
        db.execute("UPDATE remote_observations SET display_name='maps.zip' WHERE resource_id=?", (rid,))
        db.execute("UPDATE resource_versions SET media_type='application/zip' WHERE content_sha256=?", (self.sha["l1"],))
        db.commit()
        bad = lambda n: {"path": n, "sha256": None, "format": "word", "open": None, "pages": None, "problem": "word file inside a ZIP is not prepared yet"}
        prepared = lambda paths, digest, fmt, pages=None: {"members": [bad("a.docx"), bad("b.docx")]} if fmt == "zip" else None
        contents = reading.catalog(self.c.l, self.paths, self.fake_pages, prepared)
        _, _, problems = reading.queue(contents, {})
        self.assertEqual(sorted(p["source"].rsplit(" → ", 1)[1] for p in problems if " → " in p["source"]), ["a.docx", "b.docx"])

    def test_unopenable_pdf_is_a_problem_not_read(self):
        def broken(path): raise Rejected("could_not_open_pdf", "Syntax Error")
        contents = reading.catalog(self.c.l, self.paths, broken)
        items, done, problems = reading.queue(contents, {})
        self.assertEqual((items, done, len(problems)), ([], 0, 3))
        self.assertEqual(problems[0]["problem"], "could_not_open_pdf: Syntax Error")


if __name__ == "__main__": unittest.main()
