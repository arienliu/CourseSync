"""The course table (M7 step 1, docs/PLAN_ANY_COURSE.md).

Which wiki folder, assignment prefix, title, library label and exam type each course has. It is built from
the `courses` list of the registered configuration (the snapshot that `begin_run` or `config-update`
accepted), not from the file on disk, so an edit counts only after it has been accepted.

Every field except `course_id` and `course_name` is optional:
- the author's seven course entries get today's values (KNOWN), so an existing config works unchanged;
- any other course gets derived values: `wiki` from the course name (`machine-learning`), `prefix` from
  the initials of its words (`ML`), `title` and `label` from the name, and `exam` "unknown".
A bad table (a folder or prefix used twice, a wrong form, an unknown field) is refused with
`course_table_invalid`; nothing is guessed to repair it.

A course that has parts (`parent_course_id` pointing at it) is a shared course, such as Studio C: its
material can belong to a part, which `course_for` finds from the part's `hints` (default: its prefix)
in the folder and file names.
"""
import json
import re
import unicodedata
from pathlib import Path
from .common import Paths, Rejected, sha

FIELDS = ("course_id", "parent_course_id", "course_name", "teaching_unit", "wiki", "prefix", "title", "label", "exam", "hints")
KNOWN = {
    "geomatics": {"wiki": "geomatics", "prefix": "GEO", "title": "Geomatics", "label": "Geomatics", "exam": "Written + report"},
    "building_physics_1": {"wiki": "physics", "prefix": "PHY", "title": "Building Physics 1", "label": "Physics", "exam": "Written"},
    "studio_c_aud": {"wiki": "aud", "prefix": "AUD", "title": "Architectural and Urban Design (Studio C)", "label": "AUD",
                     "exam": "Design work"},
    "studio_c_up": {"wiki": "up", "prefix": "UP", "title": "Urban Planning (Studio C)", "label": "UP", "exam": "Design work"},
    "studio_c_statistics": {"wiki": "statistics", "prefix": "PSM", "title": "Probability and Statistics (Studio C)",
                            "label": "Statistics", "exam": "Project-based"},
    "history_early_modern_architecture": {"wiki": "history", "prefix": "HIS", "title": "History of Early Modern Architecture",
                                          "label": "History", "exam": "Oral"},
    "studio_c": {"wiki": "studio-c", "prefix": "SC", "title": "Studio C — shared material", "label": "Studio C", "exam": "—"},
}
# The table used when no configuration is registered yet (and by tests that build pages without a ledger).
DEFAULT_COURSES = [
    {"course_id": "geomatics", "parent_course_id": None, "course_name": "Laboratory of Geomatics for Architecture Modeling", "teaching_unit": True},
    {"course_id": "building_physics_1", "parent_course_id": None, "course_name": "Building Physics 1", "teaching_unit": True},
    {"course_id": "studio_c", "parent_course_id": None, "course_name": "City and Territory Studio C", "teaching_unit": False},
    {"course_id": "studio_c_aud", "parent_course_id": "studio_c", "course_name": "Architectural and Urban Design", "teaching_unit": True},
    {"course_id": "studio_c_up", "parent_course_id": "studio_c", "course_name": "Urban Planning", "teaching_unit": True},
    {"course_id": "studio_c_statistics", "parent_course_id": "studio_c", "course_name": "Probability and Statistics", "teaching_unit": True},
    {"course_id": "history_early_modern_architecture", "parent_course_id": None, "course_name": "History of Early Modern Architecture",
     "teaching_unit": True},
]
AUTHOR_NAMES = {c["course_id"]: c["course_name"] for c in DEFAULT_COURSES}
FOLDER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PREFIX = re.compile(r"[A-Z]{2,4}")
HINT = re.compile(r"[A-Za-z0-9]+")
SMALL = {"a", "an", "and", "at", "da", "dal", "de", "dei", "del", "della", "delle", "di", "e", "ed", "for", "in", "of", "on",
         "the", "to", "per", "con", "la", "le", "il", "lo", "gli"}
