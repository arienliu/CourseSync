"""M7 step 3: a course the author does not take goes through every stage (docs/PLAN_ANY_COURSE.md §4).

The config has one made-up course, 01ABCDE Machine Learning, with a school page and a Drive folder whose
hand-in area is called "Elaborati". Nothing in the code knows this course: every name below comes from the
config or is derived from it (courses.py, M7 step 1; blocked_folders, M7 step 2).
"""
import copy
import os
import stat
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync import library, pages, reading, report, wiki
from coursesync.collectors import batch, entry
from coursesync.common import encoded, parse
import test_m2 as fixtures
import test_drive_runtime
from test_pages import assignments
from test_reading import note

NOW = datetime(2026, 10, 21, 8, 45)
FOLDER = "machine-learning"
LECTURE = fixtures.PDF.replace(b"%%EOF", b"% lecture one\n%%EOF")
BRIEF = fixtures.PDF.replace(b"%%EOF", b"% project brief\n%%EOF")


def ml_config():
    """The example config cut down to one made-up course: a school page and a Drive folder."""
    cfg = parse((ROOT / "config/sources.example.json").read_bytes())
    school = copy.deepcopy(cfg["sources"][0]); drive = copy.deepcopy(cfg["sources"][-1])
    assert school["kind"] == "polito_course" and drive["kind"] == "google_drive_folder"
    school.update(source_id="polito_ml_2026_27", course_id="machine_learning", course_name="Machine Learning",
                  course_code="01ABCDE", academic_year="2026/27", teaching_assignment_id="200",
                  course_entry_url="https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=200")
    drive.update(source_id="drive_ml", course_id="machine_learning", course_name="Machine Learning", folder_id="root",
                 blocked_folders=[{"name": "Elaborati", "must_exist": True}])
    drive.pop("excluded_subtrees", None)   # an old descriptive field naming the author's folder; no code reads it
    cfg["sources"] = [school, drive]
    cfg["courses"] = [{"course_id": "machine_learning", "parent_course_id": None, "course_name": "Machine Learning", "teaching_unit": True}]
    return cfg


def fixture():
    """test_m2's synthetic ledger, registered with the made-up config (a local class, so its tests are not collected)."""
    class Fixture(fixtures.CollectionCase):
        def setUp(self):
            self.root = Path(tempfile.mkdtemp(prefix="anycourse-", dir=fixtures.TEST_ROOT))
            (self.root / "config").mkdir(); (self.root / "input").mkdir()
            self.cfg = ml_config(); self.school = "polito_ml_2026_27"; self.drive = "drive_ml"
            (self.root / "config/test.json").write_bytes(encoded(self.cfg))
            self.mutex = fixtures.Mutex(self.root); self.l = fixtures.Ledger(self.root, initialize=True)
            self.identity = fixtures.claim(self.l, os.getpid(), fixtures.process_birth(os.getpid()))
            self.time = "2026-10-19T10:00:00.000Z"
            self.s = fixtures.Service(self.l, self.identity, clock=lambda: self.time)
            self.begin()
    return Fixture("runTest")


