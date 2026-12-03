"""When a paused download is tried again (D69).

A failed download pauses its file at once (category "resource"), so nothing is retried in a loop. Before D69
a paused file stayed paused for good: on 2026-12-04, two Geomatics photo sets had never been downloaded,
paused after one cut-off transfer on 10 and 11 Nov, and no report said so. Now a file paused by a failure
whose cause is usually gone later (the connection, a cut-off or changed transfer, a busy server) is tried
again by a later check, at most once every RETRY_GAP and at most MAX_RETRIES times; after that, as for any
failure that needs a person (disk full, file too big, a file that is not what it claims to be, no access,
a sign-in), it waits for the user. The report lists every paused file (report.paused_files).
"""
from datetime import timedelta

from .common import now, timestamp

TEMPORARY = frozenset({
    "school_request_failed",      # the portal request failed or timed out (60 s for the whole file)
    "school_context_closed",
    "network_unavailable",        # Drive: no connection, a timeout, or cut off mid-transfer
    "incomplete_download",        # fewer bytes arrived than announced
    "download_size_mismatch",
    "remote_size_changed",        # the file was replaced between the check and the download
    "school_revision_changed",
})
TEMPORARY_HTTP = ("429", "500", "502", "503", "504")   # busy or failing server, for http_… and school_http_…
# School only: Chrome refused the file host or the native transfer never arrived; a new context resumes them (before D69).
NATIVE = frozenset({"chrome_file_host_blocked", "native_download_not_received"})
RETRY_GAP = timedelta(hours=12)   # several checks on one day try a paused file only once
MAX_RETRIES = 3                   # a file that keeps failing (e.g. too big for the 60 s school limit) then waits for the user

LAST_ATTEMPT = "SELECT state,error_code,ended_at FROM attempts WHERE task_id=? ORDER BY attempt_seq DESC LIMIT 1"
RETRIES = "SELECT count(*) AS n FROM ownership_history WHERE evidence LIKE ?"


def evidence(task_id, code, where):
    """The resume_task evidence of a D69 retry. Its fixed start is how retries are counted (retries_of)."""
    return f"D69 retry of {task_id}: paused by a temporary failure ({code}) at least 12 h ago; {where}; one new try in this check"


def retries_of(task_id):
    """(sql, args) counting the D69 retries already made for a task; resume_task records 'resume:' + evidence."""
    return RETRIES, ("resume:D69 retry of " + task_id + ":%",)


def temporary(code):
    if not isinstance(code, str):
        return False
    status = code.removeprefix("school_").removeprefix("http_") if code.startswith(("http_", "school_http_")) else None
    return code in TEMPORARY or status in TEMPORARY_HTTP


def retryable(last, retries):
    """The program will try this paused file again by itself (now or after RETRY_GAP)."""
    return bool(last) and last.get("state") == "failed" and temporary(last.get("error_code")) and retries < MAX_RETRIES


def due(last, retries, at=None):
    """last: the paused task's newest attempt as a mapping with state, error_code and ended_at (or None);
    retries: D69 retries already made. True when it may be tried again now."""
    if not retryable(last, retries) or not last.get("ended_at"):
        return False
    return timestamp(at or now()) - timestamp(last["ended_at"]) >= RETRY_GAP
