"""school-setup (M7 step 5, D65): find a student's courses on the portal and propose a config.

The user signs in in one visible window of the dedicated school profile (like school-attended). Then:
1. Only `carico` (the course list) of the student page's own call `sviluppo.studente.getStudentData` is read.
   The rest of that response holds personal data (tax code, grades): it is never kept or written anywhere.
2. Every possible course-page number (the list's `id` and `url`, and the course-page links on the student page)
   is opened in the same window and checked like a normal run checks it: course code, year, and the page's own
   `to_inc`. A number is never guessed, only confirmed by its page; anything else is left out and listed.
3. Each course's public guide (gap.pkg_guide.viewGap, no personal data) is read in the same window for its lecturers,
   co-lecturers and tutors (M11 step 3, D77); they go into the proposed teacher list.
4. A proposed config and teacher list are written as NEW files. Nothing is overwritten, no source is removed,
   nothing is written to the ledger. `config-update --accept-proposal` shows what the proposal adds, as a plan to accept.
See docs/SOURCES.md §2.3 for what the portal shows.
"""
import copy
import json
import re
from datetime import date
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit

from . import courses as course_table
from .collectors import school_identity
from .common import Paths, Rejected, integer, parse
from .mail import letters
from .school import PORTAL, RELOGIN, SIGN_ON

CONFIG = "config/sources.local.json"
PROPOSED = "config/sources.proposed.local.json"
TEMPLATE = "config/sources.polito-2026-27.example.json"
MAIL_CONFIG = "config/mail.local.json"
MAIL_PROPOSED = "config/mail.proposed.local.json"
MAIL_TEMPLATE = "config/mail.example.json"
STUDENT_PAGE = PORTAL + "sviluppo.pagina_studente_2016.main"
STUDENT_DATA = PORTAL + "sviluppo.studente.getStudentData"
MAX_DATA = 8 * 1024**2
LAYOUT = "school_course_list_layout_unknown"
CODE = re.compile(r"[0-9A-Z]{5,10}")
YEAR = re.compile(r"\b(\d{4}/\d{2})\b")
LETTERS = re.compile(r"[A-Z]{1,3}-[A-Z]{1,3}")
HEADING = "#poliCustomContent h1,#poliCustomContent h2"
PAGE_JS = """() => ({
 heading: document.querySelector('#poliCustomContent h1,#poliCustomContent h2')?.innerText || '',
 selected: [...document.querySelectorAll('select option:checked')].map(x => ({text:x.innerText,value:x.value})),
 teachers: [...new Set([...document.querySelectorAll('a[href*="scheda_pers"]')].map(a => a.innerText.replace(/\\s+/g,' ').trim()).filter(Boolean))]
})"""
LINKS_JS = """() => [...document.querySelectorAll('a[href*="chiama_materia"]')].map(a => a.href)"""
# The public course guide (M11 step 3, seen 2026-12-04): its code(s) and year in `p.policorpo`, the lecturers in a
# table, the co-lecturers and tutors in a hidden table inside #collabCompleti; each name links to scheda_pers.
GUIDE = PORTAL + "gap.pkg_guide.viewGap?"
GUIDE_JS = """() => ({
 lines: [...document.querySelectorAll('p.policorpo')].map(p => p.innerText),
 people: [...document.querySelectorAll('table a[href*="scheda_pers"]')].map(a => ({
   name: a.innerText.replace(/\\s+/g,' ').trim(), co: !!a.closest('#collabCompleti')}))
})"""


# ---------- reading what the portal shows (pure, tested with made-up pages) ----------

