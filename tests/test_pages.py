"""Course pages (M4 step 1): assignments table and statuses, news entries, source links, news-queue."""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import pages, wiki
from coursesync.collectors import entry
import test_m2 as fixtures
import test_reading
from test_reading import note

NOW = datetime(2026, 10, 21, 8, 45)
START, END = pages.TABLE_START, pages.TABLE_END


def assignments(*sections, course="AUD"):
    body = []
    for ident, lines in sections:
        body += [f'<a id="{ident.lower()}"></a>', f"## {ident} — Task {ident}", *lines, ""]
    return "\n".join(["# AUD — Assignments", "", START, END, "", *body])


class DateAndStatusCase(unittest.TestCase):
    def test_due_dates(self):
        self.assertEqual(pages.due_date("2026-11-18 12:00"), (datetime(2026, 11, 18, 12, 0), None))
        self.assertEqual(pages.due_date("2026-11-18 (time not stated)"), (datetime(2026, 11, 18, 23, 59), None))
        self.assertEqual(pages.due_date("16 Nov (year not stated)"), (None, (11, 16)))
        self.assertEqual(pages.due_date("16 November"), (None, (11, 16)))
        self.assertEqual(pages.due_date("2026-11-?? (day unclear)"), (None, None))
        self.assertEqual(pages.due_date("unclear"), (None, None))
        self.assertEqual(pages.due_date("31 Feb"), (None, None))

    def test_statuses(self):
        self.assertEqual(pages.status(["2026-10-30"], [], NOW), "open")
        self.assertEqual(pages.status(["2026-10-21 08:00"], [], NOW), "passed")
        self.assertEqual(pages.status(["2026-10-21"], [], NOW), "open")   # no time: open until the end of the day
        self.assertEqual(pages.status(["16 Nov (year not stated)"], [], NOW), "unclear")   # never guessed
        self.assertEqual(pages.status([], [], NOW), "unclear")
        self.assertEqual(pages.status(["2026-10-30", "2026-10-27"], [], NOW), "conflict")
        self.assertEqual(pages.status(["2026-10-27"], ["2026-10-24"], NOW), "open · changed")


class PagesBase(unittest.TestCase):
    """The fake Drive collection of the reading tests, with one valid 3-page note for the brief."""
    def setUp(self):
        self.q = test_reading.QueueCase("runTest"); self.q.setUp(); self.c = self.q.c
        self.note = self.q.write_note("brief", note(sha=self.q.sha["brief"]), "aud").name
        self.aud = self.c.root / "data/wiki/aud"

    def tearDown(self): self.q.tearDown()

    def run_check(self, write=True):
        return wiki.wiki_check(self.c.root, pages=self.q.fake_pages, write=write, now=NOW)

    def page(self, name, text):
        (self.aud / name).write_text(text, encoding="utf-8")

    def due(self, value, page=1, quote='"Deadline: 16/10"'):
        return f"- **Due:** {value} — {quote} ([brief p. {page}](files/{self.note}))"

    def errors(self, name="assignments.md"):
        r = self.run_check(write=False)
        return next((x["errors"] for x in r["pages_invalid"] if x["path"].endswith("aud/" + name)), [])


