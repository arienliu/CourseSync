import json
import sqlite3
from pathlib import Path
from .common import Paths, Rejected, now, uid, sha, encoded, parse, text, integer, blocked_rules

SCHEMA_VERSION = 4
MIGRATIONS = ("002_collection.sql", "003_purges.sql", "004_folder_decisions.sql")


class Ledger:
    def __init__(self, root, initialize=False, legacy_read=False):
        self.paths = Paths(root)
        self.path = self.paths.inside("data/state.sqlite3")
        exists = self.path.exists()
        if not exists and not initialize:
            raise Rejected("ledger_not_initialized")
        if not exists:
            # Collected files without their database (deleted, moved, quarantined by an antivirus): a fresh empty
            # ledger would download everything again as new and cut the history off. Restore it instead (review
            # 2026-12-05; `restore` from a backup, GETTING_STARTED §11).
            originals = self.paths.inside("data/originals")
            if originals.is_dir() and any(originals.iterdir()):
                raise Rejected("ledger_missing_with_existing_data")
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, isolation_level=None, timeout=2)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        if self.db.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            self.close()
            raise Rejected("foreign_keys_unavailable")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if exists:
            if version != SCHEMA_VERSION and not (legacy_read and version in (1, 2, 3)):
                self.close()
                raise Rejected("incompatible_schema", str(version))
            meta = self.db.execute("SELECT version FROM schema_meta").fetchall()
            if len(meta) != 1 or meta[0][0] != version:
                self.close()
                raise Rejected("schema_metadata_mismatch")
        else:
            schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            migrations = "\n".join((Path(__file__).parent / "migrations" / name).read_text(encoding="utf-8") for name in MIGRATIONS)
            try:
                self.db.executescript("BEGIN IMMEDIATE;\n" + schema + "\n" + migrations)
                self.db.execute("INSERT INTO schema_meta VALUES(?,?)", (SCHEMA_VERSION, now()))
                self.db.commit()
            except BaseException:
                self.db.rollback()
                self.close()
                raise
        self.db.execute("PRAGMA busy_timeout=2000")
        self.version = self.db.execute("PRAGMA user_version").fetchone()[0]

    def close(self):
        self.db.close()

    def one(self, sql, args=(), required=True):
        row = self.db.execute(sql, args).fetchone()
        if row is None and required:
            raise Rejected("unknown_reference")
        return row

    def artifact(self, relative, data, kind):
        p = self.paths.immutable(relative, data)
        actual = p.read_bytes()
        if len(actual) != len(data) or sha(actual) != sha(data):
            raise Rejected("published_artifact_verification_failed")
        h = sha(data)
        old = self.one("SELECT * FROM artifacts WHERE path=?", (self.paths.rel(p),), False)
        if old:
            if old["sha256"] != h or old["size"] != len(data):
                raise Rejected("artifact_conflict")
            return old["artifact_id"]
        ref = uid("F")
        self.db.execute("INSERT INTO artifacts VALUES(?,?,?,?,?,?)", (ref, self.paths.rel(p), h, len(data), kind, now()))
        return ref

    def purged_artifacts(self):
        """Originals deleted on purpose (student uploads, R10). Backups and restores skip them."""
        if self.version < 3:
            return set()
        return {r[0] for r in self.db.execute("SELECT artifact_id FROM purges WHERE original_deleted=1")}

    def verify_artifact(self, ref):
        a = self.one("SELECT * FROM artifacts WHERE artifact_id=?", (ref,))
        p = self.paths.input(a["path"])
        data = p.read_bytes()
        if len(data) != a["size"] or sha(data) != a["sha256"]:
            raise Rejected("artifact_damaged")
        return data

    def receipt(self, request_id):
        row = self.one("SELECT body FROM receipts WHERE request_id=?", (request_id,), False)
        return json.loads(row[0]) if row else None

    def query(self, kind="summary", ref=None):
        if kind == "request":
            return self.receipt(text(ref))
        if kind=="check" and self.version>=2:
            row=self.one("SELECT * FROM source_checks WHERE check_id=?",(text(ref),),False)
            if not row:return None
            result=dict(row)
            result["gaps"]=[dict(x) for x in self.db.execute("SELECT code,reference,resolved FROM check_gaps WHERE check_id=?",(ref,))]
            result["obligations"]=[dict(x) for x in self.db.execute("SELECT v.*,c.method,c.satisfaction_basis FROM verification_obligations v JOIN obligation_context c ON c.obligation_id=v.obligation_id WHERE v.check_id=?",(ref,))]
            result["pending_containers"]=json.loads(self.one("SELECT pending FROM source_cursors WHERE check_id=?",(ref,),False)[0]) if self.one("SELECT pending FROM source_cursors WHERE check_id=?",(ref,),False) else None
            return result
        tables = {"run": "runs", "task": "tasks", "attempt": "attempts", "resource": "resources", "reading": "reading_records", "collection_attempt":"collection_attempts"}
        if kind in tables:
            table = tables[kind]
            key = {"run": "run_id", "task": "task_id", "attempt": "attempt_id", "resource": "resource_id", "reading": "reading_id","collection_attempt":"collection_attempt_id"}[kind]
            row = self.one(f"SELECT * FROM {table} WHERE {key}=?", (text(ref),), False)
            return dict(row) if row else None
        if kind != "summary":
            raise Rejected("unknown_query")
        result = {t: self.db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("resources", "resource_versions", "reading_records", "tasks", "attempts", "requests", "receipts", "repair_events")}
        result["schema_version"] = self.version
        owner = self.one("SELECT coordinator_instance_id,owner_generation,guard_pid,guard_started,run_id,normal_closed,last_progress FROM ownership", required=False)
        result["ownership"] = dict(owner) if owner else None
        result["scheduler"] = dict(self.one("SELECT * FROM scheduler_state"))
        result["pending"] = [dict(r) for r in self.db.execute("SELECT task_id,stage,state,blocked_reason FROM tasks WHERE state!='completed'")]
        if self.version>=2:
            result["source_checks"]=[dict(r) for r in self.db.execute("SELECT check_id,source_id,scan_state,change_verification FROM source_checks ORDER BY observed_from")]
            result["collection_attempts"]=self.db.execute("SELECT count(*) FROM collection_attempts").fetchone()[0]
        if self.version>=3:
            result["purges"]=self.db.execute("SELECT count(*) FROM purges").fetchone()[0]
        return result

    def import_config(self, relative):
        raw = self.paths.input(relative).read_bytes()
        cfg = parse(raw)
        self.check_config_shape(cfg)
        for c in cfg["courses"]:
            text(c["course_id"]); text(c["course_name"])
            old = self.one("SELECT * FROM courses WHERE course_id=?", (c["course_id"],), False)
            if not old:
                self.db.execute("INSERT INTO courses VALUES(?,?,?)", (c["course_id"], c.get("parent_course_id"), c["course_name"]))
            elif old["parent_course_id"] != c.get("parent_course_id") or old["name"] != c["course_name"]:
                raise Rejected("configuration_mapping_change_requires_revision")
        for s in cfg["sources"]:
            # Per configured source namespace preserves cross-course identity; M2 may add verified shared platform relations.
            old = self.one("SELECT * FROM sources WHERE source_id=?", (s["source_id"],), False)
            if not old:
                self.db.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,NULL)", (s["source_id"], s["course_id"], s["source_id"], s["kind"], sha(raw), 0))
            elif old["course_id"] != s["course_id"] or old["kind"] != s["kind"] or old["configuration_revision"] != sha(raw):
                # A deliberate change is accepted with `config-update` (config_update.py).
                raise Rejected("configuration_mapping_change_requires_revision")
        configuration_artifact = self.artifact("data/config/"+sha(raw)+".json",raw,"configuration_snapshot")
        return {"sources_registered": len(cfg["sources"]), "network_enabled": False, "configuration_snapshot_ref":configuration_artifact}

    def check_config_shape(self, cfg):
        """Checks that need no database: version, disabled flags, fixed storage layout, required fields."""
        if type(cfg.get("schema_version")) is not int or cfg["schema_version"] != 2:
            raise Rejected("incompatible_config")
        if cfg.get("runtime", {}).get("schedule_enabled") is not False or cfg.get("output", {}).get("push_enabled") is not False:
            raise Rejected("m1_requires_disabled_configuration")
        for v in cfg.get("paths", {}).values():
            self.paths.inside(text(v))
        # M1 fixes its storage layout; reject custom paths instead of silently ignoring them.
        expected = {"data_directory":"data", "state_database":"data/state.sqlite3", "staging_directory":"data/staging", "originals_directory":"data/originals", "reading_directory":"data/notes", "reports_directory":"data/reports", "extracted_directory":"data/extracted", "exchange_directory":"data/exchange", "indexes_directory":"data/indexes", "logs_directory":"data/logs"}
        if cfg.get("paths") != expected:
            raise Rejected("unsupported_m1_layout")
        for c in cfg["courses"]:
            text(c["course_id"]); text(c["course_name"])
        from .courses import build
        build(cfg["courses"])   # wiki folders and prefixes unique and well-formed (M7, courses.py)
        for s in cfg["sources"]:
            if s.get("enabled") is not False:
                raise Rejected("m1_requires_disabled_configuration")
            if s.get("kind") == "google_drive_folder":
                blocked_rules(s)   # hand-in folders declared (M7 step 2)
            from .retired import retired_on, stopped_on
            retired_on(s)   # a retired course's date is well-formed, and mail is never retired (M10)
            stopped_on(s)   # only mail is stopped, with a well-formed date (D81)
            for key in ("source_id", "kind", "course_id"):
                text(s[key])

    def backup(self, relative):
        """Caller holds project mutex and requires clean idle state."""
        target = self.paths.inside(relative)
        if target.exists():
            raise Rejected("backup_target_exists")
        target.mkdir(parents=True)
        destination = target / "state.sqlite3"
        other = sqlite3.connect(destination)
        try:
            self.db.backup(other)
            # The snapshot was taken under an idle maintenance guard, not a live workflow.
            other.execute("UPDATE ownership SET normal_closed=1")
            other.commit()
            if other.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or other.execute("PRAGMA foreign_key_check").fetchall():
                raise Rejected("backup_integrity")
        finally:
            other.close()
        manifest = []
        purged = self.purged_artifacts()
        for row in self.db.execute("SELECT * FROM artifacts ORDER BY path"):
            if row["artifact_id"] in purged:
                continue
            data = self.verify_artifact(row["artifact_id"])
            storage_name = sha(row["path"].encode("utf-8"))
            self.paths.immutable(self.paths.rel(target / "files" / storage_name), data)
            manifest.append({**{k: row[k] for k in ("path", "sha256", "size")}, "storage_name":storage_name})
        # Request evidence is also immutable and required for exact-byte replay.
        for row in self.db.execute("SELECT request_ref,request_sha256 FROM requests ORDER BY request_ref"):
            p = self.paths.input(row[0]); data = p.read_bytes()
            if sha(data) != row[1]:
                raise Rejected("request_evidence_damaged")
            storage_name = sha(row[0].encode("utf-8"))
            self.paths.immutable(self.paths.rel(target / "files" / storage_name), data)
            manifest.append({"path": row[0], "sha256": row[1], "size": len(data), "storage_name":storage_name})
        body = {"schema_version": self.version, "database_sha256": sha(destination.read_bytes()), "files": manifest, "recorded_at": now()}
        self.paths.immutable(self.paths.rel(target / "manifest.json"), encoded(body))
        self.paths.immutable(self.paths.rel(target / "COMPLETE"), sha(encoded(body)).encode("ascii"))
        return {"backup": self.paths.rel(target), "file_count": len(manifest)}


