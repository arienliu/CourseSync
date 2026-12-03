"""Compare reader-helper notes with facts written down by hand beforehand (ROADMAP M3 step 5).

Each file validation/known-answers/<name>.json (outside Git: it holds course content) looks like:
{
  "sha256": "<content checksum>", "file": "<where it is>", "written_by": "...", "written_at": "YYYY-MM-DD",
  "facts":   [{"what": "deadline", "page": 1, "all": ["2026-11-03", "23:59"], "any": ["deadline", "due"]}],
  "must_not": ["s123456"]
}
A fact is found when ONE line of the note contains every `all` term, at least one `any` term (if given) and,
if `page` is given, a page reference covering that page. Matching ignores case, repeated spaces and the
kind of dash. `must_not` terms (e.g. a student ID) must appear nowhere. The note must also pass wiki-check.

Usage:  .\\.venv\\Scripts\\python.exe scripts/check_known_answers.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync import courses, wiki  # noqa: E402
from coursesync.ledger import Ledger  # noqa: E402


def normal(text):
    return re.sub(r"\s+", " ", text.replace("–", "-").replace("—", "-").replace("’", "'")).lower()


def pages_on(line):
    found = set()
    for m in wiki.REF.finditer(line):
        a = int(m.group(1)); found.update(range(a, int(m.group(2) or a) + 1))
    return found


def fact_found(fact, lines):
    for line in lines:
        text = normal(line)
        if not all(normal(t) in text for t in fact.get("all", [])):
            continue
        if fact.get("any") and not any(normal(t) in text for t in fact["any"]):
            continue
        wanted = fact.get("page")
        if wanted and not ({wanted} if isinstance(wanted, int) else set(wanted)) & pages_on(line):
            continue   # `page` may be one page or a list of pages where the fact appears
        return line.strip()
    return None


def check(answer, notes, folders=None):
    hits = [p for p in notes if p.name.endswith(f"--{answer['sha256'][:8]}.md")]
    if len(hits) != 1:
        return {"file": answer["file"], "note": None, "found": 0, "facts": len(answer["facts"]), "problems": [f"{len(hits)} notes found"]}
    text = hits[0].read_text(encoding="utf-8")
    lines = text.splitlines()
    problems = []
    folder = hits[0].parent.parent.name
    result = wiki.check_text(text, hits[0].name, folder, {answer["sha256"]: {"pages": wiki.split_note(text)[0].get("pages") and int(wiki.split_note(text)[0]["pages"])}}, folders)
    if not result["complete"]:
        problems.append("note is not complete and valid: " + "; ".join(result["errors"][:3]))
    found = 0
    for fact in answer["facts"]:
        line = fact_found(fact, lines)
        if line: found += 1
        else: problems.append(f"missing: {fact['what']} (p. {fact.get('page', '?')}) — expected {fact['all']}")
    for term in answer.get("must_not", []):
        if normal(term) in normal(text):
            problems.append(f"must not appear but does: {term!r}")
    return {"file": answer["file"], "note": hits[0].relative_to(ROOT).as_posix(), "found": found, "facts": len(answer["facts"]), "problems": problems}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    notes = wiki.note_files(ROOT / "data/wiki")
    ledger = Ledger(ROOT)
    try:
        folders = courses.of(ledger.db).folders   # the registered course table (M7)
    finally:
        ledger.close()
    results = [check(json.loads(p.read_text(encoding="utf-8")), notes, folders) for p in sorted((ROOT / "validation/known-answers").glob("*.json"))]
    for r in results:
        print(f"{r['found']}/{r['facts']}  {r['file']}  ->  {r['note']}")
        for problem in r["problems"]:
            print("      " + problem)
    total = sum(r["facts"] for r in results); found = sum(r["found"] for r in results)
    clean = all(not r["problems"] for r in results)
    print(f"\nTotal: {found}/{total} known facts found in {len(results)} notes; {'all clean' if clean else 'see problems above'}.")
    sys.exit(0 if clean and results else 1)


if __name__ == "__main__":
    main()