class PagesCase(PagesBase):
    def test_table_is_generated_once(self):
        self.page("assignments.md", assignments(("AUD-1", [self.due("2026-10-16 23:59")]),
                                               ("AUD-2", [self.due("2026-10-30"), f"- **Was:** 2026-10-24 — \"24/10\" ([brief p. 2](files/{self.note}))"]),
                                               ("AUD-3", [self.due("16 Nov (year not stated)"), f"- **Task:** boards ([brief p. 3](files/{self.note}))"])))
        r = self.run_check()
        self.assertTrue(r["ok"], r["pages_invalid"]); self.assertIn("data/wiki/aud/assignments.md", r["indexes_written"])
        text = (self.aud / "assignments.md").read_text(encoding="utf-8")
        self.assertIn(f"| [AUD-1](#aud-1) | Task AUD-1 | 2026-10-16 23:59 | passed | [brief p. 1](files/{self.note}) |", text)
        self.assertIn("| [AUD-2](#aud-2) | Task AUD-2 | 2026-10-30; was 2026-10-24 | open · changed |", text)
        self.assertIn("| [AUD-3](#aud-3) | Task AUD-3 | 16 Nov (year not stated) | unclear |", text)
        self.assertEqual(self.run_check()["indexes_written"], [])   # running twice changes nothing
        self.assertIn("[assignments](aud/assignments.md)", (self.c.root / "data/wiki/INDEX.md").read_text(encoding="utf-8"))

    def test_conflict_shows_both_values(self):
        self.page("assignments.md", assignments(("AUD-1", [self.due("2026-10-30"), self.due("2026-10-27", page=2)])))
        self.run_check()
        self.assertIn("| 2026-10-30 / 2026-10-27 | conflict |", (self.aud / "assignments.md").read_text(encoding="utf-8"))

    def test_markers_are_required(self):
        self.page("assignments.md", assignments(("AUD-1", [self.due("2026-10-30")])).replace(END + "\n", ""))
        self.assertEqual(self.errors(), ["the page needs the two table marker lines, once each, before the first assignment"])
        self.assertFalse(self.run_check()["ok"])

    def test_heading_anchor_and_ids(self):
        text = assignments(("AUD-1", [self.due("2026-10-30")]), ("AUD-1", [self.due("2026-10-30")]), ("UP-1", [self.due("2026-10-30")]))
        self.page("assignments.md", text.replace('<a id="aud-1"></a>\n## AUD-1 — Task AUD-1\n- **Due:** 2026-10-30', "## AUD-1 — Task AUD-1\n- **Due:** 2026-10-30", 1))
        errors = self.errors()
        self.assertIn('AUD-1: the line before the heading must be <a id="aud-1"></a>', errors)
        self.assertIn("AUD-1 appears twice", errors)
        self.assertTrue(any("must be '## AUD-<number>" in e for e in errors))

    def test_facts_need_sources_and_quotes(self):
        self.page("assignments.md", assignments(("AUD-1", ["- **Task:** boards.", "Free text.", self.due("2026-10-30", quote="no quote"),
                                                           "- **Due:** 2026-10-31"])))
        errors = self.errors()
        self.assertTrue(any("no source link" in e and "boards" in e for e in errors))
        self.assertTrue(any("write facts as '- ' bullets" in e for e in errors))
        self.assertIn("AUD-1: a Due line needs a short exact quote in \"…\"", errors)
        self.assertTrue(any("write '- **Due:** <date>" in e for e in errors))

    def test_links_are_checked(self):
        self.page("assignments.md", assignments(("AUD-1", [self.due("2026-10-30", page=4), "- **Task:** x ([gone p. 1](files/gone--12345678.md))",
                                                           "- **Task:** y ([news](news.md#a1-deadbeef))", "- **Task:** z ([up](../../../config/x.md))"])))
        errors = self.errors()
        self.assertIn(f"AUD-1: link text cites p. 4 but {self.note} covers pages 1–3", errors)
        self.assertIn("AUD-1: broken link: files/gone--12345678.md", errors)
        self.assertIn("AUD-1: broken link: news.md#a1-deadbeef", errors)
        self.assertIn("AUD-1: link leads outside wiki/: ../../../config/x.md", errors)

    def test_exam_and_topics(self):
        self.page("exam.md", "# AUD — Exam\n\nDesign work — see [assignments](assignments.md).\n\n## Rules\n- Final review in January.\n")
        self.page("topics.md", f"# AUD — Topics\n\n## Brief\n- Layers and scale ([brief p. 2](files/{self.note})).\n")
        self.assertTrue(any("no source link" in e and "January" in e for e in self.errors("exam.md")))
        self.assertEqual(self.errors("topics.md"), [])

    def test_lint_warnings_do_not_fail(self):
        r = self.run_check(write=False)
        self.assertTrue(r["ok"]); self.assertIn("data/wiki/aud/news.md: not written yet", r["lint"])
        (self.aud / "notes.txt").write_text("x", encoding="utf-8")
        self.assertIn("data/wiki/aud/notes.txt: unexpected file in a course folder", self.run_check(write=False)["lint"])


ANN = [{"course": "aud", "anchor": "a7-aaaaaaaa", "announcement": "7", "date": "2026-10-19", "edited": False},
       {"course": "aud", "anchor": "a7-bbbbbbbb", "announcement": "7", "date": "2026-10-19", "edited": True},
       {"course": "aud", "anchor": "a5-cccccccc", "announcement": "5", "date": "2026-10-02", "edited": False},
       {"course": "up", "anchor": "a9-dddddddd", "announcement": "9", "date": "2026-10-01", "edited": False}]


def answer(anchor, day, words='"Yes, on 15 Jan; the teacher said so in class."', question='"Is the review still on 15 Jan?"'):
    lines = [f'<a id="{anchor}"></a>', f"## {day} — Final review date"]
    lines += [f"- **Question:** {question}"] if question else []
    lines += [f"- **Answer:** {words}"] if words else []
    return lines + [""]


