import hashlib
import json
import os
import re
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

# A folder that gains this many new files in one check has them held for a look before downloading (R9).
HOLD_BATCH = 10
# Names that look like a place where students hand in work (D64). A new folder with such a name is held
# at any depth, not only at the top; two or more new files named like group work are held even in a small batch.
SUBMISSION_FOLDER = re.compile(r"deliver|submission|submit|upload|consegn|mid-?term|group|gruppo|student", re.I)
GROUP_WORK_FILE = re.compile(r"(?<![a-z])(group|gruppo|grp|team)[\s_-]*\d", re.I)
GROUP_WORK_FILES = 2


def blocked_rules(source):
    """The Drive folders (by name, directly under the source root) that hold other students' uploads: {name: must_exist}.

    They are never opened (PRD R7, decisions D18/D19). must_exist = the folder must be found exactly once,
    otherwise the scan stops: a renamed submission area must never be crawled by accident.
    Once seen, a folder's ID is remembered (scope_resolutions), so it stays blocked even if renamed.
    Since M7 step 2 they are the Drive source's `blocked_folders` setting:
    [{"name": "02_Deliveries", "must_exist": true}, ...]. A Drive source without it is refused
    (blocked_folders_missing), never treated as "nothing blocked"; an explicit [] means nothing is blocked.
    """
    rules = source.get("blocked_folders")
    sid = str(source.get("source_id", ""))
    if rules is None:
        raise Rejected("blocked_folders_missing", sid + ': add "blocked_folders": [{"name": "<hand-in folder>", "must_exist": true}] '
                       "(or [] if the folder has no hand-in area) and accept it with config-update")
    if not isinstance(rules, list):
        raise Rejected("blocked_folders_invalid", sid)
    out = {}
    for r in rules:
        if not isinstance(r, dict) or set(r) != {"name", "must_exist"} or not isinstance(r["name"], str) \
                or not r["name"].strip() or r["name"] != r["name"].strip() or "/" in r["name"] \
                or type(r["must_exist"]) is not bool or r["name"] in out:
            raise Rejected("blocked_folders_invalid", f"{sid}: each entry is {{\"name\": <folder name>, \"must_exist\": true|false}}, names once each")
        out[r["name"]] = r["must_exist"]
    return out


class Rejected(Exception):
    def __init__(self, code, detail=""):
        self.code = code
        self.detail = detail
        super().__init__(code + (": " + detail if detail else ""))


def uid(prefix):
    return prefix + uuid.uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def timestamp(value):
    text(value)
    try:
        dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
        if dt.isoformat(timespec="milliseconds").replace("+00:00", "Z") != value:
            raise ValueError()
    except ValueError:
        raise Rejected("invalid_time") from None
    return dt


def text(value):
    if not isinstance(value, str) or not value.strip():
        raise Rejected("required_text")
    return value


def integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise Rejected("invalid_integer")
    return value


def digest(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise Rejected("invalid_sha256")
    return value


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def parse(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise Rejected("duplicate_json_key")
            result[k] = v
        return result
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(Rejected("invalid_json_number")))
    except (UnicodeError, ValueError):
        raise Rejected("invalid_json") from None


def safe_components(path):
    """Reject Windows aliases even when tests run on another OS."""
    p = PureWindowsPath(str(path))
    for part in p.parts:
        if part in (p.anchor, "\\", "/"):
            continue
        if part in (".", "..") or part.endswith((".", " ")) or ":" in part or any(ord(c)<32 for c in part) or any(c in '<>"|?*' for c in part):
            raise Rejected("unsafe_path")
        if part.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
            raise Rejected("unsafe_path")


def member_paths(names):
    """Validate a passive ZIP manifest. This function never extracts members."""
    import unicodedata
    seen = set(); result = []
    for name in names:
        text(name)
        normalized = unicodedata.normalize("NFC", name.replace("\\", "/"))
        p = PureWindowsPath(normalized)
        if p.is_absolute() or p.drive or normalized.startswith("/") or "//" in normalized:
            raise Rejected("unsafe_member_path")
        safe_components(normalized.rstrip("/"))
        key = normalized.rstrip("/").casefold()
        if key in seen: raise Rejected("equivalent_member_conflict")
        seen.add(key); result.append(normalized)
    return result


def no_links(path):
    for p in [path, *path.parents]:
        try:
            s = p.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400:
            raise Rejected("reparse_path")


class Paths:
    def __init__(self, root):
        self.root = Path(os.path.abspath(root))
        safe_components(self.root)
        no_links(self.root)
        if not self.root.is_dir():
            raise Rejected("missing_root")

    def inside(self, value):
        safe_components(value)
        p = Path(value)
        if not p.is_absolute():
            p = self.root / p
        no_links(p)
        p = p.resolve()
        if not p.is_relative_to(self.root.resolve()) or len(str(p)) > 240:
            raise Rejected("outside_root_or_path_too_long")
        return p

    def input(self, value, external=False):
        p = Path(value)
        if external:
            if not p.is_absolute():
                raise Rejected("external_path_must_be_absolute")
            safe_components(p)
            no_links(p)
            p = p.resolve()
        else:
            p = self.inside(value)
        if not p.is_file() or p.suffix.lower() in (".part", ".crdownload", ".tmp"):
            raise Rejected("unpublished_or_missing_file")
        return p

    def immutable(self, relative, data):
        p = self.inside(relative)
        p.parent.mkdir(parents=True, exist_ok=True)
        no_links(p)
        if p.exists():
            if p.read_bytes() != data:
                raise Rejected("immutable_file_conflict")
            return p
        temp = self.inside(str(p) + "." + uuid.uuid4().hex + ".part")
        with temp.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        # Windows rename fails if target exists; never replace an existing artifact.
        try:
            if os.name == "nt":
                temp.rename(p)
            else:
                os.link(temp, p)
                temp.unlink()
        except FileExistsError:
            if p.read_bytes() != data:
                raise Rejected("immutable_file_conflict") from None
            temp.unlink()
        return p

    def rel(self, p):
        return self.inside(p).relative_to(self.root).as_posix()
