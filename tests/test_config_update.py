"""Deliberate config changes (D29): settings may change, a source's identity may not."""
import copy
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Rejected, encoded
from coursesync.config_update import plan_config, apply_config
from coursesync.guard import claim, process_birth
from coursesync.service import Service
import test_m2 as fixtures


class ConfigUpdateCase(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.CollectionCase("runTest"); self.c.setUp()

    def tearDown(self): self.c.tearDown()

    def write(self, change):
        cfg = copy.deepcopy(self.c.cfg); change(cfg)
        (self.c.root / "config/test.json").write_bytes(encoded(cfg))
        return plan_config(self.c.l, "config/test.json")

    def reclaim(self):
        c = self.c; c.identity = claim(c.l, os.getpid(), process_birth(os.getpid())); c.s = Service(c.l, c.identity, clock=lambda: c.time)

    def drive(self, cfg):
        return next(s for s in cfg["sources"] if s["source_id"] == self.c.drive)

    def test_unchanged_config_needs_nothing(self):
        plan = plan_config(self.c.l, "config/test.json")
        self.assertFalse(plan["changed"]); self.assertEqual(plan["refused"], [])

    def test_edited_config_blocks_runs_until_accepted(self):
        plan = self.write(lambda cfg: self.drive(cfg).update(folder_label="Renamed label"))
        self.assertEqual(plan["settings_changed"], [self.c.drive + ".folder_label"]); self.assertEqual(plan["refused"], [])
        self.c.ok("finish_run", scope_note="close before next run"); self.reclaim()
        refused = self.c.call("begin_run", configuration_ref="config/test.json", scope="next", trigger="test", source_ids=[self.c.drive])
        self.assertEqual(refused["reason_code"], "configuration_mapping_change_requires_revision")
        result = apply_config(self.c.l, plan)
        self.assertTrue(result["applied"])
        begun = self.c.call("begin_run", configuration_ref="config/test.json", scope="next", trigger="test", source_ids=[self.c.drive])
        self.assertNotEqual(begun.get("admission_state"), "rejected", begun)
        self.assertEqual(len(list((self.c.root / "data/logs/config").iterdir())), 1)

    def test_identity_change_is_refused(self):
        plan = self.write(lambda cfg: self.drive(cfg).update(folder_id="another_folder"))
        self.assertIn("folder_id", plan["refused"][0])
        with self.assertRaisesRegex(Rejected, "config_identity_change_refused"): apply_config(self.c.l, plan)
        revisions = {r[0] for r in self.c.l.db.execute("SELECT configuration_revision FROM sources")}
        self.assertEqual(revisions, {plan["old_revision"]})

    def test_removed_source_is_refused(self):
        plan = self.write(lambda cfg: cfg.update(sources=[s for s in cfg["sources"] if s["source_id"] != self.c.drive]))
        self.assertIn("source removed", plan["refused"][0])

    def test_course_rename_is_refused(self):
        plan = self.write(lambda cfg: cfg["courses"][0].update(course_name="Something else"))
        self.assertTrue(any("course" in r for r in plan["refused"]))

    def test_new_source_is_added(self):
        def add(cfg):
            extra = copy.deepcopy(self.drive(cfg)); extra.update(source_id="drive_extra", folder_id="extra_root"); cfg["sources"].append(extra)
        plan = self.write(add)
        self.assertEqual(plan["sources_added"], ["drive_extra"]); self.assertEqual(plan["refused"], [])
        apply_config(self.c.l, plan)
        self.assertIsNotNone(self.c.l.one("SELECT 1 FROM sources WHERE source_id='drive_extra'", required=False))


if __name__ == "__main__": unittest.main()