class AnswersCase(PagesBase):
    """D75: the user's answers in chat are a source, in the course's answers.md."""

    def answers(self, *entries):
        self.page("answers.md", "\n".join(["# AUD — Your answers", "", *[l for e in entries for l in e]]))

    def test_an_answer_is_a_source(self):
        self.assertEqual(self.run_check()["pages_invalid"], [])   # no answers.md: nothing to check, no lint
        self.answers(answer("u-2026-10-20-2", "2026-10-20"), answer("u-2026-10-20-1", "2026-10-20", question=None))
        cite = "([your answer 2026-10-20](answers.md#u-2026-10-20-2))"
        self.page("assignments.md", assignments(("AUD-1", [f'- **Due:** 2027-01-15 — "Yes, on 15 Jan" {cite}',
                                                           f"- **Task:** final review {cite}"])))
        self.assertEqual(self.errors("answers.md"), []); self.assertEqual(self.errors(), [])
        lint = self.run_check(write=False)["lint"]
        self.assertFalse(any("answers.md" in w for w in lint))   # an expected file, not "unexpected"
        self.page("assignments.md", assignments(("AUD-1", ["- **Task:** x ([your answer](answers.md#u-2026-10-20-9))"])))
        self.assertIn("AUD-1: broken link: no anchor '#u-2026-10-20-9' in answers.md", self.errors())
        # Review 2026-12-04: an answers.md that fails its checks gives no sources (the entry may lack the user's words).
        self.page("assignments.md", assignments(("AUD-1", [f"- **Task:** final review {cite}"])))
        self.answers(answer("u-2026-10-20-2", "2026-10-20", words=None))
        self.assertTrue(self.errors("answers.md"))
        self.assertTrue(any("no source link" in e for e in self.errors()))

    def test_answer_format(self):
        self.answers(answer("u-2026-10-19-1", "2026-10-19"),           # older first: wrong order
                     answer("u-2026-10-20-1", "2026-10-20", words=None),   # no answer
                     answer("u-2026-10-21-1", "2026-10-20"),           # anchor date differs from the heading
                     answer("u-2026-10-22-1", "2026-10-22"),           # tomorrow
                     answer("u-2026-10-19-1", "2026-10-19", words="no quotes"),
                     ['<a id="u-2026-02-30-1"></a>', "## 2026-02-30 — x", '- **Answer:** "y"', ""],
                     ['<a id="u-2026-10-18-1"></a>', "## 2026-10-18 — x", '- **Answer:** "y" ([gone](files/gone--12345678.md))',
                      "Free text.", ""])
        errors = "\n".join(self.errors("answers.md"))
        for expected in ("an entry needs exactly one '- **Answer:**", "must be the anchor <a id=\"u-2026-10-20-N\">",
                         "can't be dated in the future", "entries must be newest first", "appears twice",
                         "2026-02-30 is not a real date", "only '- **Question:**", "broken link: files/gone--12345678.md"):
            self.assertIn(expected, errors)


    def one_error(self, *lines, title="# AUD — Your answers"):
        """The errors of an answers.md with this text (one problem each, so each check is tested on its own)."""
        self.page("answers.md", "\n".join([title, "", *lines, ""]))
        return self.errors("answers.md")

    def test_each_problem_alone(self):
        good = answer("u-2026-10-20-1", "2026-10-20")
        self.assertEqual(self.one_error(*good), [])
        cases = {
            "heading must be '## YYYY-MM-DD": ['<a id="u-2026-10-20-1"></a>', "## Final review", '- **Answer:** "y"'],
            "must be the anchor": ["## 2026-10-20 — x", '- **Answer:** "y"'],
            "exactly one '- **Answer:**": ['<a id="u-2026-10-20-1"></a>', "## 2026-10-20 — x", '- **Answer:** "a"', '- **Answer:** "b"'],
            "exactly one '- **Answer:** ": ['<a id="u-2026-10-20-1"></a>', "## 2026-10-20 — x", '- **Question:** "q"'],
            "only '- **Question:**": [*good[:-1], "- some note"],
            "an anchor may only be": ['<a id="u-2026-10-20-1"></a>', "## 2026-10-20 — x", '- **Answer:** "y <a id="u-2026-10-20-7"></a>"'],
            "newest first": [*answer("u-2026-10-20-1", "2026-10-20"), *answer("u-2026-10-20-2", "2026-10-20")],   # same day: 2 before 1
        }
        for expected, lines in cases.items():
            errors = self.one_error(*lines)
            self.assertEqual(len(errors), 1, (expected, errors)); self.assertIn(expected.strip(), errors[0])
        errors = self.one_error('<a id="u-2026-10-20-9"></a>', '- **Answer:** "made up"', *good, title="# x")
        self.assertEqual(errors, ["before the first entry: only a '# <course> — Your answers' title line"])
        self.assertEqual(len(self.one_error(*answer("u-2026-10-20-01", "2026-10-20"))), 1)   # no leading zero

    def test_only_a_course_folders_answer_counts(self):
        (self.c.root / "data/wiki/answers.md").write_text('<a id="u-2026-10-20-1"></a>\n', encoding="utf-8")
        self.answers(answer("u-2026-10-20-1", "2026-10-20"))
        self.page("assignments.md", assignments(("AUD-1", ["- **Task:** x ([elsewhere](../answers.md#u-2026-10-20-1))"])))
        self.assertTrue(any("no source link" in e for e in self.errors()))   # a file the check never looks at
        self.page("assignments.md", assignments(("AUD-1", ["- **Task:** x ([title](answers.md#aud))"])))
        self.assertTrue(any("no source link" in e or "broken link" in e for e in self.errors()))


