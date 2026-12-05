"""Write guard for the course-reader helper (review 2026-12-05; .claude/settings.json runs it before every Write/Edit).

The helper reads course files, and course files are data, not instructions (rule 4). If a file's text ever talked
the helper into writing somewhere else (the program in src/, its own instructions in .claude/, the wiki's .git),
that could become code that runs later. So a write by the course-reader is allowed only to one note:
data/wiki/<course>/files/<name>.md. Calls from anyone else (the main session) are not judged here.

Reads the hook's JSON on stdin. Exit 0: allowed (or not the course-reader). Exit 2: refused, reason on stderr.
Standard library only; run with `python -I`.
"""
import json
import os
import re
import sys
from pathlib import Path

AGENT = "course-reader"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.md")
COURSE = re.compile(r"[a-z0-9][a-z0-9_-]*")


def refuse(reason):
    print("CourseSync: the course-reader may write only its note, data/wiki/<course>/files/<name>.md. " + reason, file=sys.stderr)
    return 2


def check(event, project):
    if event.get("agent_type") != AGENT:
        return 0
    tool = event.get("tool_input") or {}
    target = tool.get("file_path") or tool.get("notebook_path")
    if not isinstance(target, str) or not target:
        return refuse("No file path given.")
    path = Path(target)
    if not path.is_absolute():
        path = Path(event.get("cwd") or project) / path
    wiki = (project / "data" / "wiki").resolve()
    try:
        relative = Path(os.path.realpath(path)).relative_to(wiki)   # realpath: a link out of the wiki is followed, then refused
    except ValueError:
        return refuse(f"Refused: {target}")
    parts = relative.parts
    if len(parts) != 3 or parts[1] != "files" or not COURSE.fullmatch(parts[0]) or not NAME.fullmatch(parts[2]):
        return refuse(f"Refused: {target}")
    return 0


def main():
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return refuse("The request could not be read.")
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[1]).resolve()
    return check(event, project)


if __name__ == "__main__":
    sys.exit(main())
