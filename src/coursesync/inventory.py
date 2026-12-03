"""M2 source identity, bounded manifest admission and evidence-scoped verification."""
import json
from datetime import timedelta
from .common import Rejected, encoded, parse, sha, uid, text, integer, timestamp
from .folders import blocked_folders, builtin_blocked_ids, current_decisions

COLLECTION_FIELDS = {
    "begin_check":{"source_id","scope_mode"},
    "start_collection":{"check_id","kind","evidence"},
    "import_inventory":{"check_id","collection_attempt_id","manifest_path","manifest_sha256","action_end_evidence"},
    "fail_collection":{"check_id","collection_attempt_id","error_code","category","action_end_evidence"},
    "reconcile_collection":{"collection_attempt_id","evidence"},
}


class CollectionMixin:
    def runnable_sources(self,run_id):
        return [r[0] for r in self.db.execute("SELECT r.source_id FROM run_sources r JOIN sources s ON s.source_id=r.source_id WHERE r.run_id=? AND s.paused_reason IS NULL AND NOT EXISTS(SELECT 1 FROM collection_tasks t WHERE t.source_id=s.source_id AND t.configuration_revision=s.configuration_revision AND t.state='paused') ORDER BY r.source_id",(run_id,))]

    def source_settings(self, source_id, run_id):
        self.l.one("SELECT 1 FROM run_sources WHERE run_id=? AND source_id=?",(run_id,text(source_id)))
        row=self.l.one("SELECT c.body FROM receipts c JOIN requests q ON q.request_id=c.request_id WHERE q.run_id=? AND q.operation='begin_run'",(run_id,))
        cfg=parse(self.l.verify_artifact(json.loads(row[0])["configuration_snapshot_ref"]))
        return next(s for s in cfg["sources"] if s["source_id"]==source_id)

    def begin_check(self,r,receipt_id):
        settings=self.source_settings(r.get("source_id"),r["run_id"])
        scope=r.get("scope_mode","full")
        if scope not in ("full","bounded"):raise Rejected("invalid_scope_mode")
        source=self.l.one("SELECT * FROM sources WHERE source_id=?",(settings["source_id"],))
        roots=[settings["folder_id"]] if settings["kind"]=="google_drive_folder" else ["mail:root"] if settings["kind"]=="polito_mail" else ["material:root","news:root"]
        expected={k:settings.get(k) for k in ("source_id","kind","course_code","academic_year","teaching_assignment_id","folder_id")}
        if settings["kind"]=="polito_mail":expected["mailbox"]=settings.get("mailbox")   # D56; other kinds keep their old identity record
        ref=self.l.artifact("data/collection/identity/"+sha(encoded(expected))+".json",encoded(expected),"expected_source_identity")
        check=uid("CK")
        self.db.execute("INSERT INTO source_checks VALUES(?,?,?,?,?,?,NULL,'pending','pending')",(check,settings["source_id"],r["run_id"],source["configuration_revision"],self.clock(),self.clock()))
        self.db.execute("INSERT INTO check_context VALUES(?,?,?, ?,?,?,0)",(check,ref,"coursesync-collector-1",encoded(roots).decode(),self.identity["owner_generation"],scope))
        self.db.execute("INSERT INTO source_cursors(source_id,check_id,pending) VALUES(?,?,?) ON CONFLICT(source_id) DO UPDATE SET check_id=excluded.check_id,pending=excluded.pending,status='pending'",(settings["source_id"],check,encoded(roots).decode()))
        return {"check_id":check,"source_id":settings["source_id"],"configuration_revision":source["configuration_revision"],"roots":roots,"scope_mode":scope}

    def check(self,r):
        check=self.l.one("SELECT * FROM source_checks WHERE check_id=?",(text(r.get("check_id")),))
        self.source_settings(check["source_id"],r["run_id"])
        return check

    def start_collection(self,r,receipt_id):
        check=self.check(r)
        if self.l.one("SELECT 1 FROM external_actions WHERE state!='ended'",required=False):raise Rejected("external_action_may_be_active")
        settings=self.source_settings(check["source_id"],r["run_id"])
        if self.l.one("SELECT paused_reason FROM sources WHERE source_id=?",(check["source_id"],))[0]:raise Rejected("source_paused")
        kind=r.get("kind")
        if kind not in ("browser","drive_api","public_drive","fixture"):raise Rejected("invalid_collection_kind")
        run=self.l.one("SELECT * FROM runs WHERE run_id=?",(r["run_id"],))
        if (timestamp(self.clock())-timestamp(run["started_at"])).total_seconds()>=25*60:raise Rejected("run_closing_budget")
        task=self.l.one("SELECT * FROM collection_tasks WHERE source_id=? AND configuration_revision=?",(check["source_id"],check["scope_revision"]),False)
        taskid=task["collection_task_id"] if task else uid("CT")
        if not task:self.db.execute("INSERT INTO collection_tasks VALUES(?,?,?,'pending',0)",(taskid,check["source_id"],check["scope_revision"]))
        elif task["state"]=="paused":raise Rejected("source_paused")
        previous=self.l.one("SELECT * FROM collection_attempts WHERE collection_task_id=? ORDER BY attempt_seq DESC LIMIT 1",(taskid,),False)
        if previous and previous["state"] in ("running","unknown"):raise Rejected("active_or_unknown_collection")
        if previous and previous["retry_at"] and timestamp(self.clock())<timestamp(previous["retry_at"]):raise Rejected("retry_wait")
        count=self.db.execute("SELECT count(*) FROM collection_attempts WHERE collection_task_id=? AND run_id=?",(taskid,r["run_id"])).fetchone()[0]
        if count>=3:raise Rejected("attempt_limit")
        attempt=uid("CA");action=uid("E")
        self.db.execute("INSERT INTO collection_attempts VALUES(?,?,?,?,?,'running',?,NULL,NULL,NULL)",(attempt,taskid,r["run_id"],previous["attempt_seq"]+1 if previous else 1,check["check_id"],self.clock()))
        self.db.execute("INSERT INTO external_actions VALUES(?,NULL,?,?,?,'active',?,NULL,?)",(action,r["run_id"],self.identity["owner_generation"],kind+":"+attempt,text(r.get("evidence")),self.clock()))
        self.db.execute("UPDATE collection_tasks SET state='running' WHERE collection_task_id=?",(taskid,))
        self.db.execute("UPDATE ownership SET last_progress=?",(self.clock(),))
        return {"collection_attempt_id":attempt,"action_id":action,"source_id":settings["source_id"],"check_id":check["check_id"]}

    def reconcile_collection(self,r,receipt_id):
        a=self.l.one("SELECT * FROM collection_attempts WHERE collection_attempt_id=?",(text(r.get("collection_attempt_id")),))
        if a["state"]!="unknown":raise Rejected("collection_not_unknown")
        if self.l.one("SELECT 1 FROM external_actions WHERE kind LIKE ? AND state!='ended'",("%:"+a["collection_attempt_id"],),False):raise Rejected("external_action_may_be_active")
        evidence=text(r.get("evidence"))
        self.db.execute("UPDATE collection_attempts SET state='failed',ended_at=?,error_code='reviewed_without_result' WHERE collection_attempt_id=?",(self.clock(),a["collection_attempt_id"]))
        self.db.execute("UPDATE collection_tasks SET state='pending' WHERE collection_task_id=?",(a["collection_task_id"],))
        self.gap(a["check_id"],"interrupted_collection",evidence)
        return {"collection_attempt_id":a["collection_attempt_id"],"state":"failed"}

    def collection_attempt(self,r):
        check=self.check(r)
        a=self.l.one("SELECT * FROM collection_attempts WHERE collection_attempt_id=?",(text(r.get("collection_attempt_id")),))
        if a["check_id"]!=check["check_id"] or a["run_id"]!=r["run_id"] or a["state"]!="running":raise Rejected("collection_attempt_mismatch")
        action=self.l.one("SELECT * FROM external_actions WHERE run_id=? AND kind LIKE ?",(r["run_id"],"%:"+a["collection_attempt_id"]))
        if action["owner_generation"]!=self.identity["owner_generation"]:raise Rejected("action_owner_mismatch")
        return check,a,action

    def end_collection(self,r,a,action,state):
        self.db.execute("UPDATE external_actions SET state='ended',end_evidence=? WHERE action_id=?",(text(r.get("action_end_evidence")),action["action_id"]))
        self.db.execute("UPDATE collection_attempts SET state=?,ended_at=? WHERE collection_attempt_id=?",(state,self.clock(),a["collection_attempt_id"]))
        self.db.execute("UPDATE collection_tasks SET state=? WHERE collection_task_id=?",("completed" if state=="completed" else "pending",a["collection_task_id"]))

    def fail_collection(self,r,receipt_id):
        check,a,action=self.collection_attempt(r)
        self.end_collection(r,a,action,"failed")
        category=r.get("category","temporary")
        if category not in ("temporary","authentication","capability","resource"):raise Rejected("invalid_error_category")
        code=text(r.get("error_code"))
        retry=(timestamp(self.clock())+timedelta(seconds=10 if a["attempt_seq"]==1 else 30)).isoformat(timespec="milliseconds").replace("+00:00","Z")
        self.db.execute("UPDATE collection_attempts SET retry_at=?,error_code=? WHERE collection_attempt_id=?",(retry,code,a["collection_attempt_id"]))
        if category!="temporary":self.db.execute("UPDATE collection_tasks SET state='paused' WHERE collection_task_id=?",(a["collection_task_id"],))
        if category=="authentication":self.db.execute("UPDATE sources SET paused_reason='authentication' WHERE source_id=?",(check["source_id"],))
        self.gap(check["check_id"],category,code)
        self.db.execute("UPDATE source_checks SET scan_state='incomplete',observed_until=? WHERE check_id=?",(self.clock(),check["check_id"]))
        self.rotate_source(check["source_id"],r["run_id"])
        return {"check_id":check["check_id"],"state":"failed","category":category,"reason_code":code}

    def gap(self,check_id,code,ref):
        self.db.execute("INSERT INTO check_gaps VALUES(?,?,?,?,0) ON CONFLICT(check_id,code,reference) DO NOTHING",(uid("G"),check_id,text(code),text(ref)))

    def ensure_resource(self,source,remote,name):
        old=self.l.one("SELECT * FROM resources WHERE source_namespace=? AND remote_resource_id=?",(source["namespace"],text(remote)),False)
        if old:return old["resource_id"]
        ref=uid("R")
        self.db.execute("INSERT INTO resources(resource_id,source_namespace,remote_resource_id,display_name,recorded_at) VALUES(?,?,?,?,?)",(ref,source["namespace"],remote,text(name),self.clock()))
        self.db.execute("INSERT INTO resource_sources VALUES(?,?)",(ref,source["source_id"]))
        return ref

    def verify_identity(self,settings,identity):
        if not isinstance(identity,dict):raise Rejected("source_identity_required")
        keys=("folder_id",) if settings["kind"]=="google_drive_folder" else ("mailbox",) if settings["kind"]=="polito_mail" else ("course_code","academic_year","teaching_assignment_id")
        if any(identity.get(k)!=settings.get(k) for k in keys):raise Rejected("source_identity_mismatch")
        if not isinstance(identity.get("evidence"),str) or not identity["evidence"].strip():raise Rejected("source_identity_evidence_required")

    def import_inventory(self,r,receipt_id):
        check,a,action=self.collection_attempt(r)
        settings=self.source_settings(check["source_id"],r["run_id"])
        p=self.l.paths.input(text(r.get("manifest_path")))
        if p.stat().st_size>16*1024**2:raise Rejected("manifest_size_limit")
        raw=p.read_bytes()
        if sha(raw)!=r.get("manifest_sha256"):raise Rejected("manifest_sha256_mismatch")
        m=parse(raw)
        required={"check_id","source_id","configuration_revision","collection_attempt_id","collector_version","identity","batches","gaps"}
        if not isinstance(m,dict) or set(m)!=required:raise Rejected("invalid_manifest_fields")
        if any(m[k]!=v for k,v in {"check_id":check["check_id"],"source_id":check["source_id"],"configuration_revision":check["scope_revision"],"collection_attempt_id":a["collection_attempt_id"]}.items()):raise Rejected("manifest_identity_mismatch")
        self.verify_identity(settings,m["identity"])
        text(m["collector_version"])
        if not isinstance(m["batches"],list) or len(m["batches"])>50 or not isinstance(m["gaps"],list):raise Rejected("invalid_manifest_batches")
        source=self.l.one("SELECT * FROM sources WHERE source_id=?",(check["source_id"],))
        mf=self.l.artifact("data/collection/manifests/"+sha(raw)+".json",raw,"scan_manifest")
        admitted=[]
        for b in m["batches"]:
            admitted.extend(self.admit_batch(check,a,source,settings,b,mf))
        for g in m["gaps"]:
            if not isinstance(g,dict) or set(g)!={"code","reference"}:raise Rejected("invalid_gap")
            self.gap(check["check_id"],g["code"],g["reference"])
        self.end_collection(r,a,action,"completed")
        self.db.execute("UPDATE source_checks SET manifest_ref=?,observed_until=? WHERE check_id=?",(mf,self.clock(),check["check_id"]))
        summary=self.reconcile_check(check["check_id"],new_listing=True)
        # First accepted observation set is frozen, even when initially partial.
        if not self.l.one("SELECT 1 FROM baselines WHERE source_id=?",(source["source_id"],),False):
            observed=[dict(x) for x in self.db.execute("SELECT resource_id,signal_sha256,observed_at FROM remote_observations WHERE check_id=? AND kind='announcement' ORDER BY resource_id",(check["check_id"],))]
            frozen=encoded({"source_id":source["source_id"],"check_id":check["check_id"],"observations":observed,"gaps":summary["gaps"]})
            bf=self.l.artifact("data/collection/baselines/"+sha(frozen)+".json",frozen,"announcement_baseline")
            self.db.execute("INSERT INTO baselines VALUES(?,?,?,?,?,?)",(uid("BL"),source["source_id"],check["check_id"],bf,"complete" if summary["scan_state"]=="complete" else "partial",self.clock()))
        self.rotate_source(source["source_id"],r["run_id"])
        return {"check_id":check["check_id"],"admitted_resources":admitted,**summary,"admission_state":"accepted" if summary["scan_state"]=="complete" else "partial"}

    def admit_batch(self,check,a,source,settings,b,mf):
        fields={"container_id","parent_id","cursor","next_cursor","observed_at","terminal_evidence","entries","revision"}
        if not isinstance(b,dict) or set(b)!=fields:raise Rejected("invalid_batch_fields")
        container=text(b["container_id"]);cursor=b["cursor"]
        if b['parent_id'] is not None:text(b['parent_id'])
        if b['terminal_evidence'] is not None and not isinstance(b['terminal_evidence'],str):raise Rejected('invalid_terminal_evidence_type')
        if not isinstance(cursor,str) or (b["next_cursor"] is not None and not isinstance(b["next_cursor"],str)):raise Rejected("invalid_cursor")
        timestamp(b["observed_at"])
        if timestamp(b["observed_at"])<timestamp(check["observed_from"]) or timestamp(b["observed_at"])>timestamp(self.clock()):raise Rejected("batch_observation_outside_check")
        revision=integer(b["revision"])
        if revision>2:raise Rejected("recheck_limit")
        if not isinstance(b["entries"],list):raise Rejected("invalid_entries")
        old=self.l.one("SELECT artifact_ref FROM collection_batches WHERE check_id=? AND container_id=? AND cursor=? AND revision=?",(check["check_id"],container,cursor,revision),False)
        batchraw=encoded(b)
        br=self.l.artifact("data/collection/batches/"+sha(batchraw)+".json",batchraw,"collection_batch")
        if old:
            if old[0]!=br:raise Rejected("batch_revision_conflict")
            return []
        batch=uid("B")
        self.db.execute("INSERT INTO collection_batches VALUES(?,?,?,?,?,?,?,?,?,?)",(batch,check["check_id"],a["collection_attempt_id"],container,cursor,b["next_cursor"],b["observed_at"],b["terminal_evidence"],br,revision))
        seen=set();admitted=[]
        for e in b["entries"]:
            if not isinstance(e,dict) or set(e)!={"remote_id","name","kind","parent_id","metadata"}:raise Rejected("invalid_entry_fields")
            remote=text(e["remote_id"]);name=text(e["name"]);kind=e["kind"]
            if kind not in ("file","folder","shortcut","announcement") or e["parent_id"]!=container:raise Rejected("entry_parent_or_kind_mismatch")
            if remote in seen:
                self.gap(check["check_id"],"duplicate_resource_in_batch",remote);continue
            seen.add(remote)
            metadata=e["metadata"]
            if not isinstance(metadata,dict) or set(metadata)-{"size","created","mime_type","head","md5","modified_time","source_revision","target_id","target_kind","body","published_raw","withdrawal_evidence"}:raise Rejected("unexpected_remote_control_fields")
            if metadata.get('size') is not None:integer(metadata['size'])
            for key in ('mime_type','created','modified_time','source_revision','target_id','target_kind','published_raw'):
                if key in metadata and metadata[key] is not None and not isinstance(metadata[key],str):raise Rejected('invalid_remote_metadata_type')
            resource=self.ensure_resource(source,remote,name)
            previous=self.l.one("SELECT * FROM remote_observations WHERE resource_id=? ORDER BY observed_at DESC LIMIT 1",(resource,),False)
            stable=dict(metadata)
            if isinstance(stable.get("head"),dict):stable["head"]={k:v for k,v in stable["head"].items() if k!="observed_at"}
            signal=sha(encoded(stable))
            self.db.execute("INSERT INTO remote_observations VALUES(?,?,?,?,?,?,?,?,?,?)",(uid("RO"),check["check_id"],resource,batch,kind,container,name,signal,encoded(metadata).decode(),b["observed_at"]))
            self.db.execute("INSERT INTO visibility_observations VALUES(?,?,?,?,?,?,?)",(uid("VO"),source["source_id"],resource,check["check_id"],"present",br,b["observed_at"]))
            withdrawal=metadata.get("withdrawal_evidence")
            if withdrawal is not None:
                if not isinstance(withdrawal,dict) or set(withdrawal)!={"statement","source_ref","basis"} or withdrawal["basis"] not in ("teacher_explicit","user_confirmed"):
                    raise Rejected("explicit_withdrawal_evidence_required")
                text(withdrawal["statement"]);text(withdrawal["source_ref"])
                self.db.execute("INSERT INTO visibility_observations VALUES(?,?,?,?,?,?,?)",(uid("VO"),source["source_id"],resource,check["check_id"],"explicitly_withdrawn",br,b["observed_at"]))
            if kind=="file" and current_decisions(self.db,source["source_id"]).get(remote,{}).get("decision")=="block":
                # A single file blocked by the user (e.g. a list of classmates' names): listed, never downloaded, not counted as missing.
                self.db.execute("INSERT INTO visibility_observations VALUES(?,?,?,?,?,?,?)",(uid("VO"),source["source_id"],resource,check["check_id"],"out_of_scope",br,b["observed_at"]))
            elif kind=="file":self.plan_verification(check,source,settings,resource,remote,name,metadata,previous)
            elif kind=="announcement":
                body=text(metadata.get("body"));data=encoded({"remote_id":remote,"body":body,"published_raw":metadata.get("published_raw")})
                arf=self.l.artifact("data/collection/announcements/"+sha(data)+".json",data,"announcement")
                self.db.execute("INSERT INTO announcement_revisions VALUES(?,?,?,?,?,?) ON CONFLICT(resource_id,body_sha256) DO NOTHING",(uid("AR"),resource,sha(body.encode("utf-8")),arf,metadata.get("published_raw"),self.clock()))
            if previous and previous["parent_remote_id"]!=container:
                snapshots=self.db.execute("SELECT snapshot_id FROM dependencies WHERE kind='source_path' AND reference=?",(resource,)).fetchall()
                for snap in snapshots:self.db.execute("INSERT INTO invalidations VALUES(?,?,?,?)",(uid("I"),snap[0],"source_membership_or_path_changed",self.clock()))
            admitted.append(resource)
        return admitted

    def plan_verification(self,check,source,settings,resource,remote,name,metadata,previous):
        head=metadata.get("head")
        school=settings["kind"]=="polito_course"
        last=self.l.one("SELECT * FROM freshness WHERE resource_id=?",(resource,),False)
        md5=metadata.get("md5")
        if md5 is not None and (not isinstance(md5,str) or len(md5)!=32 or any(c not in '0123456789abcdef' for c in md5)):raise Rejected("invalid_md5")
        native=(metadata.get("mime_type") or "").startswith("application/vnd.google-apps.")
        if school:
            if not isinstance(head,dict) or not {"status","content_length","last_modified","observed_at"}<=set(head) or set(head)-{"status","content_length","last_modified","observed_at","etag"}:self.gap(check["check_id"],"head_missing",remote);head=None
            else:
                integer(head["status"]);timestamp(head["observed_at"])
                if not timestamp(check["observed_from"])<=timestamp(head["observed_at"])<=timestamp(self.clock()):raise Rejected("old_head_observation")
                if head["content_length"] is not None:integer(head["content_length"])
                if head.get("etag") is not None:text(head["etag"])
                if head["last_modified"] is not None:text(head["last_modified"])
                self.db.execute("UPDATE check_gaps SET resolved=1 WHERE check_id=? AND code IN('head_missing','head_unavailable') AND reference=?",(check["check_id"],remote))
                if head["status"] in (401,403):
                    self.db.execute("INSERT INTO visibility_observations VALUES(?,?,?,?,?,?,?)",(uid("VO"),source["source_id"],resource,check["check_id"],"access_blocked",self.l.one("SELECT identity_ref FROM check_context WHERE check_id=?",(check["check_id"],))[0],head["observed_at"]))
                self.db.execute("UPDATE freshness SET head_observed_at=?,head_evidence=? WHERE resource_id=?",(head["observed_at"],encoded(head).decode(),resource))
            oldmeta=json.loads(previous["metadata"]) if previous else {}
            oldhead=oldmeta.get("head") or {}
            changed=not previous or any((head or {}).get(k)!=oldhead.get(k) for k in ("status","content_length","last_modified","etag")) or any(metadata.get(k)!=oldmeta.get(k) for k in ("size","created"))
            due=not last or timestamp(check["observed_from"])>=timestamp(last["next_due_at"])
            method="weak_reacquire" if changed or due or not head or head["status"]!=200 else "scheduled_not_due"
            revision=sha(encoded({"head":{k:(head or {}).get(k) for k in ("status","content_length","last_modified","etag")},"size":metadata.get("size"),"created":metadata.get("created")}))
        else:
            # Native Google files are re-exported like other Drive files; exports are repeatable, so the SHA-256 shows real edits.
            method="strong_checksum" if md5 and not native else "weak_reacquire"
            revision=md5 if md5 and not native else sha(encoded(metadata))
            if not isinstance(revision,str) or not revision.strip():revision="unknown-native-revision"
        # Not due is a freshness observation (in remote_observations + freshness),
        # not unfinished work with its own task/retry pool.
        if method=="scheduled_not_due":return
        existing=self.l.one("SELECT v.*,c.observed_revision FROM verification_obligations v JOIN obligation_context c ON c.obligation_id=v.obligation_id WHERE v.check_id=? AND v.resource_id=?",(check["check_id"],resource),False)
        if existing:
            if existing["observed_revision"]!=revision:
                self.gap(check["check_id"],"listing_changed_during_check",remote)
                self.db.execute("UPDATE verification_obligations SET state='pending',required_revision=?,evidence_ref=NULL WHERE obligation_id=?",(revision,existing["obligation_id"]))
                self.db.execute("UPDATE obligation_context SET observed_revision=?,metadata=?,method=?,satisfaction_basis=NULL WHERE obligation_id=?",(revision,encoded(metadata).decode(),method,existing["obligation_id"]))
                self.db.execute("UPDATE tasks SET state=CASE WHEN state IN('completed','waiting') THEN 'pending' ELSE state END WHERE task_id=?",(existing["task_id"],))
            return
        mapping=self.l.one("SELECT t.* FROM verification_tasks v JOIN tasks t ON t.task_id=v.task_id WHERE v.resource_id=?",(resource,),False)
        if mapping and mapping["state"]!="completed":
            task=mapping["task_id"]
            if mapping["state"]=="waiting" and method not in ("scheduled_not_due","native_revision"):
                self.db.execute("UPDATE tasks SET state='pending' WHERE task_id=?",(task,))
        else:
            # A completed prior task permits a new obligation cycle; unfinished work never gets a fresh retry pool.
            candidate=uid("D");task=uid("T")
            self.db.execute("INSERT INTO candidates VALUES(?,?,?,?,?,?)",(candidate,source["source_id"],remote,name,uid("verification-cycle-"),check["observed_from"]))
            baseline=self.l.one("SELECT check_id FROM baselines WHERE source_id=?",(source["source_id"],),False)
            group="current" if baseline and baseline[0]!=check["check_id"] else "history"
            self.db.execute("INSERT INTO tasks(task_id,stage,task_key,download_candidate_id,logical_scope,state,queue_group,recorded_at) VALUES(?,'download',?,?,'file',?,?,?)",(task,"verification:"+candidate,candidate,"waiting" if method=="native_revision" else "pending",group,self.clock()))
            self.db.execute("INSERT INTO verification_tasks VALUES(?,?) ON CONFLICT(resource_id) DO UPDATE SET task_id=excluded.task_id",(resource,task))
        obligation=uid("OB")
        self.db.execute("INSERT INTO verification_obligations VALUES(?,?,?,?,?,?,NULL,?)",(obligation,check["check_id"],resource,task,revision,check["observed_from"],"blocked" if method in ("scheduled_not_due","native_revision") else "pending"))
        self.db.execute("INSERT INTO obligation_context VALUES(?,?,?,?,NULL)",(obligation,method,revision,encoded(metadata).decode()))
        if method=="strong_checksum" and last:
            v=self.l.one("SELECT v.*,a.sha256 FROM resources r JOIN resource_versions v ON v.version_id=r.latest_saved_version_id JOIN artifacts a ON a.artifact_id=v.original_ref WHERE r.resource_id=?",(resource,),False)
            if v:
                import hashlib
                if hashlib.md5(self.l.verify_artifact(v["original_ref"]),usedforsecurity=False).hexdigest()==md5:
                    evidence=self.l.one("SELECT observation_id FROM content_observations WHERE version_id=? ORDER BY acquired_at DESC LIMIT 1",(v["version_id"],),False)
                    if evidence:
                        self.db.execute("UPDATE verification_obligations SET state='satisfied',evidence_ref=? WHERE obligation_id=?",(evidence[0],obligation))
                        self.db.execute("UPDATE obligation_context SET satisfaction_basis='current_check_strong_checksum_matches_verified_bytes' WHERE obligation_id=?",(obligation,))
                        if not self.l.one("SELECT 1 FROM verification_obligations WHERE task_id=? AND state!='satisfied'",(task,),False):
                            self.db.execute("UPDATE tasks SET state='completed' WHERE task_id=?",(task,))

    def reconcile_check(self,check_id,new_listing=False):
        check=self.l.one("SELECT * FROM source_checks WHERE check_id=?",(check_id,))
        ctx=self.l.one("SELECT * FROM check_context WHERE check_id=?",(check_id,))
        roots=json.loads(ctx["required_roots"])
        batches=self.db.execute("SELECT * FROM collection_batches WHERE check_id=? ORDER BY revision",(check_id,)).fetchall()
        latest={}
        for b in batches:latest[(b["container_id"],b["cursor"])]=b
        # Build only the latest complete cursor chains. A newer root page does
        # not inherit yesterday's/earlier-revision continuation pages.
        chains={};broken=set()
        for container in {b["container_id"] for b in batches}:
            first=latest.get((container,""));chain=[];cursor="";seen=set()
            if not first:broken.add(container);continue
            while True:
                current=latest.get((container,cursor))
                if not current or current["revision"]!=first["revision"] or cursor in seen:
                    broken.add(container);break
                chain.append(current);seen.add(cursor)
                if current["next_cursor"] is None:break
                cursor=current["next_cursor"]
            chains[container]=chain
        all_entries=self.db.execute("SELECT o.*,r.remote_resource_id,b.revision FROM remote_observations o JOIN resources r ON r.resource_id=o.resource_id JOIN collection_batches b ON b.batch_id=o.batch_id WHERE o.check_id=? ORDER BY b.revision,o.observed_at",(check_id,)).fetchall()
        active_batch_ids={b["batch_id"] for chain in chains.values() for b in chain}
        entries=[e for e in all_entries if e["batch_id"] in active_batch_ids]
        folders={e["remote_resource_id"] for e in entries if e["kind"]=="folder"}
        required=set(roots)
        source=self.l.one("SELECT * FROM sources WHERE source_id=?",(check["source_id"],))
        excluded=set()
        self.db.execute("UPDATE check_gaps SET resolved=1 WHERE check_id=? AND code IN('unlinked_container','excluded_subtree_ambiguous','shortcut_scope_unverified')",(check_id,))
        if source["kind"]=="google_drive_folder":
            root_entries=[e for e in entries if e["parent_remote_id"]==roots[0]]
            for name,must_exist in blocked_folders(self.db,source["source_id"]).items():
                candidates={e["remote_resource_id"] for e in root_entries if e["display_name"]==name and e["kind"]=="folder"}
                known={x[0] for x in self.db.execute("SELECT remote_folder_id FROM scope_resolutions WHERE source_id=? AND relative_path=?",(source["source_id"],name))}
                if len(candidates)==1:
                    known|=candidates
                    folder=next(iter(candidates));mf=check["manifest_ref"]
                    self.db.execute("INSERT INTO scope_resolutions VALUES(?,?,?,?,?,?,?) ON CONFLICT(source_id,relative_path,remote_folder_id) DO NOTHING",(uid("SR"),source["source_id"],name,folder,check_id,mf,self.clock()))
                elif not known and must_exist:self.gap(check_id,"excluded_subtree_ambiguous",name)
                if len(candidates)>1:self.gap(check_id,"excluded_subtree_ambiguous",name)
                excluded|=known
            # Every folder ID once resolved as blocked stays excluded, even if its name was later dropped from the setting:
            # the collector skips it by ID (drive_runtime.folder_context), so it must not count as a missing listing here.
            excluded|=builtin_blocked_ids(self.db,source["source_id"])
            excluded|={f for f,d in current_decisions(self.db,source["source_id"]).items() if d["decision"]=="block"}
            # Guards a listing when it is accepted. Older listings, made before a folder was blocked (e.g. Studio C until
            # 2026-10-20), are history: re-checking them after a download must not reject them retroactively.
            if new_listing and (any(e["parent_remote_id"] in excluded for e in entries) or any(b["container_id"] in excluded for b in batches)):raise Rejected("excluded_subtree_was_traversed")
            for e in entries:
                if e["remote_resource_id"] in excluded and not self.l.one("SELECT 1 FROM visibility_observations WHERE resource_id=? AND check_id=? AND state='out_of_scope'",(e["resource_id"],check_id),False):
                    self.db.execute("INSERT INTO visibility_observations VALUES(?,?,?,?,?,?,?)",(uid("VO"),source["source_id"],e["resource_id"],check_id,"out_of_scope",check["manifest_ref"],e["observed_at"]))
        # Held folders (R8) are listed but deliberately not opened: they stay an open gap, not a missing listing.
        held={r[0] for r in self.db.execute("SELECT reference FROM check_gaps WHERE check_id=? AND code='folder_held'",(check_id,))}
        # Reachability is proved from roots, never inferred from an arbitrary orphan batch.
        while True:
            children={e["remote_resource_id"] for e in entries if e["kind"]=="folder" and e["parent_remote_id"] in required and e["remote_resource_id"] not in excluded and e["remote_resource_id"] not in held}
            expanded=required|children
            if expanded==required:break
            required=expanded
        for b in [x for chain in chains.values() for x in chain]:
            body=json.loads(self.l.verify_artifact(b["artifact_ref"]))
            if b["container_id"] in roots:
                if body["parent_id"] is not None:raise Rejected("root_parent_mismatch")
            elif not any(e["kind"]=="folder" and e["remote_resource_id"]==b["container_id"] and e["parent_remote_id"]==body["parent_id"] for e in entries):
                self.gap(check_id,"unlinked_container",b["container_id"])
        pending=[]
        for container in required:
            cursor="";visited=set()
            while True:
                b=next((x for x in chains.get(container,[]) if x["cursor"]==cursor),None)
                if not b:pending.append(container+":"+cursor);break
                if cursor in visited:pending.append(container+":cursor_cycle");break
                visited.add(cursor)
                if b["next_cursor"] is None:
                    if not b["terminal_evidence"]:pending.append(container+":missing_end_evidence")
                    break
                cursor=b["next_cursor"]
        for container in chains:
            if container not in required and container not in excluded:self.gap(check_id,"unlinked_container",container)
        # Shortcut target loops and out-of-scope targets are recorded without following them.
        for e in entries:
            if e["kind"]=="shortcut":
                meta=json.loads(e["metadata"]);target=meta.get("target_id")
                if target not in required|excluded:self.gap(check_id,"shortcut_scope_unverified",e["remote_resource_id"])
        for container,chain in chains.items():
            if container in required and container not in broken and chain and chain[-1]["terminal_evidence"]:
                self.db.execute("UPDATE check_gaps SET resolved=1 WHERE check_id=? AND reference=? AND code IN('batch_limit','http_403','network_unavailable','unsupported_drive_entry','public_drive_listing_unrecognized')",(check_id,container))
        if not pending:
            self.db.execute("UPDATE check_gaps SET resolved=1 WHERE check_id=? AND code='temporary'",(check_id,))
            # Authentication/capability/resource recovery needs an explicit
            # reviewed resume AND fresh coverage after that review. Old complete
            # pages or an empty success manifest cannot clear the blocker.
            for event in self.db.execute('SELECT evidence FROM ownership_history WHERE recorded_at>=? ORDER BY recorded_at DESC,event_id',(check['observed_from'],)):
                try:review=json.loads(event[0])
                except ValueError:continue
                if not isinstance(review,dict) or review.get('kind')!='source_resume' or review.get('source_id')!=source['source_id']:continue
                through=review['through_attempt_seq']
                failed=self.db.execute("SELECT coalesce(max(attempt_seq),0) FROM collection_attempts WHERE check_id=? AND state='failed'",(check_id,)).fetchone()[0]
                active=[b for container in required for b in chains.get(container,[])]
                fresh=all(self.l.one('SELECT attempt_seq FROM collection_attempts WHERE collection_attempt_id=?',(b['collection_attempt_id'],))[0]>through for b in active)
                if failed<=through and active and fresh:
                    self.db.execute("UPDATE check_gaps SET resolved=1 WHERE check_id=? AND code IN('authentication','capability','resource')",(check_id,))
                    break
        # A stable second observation can resolve an earlier concurrent-listing change.
        for remote in {e["remote_resource_id"] for e in entries}:
            history=[e for e in all_entries if e["remote_resource_id"]==remote]
            if len(history)>=2 and history[-1]["signal_sha256"]==history[-2]["signal_sha256"] and history[-1]["revision"]>history[-2]["revision"]:
                self.db.execute("UPDATE check_gaps SET resolved=1 WHERE check_id=? AND code='listing_changed_during_check' AND reference=?",(check_id,remote))
        gaps=[dict(x) for x in self.db.execute("SELECT code,reference FROM check_gaps WHERE check_id=? AND resolved=0",(check_id,))]
        enumeration_gaps=[g for g in gaps if g["code"] not in ("head_missing","head_unavailable","files_held")]
        complete=not pending and not enumeration_gaps and ctx["scope_mode"]=="full"
        state="complete" if complete else "incomplete"
        obligations=self.db.execute("SELECT state FROM verification_obligations WHERE check_id=?",(check_id,)).fetchall()
        not_due=source["kind"]=="polito_course" and len({e["resource_id"] for e in entries if e["kind"]=="file"})>len(obligations)
        verification="complete" if complete and not gaps and not not_due and all(x[0]=="satisfied" for x in obligations) else "partial"
        self.db.execute("UPDATE source_checks SET scan_state=?,change_verification=? WHERE check_id=?",(state,verification,check_id))
        self.db.execute("UPDATE source_cursors SET pending=?,last_batch_at=?,status=? WHERE source_id=?",(encoded(pending).decode(),self.clock(),state,source["source_id"]))
        if complete:
            self.db.execute("UPDATE source_cursors SET last_complete_check_id=? WHERE source_id=?",(check_id,source["source_id"]))
            current={e["resource_id"] for e in entries}
            # Old checks are reconciled again after later downloads; a file first seen after this check
            # started was simply not there yet and must not be marked as missing by it.
            for row in self.db.execute("SELECT s.resource_id FROM resource_sources s JOIN resources r ON r.resource_id=s.resource_id WHERE s.source_id=? AND r.recorded_at<=?",(source["source_id"],check["observed_from"])).fetchall():
                if row[0] not in current:self.db.execute("INSERT INTO visibility_observations VALUES(?,?,?,?,?,?,?)",(uid("VO"),source["source_id"],row[0],check_id,"not_observed",check["manifest_ref"],self.clock()))
        changes=0
        for e in entries:
            if e["kind"] in ("folder","shortcut"):continue
            old=self.l.one("SELECT signal_sha256 FROM remote_observations WHERE resource_id=? AND check_id!=? AND observed_at<=? ORDER BY observed_at DESC LIMIT 1",(e["resource_id"],check_id,check["observed_from"]),False)
            if not old or old[0]!=e["signal_sha256"]:changes+=1
        content_changes=0
        for v in self.db.execute("SELECT v.resource_id,c.version_id,c.acquired_at FROM verification_obligations v JOIN content_observations c ON c.observation_id=v.evidence_ref WHERE v.check_id=? AND v.state='satisfied'",(check_id,)):
            prior=self.l.one("SELECT version_id FROM content_observations WHERE resource_id=? AND acquired_at<? ORDER BY acquired_at DESC LIMIT 1",(v["resource_id"],check["observed_from"]),False)
            if prior and prior[0]!=v["version_id"]:content_changes+=1
        return {"scan_state":state,"change_verification":verification,"pending_containers":sorted(pending),"gaps":gaps,"discovered_or_changed":changes,"content_changes":content_changes,"zero_update_supported":complete and verification=="complete" and changes==0 and content_changes==0}

    def rotate_source(self,source_id,run_id):
        sources=self.runnable_sources(run_id)
        state=self.l.one("SELECT * FROM scheduler_state")
        turn=self.db.execute("SELECT coalesce(max(turn),0) FROM source_rotation WHERE run_id=?",(run_id,)).fetchone()[0]
        previous_count=self.db.execute("SELECT count(*) FROM source_rotation WHERE run_id=? AND turn=?",(run_id,turn)).fetchone()[0]
        if sources and previous_count>=len(sources) and not state["business_due"]:turn+=1
        already=self.l.one("SELECT 1 FROM source_rotation WHERE run_id=? AND source_id=? AND turn=?",(run_id,source_id,turn),False)
        if already:return
        self.db.execute("INSERT INTO source_rotation VALUES(?,?,?)",(run_id,source_id,turn))
        count=self.db.execute("SELECT count(*) FROM source_rotation WHERE run_id=? AND turn=?",(run_id,turn)).fetchone()[0]
        due=bool(sources) and count>=len(sources)
        self.db.execute("UPDATE scheduler_state SET source_cursor=?,scheduler_phase=?,business_due=?",((state["source_cursor"]+1)%max(1,len(sources)),"business" if due else "sources",int(due)))

    def capture_attempt_input(self,attempt_id,task_id):
        if not self.l.one("SELECT 1 FROM verification_tasks WHERE task_id=?",(task_id,),False):return
        rows=self.db.execute("SELECT v.obligation_id,c.observed_revision FROM verification_obligations v JOIN obligation_context c ON c.obligation_id=v.obligation_id WHERE task_id=? AND v.state!='satisfied' ORDER BY v.observed_from DESC,v.obligation_id",(task_id,)).fetchall()
        if rows:self.db.execute("INSERT INTO attempt_inputs VALUES(?,?,?)",(attempt_id,rows[0][1],encoded([x[0] for x in rows]).decode()))

    def admit_download_evidence(self,a,task,version,resource,acquired,data):
        captured=self.l.one("SELECT * FROM attempt_inputs WHERE attempt_id=?",(a["attempt_id"],),False)
        if not captured:return False
        import hashlib
        md5=hashlib.md5(data,usedforsecurity=False).hexdigest()
        obs=self.l.one("SELECT observation_id FROM content_observations WHERE attempt_id=? AND version_id=?",(a["attempt_id"],version))[0]
        for row in self.db.execute("SELECT v.*,c.method,c.metadata,c.observed_revision FROM verification_obligations v JOIN obligation_context c ON c.obligation_id=v.obligation_id WHERE v.task_id=? AND v.state!='satisfied'",(task["task_id"],)).fetchall():
            if row["obligation_id"] not in json.loads(captured["obligations"]):continue
            if acquired<row["observed_from"] or captured["source_revision"]!=row["observed_revision"]:continue
            metadata=json.loads(row["metadata"])
            if row["method"] in ("scheduled_not_due","native_revision"):continue
            if row["method"]=="strong_checksum" and md5!=metadata["md5"]:raise Rejected("remote_md5_mismatch")
            self.db.execute("UPDATE verification_obligations SET state='satisfied',evidence_ref=? WHERE obligation_id=?",(obs,row["obligation_id"]))
            self.db.execute("UPDATE obligation_context SET satisfaction_basis='actual_acquisition_matches_captured_check_requirements' WHERE obligation_id=?",(row["obligation_id"],))
        checks=self.db.execute("SELECT DISTINCT check_id FROM verification_obligations WHERE task_id=?",(task["task_id"],)).fetchall()
        for c in checks:self.reconcile_check(c[0])
        pending=self.l.one("SELECT 1 FROM verification_obligations WHERE task_id=? AND state!='satisfied'",(task["task_id"],),False)
        return pending is not None