def course_list(raw):
    """Only `data.carico.data` of the student data: each course's code, name and possible page numbers."""
    try:
        doc = json.loads(raw)
    except (ValueError, UnicodeError):
        raise Rejected(RELOGIN) from None   # a sign-in page instead of the data
    data = doc.get("data") if isinstance(doc, dict) else None
    carico = data.get("carico") if isinstance(data, dict) else None
    rows = carico.get("data") if isinstance(carico, dict) else None
    if not isinstance(rows, list):
        raise Rejected(LAYOUT, "no data.carico.data list")
    found = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("shortcode"), str) or not isinstance(row.get("name"), str) \
                or not CODE.fullmatch(row["shortcode"].strip()):
            raise Rejected(LAYOUT, "a course without a code or name")
        code = row["shortcode"].strip()
        modules = row.get("modules") or []
        if not isinstance(modules, list) or not all(isinstance(m, dict) for m in modules):
            raise Rejected(LAYOUT, "modules is not a list of courses")
        entry = found.setdefault(code, {"code": code, "name": " ".join(row["name"].split()), "numbers": set(), "has_modules": False,
                                        "periods": {}})
        # M10: the semester(s) of each page, kept as the portal writes it (its format is not documented;
        # retired.finished_on reads it). A module's own value wins over its course row's; values that disagree give none.
        row_value = period(row)
        own = {number: row_value for number in page_numbers(row)}
        clash = object()
        from_modules = {}
        for module in modules:
            for number in page_numbers(module):
                value = period(module)
                from_modules[number] = value if from_modules.get(number, value) == value else clash
        for number, value in from_modules.items():
            own[number] = None if value is clash else value if value is not None else own.get(number)
        for number, value in own.items():   # the same code on two rows: they must agree
            entry["periods"][number] = value if entry["periods"].get(number, value) == value else None
        entry["row_period"] = period(row) if entry.get("row_period", period(row)) == period(row) else None
        # A course with modules (like Studio C) lists them in `modules`, each with its own page number; their pages
        # carry the course's code (SOURCES.md §2.3). `previousEditions` (other years) is never read.
        for item in [row, *modules]:
            entry["numbers"] |= page_numbers(item)
        entry["has_modules"] |= row.get("hasModules") is True or bool(modules)
    return list(found.values())


def period(item):
    value = item.get("teachingPeriod")
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        return None
    value = " ".join(str(value).split())
    return value if 0 < len(value) <= 20 and value.isprintable() else None


def fill_periods(cfg, found):
    """M10: give each school page in `cfg` that has no `teaching_period` the one the course list shows. Changes `cfg`;
    returns the source ids it changed."""
    periods = {(p["code"], p["number"]): (p.get("teaching_period"), p["year"]) for p in found}
    filled = []
    for s in cfg["sources"]:
        value, year = periods.get((s.get("course_code"), str(s.get("teaching_assignment_id"))), (None, None))
        # Only for the same year's page: last year's period says nothing about this year's course.
        if s.get("kind") == "polito_course" and value and year == s.get("academic_year") and "teaching_period" not in s:
            s["teaching_period"] = value; filled.append(s["source_id"])
    return filled


def page_numbers(item):
    """Possible page numbers of one course-list row: its `id` and the numbers in its `url`."""
    numbers = set()
    if not isinstance(item.get("id"), bool) and str(item.get("id", "")).strip().isdecimal():
        numbers.add(str(item["id"]).strip())
    if isinstance(item.get("url"), str):
        query = parse_qs(urlsplit(item["url"]).query)
        numbers |= {v for key in ("incarico", "to_inc", "p_id_inc") for v in query.get(key, []) if v.isdecimal()}
    return numbers


def page_links(hrefs):
    """(code, page number) of the course-page links on the student page."""
    pairs = set()
    for href in hrefs:
        parts = urlsplit(str(href))
        query = parse_qs(parts.query)
        code, number = query.get("cod_ins", [""])[0], query.get("incarico", [""])[0]
        if parts.hostname == "didattica.polito.it" and CODE.fullmatch(code) and number.isdecimal():
            pairs.add((code, number))
    return pairs


