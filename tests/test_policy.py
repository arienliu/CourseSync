"""File policies (R12): which files are read and which are only saved, and revising old records."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Paths, Rejected
from coursesync.collectors import batch, entry
from coursesync.policies import plan_policies, apply_policies, summary
from coursesync.storage import POLICY_REVISION, policy_for
import test_m2 as fixtures
import test_drive_runtime

TIF = b"II*\x00" + b"\x00" * 60


class PolicyRuleCase(unittest.TestCase):
    def test_save_only_types(self):
        for name in ("map_1923.TIF", "ortho.tif", "data.qgs~", "notes.pdf~", "AdobeFnt23.lst", "acad.fmp", "plan.dwg", "layer.gpkg"):
            self.assertEqual(policy_for(name), "save_only", name)

    def test_readable_types(self):
        for name in ("brief.pdf", "NOTA_METODOLOGICA.txt", "slides.pptx", "photo.JPG", "data.zip", "INSTRUCTION"):
            self.assertEqual(policy_for(name), "read", name)


class PolicyRevisionCase(unittest.TestCase):
    def setUp(self):
        self.d = test_drive_runtime.DriveRuntimeCase("runTest"); self.d.setUp(); self.c = self.d.c

    def tearDown(self): self.d.tearDown()

    def download(self, files, contents, policy=None):
        result = self.c.import_([batch("root", None, self.c.time, files + [entry("delivery", "02_Deliveries", "folder", "root")], "fixture closed")],
                                check=self.c.check(self.c.drive), identity={"folder_id": "root", "evidence": "fixture"})
        collected = {"collection": result, "downloads": {f["remote_id"]: "https://drive.google.com/uc?id=" + f["remote_id"] for f in files}}
        if policy:
            with patch("coursesync.drive_runtime.policy_for", lambda name: policy), patch("coursesync.drive_runtime.POLICY_REVISION", "storage-v0.10"):
                return self.d.run_downloads(collected, self.d.transport(contents)[0], limit=10)
        return self.d.run_downloads(collected, self.d.transport(contents)[0], limit=10)

    def policy(self, remote):
        return tuple(self.c.l.one("""SELECT v.processing_policy, v.policy_revision FROM resource_versions v
            JOIN resources r ON r.resource_id=v.resource_id WHERE r.remote_resource_id=?""", (remote,)))

    def test_new_downloads_follow_the_rules(self):
        out = self.download([entry("bak", "data.qgs~", "file", "root"), entry("map", "map.tif", "file", "root"), entry("pdf", "brief.pdf", "file", "root")],
                            {"bak": b"<qgis/>", "map": TIF})
        self.assertTrue(all(x["receipt"]["admission_state"] == "accepted" for x in out), out)
        self.assertEqual(self.policy("bak"), ("save_only", POLICY_REVISION))  # staged as .bin, still accepted
        self.assertEqual(self.policy("map"), ("save_only", POLICY_REVISION))
        self.assertEqual(self.policy("pdf"), ("read", POLICY_REVISION))

    def test_save_only_is_refused_for_a_readable_format(self):
        out = self.download([entry("pdf", "brief.pdf", "file", "root")], {}, policy="save_only")
        self.assertEqual(out[0]["receipt"]["reason_code"], "unsupported_processing_policy")

    def test_old_records_are_revised_once_and_logged(self):
        self.download([entry("map", "map.tif", "file", "root"), entry("pdf", "brief.pdf", "file", "root")], {"map": TIF}, policy="read")
        self.assertEqual(self.policy("map"), ("read", "storage-v0.10"))
        changes = plan_policies(self.c.l)
        self.assertEqual(summary(changes, False)["by_direction"], {"read -> save_only": 1})
        self.assertEqual(self.policy("map")[0], "read")  # planning changes nothing
        apply_policies(self.c.l, Paths(self.c.root), changes)
        self.assertEqual(self.policy("map"), ("save_only", POLICY_REVISION))
        self.assertEqual(self.policy("pdf"), ("read", "storage-v0.10"))  # already right: untouched
        self.assertEqual(plan_policies(self.c.l), [])
        self.assertEqual(len(list((self.c.root / "data/logs/policy").iterdir())), 1)

    def test_refuses_when_reading_has_started(self):
        self.download([entry("map", "map.tif", "file", "root")], {"map": TIF}, policy="read")
        changes = plan_policies(self.c.l); changes[0]["readings"] = 1
        with self.assertRaisesRegex(Rejected, "policy_change_after_reading_started"):
            apply_policies(self.c.l, Paths(self.c.root), changes)
        self.assertEqual(self.policy("map")[0], "read")


if __name__ == "__main__": unittest.main()
