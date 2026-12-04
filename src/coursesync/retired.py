"""Retired courses (M10, D72): which sources a run checks today.

When a course is over, its school page and Drive folder get the setting `"retired": "YYYY-MM-DD"` (the day they
retire; accepted with `config-update` like any other setting). From that day on a retired source is checked once a
week instead of every day: teachers still post exam results and corrections after a course ends, so it is never
dropped. Its teachers' mail is not retired: mail sources stay active (the teacher list in config/mail.local.json
decides whose mail is kept).

`run-sources` (read-only) lists what a run checks today; `school-attended` uses it when no `--source` is given, and
the run procedure (docs/DAILY_RUN.md) uses it for every step. A source named explicitly with `--source` is always
checked, retired or not. In the report, a retired source that is not due today is neither "not checked" (it never
makes a run partial) nor "no updates" (that is earned only on a day it is checked).

Stopped mail (D81): a student who doesn't want teachers' mail collected any more gives a mail source the setting
`"stopped": "YYYY-MM-DD"` (`mail-stop`; after the first run a source can't be removed, D29). From that day the source
is never checked: `run-sources` leaves it out of `mail`, `mail-check` skips it and refuses it by name, and the report
says "stopped by you" (not "not checked", never "no updates"). The mail already saved stays; `mail-stop --undo` resumes.
"""
import re
import sqlite3
from datetime import date, timedelta
from .common import Paths, Rejected, parse, timestamp

EVERY_DAYS = 7          # a retired source is due when its last check is at least this many calendar days old
KINDS = {"polito_course": "school", "google_drive_folder": "drive", "polito_mail": "mail"}


def retired_on(source):
    """The source's retirement day as a date, or None. Raises Rejected for a malformed value."""
    value = source.get("retired")
    if value is None:
        return None
    if source.get("kind") == "polito_mail":
        raise Rejected("retired_not_for_mail")   # mail is stopped (mail-stop), not retired: there is no weekly check
    return day_of(value, "invalid_retired_date")


def stopped_on(source):
    """The day a mail source stopped (D81) as a date, or None. Raises Rejected for a malformed value or another kind."""
    value = source.get("stopped")
    if value is None:
        return None
    if source.get("kind") != "polito_mail":
        raise Rejected("stopped_only_for_mail")   # school pages and Drive folders are retired instead (course-retire)
    return day_of(value, "invalid_stopped_date")


def is_stopped(source, today):
    day = stopped_on(source)
    return day is not None and day <= today


def day_of(value, code):
    try:
        if type(value) is not str or date.fromisoformat(value).isoformat() != value:   # only YYYY-MM-DD (not 2027-W07-6)
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise Rejected(code) from None


def is_retired(source, today):
    day = retired_on(source)
    return day is not None and day <= today


def due(source, last_check, today):
    """Is this source checked today? `last_check` is the local date of its latest complete check before today's run, or None."""
    if is_stopped(source, today):
        return False   # stopped mail: never (D81)
    if not is_retired(source, today):
        return True
    return last_check is None or (today - last_check).days >= EVERY_DAYS


# When a semester's lessons and its exam session are over (PoliTo: the winter session ends in February, the summer one
# in July). Resits in September still come through: a retired page is checked weekly.
SEMESTER_DONE = {1: (3, 1), 2: (8, 1)}   # semester -> (month, day) in the academic year's second calendar year
# Only clearly semester 1 and/or 2: "1", "2", "1-2", "1, 2", "1/2", "1 e 2", "1 and 2". Nothing else is guessed at.
PERIOD = re.compile(r"\s*([12])\s*(?:(?:-|,|/|\+|e|and)\s*([12])\s*)?", re.IGNORECASE)


def finished_on(source):
    """The day a school page's course is over, from `teaching_period` (the portal's `teachingPeriod`, kept by
    school-setup) and `academic_year`; None when either is missing or not clearly semester 1 and/or 2."""
    period, year = source.get("teaching_period"), source.get("academic_year")
    if source.get("kind") != "polito_course" or type(period) is not str or type(year) is not str:
        return None
    match = PERIOD.fullmatch(period)
    if not re.fullmatch(r"\d{4}/\d{2}", year) or not match:
        return None   # a format we have not seen: no guess (the spec only says "the semester(s)")
    month, day = SEMESTER_DONE[max(int(x) for x in match.groups() if x)]
    return date(int(year[:4]) + 1, month, day)


def local_day(value):
    return timestamp(value).astimezone().date() if value else None


def last_checks(root, before=None):
    """{source_id: local date of its latest complete check} from the ledger, read-only; checks at or after `before` are ignored
    (the report asks about the day as it was before this run). Empty when there is no ledger yet."""
    path = Paths(root).root / "data" / "state.sqlite3"
    if not path.is_file():
        return {}
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        # Only a check that read the whole list counts: a failed one must not start a new week (CLAUDE.md rule 2).
        rows = db.execute("SELECT source_id, observed_from FROM source_checks WHERE scan_state='complete'"
                          + (" AND observed_from<?" if before else ""), (before,) if before else ()).fetchall()
    finally:
        db.close()
    latest = {}
    for source_id, observed in rows:
        if source_id not in latest or observed > latest[source_id]:
            latest[source_id] = observed
    return {s: local_day(v) for s, v in latest.items()}


def run_sources(root, configuration_ref="config/sources.local.json", today=None):
    """CLI entry: the sources a run checks today, by kind, and the state of every retired or stopped one."""
    today = today or date.today()
    cfg = parse(Paths(root).input(configuration_ref).read_bytes())
    checks = last_checks(root)
    out = {"today": today.isoformat(), "school": [], "drive": [], "mail": [], "retired": [], "stopped": []}
    for s in cfg["sources"]:
        last = checks.get(s["source_id"])
        is_due = due(s, last, today)
        if is_due:
            out.setdefault(KINDS.get(s["kind"], s["kind"]), []).append(s["source_id"])   # an older kind: under its own name
        if is_retired(s, today):
            out["retired"].append({"source_id": s["source_id"], "retired": s["retired"],
                                   "last_check": last.isoformat() if last else None, "due_today": is_due,
                                   "next_check": today.isoformat() if is_due else (last + timedelta(EVERY_DAYS)).isoformat()})
        if is_stopped(s, today):
            out["stopped"].append({"source_id": s["source_id"], "stopped": s["stopped"]})
    return out
