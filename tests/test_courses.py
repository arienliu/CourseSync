"""M7 step 1: the course table comes from the registered config (courses.py)."""
import copy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync import courses, reading
from coursesync.common import Rejected, encoded, parse
from coursesync.ledger import Ledger

TEST_ROOT = ROOT / "data" / "m1-tests"
TEST_ROOT.mkdir(parents=True, exist_ok=True)


def course(cid, name, **extra):
    return {"course_id": cid, "parent_course_id": None, "course_name": name, "teaching_unit": True, **extra}


class DefaultTableCase(unittest.TestCase):
    """The author's courses keep exactly the values the code had before M7."""

    def test_folders_and_order(self):
        self.assertEqual(courses.DEFAULT.folders, ("geomatics", "physics", "aud", "up", "statistics", "history", "studio-c"))

    def test_titles_prefixes_labels_exams(self):
        t = courses.DEFAULT
        self.assertEqual({f: t.prefix(f) for f in t.folders},
                         {"geomatics": "GEO", "physics": "PHY", "aud": "AUD", "up": "UP", "statistics": "PSM", "history": "HIS", "studio-c": "SC"})
        self.assertEqual({f: t.label(f) for f in t.folders},
                         {"geomatics": "Geomatics", "physics": "Physics", "aud": "AUD", "up": "UP", "statistics": "Statistics",
                          "history": "History", "studio-c": "Studio C"})
        self.assertEqual((t.title("aud"), t.exam("aud")), ("Architectural and Urban Design (Studio C)", "Design work"))
        self.assertEqual((t.title("studio-c"), t.exam("studio-c")), ("Studio C — shared material", "—"))
        self.assertEqual((t.title("geomatics"), t.exam("geomatics")), ("Geomatics", "Written + report"))
        self.assertEqual(t.drive_name("studio_c"), "Studio C Drive")

    def test_shared_course_hints(self):
        t = courses.DEFAULT
        self.assertEqual(t.course_for("studio_c", "01_Information/LECTURES/Lectures_PSM", "x.pdf"), "statistics")
        self.assertEqual(t.course_for("studio_c", "UP_material", "PSM notes.pdf"), "statistics")   # same order as before: AUD, PSM, UP
        self.assertEqual(t.course_for("studio_c", "Lectures", "lesson up.pdf"), "studio-c")       # tokens are case-sensitive
        self.assertEqual(reading.course_for("studio_c_up", "PSM", "x.pdf"), "up")                # only a shared course uses hints