def heading_parts(code, heading):
    """'01ABCDE - Name (Module) (JJ-JJ) (6 cfu)' -> (name, letters); the module stays in the name here."""
    m = re.fullmatch(rf"\s*{re.escape(code)}\s*-\s*(.+?)\s*\(\s*\d+\s*cfu\s*\)\s*", heading, re.I | re.S)
    if not m:
        return None, None
    rest = " ".join(m.group(1).split())
    m2 = re.fullmatch(r"(.+?)\s*\(([^()]+)\)", rest)
    if m2 and LETTERS.fullmatch(m2.group(2).strip()):
        return m2.group(1), m2.group(2).strip()
    return rest, None


def confirm(code, number, observed):
    """The page's own year dropdown must show this code and number; then the exact check of a normal run."""
    options = observed.get("selected")
    if not isinstance(options, list) or len(options) != 1:
        raise Rejected("school_selection_ambiguous")
    selected = str(options[0].get("text", ""))
    query = parse_qs(urlsplit(str(options[0].get("value", ""))).query)
    if query.get("to_inc") != [number] or query.get("cod_ins") != [code]:
        raise Rejected("page_number_not_confirmed")
    year = YEAR.search(selected)
    if not year:
        raise Rejected("school_year_not_shown")
    settings = {"course_code": code, "teaching_assignment_id": number, "academic_year": year.group(1)}
    school_identity(settings, observed)   # heading and selected option name the code; to_inc and cod_ins match
    name, section = heading_parts(code, str(observed.get("heading", "")))
    teachers = [t for t in observed.get("teachers", []) if isinstance(t, str) and len(letters(t)) >= 4]
    return {"code": code, "number": number, "year": year.group(1), "heading_name": name, "letters": section,
            "teachers": teachers}


def check_pages(listed, links, observe):
    """Every possible page number of every listed course, each confirmed on its own page."""
    found, left_out = [], []
    codes = {c["code"]: c for c in listed}
    own = {(c["code"], n) for c in listed for n in c["numbers"]}   # from the course list itself: this year's pages
    for code, number in sorted(links):
        if code in codes:
            codes[code]["numbers"].add(number)
        else:
            left_out.append({"code": code, "page": number, "reason": "linked on the student page but not in its course list"})
    for course in listed:
        if not course["numbers"]:
            left_out.append({"code": course["code"], "name": course["name"], "reason": "no course-page number found"})
        for number in sorted(course["numbers"]):
            try:
                page = confirm(course["code"], number, observe(course["code"], number))
            except Rejected as error:
                if error.code == RELOGIN:
                    raise
                left_out.append({"code": course["code"], "page": number, "reason": error.code})
                continue
            # A page reached only through a link: its course row's own value, if the row has one.
            value = course["periods"][number] if number in course["periods"] else course.get("row_period")
            found.append({**page, "listed_name": course["name"], "has_modules": course["has_modules"], "teaching_period": value})
    # The year: the course list's own pages show this year. A page reached only through a link must show the same
    # year (a link can lead to last year's page of the same course); with no own page, the most common year counts.
    years = [p["year"] for p in found if (p["code"], p["number"]) in own] or [p["year"] for p in found]
    common = max(sorted(set(years)), key=years.count) if years else None
    by_code = {p["code"]: p["year"] for p in found if (p["code"], p["number"]) in own}
    kept = []
    for page in found:
        expected = by_code.get(page["code"], common)
        if page["year"] != expected:
            left_out.append({"code": page["code"], "page": page["number"], "reason": f"other_year ({page['year']}, not {expected})"})
        else:
            kept.append(page)
    return kept, left_out


# ---------- the proposed files ----------

def slug(text_value, limit=40, sep="_"):
    """Lowercase words joined by `sep`, cut after a whole word (at least one word)."""
    out = ""
    for word in (w.lower() for w in course_table.ascii_words(text_value)):
        if out and len(out) + 1 + len(word) > limit:
            break
        out = out + sep + word if out else word
    return out[:limit] or "course"


def unique(value, taken, sep="_", limit=None):
    """`value`, or `value<sep>2`, `<sep>3` … not in `taken`; within `limit` characters when given."""
    candidate, n = value, 2
    while candidate in taken:
        suffix = f"{sep}{n}"
        base = value[:limit - len(suffix)].rstrip(sep) if limit else value
        candidate, n = base + suffix, n + 1
    taken.add(candidate)
    return candidate


