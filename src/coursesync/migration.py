"""Explicit maintenance migration: backup and prove restoration before write."""
import sqlite3
from pathlib import Path
from .common import Paths, Rejected, uid, encoded, now
from .ledger import Ledger, restore, SCHEMA_VERSION
from .guard import Mutex


def migrate(root):
    paths = Paths(root)
    mutex = Mutex(root)
    if not mutex.acquired:
        mutex.close()
        raise Rejected("project_mutex_busy")
    ledger = None
    try:
        ledger = Ledger(root, legacy_read=True)
        if ledger.version == SCHEMA_VERSION:
            return {"schema_version":SCHEMA_VERSION,"changed":False}
        owner = ledger.one("SELECT * FROM ownership", required=False)
        if owner and not owner["normal_closed"]:
            raise Rejected("migration_requires_clean_idle_ledger")
        if ledger.one("SELECT 1 FROM external_actions WHERE state!='ended'", required=False):
            raise Rejected("external_action_may_be_active")
        steps = []
        if ledger.version == 1:
            steps.append(_migrate_1_to_2(paths, ledger, root))
        if ledger.version == 2:
            steps.append(_migrate_db_only(paths, ledger, "003_purges.sql", 2, 3))
        if ledger.version == 3:
            steps.append(_migrate_db_only(paths, ledger, "004_folder_decisions.sql", 3, 4))
        return {"schema_version":ledger.version,"changed":True,"steps":steps,**steps[0],"to":ledger.version}
    finally:
        if ledger:ledger.close()
        mutex.close()


def _apply(ledger, script_name, version):
    script = (Path(__file__).parent/"migrations"/script_name).read_text(encoding="utf-8")
    try:
        ledger.db.executescript("BEGIN IMMEDIATE;\n"+script)
        ledger.db.execute("UPDATE schema_meta SET version=?",(version,))
        if ledger.db.execute("PRAGMA foreign_key_check").fetchall():
            raise Rejected("migration_foreign_key_failure")
        ledger.db.commit()
    except BaseException:
        ledger.db.rollback();raise
    ledger.version = version


def _migrate_1_to_2(paths, ledger, root):
    # Codex's original path: full backup (database + every file) and a proven restore before writing.
    name = "data/backups/" + uid("M")
    backup = ledger.backup(name)
    restored = restore(root,name,"data/migration-check/"+uid("R"),legacy_read=True)
    _apply(ledger, "002_collection.sql", 2)
    paths.immutable("data/migrations/"+uid("M")+".json",encoded({"from":1,"to":2,"backup":backup,"restoration_proof":restored,"recorded_at":now()}))
    return {"from":1,"to":2,"backup":backup,"restoration_proof":restored}


def _migrate_db_only(paths, ledger, script_name, old, new):
    # Adding a table never touches the archived files, so the backup is the database alone
    # (SQLite's own backup method). A full file copy would duplicate ~4 GB (decision D28).
    target = paths.inside("data/backups/" + uid("M"))
    target.mkdir(parents=True)
    copy = sqlite3.connect(target / "state.sqlite3")
    try:
        ledger.db.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or copy.execute("PRAGMA user_version").fetchone()[0] != old:
            raise Rejected("backup_integrity")
    finally:
        copy.close()
    backup = paths.rel(target / "state.sqlite3")
    _apply(ledger, script_name, new)
    paths.immutable("data/migrations/"+uid("M")+".json",encoded({"from":old,"to":new,"database_backup":backup,"recorded_at":now()}))
    return {"from":old,"to":new,"database_backup":backup}
