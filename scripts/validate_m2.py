"""Run M1 regression and M2 behavior tests, preserving exact code fingerprints."""
import io
import json
import platform
import sqlite3
import sys
import unittest
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from coursesync.common import Paths,sha,encoded


def main():
    start=datetime.now(timezone.utc);stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.discover(str(ROOT/'tests')))
    files=sorted((ROOT/'src').rglob('*.py'))+sorted((ROOT/'src').rglob('*.sql'))+sorted((ROOT/'tests').glob('test_*.py'))+sorted((ROOT/'scripts').glob('*.py'))+[ROOT/'requirements.txt',ROOT/'pyproject.toml']
    fingerprints={p.relative_to(ROOT).as_posix():sha(p.read_bytes()) for p in files}
    summary={'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),'successful':result.wasSuccessful(),'started_at':start.isoformat(),'ended_at':datetime.now(timezone.utc).isoformat(),'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'code_sha256':fingerprints}
    out='data/m2-validation/'+start.strftime('%Y%m%dT%H%M%S%fZ');paths=Paths(ROOT)
    paths.immutable(out+'/unittest.txt',stream.getvalue().replace('\n','\r\n').encode('utf-8'));paths.immutable(out+'/result.json',encoded(summary))
    print(json.dumps({k:v for k,v in summary.items() if k!='code_sha256'},ensure_ascii=False));print(str(ROOT/out))
    if not result.wasSuccessful():print(stream.getvalue());sys.exit(1)


if __name__=='__main__':main()