UNSAFE = re.compile(r'[<>:"/\\|?*\[\]\x00-\x1f]')   # not in file names (Windows) or Markdown link text
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def ascii_words(name):
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.findall(r"[A-Za-z0-9]+", plain)


def derived(c):
    """Values for a course the code does not know: from its name."""
    words = ascii_words(c["course_name"])
    wiki = "-".join(w.lower() for w in words)[:40].strip("-")
    initials = "".join(w[0] for w in words if w.lower() not in SMALL and w[0].isalpha()).upper()
    if len(initials) < 2:
        letters = "".join(w for w in words if w.isalpha()).upper()
        initials = letters[:3]
    name = re.sub(r"\s+", " ", UNSAFE.sub(" ", c["course_name"])).strip()
    return {"wiki": wiki, "prefix": initials[:4], "title": name, "label": name, "exam": "unknown"}


class Table:
    """The checked course table. Folder-keyed lookups (`title`, `prefix`…) take the wiki folder name."""

    def __init__(self, entries):
        self.entries = entries
        self.by_id = {e["course_id"]: e for e in entries}
        self.by_folder = {e["wiki"]: e for e in entries}
        # Teaching units first, in config order, then shared courses (today: geomatics … history, studio-c).
        self.folders = tuple(e["wiki"] for e in entries if e["teaching_unit"]) + \
            tuple(e["wiki"] for e in entries if not e["teaching_unit"])
        self.parts = {e["course_id"]: [p for p in entries if p["parent_course_id"] == e["course_id"]] for e in entries}

    def folder(self, course_id):
        e = self.by_id.get(course_id)
        if e is None:
            raise Rejected("unknown_course", course_id)
        return e["wiki"]

    def course_for(self, course_id, folder, name):
        """The wiki folder of a file: its source's course, or a part of it named in the folder or file name."""
        course = self.folder(course_id)
        parts = self.parts[course_id]
        if parts:
            tokens = set(re.split(r"[^A-Za-z0-9]+", folder + "/" + name))
            for token, part in sorted((h, p["wiki"]) for p in parts for h in p["hints"]):
                if token in tokens:
                    return part
        return course

    def title(self, folder):
        return self.by_folder[folder]["title"]

    def exam(self, folder):
        return self.by_folder[folder]["exam"]

    def prefix(self, folder):
        return self.by_folder[folder]["prefix"]

    def label(self, folder):
        return self.by_folder[folder]["label"]

    def drive_name(self, course_id):
        """A Drive source's name in reports and the library: 'Studio C Drive'."""
        return self.by_id[course_id]["label"] + " Drive" if course_id in self.by_id else "Drive"


def bad(detail):
    return Rejected("course_table_invalid", detail)


