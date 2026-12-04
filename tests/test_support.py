"""`support-info` (M8 step 1): a summary safe to paste in public — no names, codes, paths or personal data."""
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import support
from coursesync.common import uid
import test_reading

PLANTED = "Mario_Rossi_tesi_finale.pdf"   # a name in a gap reference, the kind of text that must never be printed
COURSE_ID = "studio_c_aud"                # a course ID written in courses.py: in the source, but not a reason code


class SupportInfoCase(unittest.TestCase):
    def setUp(self):
        self.q = test_reading.QueueCase("runTest"); self.q.setUp(); self.c = self.q.c
        git = mock.patch.object(support, "git", return_value=None)   # never run git against the real repository
        git.start(); self.addCleanup(git.stop)
        db = self.c.l.db
        check = db.execute("SELECT check_id FROM source_checks WHERE source_id='example_drive_studio_c' "
                           "ORDER BY observed_from DESC LIMIT 1").fetchone()[0]
        # Names planted wherever a reason code is read: lowercase too, which a plain [a-z_] pattern would let through.
        db.execute("INSERT INTO check_gaps VALUES(?,?,?,?,0)", (uid("G"), check, "capability", PLANTED))
        db.execute("INSERT INTO check_gaps VALUES(?,?,?,?,0)", (uid("G"), check, "Prof. Bianchi", "x"))
        db.execute("INSERT INTO check_gaps VALUES(?,?,?,?,0)", (uid("G"), check, "verdi", "y"))
        db.execute("INSERT INTO check_gaps VALUES(?,?,?,?,0)", (uid("G"), check, COURSE_ID, "z"))   # a word in courses.py
        db.execute("UPDATE sources SET paused_reason='gruppo_rossi' WHERE source_id='example_geomatics'")
        db.execute("UPDATE collection_attempts SET error_code='tesi_finale' WHERE check_id=?", (check,))
        task = db.execute("SELECT t.task_id FROM tasks t JOIN candidates c ON c.candidate_id=t.download_candidate_id "
                          "WHERE t.stage='download' AND c.source_id='example_drive_studio_c' ORDER BY t.task_id LIMIT 1").fetchone()[0]
        db.execute("UPDATE tasks SET state='paused' WHERE task_id=?", (task,))
        db.execute("UPDATE attempts SET error_code='neri' WHERE task_id=?", (task,))
        db.commit()
        runs = self.c.root / "data/runs"; runs.mkdir(parents=True)
        (runs / "RUN1.json").write_text(json.dumps({"started_at": "Mario Rossi", "state": "bianchi_group", "wiki_ok": "Verdi",
                                                   "report": "data/reports/Rossi.md"}), encoding="utf-8")
        (runs / "RUN2.json").write_text("[1, 2]", encoding="utf-8")   # not a run record: skipped
        shutil.copyfile(self.c.root / "config/test.json", self.c.root / "config/sources.local.json")

    def tearDown(self):
        self.q.tearDown()

    def info(self):
        self.c.l.db.commit()
        return support.support_info(self.c.root)

    def test_nothing_personal_or_identifying_is_printed(self):
        text = json.dumps(self.info(), ensure_ascii=False)
        db = self.c.l.db
        secrets = {PLANTED, COURSE_ID, "Bianchi", "Rossi", "rossi", "verdi", "Verdi", "tesi_finale", "neri", "bianchi",
                   str(self.c.root), self.c.root.name}
        secrets |= {r[0] for r in db.execute("SELECT source_id FROM sources")}
        secrets |= {r[0] for r in db.execute("SELECT course_id FROM sources")}
        secrets |= {r[0] for r in db.execute("SELECT display_name FROM resources WHERE display_name IS NOT NULL")}
        secrets |= {c["course_name"] for c in json.loads((self.c.root / "config/test.json").read_text(encoding="utf-8"))["courses"]}
        for env in ("USERNAME", "USERPROFILE", "LOCALAPPDATA", "COMPUTERNAME"):
            if os.environ.get(env):
                secrets.add(os.environ[env])
        leaked = sorted(s for s in secrets if s and s in text)
        self.assertEqual(leaked, [])

    def test_sources_are_numbered_and_codes_kept(self):
        out = self.info()
        sources = {s["source"]: s for s in out["database"]["sources"]}
        self.assertEqual(sorted(sources), ["drive 1", *(f"school {n}" for n in range(1, 7))])
        drive = sources["drive 1"]
        self.assertEqual(drive["gaps"], ["capability", "other"])   # a category passes; names become "other"
        self.assertEqual(drive["error_codes"], ["other"])
        self.assertEqual(drive["paused_files"], {"other": 1})
        self.assertEqual(drive["list"], "complete")
        self.assertEqual(len(drive["last_check"]), 10)                # a date, no time
        self.assertTrue(any(s["paused"] == "other" for s in sources.values()))
        self.assertEqual(out["runs"]["finished"], 1)
        self.assertEqual(out["runs"]["last"], [{"started": None, "state": "other", "wiki_ok": True, "report": True}])
        self.assertEqual(out["database"]["files_saved"], 5)
        self.assertTrue(out["database"]["config_file_matches_registered"])
        self.assertEqual(out["config"]["sources"], {"school": 6, "drive": 1})
        self.assertEqual(out["config"]["drive_blocked_folders"], [2])
        self.assertNotIn("sha", out["config"])

    def test_paused_download_is_counted_by_reason(self):
        self.c.l.db.execute("UPDATE attempts SET error_code='network_unavailable' WHERE error_code='neri'")
        drive = next(s for s in self.info()["database"]["sources"] if s["source"] == "drive 1")
        self.assertEqual(drive["paused_files"], {"network_unavailable": 1})

    def test_only_the_programs_own_codes_pass(self):
        for value in ("network_unavailable", "school_request_failed", "authentication", "school_http_403", "http_503",
                      "download_admission_file_limit", "course_table_missing"):   # the last one is from courses.py
            self.assertEqual(support.code(value), value)
        for value in ("rossi", "mario_rossi", "download_admission_rossi", "school_http_rossi", "Rossi", 5, "",
                      COURSE_ID, "geomatics", "aud", "physics"):   # course IDs and wiki folders in courses.py
            self.assertEqual(support.code(value), "other", value)
        self.assertIsNone(support.code(None))

    def test_one_broken_table_loses_only_its_part(self):
        self.c.l.db.execute("ALTER TABLE collection_attempts RENAME TO collection_attempts_old"); self.c.l.db.commit()
        out = self.info()["database"]
        drive = next(s for s in out["sources"] if s["source"] == "drive 1")
        self.assertEqual(drive["error_codes"], {"problem": "OperationalError"})
        self.assertEqual(drive["gaps"], ["capability", "other"]); self.assertEqual(out["files_saved"], 5)

    def test_works_on_a_fresh_clone_and_never_writes(self):
        empty = self.c.root / "fresh"; empty.mkdir()
        before = sorted(p.name for p in empty.rglob("*"))
        out = support.support_info(empty)
        self.assertEqual(out["config"], {"exists": False, "proposal_waiting": False})
        self.assertEqual(out["database"], {"exists": False})
        self.assertEqual(out["runs"], {"finished": 0, "active": False})
        self.assertEqual(sorted(p.name for p in empty.rglob("*")), before)

    def test_database_is_opened_read_only(self):
        stamp = (self.c.root / "data/state.sqlite3").stat().st_mtime_ns
        self.info()
        self.assertEqual((self.c.root / "data/state.sqlite3").stat().st_mtime_ns, stamp)

    def test_a_failing_part_shows_only_the_error_type(self):
        with mock.patch.object(support, "system", side_effect=OSError(r"C:\Users\Mario Rossi\secret")):
            out = self.info()
        self.assertEqual(out["system"], {"problem": "OSError"})
        self.assertNotIn("Rossi", json.dumps(out))

    def test_bad_config_and_placeholders(self):
        cfg = self.c.root / "config/sources.local.json"
        cfg.write_text('{"courses": [], "sources": [{"source_id": "REPLACE_WITH_ID"}]}', encoding="utf-8")
        out = self.info()["config"]
        self.assertTrue(out["placeholders"]); self.assertEqual(out["sources"], {"other": 1})
        cfg.write_text("{not json", encoding="utf-8")
        self.assertEqual(self.info()["config"]["problem"], "invalid_json")


if __name__ == "__main__":
    unittest.main()
