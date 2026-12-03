import base64
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync.common import Paths, Rejected, encoded, now, uid, sha, parse, integer, timestamp, member_paths
from coursesync.ledger import Ledger, restore
from coursesync.guard import Session, Mutex, claim, process_birth, same_process
from coursesync.service import Service
from coursesync.storage import preflight, MAX_FILE, MIN_FREE, validate_file, RESOURCE_POLICY_REF

TEST_ROOT = ROOT / "data" / "m1-tests"
TEST_ROOT.mkdir(parents=True, exist_ok=True)
PDF = b"%PDF-1.7\n1 0 obj<</Type /Catalog>>endobj\n%%EOF\n"


def fixture(root):
    (root / "config").mkdir()
    cfg = parse((ROOT / "config/sources.example.json").read_bytes())
    (root / "config/test.json").write_bytes(encoded(cfg))
    (root / "input").mkdir()
    (root / "input/sample.pdf").write_bytes(PDF)
    return cfg


class LocalCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="case-", dir=TEST_ROOT))
        self.cfg = fixture(self.root)
        self.mutex = Mutex(self.root)
        self.assertTrue(self.mutex.acquired)
        self.l = Ledger(self.root, initialize=True)
        self.identity = claim(self.l, os.getpid(), process_birth(os.getpid()))
        self.time = "2026-10-19T10:00:00.000Z"
        self.service = Service(self.l, self.identity, clock=lambda: self.time)
        self.run = self.call("begin_run", configuration_ref="config/test.json", scope="synthetic M1", trigger="test")["run_id"]
        self.source = self.cfg["sources"][0]["source_id"]

    def tearDown(self):
        self.l.close(); self.mutex.close()
        assert self.root.resolve().is_relative_to(TEST_ROOT.resolve())
        shutil.rmtree(self.root)

    def call(self, op, **kw):
        body = {"contract_version": 1, "request_id": uid("J"), "operation": op, **kw}
        if op != "begin_run": body.setdefault("run_id", getattr(self, "run", None))
        return self.service.submit(encoded(body))

    def accepted(self, op, **kw):
        result = self.call(op, **kw)
        self.assertEqual(result["admission_state"], "accepted", result)
        return result

    def start(self, task, scope=None):
        prepared = self.accepted("prepare_attempt", task_id=task, **({"scope": scope} if scope else {}))
        action = self.accepted("start_attempt", attempt_id=prepared["attempt_id"], kind="local", evidence="synthetic controlled operation")
        self.accepted("end_action", action_id=action["action_id"], evidence="operation ended")
        return prepared

    def imported(self, remote="one", data=PDF, source=None, acquired=None, name="sample.pdf"):
        p = self.root / "input" / name
        p.write_bytes(data)
        task = self.accepted("create_download", source_id=source or self.source, remote_resource_id=remote, display_name="CON:教师 ../"+name, input_revision=uid("REV"), observed_at=acquired or self.time)["task_id"]
        attempt = self.start(task)
        result = self.accepted("register_download", task_id=task, attempt_id=attempt["attempt_id"], path=str(p), download_complete=True, acquired_at=acquired or self.time, expected_size=len(data), expected_sha256=sha(data), processing_policy="read", policy_revision="policy-1", policy_basis="synthetic")
        return result

    def reading(self, imported=None, pages=6, tasks=None):
        imported = imported or self.imported()
        units = [{"unit_id": f"page:{i}", "unit_type": "page", "native_location": f"page {i}", "material_ref": None} for i in range(1, pages+1)]
        tasks = tasks or [[f"page:{i}" for i in range(1, min(5,pages)+1)]] + ([["page:6"]] if pages==6 else [])
        result = self.accepted("define_reading", version_id=imported["version_id"], profile_id="synthetic-profile", preparation_rules="synthetic-no-render", reading_rules="structured-fixture", basis="M1 synthetic admission only", total_pages=pages, units=units, tasks=tasks)
        return result, imported

    def result(self, reading, imported, attempt, units, notes=None, failed=()):
        body = {"result_id": uid("RSL"), "attempt_id": attempt["attempt_id"], "version_id": imported["version_id"], "content_sha256": imported["sha256"], "reading_id": reading["reading_id"], "profile_id": "synthetic-profile", "expected_revision": attempt["expected_revision"], "repair_event_id": attempt["repair_event_id"], "units": [{"unit_id": u, "status": "failed" if u in failed else "covered", "facts": [{"text": "synthetic fact", "location": u}], "issues": ["synthetic uncertainty"], "load_evidence": "test fixture; no actual AI reading"} for u in units], "notes": notes}
        raw = encoded(body); p = self.root / "input" / (uid("result")+".json"); p.write_bytes(raw)
        return p, raw

    def accept_result(self, reading, imported, task, units, notes=None, failed=()):
        attempt = self.start(task)
        path, raw = self.result(reading, imported, attempt, units, notes, failed)
        result = self.call("import_reading", task_id=task, attempt_id=attempt["attempt_id"], result_path=str(path), result_sha256=sha(raw))
        return result, attempt, path, raw

    def test_version_dedup_same_source(self):
        a = self.imported(); b = self.imported()
        self.assertEqual(a["resource_id"], b["resource_id"])
        self.assertEqual(a["version_id"], b["version_id"])
        self.assertEqual(self.l.query()["resource_versions"], 1)

    def test_distinct_id_same_name(self):
        a=self.imported("one"); b=self.imported("two")
        self.assertNotEqual(a["resource_id"], b["resource_id"])

    def test_different_source_same_bytes(self):
        a=self.imported(); b=self.imported(source=self.cfg["sources"][-1]["source_id"])
        self.assertNotEqual(a["version_id"], b["version_id"])
        self.assertEqual(self.l.query()["resources"], 2)

    def test_old_version_retained(self):
        a=self.imported(); b=self.imported(data=PDF.replace(b"Catalog",b"Pages  "))
        self.assertNotEqual(a["version_id"], b["version_id"])
        self.assertEqual(self.l.query()["resource_versions"], 2)
        for row in self.l.db.execute("SELECT original_ref FROM resource_versions"):
            self.l.verify_artifact(row[0])

    def test_return_to_old_bytes_updates_current(self):
        a=self.imported(); self.time="2026-10-19T10:01:00.000Z"
        self.imported(data=PDF+b"\nchanged")
        self.time="2026-10-19T10:02:00.000Z"; c=self.imported()
        self.assertEqual(c["version_id"],a["version_id"])
        self.assertEqual(self.l.query("resource",a["resource_id"])["latest_saved_version_id"],a["version_id"])

    def test_late_download_cannot_regress(self):
        a=self.imported(); self.time="2026-10-19T10:02:00.000Z"
        b=self.imported(data=PDF+b"\nnew")
        self.imported(acquired="2026-10-19T10:01:00.000Z")
        self.assertEqual(self.l.query("resource",a["resource_id"])["latest_saved_version_id"],b["version_id"])
        self.assertEqual(self.l.one("SELECT last_content_verified_at FROM freshness")[0],self.time)

    def test_reading_partial_and_cross_run_recovery(self):
        rd,v=self.reading(); task=rd["task_ids"][0]
        r,a,p,raw=self.accept_result(rd,v,task,[f"page:{i}" for i in range(1,6)],failed=("page:5",))
        self.assertEqual(r["admission_state"],"partial"); self.assertEqual(r["pending_scope"],["page:5"])
        original=self.l.receipt(r["request_id"])
        self.accepted("finish_run",scope_note="partial fixture")
        oldrun=self.run
        self.time="2026-10-19T10:00:30.000Z"
        # Clean new generation on same held mutex, analogous to guard's safe close/new session.
        self.identity=claim(self.l,os.getpid(),process_birth(os.getpid())); self.service=Service(self.l,self.identity,clock=lambda:self.time)
        self.run=self.accepted("begin_run",configuration_ref="config/test.json",scope="recovery",trigger="test")["run_id"]
        a2=self.start(task,["page:5"])
        self.assertEqual(a2["attempt_seq"],2)
        p,raw=self.result(rd,v,a2,["page:5"])
        self.accepted("import_reading",task_id=task,attempt_id=a2["attempt_id"],result_path=str(p),result_sha256=sha(raw))
        r2,*_=self.accept_result(rd,v,rd["task_ids"][1],["page:6"],notes={"summary":"synthetic version notes","issues":["uncertain"]})
        self.assertEqual(r2["coverage_state"],"completed")
        self.assertEqual(self.l.receipt(r["request_id"]),original)
        self.assertEqual(self.l.query("run",oldrun)["state"],"partial")

    def test_latest_saved_vs_complete(self):
        rd,v=self.reading(pages=1)
        self.accept_result(rd,v,rd["task_ids"][0],["page:1"],notes={"summary":"old complete","issues":[]})
        newer=self.imported(data=PDF+b"new")
        row=self.l.query("resource",v["resource_id"])
        self.assertEqual(row["latest_saved_version_id"],newer["version_id"])
        self.assertEqual(row["latest_complete_reading_id"],rd["reading_id"])

    def test_no_notes_no_complete(self):
        rd,v=self.reading(pages=1)
        r,*_=self.accept_result(rd,v,rd["task_ids"][0],["page:1"])
        self.assertEqual(r["coverage_state"],"partial")

    def test_repair_stable_and_old_results_historical(self):
        rd,v=self.reading(pages=1); task=rd["task_ids"][0]
        r,a,p,raw=self.accept_result(rd,v,task,["page:1"],notes={"summary":"original","issues":[]})
        e=self.accepted("repair_reading",reading_id=rd["reading_id"],units=["page:1"],basis="known misread")
        e2=self.accepted("repair_reading",reading_id=rd["reading_id"],units=["page:1"],basis="same defect")
        self.assertEqual(e["repair_event_id"],e2["repair_event_id"])
        repaired,*_=self.accept_result(rd,v,task,["page:1"],notes={"summary":"corrected","issues":[]})
        old=parse(raw);old["result_id"]=uid("late"); late=encoded(old); p.write_bytes(late)
        late_r=self.call("import_reading",task_id=task,attempt_id=a["attempt_id"],result_path=str(p),result_sha256=sha(late))
        self.assertIn(late_r["admission_state"],("rejected","historical"))
        self.assertEqual(self.l.query("reading",rd["reading_id"])["notes_revision_ref"],repaired["notes_revision_ref"])
        self.assertEqual(self.l.one("SELECT count(*) FROM tasks WHERE reading_id=?",(rd["reading_id"],))[0],1)

    def test_changed_request_conflict_keeps_original(self):
        raw=encoded({"contract_version":1,"request_id":"fixed","operation":"create_download","run_id":self.run,"source_id":self.source,"remote_resource_id":"1","input_revision":"r","observed_at":self.time})
        original=self.service.submit(raw)
        self.assertEqual(self.service.submit(raw),original)
        with self.assertRaisesRegex(Rejected,"request_conflict"): self.service.submit(raw+b" ")
        self.assertEqual(self.l.receipt("fixed"),original)

    def test_new_request_same_attempt_result_reuses(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0]
        r,a,p,raw=self.accept_result(rd,v,task,["page:1"],notes={"summary":"one","issues":[]})
        r2=self.accepted("import_reading",task_id=task,attempt_id=a["attempt_id"],result_path=str(p),result_sha256=sha(raw))
        self.assertEqual(r2["reused_receipt_id"],r["receipt_id"])
        self.assertEqual(self.l.one("SELECT attempt_id FROM requests WHERE request_id=?",(r2["request_id"],))[0],a["attempt_id"])
        self.assertEqual(self.l.one("SELECT count(*) FROM notes_revisions")[0],1)

    def test_receipt_loss_after_commit(self):
        def fault(point):
            if point=="after_commit": raise RuntimeError("lost terminal")
        raw=encoded({"contract_version":1,"request_id":"loss","operation":"create_download","run_id":self.run,"source_id":self.source,"remote_resource_id":"1","input_revision":"r","observed_at":self.time})
        self.service.fault=fault
        with self.assertRaises(RuntimeError): self.service.submit(raw)
        receipt=self.l.receipt("loss");self.assertIsNotNone(receipt)
        self.service.fault=lambda _:None
        self.assertEqual(self.service.submit(raw),receipt)
        self.assertTrue((self.root/"data/exchange/receipts"/(receipt["receipt_id"]+".json")).is_file())

    def test_rollback_after_units(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0];a=self.start(task);p,raw=self.result(rd,v,a,["page:1"])
        def fault(point):
            if point=="after_units": raise RuntimeError("injected")
        self.service.fault=fault
        with self.assertRaises(RuntimeError): self.call("import_reading",task_id=task,attempt_id=a["attempt_id"],result_path=str(p),result_sha256=sha(raw))
        self.assertEqual(self.l.one("SELECT count(*) FROM unit_results")[0],0)
        self.assertEqual(self.l.one("SELECT state FROM unit_progress")[0],"pending")

    def test_file_registration_gap_recovers(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="gap",input_revision="r",observed_at=self.time)["task_id"];a=self.start(task)
        raw=encoded({"contract_version":1,"request_id":"gap","operation":"register_download","run_id":self.run,"task_id":task,"attempt_id":a["attempt_id"],"path":"input/sample.pdf","download_complete":True,"acquired_at":self.time,"processing_policy":"read","policy_revision":"p","policy_basis":"fixture"})
        def fault(point):
            if point=="after_file": raise RuntimeError("injected")
        self.service.fault=fault
        with self.assertRaises(RuntimeError):self.service.submit(raw)
        files=list((self.root/"data/originals").rglob("original.pdf"));self.assertEqual(len(files),1)
        self.assertEqual(self.l.query()["resource_versions"],0)
        self.service.fault=lambda _:None
        self.assertEqual(self.service.submit(raw)["admission_state"],"accepted")
        self.assertEqual(len(list((self.root/"data/originals").rglob("original.pdf"))),1)

    def test_invalid_result_global_version_no_pages(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0];a=self.start(task);p,raw=self.result(rd,v,a,["page:1"])
        body=parse(raw);body["version_id"]="bad";p.write_bytes(encoded(body))
        result=self.call("import_reading",task_id=task,attempt_id=a["attempt_id"],result_path=str(p),result_sha256=sha(encoded(body)))
        self.assertEqual(result["reason_code"],"reading_identity_mismatch")
        self.assertEqual(self.l.one("SELECT count(*) FROM unit_results")[0],0)

    def test_bad_result_hash(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0];a=self.start(task);p,raw=self.result(rd,v,a,["page:1"])
        r=self.call("import_reading",task_id=task,attempt_id=a["attempt_id"],result_path=str(p),result_sha256="0"*64)
        self.assertEqual(r["reason_code"],"result_sha256_mismatch")

    def test_large_reading_candidate_rejected_before_loading(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0];a=self.start(task)
        p=self.root/"input/large.json"
        with p.open("wb") as f:f.truncate(8*1024**2+1)
        with patch.object(Path,"read_bytes",side_effect=AssertionError("must preflight before loading candidate")):
            # Request evidence and receipt publishing use read_bytes, so exercise the business validator directly.
            with self.assertRaisesRegex(Rejected,"result_size_limit"):
                self.service.import_reading({"run_id":self.run,"task_id":task,"attempt_id":a["attempt_id"],"result_path":str(p),"result_sha256":"0"*64},"unused")

    def test_out_of_scope_page(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0];a=self.start(task);p,raw=self.result(rd,v,a,["page:7"])
        r=self.call("import_reading",task_id=task,attempt_id=a["attempt_id"],result_path=str(p),result_sha256=sha(raw))
        self.assertEqual(r["reason_code"],"unit_outside_attempt_scope")

    def test_bad_size_or_hash_no_version(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="bad",input_revision="r",observed_at=self.time)["task_id"];a=self.start(task)
        for kw,reason in [({"expected_size":999},"size_mismatch"),({"expected_sha256":"0"*64},"sha256_mismatch"),({"expected_size":True},"invalid_integer")]:
            r=self.call("register_download",task_id=task,attempt_id=a["attempt_id"],path="input/sample.pdf",download_complete=True,acquired_at=self.time,processing_policy="read",policy_revision="p",policy_basis="fixture",**kw)
            self.assertEqual(r["reason_code"],reason)
        self.assertEqual(self.l.query()["resource_versions"],0)

    def test_unknown_input_controls_rejected(self):
        with self.assertRaisesRegex(Rejected,"unexpected_control_fields"):
            self.call("create_download",source_id=self.source,remote_resource_id="r",input_revision="r",observed_at=self.time,shell="ignored malicious data")

    def test_query_no_attempt_count(self):
        before=self.l.query()["attempts"]
        for _ in range(3):self.l.query()
        self.assertEqual(self.l.query()["attempts"],before)

    def test_foreign_keys_each_connection(self):
        other=Ledger(self.root)
        self.assertEqual(other.db.execute("PRAGMA foreign_keys").fetchone()[0],1);other.close()
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("INSERT INTO resource_sources VALUES('bad','bad')")

    def test_business_unique_even_new_id(self):
        a=self.imported();v=self.l.one("SELECT * FROM resource_versions")
        vals=list(v);vals[0]=uid("V");vals[2]=2
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("INSERT INTO resource_versions VALUES(?,?,?,?,?,?,?,?,?,?,?)",vals)

    def test_reading_task_unique_even_changed_task_key(self):
        rd,v=self.reading(pages=1);t=dict(self.l.one("SELECT * FROM tasks WHERE reading_id=?",(rd["reading_id"],)));t["task_id"]=uid("T");t["task_key"]=uid("fake")
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("INSERT INTO tasks VALUES("+",".join("?" for _ in t)+")",list(t.values()))

    def test_cross_resource_latest_fk(self):
        a=self.imported();b=self.imported("other")
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("UPDATE resources SET latest_saved_version_id=? WHERE resource_id=?",(b["version_id"],a["resource_id"]))

    def test_legitimate_nulls(self):
        self.assertIsNone(self.l.query("run",self.run)["planned_at"])
        self.imported();v=self.l.one("SELECT * FROM resource_versions");self.assertIsNone(v["source_version_label"])
        self.assertIsNone(self.l.one("SELECT attempt_id FROM requests WHERE operation='begin_run'")[0])

    def test_completed_requires_notes_constraint(self):
        rd,v=self.reading(pages=1)
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("UPDATE reading_records SET coverage_state='completed' WHERE reading_id=?",(rd["reading_id"],))

    def test_receipts_immutable(self):
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("UPDATE receipts SET body='{}'")

    def test_preparation_not_execution_or_fairness(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="r",input_revision="r",observed_at=self.time,queue_group="current")["task_id"]
        a=self.accepted("prepare_attempt",task_id=task)
        self.assertIsNone(self.l.query("attempt",a["attempt_id"])["started_at"])
        self.assertEqual(self.l.one("SELECT current_count FROM scheduler_state")[0],0)
        self.assertEqual(self.l.one("SELECT failure_rounds FROM tasks WHERE task_id=?",(task,))[0],0)

    def test_retry_limit_and_service_wait(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0]
        a=self.start(task);self.accepted("fail_attempt",attempt_id=a["attempt_id"],error_code="temporary",evidence="ended",retry_after_seconds=45)
        r=self.call("prepare_attempt",task_id=task);self.assertEqual(r["reason_code"],"retry_wait")
        self.time="2026-10-19T10:00:45.000Z";a2=self.start(task)
        self.accepted("fail_attempt",attempt_id=a2["attempt_id"],error_code="temporary",evidence="ended")
        self.time="2026-10-19T10:01:15.000Z";r=self.call("prepare_attempt",task_id=task)
        self.assertEqual(r["reason_code"],"attempt_limit")

    def test_three_failure_rounds_pause(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="failure",input_revision="r",observed_at=self.time)["task_id"]
        for index in range(3):
            a=self.start(task);self.accepted("fail_attempt",attempt_id=a["attempt_id"],error_code="network",evidence="explicit end")
            self.accepted("finish_run",scope_note="failed local attempt")
            if index<2:
                self.time=(timestamp(self.time)+timedelta(seconds=30)).isoformat(timespec="milliseconds").replace("+00:00","Z")
                self.identity=claim(self.l,os.getpid(),process_birth(os.getpid()));self.service=Service(self.l,self.identity,clock=lambda:self.time)
                self.run=self.accepted("begin_run",configuration_ref="config/test.json",scope="next round",trigger="test")["run_id"]
        row=self.l.query("task",task);self.assertEqual(row["failure_rounds"],3);self.assertEqual(row["state"],"paused")

    def test_unknown_action_blocks_and_no_failure_count(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="active",input_revision="r",observed_at=self.time)["task_id"]
        a=self.accepted("prepare_attempt",task_id=task);self.accepted("start_attempt",attempt_id=a["attempt_id"],kind="browser",evidence="synthetic external activity")
        r=self.call("finish_run",scope_note="must not close");self.assertEqual(r["reason_code"],"active_or_unreconciled_execution")
        self.assertEqual(self.l.query("task",task)["failure_rounds"],0)

    def test_nonpaged_reading_null_pages(self):
        v=self.imported(data=b"unknown format",name="unknown.bin")
        rd=self.accepted("define_reading",version_id=v["version_id"],profile_id="synthetic-profile",preparation_rules="synthetic-no-render",reading_rules="structured-fixture",basis="M1 synthetic admission only",total_pages=None,units=[{"unit_id":"frame:1","unit_type":"frame","native_location":"frame 1","material_ref":None}],tasks=[["frame:1"]])
        r,*_=self.accept_result(rd,v,rd["task_ids"][0],["frame:1"],notes={"summary":"fixture","issues":[]})
        self.assertEqual(r["coverage_state"],"completed");self.assertIsNone(self.l.query("reading",rd["reading_id"])["total_pages"])

    def test_save_only_no_reading(self):
        p=self.root/"input/test.mp4";data=b"\x00\x00\x00\x18ftypisom00000000";p.write_bytes(data)
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="video",input_revision="r",observed_at=self.time)["task_id"];a=self.start(task)
        v=self.accepted("register_download",task_id=task,attempt_id=a["attempt_id"],path=str(p),download_complete=True,acquired_at=self.time,processing_policy="save_only",policy_revision="storage-v0.10",policy_basis="video")
        self.assertEqual(v["reading_state"],"not_applicable")
        r=self.call("define_reading",version_id=v["version_id"]);self.assertEqual(r["reason_code"],"reading_not_applicable")

    def test_latest_pointer_does_not_cross_resources(self):
        rd,v=self.reading(pages=1);self.accept_result(rd,v,rd["task_ids"][0],["page:1"],notes={"summary":"one","issues":[]})
        other=self.imported("different")
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("UPDATE resources SET latest_complete_reading_id=? WHERE resource_id=?",(rd["reading_id"],other["resource_id"]))

    def test_budget_at_closing_boundary(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="budget",input_revision="r",observed_at=self.time)["task_id"]
        self.time="2026-10-19T10:25:00.000Z"
        self.assertEqual(self.call("prepare_attempt",task_id=task)["reason_code"],"run_closing_budget")

    def test_raw_integer_validation(self):
        for value in (True,1.5,"1",None):
            with self.subTest(value=value), self.assertRaises(Rejected):integer(value)

    def test_invalid_calendar_time(self):
        with self.assertRaises(Rejected):timestamp("2026-02-30T10:00:00.000Z")

    def test_no_write_transaction_during_wait(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="r",input_revision="r",observed_at=self.time)["task_id"]
        self.accepted("prepare_attempt",task_id=task)
        other=Ledger(self.root)
        try:other.db.execute("BEGIN IMMEDIATE");other.db.rollback()
        finally:other.close()

    def test_missing_original_blocks_reading(self):
        v=self.imported();a=self.l.one("SELECT a.* FROM artifacts a JOIN resource_versions v ON a.artifact_id=v.original_ref");(self.root/a["path"]).unlink()
        result=self.call("define_reading",version_id=v["version_id"])
        self.assertEqual(result["admission_state"],"rejected")
        self.assertEqual(result["reason_code"],"unpublished_or_missing_file")

    def test_backup_restore_and_artifacts(self):
        rd,v=self.reading(pages=1);self.accept_result(rd,v,rd["task_ids"][0],["page:1"],notes={"summary":"backup fixture","issues":[]})
        self.accepted("finish_run",scope_note="backup prepared")
        result=self.l.backup("data/backups/one")
        output=restore(self.root,"data/backups/one","data/restored/one")
        other=Ledger(output["restored_root"])
        self.assertEqual(other.query()["resource_versions"],1)
        for row in other.db.execute("SELECT artifact_id FROM artifacts"):other.verify_artifact(row[0])
        other.close();self.assertGreater(result["file_count"],3)

    def test_backup_detects_missing_file(self):
        self.imported();a=self.l.one("SELECT * FROM artifacts");(self.root/a["path"]).unlink()
        with self.assertRaises(Rejected):self.l.backup("data/backups/missing")
        self.assertFalse((self.root/"data/backups/missing/COMPLETE").exists())

    def test_incompatible_schema_no_write(self):
        self.l.db.execute("PRAGMA user_version=99")
        before=sha(self.l.path.read_bytes())
        with self.assertRaisesRegex(Rejected,"incompatible_schema"):Ledger(self.root)
        self.assertEqual(sha(self.l.path.read_bytes()),before)

    def test_download_attempt_changed_result_rejected(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="fixed",input_revision="r",observed_at=self.time)["task_id"];a=self.start(task)
        fields=dict(task_id=task,attempt_id=a["attempt_id"],path="input/sample.pdf",download_complete=True,acquired_at=self.time,processing_policy="read",policy_revision="p",policy_basis="fixture")
        original=self.accepted("register_download",**fields)
        duplicate=self.accepted("register_download",**fields)
        self.assertEqual(duplicate["reused_receipt_id"],original["receipt_id"])
        self.assertEqual(self.l.one("SELECT attempt_id FROM requests WHERE request_id=?",(duplicate["request_id"],))[0],a["attempt_id"])
        (self.root/"input/sample.pdf").write_bytes(PDF+b"changed")
        self.assertEqual(self.call("register_download",**fields)["reason_code"],"attempt_result_conflict")
        self.assertEqual(self.l.query()["resource_versions"],1)

    def test_partial_replay_preserves_admission(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0]
        r,a,p,raw=self.accept_result(rd,v,task,["page:1"],failed=["page:1"])
        duplicate=self.call("import_reading",task_id=task,attempt_id=a["attempt_id"],result_path=str(p),result_sha256=sha(raw))
        self.assertEqual(duplicate["admission_state"],"partial")
        self.assertEqual(duplicate["pending_scope"],["page:1"])

    def test_notes_can_be_completed_after_coverage(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0]
        self.accept_result(rd,v,task,["page:1"])
        oldunit=self.l.one("SELECT current_result_ref FROM unit_progress")[0]
        self.assertEqual(self.call("prepare_attempt",task_id=task)["reason_code"],"retry_wait")
        self.time="2026-10-19T10:00:30.000Z"
        r,*_=self.accept_result(rd,v,task,["page:1"],notes={"summary":"late notes","issues":[]})
        self.assertEqual(r["coverage_state"],"completed")
        self.assertEqual(self.l.one("SELECT current_result_ref FROM unit_progress")[0],oldunit)

    def test_stale_unaccepted_attempt_releases_activity(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0];a=self.start(task);p,raw=self.result(rd,v,a,["page:1"])
        self.accepted("repair_reading",reading_id=rd["reading_id"],units=["page:1"],basis="revision changed while result pending")
        r=self.call("import_reading",task_id=task,attempt_id=a["attempt_id"],result_path=str(p),result_sha256=sha(raw))
        self.assertEqual(r["admission_state"],"historical")
        self.assertEqual(self.l.query("attempt",a["attempt_id"])["state"],"partial")
        self.assertEqual(self.l.one("SELECT state FROM unit_progress")[0],"invalid")
        self.assertEqual(self.start(task)["attempt_seq"],2)

    def test_file_limit_revision_preserves_failed_attempt_on_same_task(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="oversize",input_revision="r",observed_at=self.time)["task_id"]
        with patch("coursesync.service.RESOURCE_POLICY_REF","m1-policy-1"):
            original=self.start(task)
        self.accepted("fail_attempt",attempt_id=original["attempt_id"],error_code="file_limit",category="resource",evidence="Old 250 MiB preflight rejected file; transfer ended")
        failure=dict(self.l.one("SELECT * FROM attempts WHERE attempt_id=?",(original["attempt_id"],)))
        self.accepted("resume_task",task_id=task,evidence="User approved 500 MiB policy revision; current preflight passes")
        self.time="2026-10-19T10:00:30.000Z"
        newer=self.start(task)
        self.assertEqual(newer["attempt_seq"],2)
        self.assertEqual(self.l.one("SELECT policy_ref FROM attempts WHERE attempt_id=?",(newer["attempt_id"],))[0],RESOURCE_POLICY_REF)
        self.assertEqual(dict(self.l.one("SELECT * FROM attempts WHERE attempt_id=?",(original["attempt_id"],))),failure)
        self.assertEqual(self.l.one("SELECT count(*) FROM tasks")[0],1)

    def test_authentication_source_pause_recovery(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="auth",input_revision="r",observed_at=self.time)["task_id"];a=self.start(task)
        self.accepted("fail_attempt",attempt_id=a["attempt_id"],error_code="authentication",category="authentication",evidence="ended")
        self.accepted("resume_task",task_id=task,evidence="local review")
        self.assertEqual(self.call("prepare_attempt",task_id=task)["reason_code"],"source_paused")
        self.accepted("resume_source",source_id=self.source,evidence="synthetic identity restored; no real website")
        self.time="2026-10-19T10:00:30.000Z";self.start(task)

    def test_zip_member_parent_and_hash_constraints(self):
        a=self.imported();b=self.imported("second")
        sql="INSERT INTO zip_members VALUES(?,?,?,?,?,NULL,?,'save_only','p','listed')"
        self.l.db.execute(sql,("good",a["version_id"],a["resource_id"],"data/test.dwg","data/test.dwg",None))
        for args in [("badparent",a["version_id"],b["resource_id"],"other","other",None),("badhash",a["version_id"],a["resource_id"],"hash","hash","not-a-hash")]:
            with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute(sql,args)

    def test_fair_queue_counts_only_start_and_persists(self):
        tasks=[]
        for i in range(5):
            tasks.append(self.accepted("create_download",source_id=self.source,remote_resource_id=str(i),input_revision="r",observed_at=self.time,queue_group="current" if i<4 else "history")["task_id"])
        for task in tasks[:4]:
            a=self.start(task);self.accepted("fail_attempt",attempt_id=a["attempt_id"],error_code="permanent",category="permanent",evidence="ended")
        self.assertEqual(self.l.one("SELECT current_count FROM scheduler_state")[0],4)
        self.assertEqual(self.service.get_next_task()["task"]["task_id"],tasks[4])
        self.assertEqual(self.service.get_next_task()["task"]["task_id"],tasks[4])
        self.assertEqual(self.l.one("SELECT history_due FROM scheduler_state")[0],1)
        self.accepted("finish_run",scope_note="fairness persisted")
        other=Ledger(self.root);self.assertEqual(other.one("SELECT current_count FROM scheduler_state")[0],4);other.close()

    def test_integer_page_count_rejects_string_and_bool(self):
        v=self.imported()
        for pages in ("1",True,1.2):
            result=self.call("define_reading",version_id=v["version_id"],profile_id="x",preparation_rules="p",reading_rules="r",basis="test",total_pages=pages)
            self.assertEqual(result["reason_code"],"invalid_integer")

    def test_request_run_attempt_composite_fk(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="fk",input_revision="r",observed_at=self.time)["task_id"];a=self.start(task)
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("UPDATE requests SET run_id='missing',attempt_id=? WHERE operation='begin_run'",(a["attempt_id"],))

    def test_report_confirmation_identity_structures(self):
        artifact=self.l.artifact("data/notes/fixture.json",encoded({"synthetic":True}),"synthetic_structure")
        self.l.db.execute("INSERT INTO input_snapshots VALUES('snapshot',?,?,?)",(artifact,sha(b"fixture"),self.time))
        self.l.db.execute("INSERT INTO reports VALUES('report',?,'snapshot',?,?)",(artifact,self.time,self.time))
        self.l.db.execute("INSERT INTO items VALUES('requirement','requirement')")
        self.l.db.execute("INSERT INTO item_revisions VALUES('requirement','fact-v1','snapshot')")
        self.l.db.execute("INSERT INTO confirmation_inputs VALUES('input',?,?,?,'latest')",(artifact,sha(b"fixture"),self.time))
        sql="INSERT INTO confirmation_events VALUES(?,'report','requirement',?,'declared_done',NULL,'input',?,?,NULL)"
        self.l.db.execute(sql,("event1","fact-v1","dedupe",self.time))
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute(sql,("event2","fact-v1","dedupe",self.time))
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute(sql,("event3","missing-revision","another",self.time))
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("UPDATE confirmation_events SET action='revoke'")
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("UPDATE reports SET as_of='changed'")
        self.assertIsNone(self.l.one("SELECT user_action_at FROM confirmation_events")[0])
        self.assertEqual(self.l.one("SELECT count(*) FROM report_publications")[0],0)

    def test_partial_baseline_is_frozen_structure(self):
        artifact=self.l.artifact("data/notes/baseline-fixture.json",encoded({"observed":["old"]}),"synthetic_structure")
        self.l.db.execute("INSERT INTO source_checks VALUES('check',?,?,'scope-v1',?,?,NULL,'incomplete','pending')",(self.source,self.run,self.time,self.time))
        self.l.db.execute("INSERT INTO baselines VALUES('baseline',?,'check',?,'partial',?)",(self.source,artifact,self.time))
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("UPDATE baselines SET state='complete'")
        self.l.db.execute("INSERT INTO source_checks VALUES('later',?,?,'scope-v1',?,?,NULL,'complete','pending')",(self.source,self.run,self.time,self.time))
        self.assertEqual(self.l.one("SELECT state FROM baselines")[0],"partial")

    def test_usage_checkpoint_idempotency_structure(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="usage",input_revision="r",observed_at=self.time)["task_id"];a=self.start(task)
        sql="INSERT INTO resource_usage VALUES(?,?,?,NULL,NULL,?,50,50,50,'m1-policy-1')"
        self.l.db.execute(sql,("usage1",self.run,a["attempt_id"],"checkpoint1"))
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute(sql,("usage2",self.run,a["attempt_id"],"checkpoint1"))
        self.assertEqual(self.l.one("SELECT sum(generated_bytes) FROM resource_usage")[0],50)

    def test_empty_internal_identity_constraint(self):
        for key in (""," \t\r\n"):
            with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("INSERT INTO courses VALUES(?,NULL,'name')",(key,))

    def test_internal_retry_across_runs_not_extra_fair_opportunity(self):
        task=self.accepted("create_download",source_id=self.source,remote_resource_id="fairretry",input_revision="r",observed_at=self.time,queue_group="current")["task_id"]
        a=self.start(task);self.accepted("fail_attempt",attempt_id=a["attempt_id"],error_code="network",evidence="ended")
        self.accepted("finish_run",scope_note="retry later")
        self.time="2026-10-19T10:00:30.000Z";self.identity=claim(self.l,os.getpid(),process_birth(os.getpid()));self.service=Service(self.l,self.identity,clock=lambda:self.time)
        self.run=self.accepted("begin_run",configuration_ref="config/test.json",scope="retry",trigger="test")["run_id"]
        self.start(task)
        self.assertEqual(self.l.one("SELECT current_count FROM scheduler_state")[0],1)

    def test_explicit_partial_failures_three_rounds_pause(self):
        rd,v=self.reading(pages=1);task=rd["task_ids"][0]
        for index in range(3):
            result,*_=self.accept_result(rd,v,task,["page:1"],failed=["page:1"])
            self.assertEqual(result["admission_state"],"partial")
            self.accepted("finish_run",scope_note="explicit page failure")
            if index<2:
                self.time=(timestamp(self.time)+timedelta(seconds=30)).isoformat(timespec="milliseconds").replace("+00:00","Z")
                self.identity=claim(self.l,os.getpid(),process_birth(os.getpid()));self.service=Service(self.l,self.identity,clock=lambda:self.time)
                self.run=self.accepted("begin_run",configuration_ref="config/test.json",scope="same stable task",trigger="test")["run_id"]
        self.assertEqual(self.l.query("task",task)["state"],"paused")
        self.assertEqual(self.l.query("task",task)["failure_rounds"],3)

    def test_sqlite_short_write_lock_failure_then_replay(self):
        other=Ledger(self.root)
        raw=encoded({"contract_version":1,"request_id":"short-lock","operation":"create_download","run_id":self.run,"source_id":self.source,"remote_resource_id":"locked","input_revision":"r","observed_at":self.time})
        try:
            other.db.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(sqlite3.OperationalError,"locked"):self.service.submit(raw)
            self.assertFalse(self.l.db.in_transaction)
        finally:other.db.rollback();other.close()
        self.assertIsNone(self.l.receipt("short-lock"))
        self.assertEqual(self.service.submit(raw)["admission_state"],"accepted")


