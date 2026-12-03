"""Read-only reuse of the two historic PDFs, into a new private local ledger."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync.common import Paths, sha, uid, encoded, parse
from coursesync.cli import local_import
from coursesync.ledger import Ledger, restore
from coursesync.guard import Session


def main():
    samples = ROOT / "validation" / "2026-10-17"
    before = {str(p.relative_to(samples)):sha(p.read_bytes()) for p in samples.rglob("*") if p.is_file()}
    root = ROOT / "data" / "smoke" / uid("M1")
    root.mkdir(parents=True)
    paths = Paths(root)
    cfgraw = (ROOT / "config/sources.local.json").read_bytes()
    cfg = parse(cfgraw)
    paths.immutable("config/sources.local.json", cfgraw)
    school = next(s["source_id"] for s in cfg["sources"] if s["course_id"]=="geomatics")
    drive = next(s["source_id"] for s in cfg["sources"] if s["kind"]=="google_drive_folder")
    drive_remote = parse((samples/"drive/sample_validation.json").read_bytes())["file_id"]
    rows = []
    for relative, source, remote, expected in [
        ("school/FINAL TIMETABLE.pdf",school,"34192953","0885c94e58bd7839ff81cc7f3ad8ad221f864079dc1cebd6ec1c7d7bbf66a121"),
        ("drive/Graphical rules.pdf",drive,drive_remote,"d170c7b91359d654794621398aca79496d4d494cfeb75e56c388556c2e6ea420"),
    ]:
        p = samples / relative
        assert sha(p.read_bytes()) == expected
        first = local_import(root,"config/sources.local.json",source,remote,str(p),external=True)
        assert first["import"]["admission_state"] == "accepted", first
        repeated = local_import(root,"config/sources.local.json",source,remote,str(p),external=True)
        assert repeated["import"]["reused"] is True, repeated
        rows.append({"sample":relative,"size":p.stat().st_size,"sha256":expected,"first_import":first,"repeat_import":repeated})
    with Session(root) as s:
        backup = s.call({"command":"backup","path":"data/backups/smoke"})
    restored = restore(root,"data/backups/smoke","data/restored")
    ledger = Ledger(root)
    summary = ledger.query()
    assert summary["resources"]==2 and summary["resource_versions"]==2 and summary["attempts"]==2
    assert summary["reading_records"]==0
    for row in ledger.db.execute("SELECT artifact_id FROM artifacts"):ledger.verify_artifact(row[0])
    ledger.close()
    after = {str(p.relative_to(samples)):sha(p.read_bytes()) for p in samples.rglob("*") if p.is_file()}
    assert before == after, "Historic originals or records changed"
    evidence = {"scope":"M1 file import only; no new reading, remote access, reports or scheduling", "root":str(root), "samples":rows,"summary":summary,"backup":backup,"restore":restored,"historical_files_unchanged":len(before)}
    paths.immutable("data/smoke_result.json",encoded(evidence))
    print(json.dumps({"root":str(root),"resources":2,"versions":2,"attempts":2,"historical_files_unchanged":len(before),"evidence":str(root/"data/smoke_result.json")},ensure_ascii=False))


if __name__ == "__main__":main()
