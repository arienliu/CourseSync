"""M7 step 2: a Drive source's hand-in folders are its `blocked_folders` setting, not names in the code."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync.collectors import batch, collect_public_drive, entry
from coursesync.drive_runtime import settings_for
from coursesync.purge import plan_purge
from coursesync.common import Rejected, blocked_rules
from coursesync.folders import blocked_folders
import test_m2 as fixtures


class RulesCase(unittest.TestCase):
    def test_rules_are_read(self):
        self.assertEqual(blocked_rules({"blocked_folders": [{"name": "Consegne", "must_exist": True}, {"name": "Old", "must_exist": False}]}),
                         {"Consegne": True, "Old": False})
        self.assertEqual(blocked_rules({"blocked_folders": []}), {})   # declared: nothing to block

    def test_missing_setting_is_refused(self):
        with self.assertRaises(Rejected) as e:
            blocked_rules({"source_id": "drive_x", "folder_id": "root"})
        self.assertEqual(e.exception.code, "blocked_folders_missing")
        self.assertIn("config-update", e.exception.detail)

    def test_bad_settings_are_refused(self):
        for rules in ("02_Deliveries", [{"name": "A"}], [{"name": "A", "must_exist": "yes"}], [{"name": "", "must_exist": True}],
                      [{"name": "A/B", "must_exist": True}], [{"name": " A", "must_exist": True}],
                      [{"name": "A", "must_exist": True, "extra": 1}], [{"name": "A", "must_exist": True}, {"name": "A", "must_exist": False}]):
            with self.subTest(rules=rules), self.assertRaises(Rejected) as e:
                blocked_rules({"blocked_folders": rules})
            self.assertEqual(e.exception.code, "blocked_folders_invalid")


class CollectorUsesSettingCase(unittest.TestCase):
    def listing(self, root_entries, rules):
        html = fixtures.AdapterCase("runTest").html; seen = []
        class Public:
            def body(self, url):
                folder = url.split("id=")[1]; seen.append(folder)
                return html(root_entries) if folder == "root" else html([])
        result, _ = collect_public_drive({"folder_id": "root", "blocked_folders": rules}, lambda: "2026-10-20T10:00:00.000Z",
                                         lambda f, b: None, Public())
        return result, seen

    def test_another_students_hand_in_folder_is_never_opened(self):
        result, seen = self.listing([("hand", "Consegne studenti"), ("info", "Materiale")], [{"name": "Consegne studenti", "must_exist": True}])
        self.assertEqual(seen, ["root", "info"]); self.assertEqual(result["gaps"], [])

    def test_a_required_folder_that_is_missing_stops_the_scan(self):
        result, seen = self.listing([("info", "Materiale")], [{"name": "Consegne studenti", "must_exist": True}])
        self.assertEqual(seen, ["root"]); self.assertEqual(result["gaps"][0]["code"], "excluded_subtree_ambiguous")

    def test_the_authors_names_are_not_built_in_any_more(self):
        result, seen = self.listing([("delivery", "02_Deliveries"), ("info", "Materiale")], [])
        self.assertEqual(seen, ["root", "delivery", "info"])

    def test_no_setting_no_scan(self):
        with self.assertRaises(Rejected) as e:
            collect_public_drive({"folder_id": "root"}, lambda: "x", lambda f, b: None, object())
        self.assertEqual(e.exception.code, "blocked_folders_missing")


class RegisteredSettingCase(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.CollectionCase("runTest"); self.c.setUp()

    def tearDown(self): self.c.tearDown()

    def test_rules_come_from_the_registered_config(self):
        self.assertEqual(blocked_folders(self.c.l.db, self.c.drive), {"02_Deliveries": True, "Studio C": False})
        with self.assertRaises(Rejected):
            blocked_folders(self.c.l.db, "no_such_source")

    def test_a_config_without_the_setting_is_refused_at_registration(self):
        cfg = copy.deepcopy(self.c.cfg)
        del [s for s in cfg["sources"] if s["kind"] == "google_drive_folder"][0]["blocked_folders"]
        with self.assertRaises(Rejected) as e:
            self.c.l.check_config_shape(cfg)
        self.assertEqual(e.exception.code, "blocked_folders_missing")


    def test_a_resolved_folder_stays_blocked_after_its_name_is_dropped(self):
        c = self.c
        root = [entry("delivery", "02_Deliveries", "folder", "root"), entry("info", "Information", "folder", "root"),
                entry("studio", "Studio C", "folder", "root")]
        def listing(): return [batch("root", None, c.time, root, "end"), batch("info", "root", c.time, [], "end")]
        first = c.import_(listing(), check=c.check(c.drive), identity={"folder_id": "root", "evidence": "fixture"})
        self.assertEqual(first["scan_state"], "complete", first)   # Studio C resolved by name and remembered by ID
        with patch("coursesync.inventory.blocked_folders", return_value={"02_Deliveries": True}),                 patch("coursesync.purge.blocked_folders", return_value={"02_Deliveries": True}):
            second = c.import_(listing(), check=c.check(c.drive), identity={"folder_id": "root", "evidence": "fixture"})
            self.assertEqual(second["scan_state"], "complete", second)   # not a missing listing
            self.assertEqual(plan_purge(c.l, c.l.paths, c.drive, "studio")["folder_id"], "studio")   # still counts as blocked

    def test_the_config_file_must_be_the_registered_one(self):
        c = self.c
        self.assertEqual(settings_for(c.root, "config/test.json", c.drive, sha_of(c.root / "config/test.json"))["folder_id"], "root")
        with self.assertRaises(Rejected) as e:
            settings_for(c.root, "config/test.json", c.drive, "0" * 64)
        self.assertEqual(e.exception.code, "configuration_changed_during_run")


def sha_of(path):
    from coursesync.common import sha
    return sha(path.read_bytes())


if __name__ == "__main__":
    unittest.main()
