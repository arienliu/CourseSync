"""One-shot scheduled-executor probe; no collection ledger or scheduler changes."""
import sys
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync.common import Paths, encoded, now, uid, Rejected
from coursesync.school import SchoolBrowser, settings_for


def main():
    root = ROOT / "data/m2-live/Lcd732c6736254172899b9ed576437493"
    source = "polito_geomatics_2026_27"
    settings = settings_for(root, "config/sources.local.json", source)
    result = {"probe": "scheduled-executor-school-chrome", "started_at": now(),
              "channel": "chrome", "headless": True, "playwright": version("playwright"),
              "source_id": source, "changes_scheduler_or_ledger": False}
    try:
        with SchoolBrowser(root) as browser:
            browser._goto(settings["course_entry_url"])
            browser.identity(settings)
            import json
            result["root_entry_count"] = len(json.loads(browser.listing(settings)))
        result["ok"] = True
    except Rejected as error:
        result.update(ok=False, reason_code=error.code)
    result["ended_at"] = now()
    path = Paths(ROOT).immutable("data/m2-validation/scheduled-chrome/" + uid("P") + ".json", encoded(result))
    print(encoded({**result, "evidence_path": str(path)}).decode(), flush=True)
    if not result["ok"]: sys.exit(2)


if __name__ == "__main__": main()