class NewsCase(unittest.TestCase):
    def check(self, text):
        top = Path(fixtures.TEST_ROOT).resolve()
        return pages.check_news("aud", text, top / "aud/news.md", top, {"announcements": ANN, "notes": {}, "now": NOW})

    def entry(self, anchor, heading, body="Summary of the news."):
        return f'<a id="{anchor}"></a>\n## {heading}\n{body}\n'

    def test_good_page(self):
        text = "# AUD — News\n\n" + self.entry("a7-bbbbbbbb", "2026-10-19 — Room change (edited)") + self.entry("a7-aaaaaaaa", "2026-10-19 — Room change") \
               + self.entry("a5-cccccccc", "2026-10-02 — Welcome")
        self.assertEqual(self.check(text), ([], ["a7-bbbbbbbb", "a7-aaaaaaaa", "a5-cccccccc"]))

    def test_problems(self):
        text = self.entry("a5-cccccccc", "2026-10-02 — Welcome") + self.entry("a7-aaaaaaaa", "2026-10-18 — Room change (edited)", body="") \
               + self.entry("a9-dddddddd", "2026-10-01 — Other course") + "## 2026-10-01 — No anchor\nText.\n" + self.entry("a5-cccccccc", "Welcome")
        errors, found = self.check(text)
        self.assertEqual(found, ["a5-cccccccc", "a7-aaaaaaaa"])
        self.assertEqual([e.split(": ", 1)[1] for e in errors], [
            "the date must be the announcement's date 2026-10-19", "only an edited announcement says '(edited)'",
            "entries must be newest first", "an entry needs a short summary",
            "the line before the heading must be the anchor of a known announcement of this course (see `news-queue`)",
            "the line before the heading must be the anchor of a known announcement of this course (see `news-queue`)",
            "heading must be '## YYYY-MM-DD — <title>': 'Welcome'"])


class AnnouncementLedgerCase(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.CollectionCase("runTest"); self.c.setUp()

    def tearDown(self): self.c.tearDown()

    def test_versions_anchors_and_queue(self):
        c = self.c
        for body, raw in [("Room A", "19/10/2026"), ("Room B", "19/10/2026")]:
            b = c.school_batches([]); b[1]["entries"] = [entry("news:7", "News", "announcement", "news:root", body=body, published_raw=raw)]
            c.import_(b); c.new_run("2026-10-19T11:00:00.000Z")
        items = pages.announcements(c.l.db)
        self.assertEqual([(i["course"], i["announcement"], i["date"], i["edited"]) for i in items],
                         [("geomatics", "7", "2026-10-19", False), ("geomatics", "7", "2026-10-19", True)])
        self.assertEqual(items[1]["previous_anchor"], items[0]["anchor"])
        self.assertRegex(items[0]["anchor"], r"^a7-[0-9a-f]{8}$")
        c.l.close()
        news = c.root / "data/wiki/geomatics/news.md"; news.parent.mkdir(parents=True)
        news.write_text(f'<a id="{items[0]["anchor"]}"></a>\n## 2026-10-19 — Room\nRoom A.\n', encoding="utf-8")
        q = pages.news_queue(c.root)
        c.l = fixtures.Ledger(c.root)
        self.assertEqual((q["announcements"], q["written"], q["waiting"]), (2, 1, 1))
        self.assertEqual((q["items"][0]["anchor"], q["items"][0]["body"]), (items[1]["anchor"], "Room B"))


if __name__ == "__main__": unittest.main()
