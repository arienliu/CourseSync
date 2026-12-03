"""All mutations run in the guard on its private coordinator connection."""
import json
import shutil
import sqlite3
from datetime import timedelta
from .common import Rejected, uid, now, timestamp, text, integer, digest, sha, encoded, parse
from .storage import validate_file, preflight, policy_for, RESOURCE_POLICY_REF
from .inventory import CollectionMixin, COLLECTION_FIELDS

FIELDS = {
    "begin_run": {"configuration_ref", "scope", "trigger", "planned_at", "source_ids"},
    "create_download": {"source_id", "remote_resource_id", "display_name", "input_revision", "observed_at", "queue_group"},
    "prepare_attempt": {"task_id", "scope"},
    "start_attempt": {"attempt_id", "kind", "evidence"},
    "end_action": {"action_id", "evidence"},
    "fail_attempt": {"attempt_id", "error_code", "retry_after_seconds", "evidence", "category"},
    "register_download": {"task_id", "attempt_id", "path", "external_input", "download_complete", "acquired_at", "expected_size", "expected_sha256", "processing_policy", "policy_revision", "policy_basis", "source_version_label"},
    "define_reading": {"version_id", "profile_id", "preparation_rules", "reading_rules", "basis", "total_pages", "units", "tasks", "queue_group"},
    "import_reading": {"task_id", "attempt_id", "result_path", "result_sha256"},
    "repair_reading": {"reading_id", "units", "basis"},
    "resume_task": {"task_id", "evidence"},
    "resume_source": {"source_id", "evidence"},
    "reconcile_attempt": {"attempt_id", "evidence"},
    "finish_run": {"scope_note"},
}
FIELDS.update(COLLECTION_FIELDS)