class BoundaryTests(unittest.TestCase):
    def test_windows_zip_member_aliases(self):
        for names in (["../escape"],["C:/absolute"],["/absolute"],["\\\\host/share"],["file:stream"],["CON"],["a. "],["A.pdf","a.pdf"],["e\u0301.pdf","é.pdf"]):
            with self.subTest(names=names),self.assertRaises(Rejected):member_paths(names)
        self.assertEqual(member_paths(["folder/a.pdf","folder/b.dwg"]),["folder/a.pdf","folder/b.dwg"])

    @unittest.skipUnless(os.name=="nt","Windows junction behavior")
    def test_real_junction_refuses_write(self):
        root=Path(tempfile.mkdtemp(prefix="junction-",dir=TEST_ROOT));target=root/"target";target.mkdir();project=root/"project";project.mkdir();link=project/"link"
        command="New-Item -ItemType Junction -Path '"+str(link).replace("'","''")+"' -Target '"+str(target).replace("'","''")+"' | Out-Null"
        result=subprocess.run(["powershell","-NoProfile","-Command",command],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        try:
            with self.assertRaisesRegex(Rejected,"reparse_path"):Paths(project).immutable("link/blocked.txt",b"blocked")
            self.assertEqual(list(target.iterdir()),[])
        finally:
            assert link.parent==project and root.resolve().is_relative_to(TEST_ROOT.resolve())
            os.rmdir(link)  # Removes the exact junction itself, never its target.
            shutil.rmtree(root)
    def test_resource_thresholds_before_equal_after(self):
        self.assertEqual(MAX_FILE,500*1024**2)
        for size in (314683392,341291008,MAX_FILE-1,MAX_FILE):preflight(size,MIN_FREE+2*size)
        with self.assertRaisesRegex(Rejected,"file_limit"):preflight(MAX_FILE+1,MIN_FREE*2)
        with self.assertRaisesRegex(Rejected,"disk_limit"):preflight(1,MIN_FREE+1)

    def test_windows_unsafe_paths(self):
        p=Paths(ROOT)
        for value in ("../outside","data/CON.pdf","data/file:stream","data/a. ","data/NUL","data/COM1.txt","data/x/../y"):
            with self.subTest(value=value),self.assertRaises(Rejected):p.inside(value)

    def test_prefix_sibling_not_inside(self):
        with self.assertRaises(Rejected):Paths(ROOT).inside(str(ROOT)+"-other/output")

    def test_duplicate_json_keys_and_nan(self):
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}'):
            with self.assertRaises(Rejected):parse(raw)

    def test_signature_html_and_empty(self):
        root=Path(tempfile.mkdtemp(dir=TEST_ROOT));p=root/"sample.pdf"
        try:
            for data in (b"",b"<html>Login</html>",b"not a pdf",b"%PDF-1.7 no trailer"):
                p.write_bytes(data)
                with self.assertRaises(Rejected):validate_file(p)
        finally:
            assert root.resolve().is_relative_to(TEST_ROOT.resolve());shutil.rmtree(root)

    def test_process_creation_identity(self):
        birth=process_birth(os.getpid())
        self.assertTrue(same_process(os.getpid(),birth))
        self.assertFalse(same_process(os.getpid(),str(int(birth)+1)))

    def test_git_privacy_ignores(self):
        paths=["data/state.sqlite3","validation/2026-10-17/school/FINAL TIMETABLE.pdf","config/sources.local.json",".venv/pyvenv.cfg"]
        result=subprocess.run(["git","check-ignore",*paths],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(result.returncode,0);self.assertEqual(len(result.stdout.splitlines()),4)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(tempfile.mkdtemp(prefix="guard-",dir=TEST_ROOT));fixture(self.root)
    def tearDown(self):
        assert self.root.resolve().is_relative_to(TEST_ROOT.resolve());shutil.rmtree(self.root)
    def begin_raw(self):
        return encoded({"contract_version":1,"request_id":"START","operation":"begin_run","configuration_ref":"config/test.json","scope":"guard test","trigger":"test"})
    def test_double_coordinator_replay_readonly(self):
        with Session(self.root) as one:
            first=one.submit_raw(self.begin_raw());self.assertTrue(one.ready["authorized"])
            with Session(self.root) as two:
                self.assertFalse(two.ready["authorized"])
                self.assertEqual(two.submit_raw(self.begin_raw()),first)
                with self.assertRaisesRegex(Rejected,"project_mutex_busy"):two.submit("create_download",source_id="example_geomatics",remote_resource_id="r",input_revision="r",observed_at=now())
            # Private original connection still authorized after all short calls have returned.
            self.assertEqual(one.submit("finish_run",scope_note="clean guard finish")["admission_state"],"accepted")
        with Session(self.root) as three:self.assertTrue(three.ready["authorized"])

    def test_short_query_process_does_not_release_mutex(self):
        with Session(self.root) as s:
            s.submit_raw(self.begin_raw())
            result=subprocess.run([sys.executable,str(ROOT/"scripts/coursesync.py"),"--root",str(self.root),"query"],capture_output=True,text=True)
            self.assertEqual(result.returncode,0)
            m=Mutex(self.root);self.assertFalse(m.acquired);m.close()
            s.submit("finish_run",scope_note="short query exited; mutex survived")

    def test_guard_crash_with_parent_alive_no_takeover(self):
        s=Session(self.root);s.submit_raw(self.begin_raw());s.process.kill();s.process.wait(timeout=10);s.close()
        with Session(self.root,recovery_evidence="do not trust this alone") as other:
            self.assertFalse(other.ready["authorized"])
            self.assertEqual(other.ready["reason_code"],"old_coordinator_still_alive")
            self.assertEqual(other.submit_raw(self.begin_raw())["request_id"],"START")

    def test_stale_owner_cannot_mutate(self):
        with Session(self.root) as s:
            s.submit_raw(self.begin_raw())
            l=Ledger(self.root)
            identity=dict(l.one("SELECT * FROM ownership"));identity["owner_generation"]-=1
            with self.assertRaisesRegex(Rejected,"owner_or_coordinator_mismatch"):Service(l,identity).authority()
            l.close();s.submit("finish_run",scope_note="old owner rejected")

    def worker(self, active=False):
        code="\n".join([
            "import sys,json", "sys.path.insert(0,"+repr(str(ROOT/"src"))+")",
            "from coursesync.guard import Session", "from coursesync.common import now",
            "with Session("+repr(str(self.root))+") as s:",
            "    b=s.submit('begin_run',configuration_ref='config/test.json',scope='worker',trigger='test')",
            "    action=None",
            *( ["    t=s.submit('create_download',source_id='example_geomatics',remote_resource_id='r',input_revision='r',observed_at=now())", "    a=s.submit('prepare_attempt',task_id=t['task_id'])", "    action=s.submit('start_attempt',attempt_id=a['attempt_id'],kind='browser',evidence='synthetic activity marker')['action_id']"] if active else []),
            "    print(json.dumps({'run_id':b['run_id'],'action_id':action}),flush=True)",
        ])
        result=subprocess.run([sys.executable,"-c",code],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        return json.loads(result.stdout)

    def test_safe_recovery_after_coordinator_exit_increments_generation(self):
        old=self.worker()
        with Session(self.root) as s:
            self.assertFalse(s.ready["authorized"]);self.assertEqual(s.ready["reason_code"],"recovery_review_required")
        with Session(self.root,recovery_evidence="Controlled worker process exited, all its operations ended") as s:
            self.assertTrue(s.ready["authorized"])
            summary=s.call({"command":"query"});self.assertEqual(summary["ownership"]["owner_generation"],2)
            self.assertEqual(s.call({"command":"query","kind":"run","ref":old["run_id"]})["state"],"interrupted")
            s.submit("begin_run",configuration_ref="config/test.json",scope="safe recovery",trigger="test")
            s.submit("finish_run",scope_note="no active work")

    def test_external_activity_blocks_until_complete_evidence_review(self):
        old=self.worker(active=True)
        with Session(self.root,recovery_evidence="TTL expired is insufficient") as s:
            self.assertFalse(s.ready["authorized"]);self.assertEqual(s.ready["reason_code"],"external_action_may_be_active")
            with self.assertRaisesRegex(Rejected,"all_external_actions_need_end_evidence"):
                s.call({"command":"review_recovery","review":{"coordinator_end_evidence":"worker subprocess exited","actions":{}}})
            reviewed=s.call({"command":"review_recovery","review":{"coordinator_end_evidence":"Controlled worker PID and creation time verified ended","actions":{old["action_id"]:"Synthetic marker only, worker ended; no real browser operation existed"}}})
            self.assertTrue(reviewed["authorized"])
            self.assertEqual(reviewed["owner_generation"],2)
            s.submit("begin_run",configuration_ref="config/test.json",scope="reviewed local recovery",trigger="test")
            summary=s.call({"command":"query"})
            for t in summary["pending"]:
                # Unknown old attempt is separately reconciled; it is not silently retried.
                l=Ledger(self.root)
                attempts=l.db.execute("SELECT attempt_id FROM attempts WHERE task_id=? AND state='unknown'",(t["task_id"],)).fetchall();l.close()
                for a in attempts:s.submit("reconcile_attempt",attempt_id=a[0],evidence="Synthetic no-result operation reviewed")
            self.assertEqual(s.submit("finish_run",scope_note="reviewed recovery")["admission_state"],"accepted")

    def test_cli_save_only_and_manual_source_retained(self):
        p=self.root/"input/test.dwg";p.write_bytes(b"AC1027 synthetic DWG fixture")
        command=[sys.executable,str(ROOT/"scripts/coursesync.py"),"--root",str(self.root),"local-import","--config","config/test.json","--source","example_geomatics","--remote-id","dwg","--file",str(p)]
        result=subprocess.run(command,cwd=ROOT.parent,capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        output=json.loads(result.stdout);self.assertEqual(output["import"]["processing_policy"],"save_only")
        self.assertTrue(p.exists());l=Ledger(self.root);self.assertEqual(l.query()["reading_records"],0);l.close()

    def test_restore_can_open_new_guard_and_continue(self):
        with Session(self.root) as s:s.call({"command":"backup","path":"data/backups/idle"})
        restored=restore(self.root,"data/backups/idle","data/restored/idle")
        restored_root=Path(restored["restored_root"])
        shutil.copytree(self.root/"config",restored_root/"config")
        with Session(restored_root) as s:
            self.assertTrue(s.ready["authorized"])
            result=s.submit("begin_run",configuration_ref="config/test.json",scope="restored",trigger="test")
            self.assertEqual(result["admission_state"],"accepted")
            self.assertEqual(s.submit("finish_run",scope_note="restored ledger writable")["admission_state"],"accepted")


if __name__ == "__main__":unittest.main()