class AnyCourseCase(unittest.TestCase):
    def setUp(self):
        self.c = fixture(); self.c.setUp()
        self.d = test_drive_runtime.DriveRuntimeCase("runTest"); self.d.c = self.c   # its download helpers, on this ledger

    def tearDown(self):
        for f in self.c.root.rglob("*"):
            if f.is_file(): f.chmod(stat.S_IWRITE | stat.S_IREAD)   # the library makes originals read-only
        self.c.tearDown()

    def school_check(self):
        """The school page: one lecture file and one announcement; the lecture is downloaded."""
        c = self.c
        head = {"status": 200, "content_length": len(LECTURE), "last_modified": "Tue, 06 Oct 2026 10:26:03 GMT", "observed_at": c.time}
        lecture = entry("lec1", "Lecture 1.pdf", "file", "material:root", size=len(LECTURE), created="2026-10-06", head=head)
        news = entry("news:7", "News", "announcement", "news:root", body="The exam is on 20 January.", published_raw="19/10/2026")
        result = c.import_([batch("material:root", None, c.time, [lecture], "fixture JSON end"),
                            batch("news:root", None, c.time, [news], "fixture table end")],
                           identity={"course_code": "01ABCDE", "academic_year": "2026/27", "teaching_assignment_id": "200", "evidence": "fixture"})
        self.assertEqual((result["admission_state"], result["scan_state"]), ("accepted", "complete"), result)
        self.assertEqual(c.download(data=LECTURE)["admission_state"], "accepted")

    def drive_listing(self, inside_hand_in=False):
        c = self.c
        root = [entry("hand", "Elaborati", "folder", "root"), entry("mat", "Materiale", "folder", "root")]
        batches = [batch("root", None, c.time, root, "fixture closed"),
                   batch("mat", "root", c.time, [entry("brief", "Project brief.pdf", "file", "mat")], "fixture closed")]
        if inside_hand_in:
            batches.append(batch("hand", "root", c.time, [entry("s1", "Rossi.pdf", "file", "hand")], "fixture closed"))
        return c.import_(batches, check=c.check(c.drive), identity={"folder_id": "root", "evidence": "fixture"})

    def drive_check(self):
        result = self.drive_listing()
        self.assertEqual((result["admission_state"], result["scan_state"]), ("accepted", "complete"), result)
        collected = {"collection": result, "downloads": {"brief": "https://drive.google.com/uc?id=brief"}}
        out = self.d.run_downloads(collected, self.d.transport({"brief": BRIEF})[0], limit=5)
        self.assertEqual([x["receipt"]["admission_state"] for x in out], ["accepted"])
        self.assertEqual([r[0] for r in self.c.l.db.execute("SELECT relative_path FROM scope_resolutions")], ["Elaborati"])

    def test_the_hand_in_folder_of_the_setting_is_never_listed(self):
        self.school_check()
        refused = self.drive_listing(inside_hand_in=True)
        self.assertEqual(refused["reason_code"], "excluded_subtree_was_traversed", refused)

    def test_every_stage(self):
        c = self.c
        self.school_check(); self.drive_check()
        c.l.db.commit()
        pages_of = lambda path: 3

        # Reading queue: both files belong to the derived wiki folder.
        q = reading.reading_queue(c.root, pages=pages_of)
        self.assertEqual(sorted((i["name"], i["course"]) for i in q["items"]), [("Lecture 1.pdf", FOLDER), ("Project brief.pdf", FOLDER)])
        brief = next(i for i in q["items"] if i["name"] == "Project brief.pdf")
        self.assertTrue(brief["note"].startswith(f"data/wiki/{FOLDER}/files/"))

        # A note, then wiki-check: the course index uses the config's name and the derived exam type.
        path = c.root / brief["note"]; path.parent.mkdir(parents=True)
        path.write_text(note(sha=brief["sha256"], course=FOLDER), encoding="utf-8")
        check = wiki.wiki_check(c.root, pages=pages_of, now=NOW)
        self.assertTrue(check["ok"], check); self.assertEqual(check["unknown_folders"], [])
        index = (c.root / f"data/wiki/{FOLDER}/index.md").read_text(encoding="utf-8")
        self.assertIn("# Machine Learning — file notes", index); self.assertIn("Final exam: **unknown**", index)
        self.assertIn(f"[Machine Learning]({FOLDER}/index.md)", (c.root / "data/wiki/INDEX.md").read_text(encoding="utf-8"))
        self.assertFalse(any(p.name == "geomatics" for p in (c.root / "data/wiki").iterdir()))   # no author's course appears
        self.assertEqual(reading.reading_queue(c.root, pages=pages_of)["done"], 1)   # the queue accepts the note too
        stray = c.root / "data/wiki/geomatics"; stray.mkdir()   # an author's folder is unknown here
        self.assertEqual(wiki.wiki_check(c.root, pages=pages_of, write=False, now=NOW)["unknown_folders"], ["data/wiki/geomatics"])
        stray.rmdir()

        # Assignments: the derived prefix ML is required, the author's prefixes are not accepted.
        link = f"([brief p. 1](files/{path.name}))"
        page = c.root / f"data/wiki/{FOLDER}/assignments.md"
        page.write_text(assignments(("ML-1", [f'- **Due:** 2026-10-30 — "Deadline: 30/10" {link}'])), encoding="utf-8")
        self.assertEqual(wiki.wiki_check(c.root, pages=pages_of, now=NOW)["pages_invalid"], [])
        page.write_text(assignments(("GEO-1", [f'- **Due:** 2026-10-30 — "Deadline: 30/10" {link}'])), encoding="utf-8")
        bad = wiki.wiki_check(c.root, pages=pages_of, write=False, now=NOW)["pages_invalid"]
        self.assertIn("heading must be '## ML-<number>", bad[0]["errors"][0])
        page.write_text(assignments(("ML-1", [f'- **Due:** 2026-10-30 — "Deadline: 30/10" {link}'])), encoding="utf-8")

        # News: the announcement waits in this course, and counts as written once its entry exists.
        waiting = pages.news_queue(c.root)
        self.assertEqual([(i["course"], i["body"]) for i in waiting["items"]], [(FOLDER, "The exam is on 20 January.")])
        anchor = waiting["items"][0]["anchor"]
        (c.root / f"data/wiki/{FOLDER}/news.md").write_text(
            f'# Machine Learning — News\n\n<a id="{anchor}"></a>\n## 2026-10-19 — Exam date\nThe exam is on 20 January.\n', encoding="utf-8")
        self.assertEqual(pages.news_queue(c.root)["waiting"], 0)

        # Report facts: source names and library paths come from the course table.
        status = report.report_status(c.root, since="2026-01-01T00:00:00.000Z", pdf_pages=pages_of, now=NOW)
        self.assertEqual(sorted(s["name"] for s in status["sources"]), ["Machine Learning", "Machine Learning Drive"])
        self.assertEqual(sorted(f["library"] for f in status["files"]),
                         ["data/library/Machine Learning Drive/Materiale/Project brief.pdf", "data/library/Machine Learning/Lecture 1.pdf"])
        self.assertEqual([(x["course"], x["id"]) for x in status["coming_up"]], [(FOLDER, "ML-1")])
        self.assertEqual((status["backlog"]["read"], status["backlog"]["waiting"]), (1, 1))
        self.assertTrue(status["wiki"]["ok"], status["wiki"])
        self.assertEqual(status["announcements"][0]["news_entry"], f"data/wiki/{FOLDER}/news.md#{anchor}")

        # Library: real files at those paths.
        built = library.library_build(c.root)
        self.assertEqual((built["current"], built["originals_missing"]), (2, []))
        self.assertEqual((c.root / "data/library/Machine Learning/Lecture 1.pdf").read_bytes(), LECTURE)
        self.assertEqual((c.root / "data/library/Machine Learning Drive/Materiale/Project brief.pdf").read_bytes(), BRIEF)


if __name__ == "__main__":
    unittest.main()