def prefix_for(name, taken):
    """Initials as the course table derives them; another short form when they are taken."""
    words = [w for w in course_table.ascii_words(name) if w.lower() not in course_table.SMALL and w[0].isalpha()]
    initials = "".join(w[0] for w in words).upper()
    joined = "".join(words).upper()
    options = [initials[:4], initials[:3], initials[:2], joined[:3], joined[:4], (initials[:1] + joined[1:3])[:3],
               *(initials[:2] + c for c in joined[2:]), *(joined[:2] + c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")]
    for option in options:
        if course_table.PREFIX.fullmatch(option) and option not in taken:
            taken.add(option)
            return option
    raise Rejected("course_table_invalid", f"no free prefix for {name}")


def split_name(full):
    """'First Last' -> (first, last, sure). Two words are sure; more (a double first or last name) are not."""
    words = full.split()
    return " ".join(words[:-1]), words[-1] if words else "", len(words) == 2


def split_guide_name(full):
    """The course guide shows 'Last First' -> (first, last, sure). With 3+ words the split is a guess: checked by the user."""
    words = full.split()
    # A surname particle stays with the surname ('De Rosa Maria', 'D' Amico Marco'): alone, 'de' or 'd' would be found
    # in almost any sender's name by mail-check. Only with 3+ words: 'Li Xiang' is a surname and a first name.
    cut = 2 if len(words) >= 3 and letters(words[0]) in PARTICLES else 1
    return " ".join(words[cut:]), " ".join(words[:cut]), len(words) == 2


PARTICLES = {"d", "da", "dal", "dall", "dalla", "de", "dei", "degli", "del", "dell", "della", "delle", "dello", "di",
             "der", "la", "le", "lo", "van", "von"}


def listed_as(teacher, full):
    """Is `full` (in any order) this list entry? Like mail-check: every word of the last name and the first name's
    first word must be words of it, so 'Bertoli' Carla Teresa' is the entry first 'Carla', last 'Bertoli'."""
    words = {letters(w) for w in full.split()}
    first = (teacher.get("first") or "").split()
    need = {letters(w) for w in (teacher.get("last") or "").split()} | ({letters(first[0])} if first else set())
    return bool(first) and "" not in need and need <= words


def guide_people(code, year, observed):
    """Everyone the course guide lists (all sections: a tutor of another section never writes to you, a missed one
    would be lost). The page must name this code and year, or nothing from it is used."""
    lines = [" ".join(str(x).split()) for x in observed.get("lines", [])]
    if code not in {c.strip() for line in lines for c in line.split(",")} or f"A.A. {year}" not in lines:
        raise Rejected("course_guide_not_confirmed")
    people, seen = [], set()
    for p in observed.get("people", []):
        name = " ".join(str(p.get("name", "")).split())
        if len(letters(name)) >= 4 and name not in seen:
            seen.add(name); people.append({"name": name, "co": bool(p.get("co"))})
    return people


def guide_extras(found, cfg, guide, notes):
    """The guide's people for each course code whose course keeps teachers' mail (it has a mail source). A course with
    modules gets them on its parent course (the guide doesn't say which module a co-lecturer teaches)."""
    extra = []
    if cfg is None:
        return extra
    parents = {c["course_id"]: c.get("parent_course_id") for c in cfg["courses"]}
    mailed = {s["course_id"] for s in cfg["sources"] if s.get("kind") == "polito_mail"}
    for code in sorted({p["code"] for p in found}):
        year = next(p["year"] for p in found if p["code"] == code)
        ids = {s["course_id"] for s in cfg["sources"] if s.get("kind") == "polito_course" and s.get("course_code") == code}
        up = {parents.get(i) for i in ids}
        target = next(iter(ids)) if len(ids) == 1 else (next(iter(up)) if len(up) == 1 and None not in up else None)
        if target is None or target not in mailed:
            notes.append({"code": code, "reason": "course_guide_course_unclear" if target is None else "course_has_no_mail_source"})
            continue
        try:
            people = guide_people(code, year, guide(code, year))
        except Rejected as error:
            if error.code == RELOGIN:
                raise
            notes.append({"code": code, "reason": error.code})
            continue
        extra += [{**p, "course_id": target, "family": ids | {target}, "code": code, "year": year} for p in people]
    return extra


def propose(found, existing, template, with_mail=True):
    """The config with every confirmed page that it does not have yet. Returns (config or None, added, already).
    Mail sources are added only when there will be a teacher list for them (`with_mail`)."""
    cfg = copy.deepcopy(existing) if existing is not None else \
        {**copy.deepcopy(template), "configuration_status": "proposed_by_school_setup", "sources": [], "courses": []}
    have = {(s.get("course_code"), str(s.get("teaching_assignment_id"))) for s in cfg["sources"] if s.get("kind") == "polito_course"}
    already = [p for p in found if (p["code"], p["number"]) in have]
    new = [p for p in found if (p["code"], p["number"]) not in have]
    if not new:
        return None, [], already
    table = course_table.build(cfg["courses"]) if cfg["courses"] else None
    ids = {c["course_id"] for c in cfg["courses"]}
    sources = {s["source_id"] for s in cfg["sources"]}
    folders = set(table.by_folder) if table else set()
    # A new course's prefix is also its default hint: keep it clear of every prefix and hint already in use.
    prefixes = {x for e in table.entries for x in (e["prefix"], *e["hints"])} if table else set()
    added = []

    def add_course(name, parent=None, teaching=True):
        cid = unique(slug(name) if parent is None else parent + "_" + slug(name, 30), ids)
        entry = {"course_id": cid, "parent_course_id": parent, "course_name": name, "teaching_unit": teaching}
        derived = course_table.derived(entry)
        wiki = unique(derived["wiki"], folders, "-", limit=40)   # the course table allows 40 characters
        if wiki != derived["wiki"]: entry["wiki"] = wiki
        prefix = prefix_for(name, prefixes)
        if prefix != derived["prefix"]: entry["prefix"] = prefix
        cfg["courses"].append(entry)
        return cid

    def add_sources(cid, page, name, year_tag, mail=True):
        sid = unique(f"polito_{cid}_{year_tag}", sources)
        cfg["sources"].append({"source_id": sid, "kind": "polito_course", "enabled": False, "course_id": cid,
            "course_code": page["code"], "course_name": name, "academic_year": page["year"],
            "course_entry_url": PORTAL + "sviluppo.chiama_materia?" + urlencode({"incarico": page["number"]}),
            "teaching_assignment_id": page["number"], "sections": ["news", "material"],
            "course_mapping_status": "confirmed_by_school_setup",
            **({"teaching_period": page["teaching_period"]} if page.get("teaching_period") else {})})
        if mail: add_mail(cid, year_tag)
        added.append({"course_id": cid, "source_id": sid, "code": page["code"], "page": page["number"], "name": name,
                      "letters": page["letters"], "year": page["year"], "teachers": page["teachers"]})

    def add_mail(cid, year_tag):
        if not with_mail:
            return
        cfg["sources"].append({"source_id": unique(f"mail_{cid}_{year_tag}", sources), "kind": "polito_mail", "enabled": False,
            "course_id": cid, "mailbox": "mail.studenti.polito.it", "teacher_list": MAIL_CONFIG,
            "note": "Teachers' mail for this course from the PoliTo student inbox, read-only (D56)"})

    for code in sorted({p["code"] for p in new}):
        pages = [p for p in new if p["code"] == code]
        year_tag = pages[0]["year"].replace("/", "_")
        known = [s for s in cfg["sources"] if s.get("kind") == "polito_course" and s.get("course_code") == code]
        parents = {c["parent_course_id"] for c in cfg["courses"] for s in known if c["course_id"] == s["course_id"]}
        single = sorted({s["course_id"] for s in known for c in cfg["courses"] if c["course_id"] == s["course_id"] and c["parent_course_id"] is None})
        if single:   # another page of a course already listed as one course: it joins it, as course-add does (review 2026-12-04)
            for page in pages:
                add_sources(single[0], page, page["heading_name"] or page["listed_name"], year_tag, mail=False)
            continue
        if len(pages) + len(known) == 1 and not pages[0]["has_modules"]:   # modules: from the course list only
            page = pages[0]
            name = page["heading_name"] or page["listed_name"]
            add_sources(add_course(name), page, name, year_tag)
            continue
        # Several pages for one code: a course with modules (like Studio C). The module is the heading's last (…).
        parent = next(iter(parents)) if len(parents) == 1 and None not in parents else None
        if parent is None:
            parent = add_course(pages[0]["listed_name"], teaching=False)
            add_mail(parent, year_tag)
        for page in pages:
            m = re.fullmatch(r"(.+?)\s*\(([^()]+)\)", page["heading_name"] or "")
            module = m.group(2) if m else page["heading_name"] or f"{page['listed_name']} {page['number']}"
            add_sources(add_course(module, parent), page, module, year_tag)
    course_table.build(cfg["courses"])   # the table must be valid before anything is written
    return cfg, added, already


def propose_mail(added, existing, template, today, extra=()):
    """The teacher list with each new course's teachers from its course page, and the course guide's people (`extra`,
    from guide_extras) not on it yet. Returns (list or None, names to check)."""
    cfg = copy.deepcopy(existing) if existing is not None else \
        {k: v for k, v in copy.deepcopy(template).items() if k != "catch_up"} | {"collect_from": today, "teachers": []}
    known = {(letters(t.get("first", "") + t.get("last", "")), t.get("course_id")) for t in cfg["teachers"]}
    check, changed = [], False
    for a in added:
        for name in a["teachers"]:
            first, last, sure = split_name(name)
            if (letters(first + last), a["course_id"]) in known or len(letters(first)) < 2 or len(letters(last)) < 2:
                continue
            cfg["teachers"].append({"first": first, "last": last, "course_id": a["course_id"],
                                    "basis": f"school-setup: teacher shown on the course page ({a['code']})"})
            known.add((letters(first + last), a["course_id"])); changed = True
            if not sure:
                check.append(f"{name} ({a['course_id']}): written as first '{first}', last '{last}' — check the split")
    for e in extra:
        if any(t.get("course_id") in e["family"] and listed_as(t, e["name"]) for t in cfg["teachers"]):
            continue   # already on the list for this course (or one of its modules)
        first, last, sure = split_guide_name(e["name"])
        if len(letters(first)) < 2 or len(letters(last)) < 2:
            check.append(f"{e['name']} ({e['course_id']}): not added, the name can't be split into a first and a last "
                         "name; add them with teacher-add if you want their mail")
            continue
        elsewhere = [t["course_id"] for t in cfg["teachers"] if listed_as(t, e["name"])]
        if elsewhere:   # mail-check files a teacher's mail under their first entry on the list
            check.append(f"{e['name']}: on the list for {', '.join(sorted(set(elsewhere)))} and now {e['course_id']}; "
                         f"their mail is filed under {elsewhere[0]}, their first entry whose mail is collected")
        role = "co-lecturer or tutor" if e["co"] else "lecturer"
        cfg["teachers"].append({"first": first, "last": last, "course_id": e["course_id"],
                                "basis": f"school-setup: {role} in the public course guide ({e['code']}, {e['year']})"})
        changed = True
        if not sure:
            check.append(f"{e['name']} ({e['course_id']}): written as first '{first}', last '{last}' — check the split "
                         "(the guide shows the last name first)")
    return (cfg if changed else None), check


def names(first, proposed):
    """Where a file may go: `first` (when there is none yet), else the proposed name, then -2, -3 …"""
    return ([first] if first else []) + [proposed] + [proposed.replace(".local.json", f"-{n}.local.json") for n in range(2, 100)]


def write_new(paths, candidates, data):
    """Create the first of `candidates` that does not exist yet; never replace a file."""
    body = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    for relative in candidates:
        target = paths.inside(relative)
        try:
            stream = target.open("xb")
        except FileExistsError:
            continue
        try:
            with stream:
                stream.write(body)
        except BaseException:
            target.unlink(missing_ok=True)   # our own half-written file, never one that was there before
            raise
        return relative
    raise Rejected("school_setup_no_free_file_name")


def plan_setup(root, portal, *, config=CONFIG, mail_config=MAIL_CONFIG, timeout=600, today=None):
    """Sign in, list, confirm, write. `portal` reads the school pages (Portal below, a fake in tests)."""
    from .ledger import Ledger
    integer(timeout, 1)
    paths = Paths(root)
    shape = SimpleNamespace(paths=paths)
    existing = parse(paths.input(config).read_bytes()) if paths.inside(config).is_file() else None
    if existing is not None:
        Ledger.check_config_shape(shape, existing)   # an old or broken config stops here with its reason
        if any(s.get("kind") == "polito_course" and not str(s.get("teaching_assignment_id", "")).isdecimal() for s in existing["sources"]):
            raise Rejected("config_has_placeholders", f"{config} still has REPLACE_WITH_ID: move it out of the config folder "
                           "(or rename it) and run school-setup again to get a new one")
    template = parse(paths.input(TEMPLATE).read_bytes())
    existing_mail = parse(paths.input(mail_config).read_bytes()) if paths.inside(mail_config).is_file() else None
    mail_template = parse(paths.input(MAIL_TEMPLATE).read_bytes())
    listed = course_list(portal.sign_in(timeout))   # the raw response is not kept
    found, left_out = check_pages(listed, page_links(portal.links()), portal.observe)
    # A course list with no e-mail source left (source-remove --all-mail) gets none for new courses either.
    wants_mail = existing is None or any(s.get("kind") == "polito_mail" for s in existing["sources"])
    cfg, added, already = propose(found, existing, template, with_mail=wants_mail)
    guide_notes = []   # M11 step 3: co-lecturers and tutors from each course's public guide
    extra = guide_extras(found, cfg if cfg is not None else existing, portal.guide, guide_notes)
    mail, check = propose_mail(added, existing_mail, mail_template, today or date.today().isoformat(), extra)
    if mail is None and existing_mail is None and cfg is not None:
        cfg, added, already = propose(found, existing, template, with_mail=False)   # no teacher list: no mail sources
    # Pages already in the config get their teaching period too (M10), so the report can suggest retiring them.
    filled = fill_periods(cfg if cfg is not None else (base := copy.deepcopy(existing or {"sources": []})), found)
    if cfg is None and filled:
        cfg = base
    written = {"sources": None, "mail": None}
    if cfg is not None:
        Ledger.check_config_shape(shape, cfg)   # the shape every run requires
        written["sources"] = write_new(paths, names(None if existing is not None else config, PROPOSED), cfg)
    if mail is not None:
        written["mail"] = write_new(paths, names(None if existing_mail is not None else mail_config, MAIL_PROPOSED), mail)
    steps = []
    if filled and existing is not None:
        steps.append("the proposal also adds each course's teaching period (teaching_period), so the report can suggest "
                     "retiring a course once it is over")
    if written["sources"] and existing is not None:
        steps.append("config-update --accept-proposal (dry run) shows the new courses and teachers; add them with --accept-proposal --apply")
    elif written["mail"] and existing_mail is not None:
        steps.append("config-update --accept-proposal (dry run) shows the new teachers; add them with --accept-proposal --apply")
    if added:
        steps.append("check each course's section letters and teachers; add the studio's Drive folder with drive-add")
    if check or guide_notes:
        steps.append("fix a wrongly split name, or add a teacher the guide didn't list, with teacher-remove / teacher-add "
                     "(once the teacher list is in config/mail.local.json: after accepting a proposal, if one was written)")
    from_guide = [t for t in (mail or {}).get("teachers", []) if "public course guide" in str(t.get("basis", ""))
                  and t not in (existing_mail or {}).get("teachers", [])]
    return {"courses_listed": [{"code": c["code"], "name": c["name"]} for c in listed],
            "added": added, "already_in_config": [{"code": p["code"], "page": p["number"]} for p in already],
            "left_out": left_out, "names_to_check": check, "periods_added": filled,
            "course_guide": {"people_listed": len(extra), "teachers_proposed": len(from_guide), "not_read": guide_notes},
            "written": written, "next": steps}


# ---------- the real school window ----------

class Portal:
    """The three things school-setup asks of the school window; every page goes through the program's own guards."""

    def __init__(self, browser):
        self.browser = browser

    def student_data(self):
        response = self.browser._request(STUDENT_DATA, allow_status=True)
        try:
            if response.status in (401, 403): raise Rejected(RELOGIN)
            if response.status != 200: raise Rejected("school_http_" + str(response.status))
            if int(response.headers.get("content-length", "0")) > MAX_DATA: raise Rejected("response_size_limit")
            raw = response.body()
            if len(raw) > MAX_DATA: raise Rejected("response_size_limit")
            try:
                doc = json.loads(raw)
            except (ValueError, UnicodeError):
                raise Rejected(RELOGIN) from None
            if not isinstance(doc, dict) or not isinstance(doc.get("data"), dict):
                raise Rejected(RELOGIN)   # not ready yet (or signed out): keep waiting until the timeout
            return raw
        finally:
            response.dispose()

    def sign_in(self, timeout):
        b = self.browser
        if b.headless:
            raise Rejected("visible_school_login_required")
        b._goto(SIGN_ON + urlencode({"target": STUDENT_PAGE}), login=True)
        deadline = b.monotonic() + min(timeout, 900)
        while b.monotonic() < deadline:
            if urlsplit(b.page.url).hostname == "didattica.polito.it":
                try:
                    return self.student_data()
                except Rejected as error:
                    if error.code != RELOGIN: raise
            try:
                b.page.wait_for_timeout(2000)
            except b.browser_error:
                raise Rejected("school_login_cancelled") from None
        raise Rejected("school_login_timeout")

    def links(self):
        page = self.browser.page
        try:
            page.wait_for_selector('a[href*="chiama_materia"]', state="attached", timeout=15000)   # hidden icons: never "visible"
        except self.browser.browser_error:
            return []   # no link shown: the course list's own numbers are tried
        return page.evaluate(LINKS_JS)

    def observe(self, code, number):
        b = self.browser
        b._goto(PORTAL + "sviluppo.chiama_materia?" + urlencode({"cod_ins": code, "incarico": number}))
        try:
            b.page.locator(HEADING).first.wait_for(state="visible")
            return b.page.evaluate(PAGE_JS)
        except b.browser_error:
            raise Rejected("school_identity_layout_unknown") from None

    def guide(self, code, year):
        """The course's public guide page for this academic year ('2026/27' -> p_a_acc=2027), read-only."""
        b = self.browser
        b._goto(GUIDE + urlencode({"p_cod_ins": code, "p_a_acc": int(year[:4]) + 1}))
        try:
            b.page.locator("p.policorpo").first.wait_for(state="attached", timeout=15000)
            return b.page.evaluate(GUIDE_JS)
        except b.browser_error:
            raise Rejected("course_guide_layout_unknown") from None


def school_setup(root, config=CONFIG, mail_config=MAIL_CONFIG, timeout=600):
    """CLI entry: one visible window; the user signs in; read-only towards the school."""
    from .school import SchoolBrowser
    with SchoolBrowser(root, headless=False) as browser:
        return plan_setup(root, Portal(browser), config=config, mail_config=mail_config, timeout=timeout)