class Service(CollectionMixin):
    def __init__(self, ledger, identity, fault=None, clock=now):
        self.l = ledger
        self.db = ledger.db
        self.identity = identity
        self.fault = fault or (lambda _: None)
        self.clock = clock

    def authority(self, require_run=True):
        owner = self.l.one("SELECT * FROM ownership", required=False)
        if not owner or owner["normal_closed"] or any(owner[k] != self.identity[k] for k in ("owner_token", "owner_generation", "coordinator_instance_id", "guard_pid", "guard_started")):
            raise Rejected("owner_or_coordinator_mismatch")
        if require_run and not owner["run_id"]:
            raise Rejected("run_required")
        return owner

    def submit(self, raw):
        request = parse(raw)
        if not isinstance(request, dict):
            raise Rejected("request_object_required")
        request_id = text(request.get("request_id"))
        op = text(request.get("operation"))
        if type(request.get("contract_version")) is not int or request["contract_version"] != 1:
            raise Rejected("incompatible_contract")
        h = sha(raw)
        old = self.l.one("SELECT * FROM requests WHERE request_id=?", (request_id,), False)
        if old:
            if old["request_sha256"] != h:
                # Conflict is audit only; original receipt and all business data remain fixed.
                self.authority(False)
                self.db.execute("INSERT INTO request_conflicts VALUES(?,?,?,?)", (uid("X"), request_id, h, self.clock()))
                raise Rejected("request_conflict")
            receipt = self.l.receipt(request_id)
            if receipt:
                self.recover_receipt(receipt)
                return receipt
        if op not in FIELDS:
            raise Rejected("unsupported_m1_operation")
        if set(request) - FIELDS[op] - {"contract_version", "request_id", "operation", "run_id"}:
            raise Rejected("unexpected_control_fields")
        owner = self.authority(op != "begin_run")
        if op != "begin_run" and request.get("run_id") != owner["run_id"]:
            raise Rejected("run_mismatch")
        # Evidence path is hash based; no caller ID is used as a filesystem name.
        reqref = "data/exchange/requests/" + h + ".json"
        self.l.paths.immutable(reqref, raw)
        rid = uid("C")
        stamp = self.clock()
        body = {"contract_version": 1, "receipt_id": rid, "request_id": request_id, "operation": op, "request_sha256": h, "recorded_at": stamp}
        self.db.execute("BEGIN IMMEDIATE")
        try:
            # Untrusted claimed identities stay in the raw request on rejection.
            self.db.execute("INSERT INTO requests VALUES(?,?,?,?,NULL,NULL,?)", (request_id, op, h, reqref, stamp))
            self.db.execute("SAVEPOINT business")
            try:
                payload = getattr(self, op)(request, rid)
                if op != "begin_run":
                    self.db.execute("UPDATE requests SET run_id=? WHERE request_id=?", (request["run_id"], request_id))
                self.fault("after_business")
                body.update(payload)
                body.setdefault("admission_state", "accepted")
            except Rejected as error:
                self.db.execute("ROLLBACK TO business")
                body.update(admission_state="rejected", reason_code=error.code)
            self.db.execute("RELEASE business")
            self.db.execute("INSERT INTO receipts VALUES(?,?,?,?,?)", (rid, request_id, body["admission_state"], encoded(body).decode("utf-8"), stamp))
            self.fault("before_commit")
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        self.fault("after_commit")
        self.recover_receipt(body)
        return body

    def recover_receipt(self, body):
        self.l.paths.immutable("data/exchange/receipts/" + body["receipt_id"] + ".json", encoded(body))

    def begin_run(self, r, receipt_id):
        owner = self.authority(False)
        if owner["run_id"] or r.get("run_id") is not None:
            raise Rejected("active_run_conflict")
        configuration = self.l.import_config(text(r.get("configuration_ref")))
        scope = text(r.get("scope")); trigger = text(r.get("trigger"))
        if trigger not in ("manual", "test", "local_import"):
            raise Rejected("m1_trigger_not_supported")
        planned = r.get("planned_at")
        if planned is not None:
            timestamp(planned)
        run = uid("RUN")
        self.db.execute("INSERT INTO runs VALUES(?,?,?,?,?,NULL,'running',NULL)", (run, trigger, scope, planned, self.clock()))
        self.db.execute("UPDATE ownership SET run_id=?,request_id=?,last_progress=? WHERE singleton=1", (run, r["request_id"], self.clock()))
        self.db.execute("UPDATE requests SET run_id=? WHERE request_id=?", (run, r["request_id"]))
        selected=r.get("source_ids",[])
        if not isinstance(selected,list) or len(set(selected))!=len(selected):raise Rejected("invalid_manual_source_selection")
        for source_id in selected:
            self.l.one("SELECT source_id FROM sources WHERE source_id=?",(text(source_id),))
            self.db.execute("INSERT INTO run_sources VALUES(?,?)",(run,source_id))
        return {"run_id": run, **configuration, "manual_source_ids":selected,"network_enabled":bool(selected)}

    def create_download(self, r, receipt_id):
        source = self.l.one("SELECT * FROM sources WHERE source_id=?", (text(r.get("source_id")),))
        remote = text(r.get("remote_resource_id")); revision = text(r.get("input_revision"))
        observed = text(r.get("observed_at")); timestamp(observed)
        group = r.get("queue_group", "history")
        if group not in ("current", "history"):
            raise Rejected("invalid_queue_group")
        name = r.get("display_name")
        if name is not None:
            text(name)
        row = self.l.one("SELECT * FROM candidates WHERE source_id=? AND remote_resource_id=? AND input_revision=?", (source["source_id"], remote, revision), False)
        candidate = row["candidate_id"] if row else uid("D")
        if not row:
            self.db.execute("INSERT INTO candidates VALUES(?,?,?,?,?,?)", (candidate, source["source_id"], remote, name, revision, observed))
        row = self.l.one("SELECT * FROM tasks WHERE download_candidate_id=?", (candidate,), False)
        task = row["task_id"] if row else uid("T")
        if not row:
            self.db.execute("INSERT INTO tasks(task_id,stage,task_key,download_candidate_id,logical_scope,state,queue_group,recorded_at) VALUES(?,'download',?,?,'file','pending',?,?)", (task, "download:" + candidate, candidate, group, self.clock()))
        return {"task_id": task, "candidate_id": candidate, "task_state": row["state"] if row else "pending"}

    def task(self, r):
        return self.l.one("SELECT * FROM tasks WHERE task_id=?", (text(r.get("task_id")),))

    def attempt(self, r, stage=None):
        attempt = self.l.one("SELECT * FROM attempts WHERE attempt_id=?", (text(r.get("attempt_id")),))
        task = self.l.one("SELECT * FROM tasks WHERE task_id=?", (attempt["task_id"],))
        if attempt["run_id"] != r["run_id"] or r.get("task_id", task["task_id"]) != task["task_id"] or (stage and task["stage"] != stage):
            raise Rejected("attempt_task_run_mismatch")
        if attempt["state"] not in ("running", "completed", "partial"):
            raise Rejected("attempt_not_started_or_unconfirmed")
        return attempt, task

    def prepare_attempt(self, r, receipt_id):
        task = self.task(r)
        if task["state"] in ("waiting", "paused", "completed"):
            raise Rejected("task_not_runnable")
        if task["stage"] == "download":
            source = self.l.one("SELECT s.paused_reason FROM sources s JOIN candidates c ON c.source_id=s.source_id WHERE c.candidate_id=?", (task["download_candidate_id"],))
            if source[0]: raise Rejected("source_paused")
        if self.l.one("SELECT 1 FROM attempts WHERE task_id=? AND state IN('prepared','running','unknown')", (task["task_id"],), False):
            raise Rejected("active_or_unknown_attempt")
        run = self.l.one("SELECT * FROM runs WHERE run_id=?", (r["run_id"],))
        if (timestamp(self.clock()) - timestamp(run["started_at"])).total_seconds() >= 25 * 60:
            raise Rejected("run_closing_budget")
        started = self.db.execute("SELECT * FROM attempts WHERE task_id=? AND run_id=? AND started_at IS NOT NULL ORDER BY attempt_seq", (task["task_id"], r["run_id"])).fetchall()
        maximum = 2 if task["stage"] == "reading" else 3
        if len(started) >= maximum:
            raise Rejected("attempt_limit")
        previous = self.l.one("SELECT retry_at FROM attempts WHERE task_id=? AND started_at IS NOT NULL ORDER BY attempt_seq DESC LIMIT 1", (task["task_id"],), False)
        if previous and previous[0] and timestamp(self.clock()) < timestamp(previous[0]):
            raise Rejected("retry_wait")
        expected = None; repair = None
        if task["stage"] == "reading":
            reading = self.l.one("SELECT * FROM reading_records WHERE reading_id=?", (task["reading_id"],))
            expected = reading["revision"]
            version = self.l.one("SELECT * FROM resource_versions WHERE version_id=?", (reading["version_id"],))
            self.l.verify_artifact(version["original_ref"])
            repairrow = self.l.one("SELECT * FROM repair_events WHERE reading_id=? AND state='open' ORDER BY recorded_at LIMIT 1", (reading["reading_id"],), False)
            repair = repairrow["repair_event_id"] if repairrow else None
            input_revision = version["content_sha256"]
            fixed = json.loads(task["logical_scope"])
            scope = r.get("scope", fixed)
            if not isinstance(scope, list) or not scope or len(scope) > 5 or len(set(scope)) != len(scope) or any(x not in fixed for x in scope):
                raise Rejected("invalid_attempt_scope")
        else:
            input_revision = self.l.one("SELECT input_revision FROM candidates WHERE candidate_id=?", (task["download_candidate_id"],))[0]
            scope = ["file"]
        seq = self.db.execute("SELECT coalesce(max(attempt_seq),0)+1 FROM attempts WHERE task_id=?", (task["task_id"],)).fetchone()[0]
        attempt = uid("A")
        self.db.execute("INSERT INTO attempts VALUES(?,?,?,?, 'prepared',?,?,?,?,?,NULL,NULL,'pending','pending',NULL,NULL,?)", (attempt, task["task_id"], r["run_id"], seq, encoded(scope).decode(), expected, input_revision, repair, RESOURCE_POLICY_REF, self.clock()))
        self.capture_attempt_input(attempt,task["task_id"])
        return {"attempt_id": attempt, "attempt_seq": seq, "scope": scope, "expected_revision": expected, "repair_event_id": repair}

    def start_attempt(self, r, receipt_id):
        a = self.l.one("SELECT * FROM attempts WHERE attempt_id=?", (text(r.get("attempt_id")),))
        if a["run_id"] != r["run_id"] or a["state"] != "prepared":
            raise Rejected("attempt_not_prepared")
        run = self.l.one("SELECT started_at FROM runs WHERE run_id=?", (r["run_id"],))
        if (timestamp(self.clock())-timestamp(run[0])).total_seconds() >= 25*60:
            raise Rejected("run_closing_budget")
        # No second live external action within a project; all actions must end explicitly.
        if self.l.one("SELECT 1 FROM external_actions WHERE state!='ended'", required=False):
            raise Rejected("external_action_may_be_active")
        task = self.l.one("SELECT * FROM tasks WHERE task_id=?", (a["task_id"],))
        source_id = None
        if task["stage"] == "download":
            source_id = self.l.one("SELECT source_id FROM candidates WHERE candidate_id=?", (task["download_candidate_id"],))[0]
        if source_id and self.l.one("SELECT paused_reason FROM sources WHERE source_id=?", (source_id,))[0]:
            raise Rejected("source_paused")
        kind = r.get("kind", "local")
        if kind not in ("local", "reading", "browser", "download", "ai"):
            raise Rejected("invalid_action_kind")
        action = uid("E")
        self.db.execute("INSERT INTO external_actions VALUES(?,?,?,?,?,'active',?,NULL,?)", (action, a["attempt_id"], r["run_id"], self.identity["owner_generation"], kind, text(r.get("evidence")), self.clock()))
        self.db.execute("UPDATE attempts SET state='running',started_at=?,start_observation='observed' WHERE attempt_id=?", (self.clock(), a["attempt_id"]))
        self.db.execute("UPDATE tasks SET state='running' WHERE task_id=?", (a["task_id"],))
        old = self.l.one("SELECT * FROM task_rounds WHERE task_id=? AND run_id=?", (a["task_id"], r["run_id"]), False)
        if not old:
            self.db.execute("INSERT INTO task_rounds VALUES(?,?,1,'running')", (a["task_id"], r["run_id"]))
        opportunity_key = a["input_revision"] + ":" + str(a["expected_revision"])
        opportunity = self.l.one("SELECT 1 FROM fair_opportunities WHERE task_id=? AND input_revision=?", (a["task_id"], opportunity_key), False)
        if not opportunity:
            self.db.execute("INSERT INTO fair_opportunities VALUES(?,?,?,?)", (a["task_id"], opportunity_key, r["run_id"], self.clock()))
            s = self.l.one("SELECT * FROM scheduler_state")
            if task["queue_group"] == "history":
                self.db.execute("UPDATE scheduler_state SET current_count=0,history_due=0,business_due=0,scheduler_phase='sources'")
            else:
                count = min(4, s["current_count"] + 1)
                self.db.execute("UPDATE scheduler_state SET current_count=?,history_due=?,business_due=0,scheduler_phase='sources'", (count, int(count == 4)))
        # Source/business alternation is independent of the 4:1 opportunity counter.
        self.db.execute("UPDATE scheduler_state SET business_due=0,scheduler_phase='sources'")
        self.db.execute("UPDATE ownership SET last_progress=?", (self.clock(),))
        return {"attempt_id": a["attempt_id"], "action_id": action}

    def end_action(self, r, receipt_id):
        action = self.l.one("SELECT * FROM external_actions WHERE action_id=?", (text(r.get("action_id")),))
        if action["run_id"] != r["run_id"] or action["owner_generation"] != self.identity["owner_generation"]:
            raise Rejected("action_owner_mismatch")
        if action["state"] != "ended":
            self.db.execute("UPDATE external_actions SET state='ended',end_evidence=? WHERE action_id=?", (text(r.get("evidence")), action["action_id"]))
        return {"action_id": action["action_id"], "state": "ended"}

    def ensure_ended(self, attempt):
        if self.l.one("SELECT 1 FROM external_actions WHERE attempt_id=? AND state!='ended'", (attempt["attempt_id"],), False):
            raise Rejected("external_action_may_be_active")

    def fail_attempt(self, r, receipt_id):
        a, task = self.attempt(r)
        self.ensure_ended(a)
        if a["state"] != "running":
            raise Rejected("attempt_already_finished")
        code = text(r.get("error_code")); text(r.get("evidence"))
        category = r.get("category", "temporary")
        if category not in ("temporary", "authentication", "resource", "permanent"):
            raise Rejected("invalid_error_category")
        count = self.db.execute("SELECT count(*) FROM attempts WHERE task_id=? AND run_id=? AND started_at IS NOT NULL", (task["task_id"], r["run_id"])).fetchone()[0]
        wait = (30 if task["stage"] == "reading" else (10 if count == 1 else 30))
        wait = max(wait, integer(r.get("retry_after_seconds", 0)))
        retry = (timestamp(self.clock()) + timedelta(seconds=wait)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        self.db.execute("UPDATE attempts SET state='failed',ended_at=?,end_observation='observed',error_code=?,retry_at=? WHERE attempt_id=?", (self.clock(), code, retry, a["attempt_id"]))
        self.db.execute("UPDATE tasks SET state=?,blocked_reason=? WHERE task_id=?", ("failed" if category == "temporary" else "paused", None if category == "temporary" else category, task["task_id"]))
        self.db.execute("UPDATE task_rounds SET outcome='failed' WHERE task_id=? AND run_id=?", (task["task_id"], r["run_id"]))
        if category == "authentication" and task["stage"] == "download":
            self.db.execute("UPDATE sources SET paused_reason='authentication' WHERE source_id=(SELECT source_id FROM candidates WHERE candidate_id=?)", (task["download_candidate_id"],))
        return {"attempt_id": a["attempt_id"], "state": "failed", "retry_at": retry}

    def register_download(self, r, receipt_id):
        a, task = self.attempt(r, "download")
        self.ensure_ended(a)
        candidate = self.l.one("SELECT * FROM candidates WHERE candidate_id=?", (task["download_candidate_id"],))
        source = self.l.one("SELECT * FROM sources WHERE source_id=?", (candidate["source_id"],))
        if r.get("download_complete") is not True or type(r.get("external_input", False)) is not bool:
            raise Rejected("download_not_confirmed")
        acquired = text(r.get("acquired_at")); timestamp(acquired)
        if timestamp(acquired) > timestamp(self.clock()):
            raise Rejected("future_acquisition")
        expected_size = r.get("expected_size")
        if expected_size is not None:
            integer(expected_size)
        p = self.l.paths.input(text(r.get("path")), external=r.get("external_input", False))
        data, h, media, ext = validate_file(p, expected_size, r.get("expected_sha256"))
        preflight(len(data), shutil.disk_usage(self.l.path.parent).free)
        policy = r.get("processing_policy", "read")
        basis = text(r.get("policy_basis")); policy_revision = text(r.get("policy_revision"))
        # Save-only is refused for recognised readable formats. Unusual names (e.g. *.qgs~) are staged as .bin.
        if policy not in ("read", "save_only") or (policy == "save_only" and policy_for(p.name) != "save_only" and p.suffix.lower() != ".bin"):
            raise Rejected("unsupported_processing_policy")
        prior = self.l.one("SELECT c.body FROM receipts c JOIN requests q ON c.request_id=q.request_id WHERE q.attempt_id=? AND q.operation='register_download' AND c.admission_state='accepted' ORDER BY c.recorded_at LIMIT 1", (a["attempt_id"],), False)
        if prior:
            original = json.loads(prior[0])
            if any(original.get(k) != v for k,v in {"sha256":h,"acquired_at":acquired,"processing_policy":policy,"policy_revision":policy_revision,"source_version_label":r.get("source_version_label")}.items()):
                raise Rejected("attempt_result_conflict")
            self.db.execute("UPDATE requests SET run_id=?,attempt_id=? WHERE request_id=?", (r["run_id"], a["attempt_id"], r["request_id"]))
            return {k:v for k,v in original.items() if k in {"resource_id","version_id","sha256","acquired_at","processing_policy","policy_revision","source_version_label","reading_state"}} | {"reused_receipt_id":original["receipt_id"]}
        resource = self.l.one("SELECT * FROM resources WHERE source_namespace=? AND remote_resource_id=?", (source["namespace"], candidate["remote_resource_id"]), False)
        resource_id = resource["resource_id"] if resource else uid("R")
        if not resource:
            self.db.execute("INSERT INTO resources(resource_id,source_namespace,remote_resource_id,display_name,recorded_at) VALUES(?,?,?,?,?)", (resource_id, source["namespace"], candidate["remote_resource_id"], candidate["display_name"], self.clock()))
            self.db.execute("INSERT INTO resource_sources VALUES(?,?)", (resource_id, source["source_id"]))
        v = self.l.one("SELECT * FROM resource_versions WHERE resource_id=? AND content_sha256=?", (resource_id, h), False)
        if v:
            self.l.verify_artifact(v["original_ref"])
            if v["processing_policy"] != policy or v["policy_revision"] != policy_revision:
                raise Rejected("policy_change_requires_revision")
            version = v["version_id"]
        else:
            # Deterministic archive path allows recovery after file publication but before DB commit.
            archive_key = sha(encoded([source["namespace"], candidate["remote_resource_id"], h]))
            artifact = self.l.artifact(f"data/originals/{archive_key}/original{ext}", data, "original")
            self.fault("after_file")
            seq = self.db.execute("SELECT coalesce(max(local_version_seq),0)+1 FROM resource_versions WHERE resource_id=?", (resource_id,)).fetchone()[0]
            version = uid("V")
            label = r.get("source_version_label")
            if label is not None: text(label)
            self.db.execute("INSERT INTO resource_versions VALUES(?,?,?,?,?,?,?,?,?,?,?)", (version, resource_id, seq, h, artifact, media, policy, policy_revision, basis, label, self.clock()))
        oldobs = self.l.one("SELECT * FROM content_observations WHERE attempt_id=? AND version_id=?", (a["attempt_id"], version), False)
        if not oldobs:
            self.db.execute("INSERT INTO content_observations VALUES(?,?,?,?,?,?)", (uid("O"), resource_id, version, a["attempt_id"], acquired, self.clock()))
        # Late historical downloads are retained but cannot move a newer observed pointer backwards.
        if not resource or not resource["latest_observed_at"] or acquired >= resource["latest_observed_at"]:
            self.db.execute("UPDATE resources SET latest_saved_version_id=?,latest_observed_at=? WHERE resource_id=?", (version, acquired, resource_id))
        fresh = self.l.one("SELECT * FROM freshness WHERE resource_id=?", (resource_id,), False)
        if not fresh or acquired > fresh["last_content_verified_at"]:
            due = (timestamp(acquired) + timedelta(days=7)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            self.db.execute("INSERT INTO freshness(resource_id,last_content_verified_at,next_due_at) VALUES(?,?,?) ON CONFLICT(resource_id) DO UPDATE SET last_content_verified_at=excluded.last_content_verified_at,next_due_at=excluded.next_due_at", (resource_id, acquired, due))
        obligations_pending=self.admit_download_evidence(a,task,version,resource_id,acquired,data)
        self.complete_attempt(a, task, "partial" if obligations_pending else "completed")
        self.db.execute("UPDATE requests SET run_id=?,attempt_id=? WHERE request_id=?", (r["run_id"], a["attempt_id"], r["request_id"]))
        return {"resource_id": resource_id, "version_id": version, "sha256": h, "acquired_at": acquired, "processing_policy": policy, "policy_revision": policy_revision, "source_version_label": r.get("source_version_label"), "reading_state": "not_applicable" if policy == "save_only" else "pending"}

    def complete_attempt(self, a, task, state):
        if a["state"] == "running":
            retry = None
            if state == "partial":
                retry = (timestamp(self.clock())+timedelta(seconds=30)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            self.db.execute("UPDATE attempts SET state=?,ended_at=?,end_observation='observed',retry_at=? WHERE attempt_id=?", (state, self.clock(), retry, a["attempt_id"]))
        self.db.execute("UPDATE tasks SET state=? WHERE task_id=?", ("completed" if state == "completed" else "pending", task["task_id"]))
        self.db.execute("UPDATE task_rounds SET outcome=? WHERE task_id=? AND run_id=?", (state, task["task_id"], a["run_id"]))

    def define_reading(self, r, receipt_id):
        version = self.l.one("SELECT * FROM resource_versions WHERE version_id=?", (text(r.get("version_id")),))
        if version["processing_policy"] != "read":
            raise Rejected("reading_not_applicable")
        self.l.verify_artifact(version["original_ref"])
        profile = text(r.get("profile_id"))
        rules = [text(r.get(k)) for k in ("preparation_rules", "reading_rules", "basis")]
        old = self.l.one("SELECT * FROM reading_profiles WHERE profile_id=?", (profile,), False)
        if old and [old[k] for k in ("preparation_rules", "reading_rules", "basis")] != rules:
            raise Rejected("profile_identity_conflict")
        if not old:
            self.db.execute("INSERT INTO reading_profiles VALUES(?,?,?,?)", (profile, *rules))
        reading = self.l.one("SELECT * FROM reading_records WHERE version_id=? AND reading_profile_ref=?", (version["version_id"], profile), False)
        pages = r.get("total_pages")
        if pages is not None: integer(pages, 1)
        units = r.get("units")
        if not isinstance(units, list) or not units or any(not isinstance(x, dict) for x in units):
            raise Rejected("coverage_manifest_required")
        ids = []
        for u in units:
            if set(u) != {"unit_id", "unit_type", "native_location", "material_ref"}:
                raise Rejected("invalid_unit_fields")
            ids.append(text(u["unit_id"])); text(u["unit_type"]); text(u["native_location"])
            if u["material_ref"] is not None:
                self.l.verify_artifact(text(u["material_ref"]))
        if len(set(ids)) != len(ids):
            raise Rejected("duplicate_unit")
        if version["media_type"] == "application/pdf":
            if pages is None or ids != [f"page:{i}" for i in range(1, pages + 1)] or any(u["unit_type"] != "page" for u in units):
                raise Rejected("pdf_page_manifest_required")
        elif pages is not None and (len(ids) != pages or any(u["unit_type"] != "page" for u in units)):
            raise Rejected("page_manifest_mismatch")
        batches = r.get("tasks")
        if not isinstance(batches, list) or not batches or any(not isinstance(b, list) or not b or len(b)>5 for b in batches):
            raise Rejected("invalid_batches")
        flattened = [x for b in batches for x in b]
        if len(flattened) != len(set(flattened)) or set(flattened) != set(ids):
            raise Rejected("overlapping_or_incomplete_task_scopes")
        if pages and any(b != ids[ids.index(b[0]):ids.index(b[0])+len(b)] for b in batches):
            raise Rejected("noncontiguous_page_task")
        manifest_body = {"version_id": version["version_id"], "profile_id": profile, "total_pages": pages, "units": units, "tasks": batches}
        manifest_raw = encoded(manifest_body)
        if reading:
            if self.l.verify_artifact(reading["coverage_manifest_ref"]) != manifest_raw:
                raise Rejected("reading_manifest_conflict")
            return {"reading_id": reading["reading_id"], "task_ids": [x[0] for x in self.db.execute("SELECT task_id FROM tasks WHERE reading_id=? ORDER BY recorded_at,task_id", (reading["reading_id"],))]}
        reading_id = uid("RD")
        mf = self.l.artifact("data/notes/manifests/" + sha(manifest_raw) + ".json", manifest_raw, "coverage_manifest")
        self.db.execute("INSERT INTO reading_records VALUES(?,?,?,?,?,?,'pending',NULL,0,?)", (reading_id, version["version_id"], version["resource_id"], profile, pages, mf, self.clock()))
        for u in units:
            self.db.execute("INSERT INTO coverage_units VALUES(?,?,?,?,?)", (reading_id, u["unit_id"], u["unit_type"], u["native_location"], u["material_ref"]))
            self.db.execute("INSERT INTO unit_progress VALUES(?,?,NULL,'pending',NULL)", (reading_id, u["unit_id"]))
        tasks = []
        group = r.get("queue_group", "history")
        if group not in ("current", "history"): raise Rejected("invalid_queue_group")
        for batch in batches:
            task = uid("T"); tasks.append(task)
            start = ids.index(batch[0])+1 if pages else None
            end = ids.index(batch[-1])+1 if pages else None
            scope = encoded(batch).decode()
            self.db.execute("INSERT INTO tasks(task_id,stage,task_key,reading_id,page_start,page_end,logical_scope,state,queue_group,recorded_at) VALUES(?,'reading',?,?,?,?,?,'pending',?,?)", (task, "reading:" + reading_id + ":" + sha(encoded(batch)), reading_id, start, end, scope, group, self.clock()))
        return {"reading_id": reading_id, "task_ids": tasks}

    def import_reading(self, r, receipt_id):
        a, task = self.attempt(r, "reading")
        self.ensure_ended(a)
        p = self.l.paths.input(text(r.get("result_path")))
        if p.stat().st_size > 8 * 1024**2: raise Rejected("result_size_limit")
        with p.open("rb") as stream:
            raw = stream.read(8 * 1024**2 + 1)
        if len(raw) > 8 * 1024**2: raise Rejected("result_size_limit")
        if sha(raw) != digest(r.get("result_sha256")): raise Rejected("result_sha256_mismatch")
        result = parse(raw)
        if not isinstance(result, dict) or set(result) != {"result_id", "attempt_id", "version_id", "content_sha256", "reading_id", "profile_id", "expected_revision", "repair_event_id", "units", "notes"}:
            raise Rejected("invalid_reading_result_fields")
        reading = self.l.one("SELECT * FROM reading_records WHERE reading_id=?", (task["reading_id"],))
        version = self.l.one("SELECT * FROM resource_versions WHERE version_id=?", (reading["version_id"],))
        self.l.verify_artifact(version["original_ref"])
        checks = {"attempt_id": a["attempt_id"], "version_id": version["version_id"], "content_sha256": version["content_sha256"], "reading_id": reading["reading_id"], "profile_id": reading["reading_profile_ref"], "expected_revision": a["expected_revision"], "repair_event_id": a["repair_event_id"]}
        if any(result[k] != v or (k == "expected_revision" and type(result[k]) is not int) for k, v in checks.items()):
            raise Rejected("reading_identity_mismatch")
        text(result["result_id"])
        units = result["units"]
        actual = json.loads(a["actual_scope"])
        if not isinstance(units, list) or any(not isinstance(u, dict) for u in units): raise Rejected("invalid_units")
        claimed = [u.get("unit_id") for u in units]
        if any(not isinstance(x, str) or x not in actual for x in claimed) or len(set(claimed)) != len(claimed):
            raise Rejected("unit_outside_attempt_scope")
        # Immutable candidate saved even for late results; it is never automatically promoted.
        candidate_ref = self.l.artifact("data/exchange/results/" + sha(raw) + ".json", raw, "reading_candidate")
        duplicate = self.l.one("SELECT body FROM receipts WHERE request_id IN(SELECT request_id FROM requests WHERE attempt_id=?) AND admission_state IN('accepted','partial') ORDER BY recorded_at LIMIT 1", (a["attempt_id"],), False)
        if duplicate:
            original = json.loads(duplicate[0])
            if original.get("result_sha256") != sha(raw): raise Rejected("attempt_result_conflict")
            self.db.execute("UPDATE requests SET run_id=?,attempt_id=? WHERE request_id=?", (r["run_id"], a["attempt_id"], r["request_id"]))
            return {"admission_state": original["admission_state"], "reading_id": reading["reading_id"], "reused_receipt_id": original["receipt_id"], "accepted_scope": original["accepted_scope"], "pending_scope": original["pending_scope"], "result_sha256": sha(raw)}
        if reading["revision"] != a["expected_revision"]:
            self.db.execute("UPDATE requests SET run_id=?,attempt_id=? WHERE request_id=?", (r["run_id"], a["attempt_id"], r["request_id"]))
            if a["state"] == "running":
                self.db.execute("UPDATE attempts SET state='partial',ended_at=?,end_observation='observed',error_code='stale_reading_revision' WHERE attempt_id=?", (self.clock(), a["attempt_id"]))
            return {"admission_state": "historical", "candidate_ref": candidate_ref, "reason_code": "stale_reading_revision", "accepted_scope": [], "pending_scope": actual}
        accepted = []; failures = []
        for u in units:
            valid = (set(u) == {"unit_id", "status", "facts", "issues", "load_evidence"}
                     and u.get("status") == "covered" and isinstance(u.get("facts"), list)
                     and isinstance(u.get("issues"), list) and isinstance(u.get("load_evidence"), str) and u["load_evidence"].strip())
            if valid:
                for fact in u["facts"]:
                    if not isinstance(fact, dict) or set(fact) != {"text", "location"} or any(not isinstance(v,str) or not v.strip() for v in fact.values()): valid = False
                if any(not isinstance(x,str) or not x.strip() for x in u["issues"]): valid = False
            if not valid:
                failures.append(u["unit_id"]); continue
            unitraw = encoded({**checks, "unit": u})
            artifact = self.l.artifact("data/notes/units/" + sha(unitraw) + ".json", unitraw, "unit_result")
            progress = self.l.one("SELECT * FROM unit_progress WHERE reading_id=? AND unit_id=?", (reading["reading_id"], u["unit_id"]))
            if progress["state"] != "valid":
                resultid = uid("U")
                # receipt FK is deferred only within this transaction via explicit pragma.
                self.db.execute("PRAGMA defer_foreign_keys=ON")
                self.db.execute("INSERT INTO unit_results VALUES(?,?,?,?,?,?,?,1)", (resultid, reading["reading_id"], u["unit_id"], a["attempt_id"], artifact, receipt_id, reading["revision"]))
                self.db.execute("UPDATE unit_progress SET current_result_ref=?,state='valid',accepted_receipt_id=? WHERE reading_id=? AND unit_id=?", (resultid, receipt_id, reading["reading_id"], u["unit_id"]))
            accepted.append(u["unit_id"])
        self.fault("after_units")
        pending = [u for u in actual if u not in accepted]
        complete = self.db.execute("SELECT count(*) FROM unit_progress WHERE reading_id=? AND state!='valid'", (reading["reading_id"],)).fetchone()[0] == 0
        notes = result["notes"]
        notesref = reading["notes_revision_ref"]
        if notes is not None and (not isinstance(notes, dict) or set(notes) != {"summary", "issues"} or not isinstance(notes["summary"], str) or not notes["summary"].strip() or not isinstance(notes["issues"], list) or any(not isinstance(x,str) or not x.strip() for x in notes["issues"])):
            raise Rejected("invalid_version_notes")
        if complete and notes is not None:
            content = {"version_id": version["version_id"], "content_sha256": version["content_sha256"], "reading_id": reading["reading_id"], "revision": reading["revision"], "notes": notes,
                       "unit_results": [x[0] for x in self.db.execute("SELECT current_result_ref FROM unit_progress WHERE reading_id=? ORDER BY unit_id", (reading["reading_id"],))]}
            data = encoded(content)
            jsonref = self.l.artifact("data/notes/revisions/" + sha(data) + ".json", data, "notes")
            md = ("# 阅读记录\r\n\r\n" + version["version_id"] + " / " + version["content_sha256"] + "\r\n\r\n" + notes["summary"].replace("\n", "\r\n") + "\r\n\r\n待核对：\r\n" + "\r\n".join(notes["issues"]) + "\r\n").encode("utf-8")
            mdref = self.l.artifact("data/notes/revisions/" + sha(data) + ".md", md, "notes_markdown")
            notesref = uid("N")
            nextseq = self.db.execute("SELECT coalesce(max(revision),0)+1 FROM notes_revisions WHERE reading_id=?", (reading["reading_id"],)).fetchone()[0]
            self.db.execute("INSERT INTO notes_revisions VALUES(?,?,?,?,?,?)", (notesref, reading["reading_id"], nextseq, jsonref, mdref, self.clock()))
        state = "completed" if complete and notesref else "partial"
        self.db.execute("UPDATE reading_records SET coverage_state=?,notes_revision_ref=? WHERE reading_id=?", (state, notesref, reading["reading_id"]))
        if state == "completed":
            # A late completion of an older version must not replace a newer complete reading.
            old = self.l.one("SELECT rr.version_id,rv.local_version_seq FROM resources r JOIN reading_records rr ON rr.reading_id=r.latest_complete_reading_id JOIN resource_versions rv ON rv.version_id=rr.version_id WHERE r.resource_id=?", (reading["resource_id"],), False)
            if not old or old["local_version_seq"] <= version["local_version_seq"]:
                self.db.execute("UPDATE resources SET latest_complete_reading_id=? WHERE resource_id=?", (reading["reading_id"], reading["resource_id"]))
            self.db.execute("UPDATE repair_events SET state='resolved' WHERE reading_id=? AND state='open'", (reading["reading_id"],))
        taskpending = self.db.execute("SELECT unit_id FROM unit_progress WHERE reading_id=? AND state!='valid'", (reading["reading_id"],)).fetchall()
        fixed = json.loads(task["logical_scope"])
        task_done = not any(x[0] in fixed for x in taskpending) and (not complete or state == "completed")
        self.complete_attempt(a, task, "completed" if task_done else "partial")
        if not task_done and any(u.get("status") == "failed" for u in units):
            self.db.execute("UPDATE task_rounds SET outcome='failed' WHERE task_id=? AND run_id=?", (task["task_id"], r["run_id"]))
            self.db.execute("UPDATE attempts SET error_code='partial_units_failed' WHERE attempt_id=?", (a["attempt_id"],))
        self.db.execute("UPDATE requests SET run_id=?,attempt_id=? WHERE request_id=?", (r["run_id"], a["attempt_id"], r["request_id"]))
        return {"admission_state": "partial" if pending else "accepted", "reading_id": reading["reading_id"], "accepted_scope": accepted, "pending_scope": pending, "coverage_state": state, "notes_revision_ref": notesref, "result_sha256": sha(raw), "invalid_units": failures}

    def repair_reading(self, r, receipt_id):
        reading = self.l.one("SELECT * FROM reading_records WHERE reading_id=?", (text(r.get("reading_id")),))
        units = r.get("units")
        if not isinstance(units, list) or not units or any(not isinstance(x, str) for x in units) or len(set(units)) != len(units):
            raise Rejected("invalid_repair_scope")
        units = sorted(units)
        for unit in units:
            self.l.one("SELECT * FROM coverage_units WHERE reading_id=? AND unit_id=?", (reading["reading_id"], unit))
        scope = encoded(units).decode()
        old = self.l.one("SELECT * FROM repair_events WHERE reading_id=? AND scope=? AND state='open'", (reading["reading_id"], scope), False)
        if old: return {"repair_event_id": old["repair_event_id"], "revision": reading["revision"]}
        event = uid("RE"); rev = reading["revision"] + 1
        self.db.execute("INSERT INTO repair_events VALUES(?,?,?,?,?,'open',?)", (event, reading["reading_id"], scope, text(r.get("basis")), rev, self.clock()))
        for unit in units:
            self.db.execute("UPDATE unit_progress SET state='invalid' WHERE reading_id=? AND unit_id=?", (reading["reading_id"], unit))
        self.db.execute("UPDATE reading_records SET coverage_state='repair',notes_revision_ref=NULL,revision=? WHERE reading_id=?", (rev, reading["reading_id"]))
        self.db.execute("UPDATE resources SET latest_complete_reading_id=NULL WHERE latest_complete_reading_id=?", (reading["reading_id"],))
        for task in self.db.execute("SELECT * FROM tasks WHERE reading_id=?", (reading["reading_id"],)).fetchall():
            if set(units) & set(json.loads(task["logical_scope"])):
                self.db.execute("UPDATE tasks SET state=CASE WHEN state='paused' THEN 'paused' ELSE 'pending' END WHERE task_id=?", (task["task_id"],))
        return {"repair_event_id": event, "revision": rev}

    def resume_task(self, r, receipt_id):
        task = self.task(r); evidence = text(r.get("evidence"))
        if task["state"] not in ("paused", "waiting", "interrupted"):
            raise Rejected("task_not_blocked")
        if self.l.one("SELECT 1 FROM attempts WHERE task_id=? AND state IN('prepared','running','unknown')", (task["task_id"],), False):
            raise Rejected("active_or_unknown_attempt")
        self.db.execute("UPDATE tasks SET state='pending',blocked_reason=NULL,failure_rounds=0 WHERE task_id=?", (task["task_id"],))
        self.db.execute("INSERT INTO ownership_history VALUES(?,?,?,?)", (uid("H"), self.identity["owner_generation"], "resume:" + evidence, self.clock()))
        return {"task_id": task["task_id"], "state": "pending"}

    def reconcile_attempt(self, r, receipt_id):
        a = self.l.one("SELECT * FROM attempts WHERE attempt_id=?", (text(r.get("attempt_id")),))
        if a["state"] not in ("prepared", "running", "unknown"):
            raise Rejected("attempt_not_unconfirmed")
        self.ensure_ended(a)
        evidence = text(r.get("evidence"))
        # Explicit no-result review frees the stable task; it is not a new failure round.
        self.db.execute("UPDATE attempts SET state='cancelled',ended_at=?,end_observation='unknown',error_code='reconciled_without_result' WHERE attempt_id=?", (self.clock(), a["attempt_id"]))
        self.db.execute("UPDATE tasks SET state='pending' WHERE task_id=?", (a["task_id"],))
        self.db.execute("INSERT INTO ownership_history VALUES(?,?,?,?)", (uid("H"), self.identity["owner_generation"], "reconcile:" + evidence, self.clock()))
        return {"attempt_id": a["attempt_id"], "state": "cancelled"}

    def resume_source(self, r, receipt_id):
        source = self.l.one("SELECT * FROM sources WHERE source_id=?", (text(r.get("source_id")),))
        evidence = text(r.get("evidence"))
        self.db.execute("UPDATE sources SET paused_reason=NULL WHERE source_id=?", (source["source_id"],))
        self.db.execute("UPDATE collection_tasks SET state='pending',failure_rounds=0 WHERE source_id=? AND state='paused'",(source["source_id"],))
        through=self.db.execute('SELECT coalesce(max(a.attempt_seq),0) FROM collection_attempts a JOIN collection_tasks t ON t.collection_task_id=a.collection_task_id WHERE t.source_id=?',(source['source_id'],)).fetchone()[0]
        review=encoded({'kind':'source_resume','source_id':source['source_id'],'evidence':evidence,'through_attempt_seq':through}).decode()
        self.db.execute("INSERT INTO ownership_history VALUES(?,?,?,?)", (uid("H"), self.identity["owner_generation"], review, self.clock()))
        return {"source_id":source["source_id"], "state":"local_pause_cleared", "identity_access_verified_by_program":False}

    def finish_run(self, r, receipt_id):
        if self.l.one("SELECT 1 FROM external_actions WHERE state!='ended'", required=False) or self.l.one("SELECT 1 FROM attempts WHERE run_id=? AND state IN('prepared','running','unknown')", (r["run_id"],), False) or self.l.one("SELECT 1 FROM collection_attempts WHERE run_id=? AND state IN('running','unknown')",(r["run_id"],),False):
            raise Rejected("active_or_unreconciled_execution")
        for task in self.db.execute("SELECT DISTINCT collection_task_id FROM collection_attempts WHERE run_id=?",(r["run_id"],)).fetchall():
            last=self.l.one("SELECT state FROM collection_attempts WHERE run_id=? AND collection_task_id=? ORDER BY attempt_seq DESC LIMIT 1",(r["run_id"],task[0]))
            completed=last[0]=='completed'
            self.db.execute("UPDATE collection_tasks SET failure_rounds=CASE WHEN ? THEN 0 ELSE failure_rounds+1 END WHERE collection_task_id=?",(bool(completed),task[0]))
            self.db.execute("UPDATE collection_tasks SET state='paused' WHERE collection_task_id=? AND failure_rounds>=3",(task[0],))
        for row in self.db.execute("SELECT * FROM task_rounds WHERE run_id=?", (r["run_id"],)).fetchall():
            if row["outcome"] == "failed":
                self.db.execute("UPDATE tasks SET failure_rounds=failure_rounds+1 WHERE task_id=?", (row["task_id"],))
                self.db.execute("UPDATE tasks SET state='paused',blocked_reason='three_failed_rounds' WHERE task_id=? AND failure_rounds>=3", (row["task_id"],))
            elif row["outcome"] == "completed":
                self.db.execute("UPDATE tasks SET failure_rounds=0 WHERE task_id=?", (row["task_id"],))
        pending = [dict(x) for x in self.db.execute("SELECT task_id,state FROM tasks WHERE state!='completed'")]
        # M1 has no generated report/LATEST. Never declare full workflow completion.
        checks=[dict(x) for x in self.db.execute("SELECT check_id,source_id,scan_state,change_verification FROM source_checks WHERE run_id=? OR check_id IN(SELECT check_id FROM collection_attempts WHERE run_id=?)",(r["run_id"],r["run_id"]))]
        checked={x['source_id'] for x in checks}
        missing=[x[0] for x in self.db.execute("SELECT source_id FROM run_sources WHERE run_id=? ORDER BY source_id",(r['run_id'],)) if x[0] not in checked]
        gaps = {"pending_tasks": pending, "source_checks":checks,"unvisited_source_ids":missing,"report": "M4_not_implemented", "scope_note": text(r.get("scope_note"))}
        self.db.execute("UPDATE runs SET state='partial',ended_at=?,gaps=? WHERE run_id=?", (self.clock(), encoded(gaps).decode(), r["run_id"]))
        self.db.execute("UPDATE ownership SET normal_closed=1,last_progress=?", (self.clock(),))
        return {"run_id": r["run_id"], "state": "partial", "local_work_closed": True, "gaps": gaps}

    def get_next_task(self):
        self.authority()
        if self.l.one("SELECT 1 FROM external_actions WHERE state!='ended'", required=False):
            return {"task": None, "reason_code": "external_action_may_be_active"}
        s = self.l.one("SELECT * FROM scheduler_state")
        rows = self.db.execute("SELECT * FROM tasks WHERE state IN('pending','failed') ORDER BY priority,recorded_at,task_id").fetchall()
        groups = {g: [r for r in rows if r["queue_group"] == g] for g in ("history", "current")}
        preferred = "history" if s["history_due"] else "current"
        row = (groups[preferred] or groups["history" if preferred == "current" else "current"])
        owner=self.authority()
        selected=self.runnable_sources(owner["run_id"])
        if selected and (not s["business_due"] or not row):
            turn=self.db.execute("SELECT coalesce(max(turn),0) FROM source_rotation WHERE run_id=?",(owner["run_id"],)).fetchone()[0]
            seen={x[0] for x in self.db.execute("SELECT source_id FROM source_rotation WHERE run_id=? AND turn=?",(owner["run_id"],turn))}
            if set(selected)<=seen and not s["business_due"]:seen=set()
            ordered=selected[s["source_cursor"]%len(selected):]+selected[:s["source_cursor"]%len(selected)]
            available=[x for x in ordered if x not in seen and not self.l.one("SELECT paused_reason FROM sources WHERE source_id=?",(x,))[0]]
            if available:return {"task":None,"source_id":available[0],"phase":"sources"}
        return {"task": dict(row[0]) if row else None}