def build(courses):
    """Check the config's `courses` list and fill in the missing fields. Raises course_table_invalid."""
    if not isinstance(courses, list) or not courses:
        raise bad("the config needs a non-empty 'courses' list")
    entries, ids = [], set()
    for c in courses:
        if not isinstance(c, dict):
            raise bad("each course must be an object")
        cid = c.get("course_id")
        if not isinstance(cid, str) or not cid.strip():
            raise bad("a course has no course_id")
        unknown = sorted(set(c) - set(FIELDS))
        if unknown:
            raise bad(f"course {cid}: unknown field(s) {', '.join(unknown)}")
        if not isinstance(c.get("course_name"), str) or not c["course_name"].strip():
            raise bad(f"course {cid}: course_name is missing")
        if cid in ids:
            raise bad(f"course {cid} is listed twice")
        ids.add(cid)
        # Today's values only for the author's own courses: same id AND same name, never for another course reusing an id.
        base = KNOWN[cid] if cid in KNOWN and c["course_name"] == AUTHOR_NAMES[cid] else derived(c)
        e = {"course_id": cid, "parent_course_id": c.get("parent_course_id"), "course_name": c["course_name"],
             "teaching_unit": c.get("teaching_unit", True)}
        for key in ("wiki", "prefix", "title", "label", "exam"):
            e[key] = c.get(key, base[key])
            if not isinstance(e[key], str) or not e[key].strip() or e[key] != e[key].strip() or \
                    (UNSAFE.search(e[key]) if key in ("title", "label") else re.search(r"[|\x00-\x1f]", e[key])):
                raise bad(f"course {cid}: '{key}' must be non-empty text on one line, without | and, in title and label, without < > : \" / \\ ? * [ ]")
        e["hints"] = c.get("hints", [e["prefix"]])
        if type(e["teaching_unit"]) is not bool:
            raise bad(f"course {cid}: teaching_unit must be true or false")
        if not FOLDER.fullmatch(e["wiki"]) or e["wiki"] in RESERVED or len(e["wiki"]) > 40:
            raise bad(f"course {cid}: wiki folder {e['wiki']!r} must use lowercase letters, digits and '-' (at most 40)")
        if not PREFIX.fullmatch(e["prefix"]):
            raise bad(f"course {cid}: prefix {e['prefix']!r} must be 2–4 capital letters; set 'prefix' in the config")
        if not isinstance(e["hints"], list) or not all(isinstance(h, str) and HINT.fullmatch(h) for h in e["hints"]):
            raise bad(f"course {cid}: hints must be a list of letters/digits tokens")
        entries.append(e)
    for e in entries:
        parent = e["parent_course_id"]
        if parent is not None and (parent not in ids or parent == e["course_id"]):
            raise bad(f"course {e['course_id']}: parent_course_id {parent!r} is not another course in the list")
        if parent is not None and next(p for p in entries if p["course_id"] == parent)["parent_course_id"] is not None:
            raise bad(f"course {e['course_id']}: a part cannot have parts of its own")
    for parent in {e["parent_course_id"] for e in entries if e["parent_course_id"]}:
        owner = {}
        for e in entries:
            if e["parent_course_id"] == parent:
                for h in e["hints"]:
                    if h in owner:
                        raise bad(f"courses {owner[h]} and {e['course_id']} have the same hint {h!r}; set 'hints' in the config")
                    owner[h] = e["course_id"]
    for key in ("wiki", "prefix"):
        seen = {}
        for e in entries:
            if e[key] in seen:
                raise bad(f"courses {seen[e[key]]} and {e['course_id']} have the same {key} {e[key]!r}; set '{key}' in the config")
            seen[e[key]] = e["course_id"]
    return Table(entries)


DEFAULT = build(DEFAULT_COURSES)
_cache = {}    # (database, revision) -> registered config
_tables = {}   # id(config) -> its course table


def of(db):
    """The table of the configuration registered in this ledger; DEFAULT when none is registered yet."""
    cfg = registered(db)
    if cfg is None:
        return DEFAULT
    key = id(cfg)
    if key not in _tables:
        _tables[key] = build(cfg.get("courses"))
    return _tables[key]


def registered(db):
    """The configuration registered in this ledger (the accepted snapshot), or None before the first run."""
    revisions = [r[0] for r in db.execute("SELECT DISTINCT configuration_revision FROM sources")]
    if not revisions:
        return None
    if len(revisions) > 1:
        raise Rejected("course_table_unclear", "the sources were registered from different configurations")
    database = Path(db.execute("PRAGMA database_list").fetchone()[2])
    key = (str(database), revisions[0])
    if key not in _cache:
        paths = Paths(database.parent.parent)   # <root>/data/state.sqlite3
        try:
            raw = paths.inside(f"data/config/{revisions[0]}.json").read_bytes()
        except OSError:
            raise Rejected("course_table_missing", f"data/config/{revisions[0]}.json")
        if sha(raw) != revisions[0]:
            raise Rejected("course_table_missing", "the configuration snapshot does not match its checksum")
        _cache[key] = json.loads(raw.decode("utf-8"))
    return _cache[key]