class ConfigTableCase(unittest.TestCase):
    """A course the code does not know gets derived values; explicit fields win; a bad table is refused."""

    def test_made_up_course_is_derived(self):
        t = courses.build([course("ml", "Machine Learning and Data Mining")])
        self.assertEqual(t.folders, ("machine-learning-and-data-mining",))
        f = t.folders[0]
        self.assertEqual((t.prefix(f), t.title(f), t.label(f), t.exam(f)),
                         ("MLDM", "Machine Learning and Data Mining", "Machine Learning and Data Mining", "unknown"))
        self.assertEqual(courses.build([course("g", "Geotecnica")]).prefix("geotecnica"), "GEO")   # one word: its first letters
        self.assertEqual(courses.build([course("s", "Scienza delle Costruzioni")]).prefix("scienza-delle-costruzioni"), "SC")

    def test_explicit_fields_win(self):
        t = courses.build([course("geomatics", "Geomatics", wiki="geo-lab", prefix="GL", title="Geo lab", label="Geo", exam="Oral")])
        self.assertEqual(t.folders, ("geo-lab",))
        self.assertEqual((t.prefix("geo-lab"), t.title("geo-lab"), t.label("geo-lab"), t.exam("geo-lab")), ("GL", "Geo lab", "Geo", "Oral"))

    def test_shared_course_with_custom_hints(self):
        t = courses.build([course("lab", "Design Lab", teaching_unit=False),
                           {**course("lab_a", "Architecture"), "parent_course_id": "lab", "hints": ["ARCH"]},
                           {**course("lab_b", "Building Technology"), "parent_course_id": "lab"}])
        self.assertEqual(t.folders, ("architecture", "building-technology", "design-lab"))
        self.assertEqual(t.course_for("lab", "ARCH", "a.pdf"), "architecture")
        self.assertEqual(t.course_for("lab", "x", "BT notes.pdf"), "building-technology")
        self.assertEqual(t.course_for("lab", "x", "y.pdf"), "design-lab")

    def test_review_fixes(self):
        # a known id with another course's name gets derived values, not the author's
        t = courses.build([course("geomatics", "Geomatics for Engineers")])
        self.assertEqual((t.folders, t.prefix("geomatics-for-engineers"), t.exam("geomatics-for-engineers")),
                         (("geomatics-for-engineers",), "GE", "unknown"))
        # unsafe characters in a name are left out of the derived title and label
        t = courses.build([course("d", "Design: Lab/Studio [A]")])
        self.assertEqual((t.title("design-lab-studio-a"), t.label("design-lab-studio-a")), ("Design Lab Studio A", "Design Lab Studio A"))
        # a Roman numeral counts
        self.assertEqual(courses.build([course("a", "Analysis I")]).prefix("analysis-i"), "AI")
        with self.assertRaises(Rejected):   # "Analysis II" also gives AI: the user must set one prefix
            courses.build([course("a", "Analysis I"), course("b", "Analysis II")])
        # two parts of one shared course cannot share a hint
        with self.assertRaises(Rejected):
            courses.build([course("lab", "Lab", teaching_unit=False, prefix="LAB"),
                           {**course("a", "Architecture"), "parent_course_id": "lab", "hints": ["X"]},
                           {**course("b", "Building"), "parent_course_id": "lab", "hints": ["X"]}])

    def test_bad_tables_are_refused(self):
        cases = [
            [course("a", "Machine Learning"), course("b", "Mobile Labs")],                    # same derived prefix ML
            [course("a", "Physics", wiki="physics"), course("b", "Physics II", wiki="physics", prefix="PHB")],
            [course("a", "Physics", wiki="Physics!")],
            [course("a", "Physics", prefix="phy")],
            [course("a", "Physics", prefx="PHY")],                                           # a typo is not ignored
            [course("a", "X")],                                                                # no usable prefix
            [{**course("a", "Physics"), "parent_course_id": "missing"}],
            [course("a", "Physics"), course("a", "Physics again")],
            [course("a", "Physics", wiki="con")],
            [course("a", "Physics", exam="Written | oral")],
            [course("a", "Physics", hints="PHY")],
            [course("a", "Physics", title="Physics: lab")],
            [course("a", "Physics", label="A/B")],
            [course("a", "Physics", title="Physics\r")],
            [],
        ]
        for c in cases:
            with self.subTest(c=c), self.assertRaises(Rejected) as e:
                courses.build(c)
            self.assertEqual(e.exception.code, "course_table_invalid")


class RegisteredTableCase(unittest.TestCase):
    """At run time the table comes from the registered snapshot, not from the file on disk."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="courses-", dir=TEST_ROOT))
        (self.root / "config").mkdir()
        self.cfg = parse((ROOT / "config/sources.example.json").read_bytes())
        self.l = Ledger(self.root, initialize=True)

    def tearDown(self):
        self.l.close()
        assert self.root.resolve().is_relative_to(TEST_ROOT.resolve())
        shutil.rmtree(self.root)

    def register(self, cfg):
        (self.root / "config/test.json").write_bytes(encoded(cfg))
        self.l.import_config("config/test.json")

    def test_no_config_yet_gives_default(self):
        self.assertIs(courses.of(self.l.db), courses.DEFAULT)

    def test_example_config_gives_the_known_table(self):
        self.register(self.cfg)
        t = courses.of(self.l.db)
        self.assertEqual(t.folders, courses.DEFAULT.folders)
        self.assertEqual([t.title(f) for f in t.folders], [courses.DEFAULT.title(f) for f in t.folders])

    def test_registered_fields_are_used_and_disk_edits_are_not(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["courses"][0]["exam"] = "Oral"
        self.register(cfg)
        cfg["courses"][0]["exam"] = "Written"   # edited on disk but never accepted
        (self.root / "config/test.json").write_bytes(encoded(cfg))
        self.assertEqual(courses.of(self.l.db).exam("geomatics"), "Oral")

    def test_bad_table_is_refused_at_registration(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["courses"][1]["prefix"] = "GEO"   # the same as geomatics
        with self.assertRaises(Rejected) as e:
            self.l.check_config_shape(cfg)
        self.assertEqual(e.exception.code, "course_table_invalid")


if __name__ == "__main__":
    unittest.main()
