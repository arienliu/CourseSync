"""school-setup (M7 step 5): made-up portal pages; only pages that confirm their own number are proposed."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync import courses, school_setup as setup
from coursesync.common import Rejected
from coursesync.school import RELOGIN

TEST_ROOT = ROOT / "data" / "m1-tests"
TEST_ROOT.mkdir(parents=True, exist_ok=True)
TODAY = "2026-12-03"


def entry(code, name, id_=None, url="", modules=()):
    """A course-list row as the portal sends it (2026-12-03): whole-number ids; a course with modules lists them."""
    row = {"name": name, "shortcode": code, "numcor": 1, "alfa": "JJ-JJ", "cfu": 6, "isModule": False, "hasModules": bool(modules),
           "id": id_, "teacherId": 1, "teacherName": "x", "year": 2027, "url": url, "previousEditions": [{"id": 1}]}
    if modules:
        row["modules"] = [{**entry(code, n, i), "isModule": True} for n, i in modules]
    return row


def page(code, title, number, letters="JJ-JJ", teachers=(), year="2026/27"):
    """What a course page shows: heading, the selected year option (with its to_inc) and the teacher links."""
    section = f" ({letters})" if letters else ""
    return {"heading": f"{code} - {title}{section} (6 cfu)",
            "selected": [{"text": f"{year} - {title} ({code})",
                          "value": f"/pls/portal30/sviluppo.portlet_corsi.altri_anni?cod_ins={code}&from_inc={number}&to_inc={number}&a_acc=2027"}],
            "teachers": list(teachers)}


def link(code, number):
    return f"https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?cod_ins={code}&incarico={number}"


class FakePortal:
    def __init__(self, rows, links, pages, relogin=()):
        self.rows, self.hrefs, self.pages, self.relogin, self.opened = rows, links, pages, set(relogin), []
        self.guides = {}   # code -> what the public course guide shows (or a Rejected to raise)

    def sign_in(self, timeout):
        # The real answer also carries personal data; school-setup must read only `carico`.
        return json.dumps({"success": True, "data": {"anagrafica": {"data": {"codiceFiscale": {"value": "SECRET"}}},
                                                     "carico": {"data": self.rows}}}).encode()

    def links(self):
        return self.hrefs

    def observe(self, code, number):
        self.opened.append((code, number))
        if (code, number) in self.relogin:
            raise Rejected(RELOGIN)
        if (code, number) not in self.pages:
            raise Rejected("school_navigation_failed")
        return self.pages[(code, number)]

    def guide(self, code, year):
        shown = self.guides.get(code, Rejected("school_navigation_failed"))
        if isinstance(shown, Rejected):
            raise shown
        return shown


def guide(codes, people, year="2026/27"):
    """What a public course guide shows (seen 2026-12-04): its codes and year, then 'Last First' names."""
    return {"lines": [codes, f"A.A. {year}"], "people": [{"name": n, "co": co} for n, co in people]}


def made_up_portal(**kw):
    rows = [entry("01ABCDE", "Machine Learning", 111),
            entry("02FGHIJ", "Design Studio", 221, modules=[("Architecture", 221), ("Urban planning", 222)]),
            entry("03KLMNO", "Data Ethics", 999)]                    # its id is not its page number
    links = [link("03KLMNO", "333"), link("03KLMNO", "333"),         # only a link has the right number
             link("09ZZZZZ", "900")]                                 # a link to a course not in the list
    pages = {("01ABCDE", "111"): page("01ABCDE", "Machine Learning", "111", teachers=["Ada Lovelace"]),
             ("02FGHIJ", "221"): page("02FGHIJ", "Design Studio (Architecture)", "221", "AA-ZZ", ["Gio Ponti"]),
             ("02FGHIJ", "222"): page("02FGHIJ", "Design Studio (Urban planning)", "222", "AA-ZZ", ["Maria de la Cruz"]),
             ("03KLMNO", "999"): page("03KLMNO", "Data Ethics", "333"),  # the page shows another to_inc
             ("03KLMNO", "333"): page("03KLMNO", "Data Ethics", "333", None)}
    return FakePortal(rows, links, pages, **kw)


class SetupCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="setup-", dir=TEST_ROOT))
        (self.root / "config").mkdir()
        for name in ("sources.polito-2026-27.example.json", "mail.example.json"):
            shutil.copyfile(ROOT / "config" / name, self.root / "config" / name)

    def tearDown(self):
        assert self.root.resolve().is_relative_to(TEST_ROOT.resolve())
        shutil.rmtree(self.root)

    def run_setup(self, portal):
        return setup.plan_setup(self.root, portal, today=TODAY)

    def read(self, relative):
        return json.loads((self.root / relative).read_text(encoding="utf-8"))

    def test_new_student_gets_a_config_of_confirmed_pages_only(self):
        result = self.run_setup(made_up_portal())
        self.assertEqual(result["written"], {"sources": "config/sources.local.json", "mail": "config/mail.local.json"})
        cfg = self.read("config/sources.local.json")
        school = {(s["course_code"], s["teaching_assignment_id"]) for s in cfg["sources"] if s["kind"] == "polito_course"}
        self.assertEqual(school, {("01ABCDE", "111"), ("02FGHIJ", "221"), ("02FGHIJ", "222"), ("03KLMNO", "333")})
        self.assertFalse(any(s["course_code"] in ("01PRYWG", "01WOSWG") for s in cfg["sources"] if "course_code" in s))   # no author course
        reasons = {(x["code"], x.get("page")): x["reason"] for x in result["left_out"]}
        self.assertEqual(reasons, {("03KLMNO", "999"): "page_number_not_confirmed",
                                   ("09ZZZZZ", "900"): "linked on the student page but not in its course list"})
        by_id = {c["course_id"]: c for c in cfg["courses"]}
        studio = by_id["design_studio"]
        self.assertFalse(studio["teaching_unit"])
        parts = sorted(c["course_name"] for c in cfg["courses"] if c["parent_course_id"] == "design_studio")
        self.assertEqual(parts, ["Architecture", "Urban planning"])
        table = courses.build(cfg["courses"])   # valid table: folders and prefixes unique
        self.assertEqual(len(set(table.by_folder)), len(cfg["courses"]))
        mails = {s["course_id"] for s in cfg["sources"] if s["kind"] == "polito_mail"}
        self.assertEqual(mails, set(by_id))   # one per course, the studio included
        ml = next(s for s in cfg["sources"] if s.get("course_code") == "01ABCDE")
        self.assertEqual((ml["academic_year"], ml["course_entry_url"], ml["enabled"]),
                         ("2026/27", "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=111", False))
        added = {a["code"] + "/" + a["page"]: a["letters"] for a in result["added"]}
        self.assertEqual(added["01ABCDE/111"], "JJ-JJ"); self.assertIsNone(added["03KLMNO/333"])
        mail = self.read("config/mail.local.json")
        self.assertEqual(mail["collect_from"], TODAY); self.assertNotIn("catch_up", mail)
        self.assertIn({"first": "Ada", "last": "Lovelace", "course_id": "machine_learning"},
                      [{k: t[k] for k in ("first", "last", "course_id")} for t in mail["teachers"]])
        self.assertEqual(len(result["names_to_check"]), 1); self.assertIn("Maria de la Cruz", result["names_to_check"][0])
        for name in ("sources.local.json", "mail.local.json"):
            self.assertNotIn("SECRET", (self.root / "config" / name).read_text(encoding="utf-8"))   # only `carico` is read
        self.assertNotIn("SECRET", json.dumps(result))

    def test_existing_config_is_never_replaced(self):
        self.run_setup(made_up_portal())
        before = (self.root / "config/sources.local.json").read_bytes()
        again = self.run_setup(made_up_portal())   # nothing new: nothing written
        self.assertEqual(again["written"], {"sources": None, "mail": None}); self.assertEqual(len(again["already_in_config"]), 4)
        portal = made_up_portal()
        portal.rows.append(entry("04PQRST", "Robotics", 444))
        portal.pages[("04PQRST", "444")] = page("04PQRST", "Robotics", "444", teachers=["Alan Turing"])
        result = self.run_setup(portal)
        self.assertEqual(result["written"], {"sources": "config/sources.proposed.local.json", "mail": "config/mail.proposed.local.json"})
        self.assertEqual((self.root / "config/sources.local.json").read_bytes(), before)
        proposed = self.read("config/sources.proposed.local.json")
        old = json.loads(before)
        self.assertEqual(proposed["sources"][:len(old["sources"])], old["sources"])   # everything kept, in order
        self.assertEqual([s["source_id"] for s in proposed["sources"][len(old["sources"]):]],
                         ["polito_robotics_2026_27", "mail_robotics_2026_27"])
        self.assertIn("config-update --accept-proposal", result["next"][0])   # M10: the proposal is added by one command
        self.assertEqual(self.run_setup(portal)["written"]["sources"], "config/sources.proposed-2.local.json")   # a new name, never a replacement

    def test_teaching_periods_are_kept_and_filled_in(self):
        # M10: the course list's teachingPeriod goes into new pages, and into pages already in the config (a proposal).
        self.run_setup(made_up_portal())
        before = (self.root / "config/sources.local.json").read_bytes()
        self.assertFalse(any("teaching_period" in s for s in json.loads(before)["sources"]))   # this portal had none
        portal = made_up_portal()
        portal.rows[0]["teachingPeriod"] = "1"
        portal.rows[1]["modules"][1]["teachingPeriod"] = 2   # only this module says it: only its page gets it
        portal.rows[2]["teachingPeriod"] = "x" * 21           # too long to be a period: left out
        result = self.run_setup(portal)
        self.assertEqual(result["added"], [])
        self.assertEqual(result["written"]["sources"], "config/sources.proposed.local.json")
        self.assertEqual((self.root / "config/sources.local.json").read_bytes(), before)
        proposed = {s["course_code"] + "/" + s["teaching_assignment_id"]: s.get("teaching_period")
                    for s in self.read("config/sources.proposed.local.json")["sources"] if s["kind"] == "polito_course"}
        self.assertEqual(proposed, {"01ABCDE/111": "1", "02FGHIJ/221": None, "02FGHIJ/222": "2", "03KLMNO/333": None})
        self.assertEqual(len(result["periods_added"]), 2)

    def test_module_periods_stay_per_page(self):
        portal = made_up_portal()
        portal.rows[1]["teachingPeriod"] = "1-2"               # the course row: all year
        portal.rows[1]["modules"][0]["teachingPeriod"] = "1"   # its modules: one semester each
        portal.rows[1]["modules"][1]["teachingPeriod"] = "2"
        portal.rows[2]["teachingPeriod"] = "2"                 # its only page (333) is reached through a link: the row's value
        self.run_setup(portal)
        periods = {s["teaching_assignment_id"]: s.get("teaching_period")
                   for s in self.read("config/sources.local.json")["sources"] if s["kind"] == "polito_course"}
        self.assertEqual(periods, {"111": None, "221": "1", "222": "2", "333": "2"})

    def test_module_added_later_joins_its_parent(self):
        portal = made_up_portal()
        del portal.pages[("02FGHIJ", "222")]
        self.run_setup(portal)
        cfg = self.read("config/sources.local.json")
        self.assertIn("design_studio", {c["course_id"] for c in cfg["courses"]})
        result = self.run_setup(made_up_portal())
        proposed = self.read("config/sources.proposed.local.json")
        new = [c for c in proposed["courses"] if c["course_id"] not in {x["course_id"] for x in cfg["courses"]}]
        self.assertEqual([(c["course_name"], c["parent_course_id"]) for c in new], [("Urban planning", "design_studio")])
        self.assertEqual([a["page"] for a in result["added"]], ["222"])

    def test_a_new_page_of_a_single_course_joins_it(self):
        """Review 2026-12-04: a second page for a course listed as one course (e.g. another section) joins that course,
        as course-add does, instead of making a parent course beside it."""
        self.run_setup(made_up_portal())
        cfg = self.read("config/sources.local.json")
        portal = made_up_portal()
        portal.rows.append(entry("01ABCDE", "Machine Learning", 112))
        portal.pages[("01ABCDE", "112")] = page("01ABCDE", "Machine Learning", "112", teachers=["Ada Lovelace"])
        result = self.run_setup(portal)
        proposed = self.read("config/sources.proposed.local.json")
        self.assertEqual(proposed["courses"], cfg["courses"])   # no new course, no new parent
        new = proposed["sources"][len(cfg["sources"]):]
        self.assertEqual([(s["kind"], s["course_id"], s["teaching_assignment_id"]) for s in new],
                         [("polito_course", "machine_learning", "112")])   # and no second mail source
        self.assertEqual([a["page"] for a in result["added"]], ["112"])

    def test_unknown_layout_and_lost_sign_in_stop(self):
        with self.assertRaises(Rejected) as e:
            setup.course_list(json.dumps({"data": {"carico": {"rows": []}}}).encode())
        self.assertEqual(e.exception.code, setup.LAYOUT)
        with self.assertRaises(Rejected) as e:
            setup.course_list(b"<html>sign in</html>")
        self.assertEqual(e.exception.code, RELOGIN)
        with self.assertRaises(Rejected) as e:
            self.run_setup(made_up_portal(relogin=[("02FGHIJ", "221")]))
        self.assertEqual(e.exception.code, RELOGIN)
        self.assertEqual(sorted(p.name for p in (self.root / "config").iterdir()),
                         ["mail.example.json", "sources.polito-2026-27.example.json"])   # nothing written

    def test_page_of_another_course_or_year_is_refused(self):
        other = page("01ABCDE", "Machine Learning", "111")
        other["heading"] = "05UVWXY - Something else (6 cfu)"
        with self.assertRaises(Rejected) as e:
            setup.confirm("01ABCDE", "111", other)
        self.assertEqual(e.exception.code, "source_identity_mismatch")
        no_year = page("01ABCDE", "Machine Learning", "111"); no_year["selected"][0]["text"] = "Machine Learning (01ABCDE)"
        with self.assertRaises(Rejected) as e:
            setup.confirm("01ABCDE", "111", no_year)
        self.assertEqual(e.exception.code, "school_year_not_shown")

    def test_config_update_accepts_the_proposal(self):
        from coursesync.config_update import apply_config, plan_config
        import test_m2 as fixtures
        from unittest.mock import patch
        real = fixtures.parse

        def filled(raw):   # the fixture's example config with every school page number filled in, as a user's would be
            cfg = real(raw)
            for i, s in enumerate(cfg["sources"]):
                if s["kind"] == "polito_course" and not str(s["teaching_assignment_id"]).isdecimal():
                    s["teaching_assignment_id"] = str(900 + i)
            return cfg
        c = fixtures.CollectionCase("runTest")
        with patch.object(fixtures, "parse", filled): c.setUp()
        self.addCleanup(c.tearDown)
        for name in ("sources.polito-2026-27.example.json", "mail.example.json"):
            shutil.copyfile(ROOT / "config" / name, c.root / "config" / name)
        result = setup.plan_setup(c.root, made_up_portal(), config="config/test.json", today=TODAY)
        self.assertEqual(result["written"]["sources"], "config/sources.proposed.local.json")
        plan = plan_config(c.l, result["written"]["sources"])
        self.assertEqual(plan["refused"], []); self.assertEqual(len(plan["sources_added"]), 4)   # 4 pages; this config has no e-mail source, so none is added
        self.assertTrue(apply_config(c.l, plan)["applied"])

    def test_link_to_last_years_page_is_left_out(self):
        portal = made_up_portal()
        portal.hrefs.append(link("01ABCDE", "110"))
        portal.pages[("01ABCDE", "110")] = page("01ABCDE", "Machine Learning", "110", year="2025/26")
        result = self.run_setup(portal)
        reasons = {(x["code"], x.get("page")): x["reason"] for x in result["left_out"]}
        self.assertEqual(reasons[("01ABCDE", "110")], "other_year (2025/26, not 2026/27)")
        cfg = self.read("config/sources.local.json")
        self.assertEqual([c["course_id"] for c in cfg["courses"] if "machine" in c["course_id"]], ["machine_learning"])   # no modules made up

    def test_a_page_that_fails_does_not_make_modules(self):
        portal = made_up_portal()
        del portal.pages[("03KLMNO", "999")]   # the list's own number does not open; the link's does
        self.run_setup(portal)
        ethics = [c for c in self.read("config/sources.local.json")["courses"] if "ethics" in c["course_id"]]
        self.assertEqual(ethics, [{"course_id": "data_ethics", "parent_course_id": None, "course_name": "Data Ethics", "teaching_unit": True}])

    def test_unfilled_template_stops_with_a_reason(self):
        shutil.copyfile(ROOT / "config/sources.polito-2026-27.example.json", self.root / "config/sources.local.json")
        with self.assertRaises(Rejected) as e:
            self.run_setup(made_up_portal())
        self.assertEqual(e.exception.code, "config_has_placeholders")
        with self.assertRaises(Rejected):
            setup.plan_setup(self.root, made_up_portal(), timeout=0)

    def test_no_teachers_no_mail_sources(self):
        portal = made_up_portal()
        for observed in portal.pages.values(): observed["teachers"] = []
        result = self.run_setup(portal)
        self.assertIsNone(result["written"]["mail"])
        self.assertFalse([s for s in self.read("config/sources.local.json")["sources"] if s["kind"] == "polito_mail"])

    def test_same_long_name_twice_still_fits_the_table(self):
        name = "Laboratory of Geomatics for Architecture modeling"
        portal = FakePortal([entry("01AAAAA", name, 1)], [], {("01AAAAA", "1"): page("01AAAAA", name, "1")})
        self.run_setup(portal)
        portal.rows.append(entry("01BBBBB", name, 2)); portal.pages[("01BBBBB", "2")] = page("01BBBBB", name, "2")
        result = self.run_setup(portal)
        proposed = self.read(result["written"]["sources"])
        table = courses.build(proposed["courses"])
        self.assertTrue(all(len(f) <= 40 for f in table.by_folder)); self.assertEqual(len(table.by_folder), 2)

    def test_course_guide_adds_co_lecturers_and_tutors(self):
        # M11 step 3: everyone the guide lists, all sections, once; a name already listed (in any order) is skipped.
        portal = made_up_portal()
        portal.guides = {
            "01ABCDE": guide("01ABCDE, 01ABCXX", [("Lovelace Ada", False), ("Babbage Charles", False),   # another section
                                                  ("Hopper Grace", True), ("Hopper  Grace", True)]),
            "02FGHIJ": guide("02FGHIJ", [("Ponti Gio", False), ("Llorca Ferrer Carla", True)]),   # Ponti: a module's teacher
            "03KLMNO": guide("03KLMNO", [("Turing Alan", True)], year="2025/26")}                   # last year's guide
        result = self.run_setup(portal)
        people = {(t["first"], t["last"], t["course_id"]): t["basis"] for t in self.read("config/mail.local.json")["teachers"]}
        self.assertEqual(people[("Charles", "Babbage", "machine_learning")],
                         "school-setup: lecturer in the public course guide (01ABCDE, 2026/27)")
        self.assertIn("co-lecturer or tutor", people[("Grace", "Hopper", "machine_learning")])
        self.assertIn(("Ferrer Carla", "Llorca", "design_studio"), people)   # a course with modules: on the parent
        self.assertFalse(any(last in ("Lovelace", "Ponti", "Turing") and "guide" in basis
                             for (_, last, _), basis in people.items()))
        self.assertEqual(len([k for k in people if k[1] == "Hopper"]), 1)
        self.assertTrue(any("Llorca Ferrer Carla" in c and "last name first" in c for c in result["names_to_check"]))
        self.assertEqual(result["course_guide"], {"people_listed": 5, "teachers_proposed": 3, "not_read": [{"code": "03KLMNO", "reason": "course_guide_not_confirmed"}]})
        self.assertEqual(self.run_setup(portal)["written"]["mail"], None)   # a second run: everyone is listed already
        portal.guides["01ABCDE"] = Rejected(RELOGIN)                           # signed out while reading a guide: stop
        with self.assertRaises(Rejected) as e:
            self.run_setup(portal)
        self.assertEqual(e.exception.code, RELOGIN)

    def test_listed_as(self):
        entry_ = {"first": "Carla", "last": "Bertoli"}
        self.assertTrue(setup.listed_as(entry_, "Bertoli' Carla Teresa"))
        self.assertTrue(setup.listed_as({"first": "Guido", "last": "Lo Presti"}, "Lo Presti Guido Carlo Maria"))
        self.assertFalse(setup.listed_as(entry_, "Bertolì Maria"))
        self.assertFalse(setup.listed_as({"first": "", "last": "Bertoli"}, "Bertoli Carla"))
        self.assertEqual(setup.split_guide_name("Ferrandi Paolo"), ("Paolo", "Ferrandi", True))
        self.assertEqual(setup.split_guide_name("De Rosa Maria"), ("Maria", "De Rosa", False))     # the particle stays
        self.assertEqual(setup.split_guide_name("D' Amico Marco"), ("Marco", "D' Amico", False))
        self.assertEqual(setup.split_guide_name("Li Xiang"), ("Xiang", "Li", True))                # a surname, not a particle

    def test_course_guide_with_an_existing_config_and_list(self):
        self.run_setup(made_up_portal())   # the first setup: config and teacher list written
        cfg = self.read("config/sources.local.json")
        cfg["sources"] = [s for s in cfg["sources"] if s.get("source_id") != "mail_machine_learning_2026_27"]
        (self.root / "config/sources.local.json").write_text(json.dumps(cfg), encoding="utf-8")
        before = (self.root / "config/mail.local.json").read_bytes()
        portal = made_up_portal()
        portal.guides = {"01ABCDE": guide("01ABCDE", [("Babbage Charles", False)]),                   # no mail source
                         "03KLMNO": guide("03KLMNO", [("Ponti Gio", True), ("Q Rossi Mario", True), ("Turing Alan", True)])}
        result = self.run_setup(portal)
        self.assertIn({"code": "01ABCDE", "reason": "course_has_no_mail_source"}, result["course_guide"]["not_read"])
        self.assertEqual(result["written"]["mail"], "config/mail.proposed.local.json")   # never the list itself
        self.assertEqual((self.root / "config/mail.local.json").read_bytes(), before)
        new = [(t["first"], t["last"], t["course_id"]) for t in self.read("config/mail.proposed.local.json")["teachers"]
               if "guide" in t.get("basis", "")]
        self.assertEqual(new, [("Gio", "Ponti", "data_ethics"), ("Alan", "Turing", "data_ethics")])
        notes = " ".join(result["names_to_check"])
        self.assertIn("Ponti Gio: on the list for design_studio_architecture and now data_ethics", notes)   # mail goes to the first
        self.assertIn("Q Rossi Mario (data_ethics): not added", notes)
        self.assertEqual(result["course_guide"]["teachers_proposed"], 2)
        self.assertTrue(any("accept-proposal" in s for s in result["next"]))

    def test_heading_parts(self):
        self.assertEqual(setup.heading_parts("01PRYWG", "01PRYWG - Laboratory of Geomatics (JJ-JJ) (6 cfu)"), ("Laboratory of Geomatics", "JJ-JJ"))
        self.assertEqual(setup.heading_parts("01WOSWG", "01WOSWG - City Studio C (Urban planning) (AA-ZZ) (14 cfu)"),
                         ("City Studio C (Urban planning)", "AA-ZZ"))
        self.assertEqual(setup.heading_parts("01TLWWG", "01TLWWG - Building physics-1 (6 cfu)"), ("Building physics-1", None))


if __name__ == "__main__":
    unittest.main()