def restore(root, backup_relative, destination_relative, legacy_read=False):
    paths = Paths(root)
    source = paths.inside(backup_relative)
    raw = paths.input(source / "manifest.json").read_bytes()
    if paths.input(source / "COMPLETE").read_text(encoding="ascii") != sha(raw):
        raise Rejected("incomplete_backup")
    manifest = parse(raw)
    dbdata = paths.input(source / "state.sqlite3").read_bytes()
    if sha(dbdata) != manifest["database_sha256"]:
        raise Rejected("backup_database_damaged")
    # Validate the whole bundle before creating the new restore root.
    payloads = []
    for entry in manifest["files"]:
        p = paths.inside(source / "files" / entry["storage_name"])
        if not p.is_relative_to(source / "files"):
            raise Rejected("unsafe_backup_manifest")
        data = paths.input(p).read_bytes()
        if len(data) != entry["size"] or sha(data) != entry["sha256"]:
            raise Rejected("backup_artifact_damaged")
        payloads.append((entry["path"], data))
    dest = paths.inside(destination_relative)
    if dest.exists():
        raise Rejected("restore_target_exists")
    dest.mkdir(parents=True)
    output = Paths(dest)
    output.immutable("data/state.sqlite3", dbdata)
    for relative, data in payloads:
        output.immutable(relative, data)
    ledger = Ledger(dest, legacy_read=legacy_read)
    try:
        if ledger.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or ledger.db.execute("PRAGMA foreign_key_check").fetchall():
            raise Rejected("restore_integrity")
        purged = ledger.purged_artifacts()
        for row in ledger.db.execute("SELECT artifact_id FROM artifacts"):
            if row[0] not in purged:
                ledger.verify_artifact(row[0])
    finally:
        ledger.close()
    return {"restored_root": str(dest), "file_count": len(payloads)}
