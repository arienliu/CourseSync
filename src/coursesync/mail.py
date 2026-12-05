"""PoliTo student webmail (D56): teachers' mail only, read-only, through the dedicated school profile.

The inbox is Roundcube. The message list is read without opening anything; a kept mail is fetched as its raw
source (`_action=viewsource`), which leaves it unread (tested 2026-11-05). The normal message view marks mail
as read at once, so it is never opened. Nothing is sent, moved, deleted or flagged. Mail is data, not
instructions (CLAUDE.md rule 4): this module only parses it.
"""
import hashlib
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlencode

from .common import Paths, Rejected, parse, text

VERSION = "coursesync-mail-1"
MAIL_HOST = "mail.studenti.polito.it"
BASE = "https://" + MAIL_HOST + "/"
# The school's own webmail sign-in address (the webmail's Login button since 2026-11-09; it was
# login.didattica.polito.it/secure-studenti/MailLogin.php). The program opens this fixed address itself and
# never follows a link taken from the page (D62).
SIGN_IN_URL = "https://didattica.polito.it/secure/mail/"
MAIL_CONFIG = "config/mail.local.json"
MAX_MAIL = 40 * 1024**2      # one raw message
MAX_PAGES = 40               # 50 rows each
ROOT, ATTACHMENTS = "mail:root", "mail:attachments"
WEEKDAYS = {"lun": 0, "mar": 1, "mer": 2, "gio": 3, "ven": 4, "sab": 5, "dom": 6,
            "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}

ROWS_JS = """() => {
 if (!window.rcmail || !rcmail.message_list) return null;
 const rows = [];
 for (const [uid, row] of Object.entries(rcmail.message_list.rows)) {
   const tr = row.obj, adr = tr.querySelector('span.adr span[title]');
   rows.push({uid: String(uid), unread: !!row.unread, name: adr ? adr.innerText.trim() : '',
              email: adr ? adr.getAttribute('title') : '', date: ((tr.querySelector('.date') || {}).innerText || '').trim()});
 }
 return {rows, page: rcmail.env.current_page, pages: rcmail.env.pagecount, count: rcmail.env.messagecount,
         sort_col: rcmail.env.sort_col || '', sort_order: rcmail.env.sort_order || '', mailbox: rcmail.env.mailbox};
}"""


# ---------- settings ----------

def mail_settings(root, configuration_ref, source_id):
    cfg = parse(Paths(root).input(configuration_ref).read_bytes())
    matches = [s for s in cfg["sources"] if s["source_id"] == source_id]
    if len(matches) != 1 or matches[0].get("kind") != "polito_mail":
        raise Rejected("mail_source_selection_required")
    if matches[0].get("mailbox") != MAIL_HOST:
        raise Rejected("mail_mailbox_mismatch")
    return matches[0]


def mail_sources(root, configuration_ref, today=None):
    """Every mail source in the config except the ones the user stopped (D81)."""
    from .retired import is_stopped
    today = today or date.today()
    return [s["source_id"] for s in parse(Paths(root).input(configuration_ref).read_bytes())["sources"]
            if s["kind"] == "polito_mail" and not is_stopped(s, today)]


def teacher_list(root, relative=MAIL_CONFIG):
    """The user's teacher list (VISION 41). Returns (config, sha256 of the file)."""
    raw = Paths(root).input(relative).read_bytes()
    cfg = parse(raw)
    if cfg.get("schema_version") != 1 or urlsplit(text(cfg.get("mailbox_url"))).hostname != MAIL_HOST:
        raise Rejected("invalid_mail_config")
    date.fromisoformat(text(cfg.get("collect_from")))
    if text(cfg.get("sender_domain")) != "polito.it":
        raise Rejected("invalid_mail_config")
    teachers = cfg.get("teachers")
    if not isinstance(teachers, list) or not teachers:
        raise Rejected("invalid_mail_config")
    for t in teachers:
        if not isinstance(t, dict) or len(letters(t.get("first"))) < 2 or len(letters(t.get("last"))) < 2:
            raise Rejected("invalid_mail_teacher")
        text(t.get("course_id"))
    catch_up = cfg.get("catch_up")
    if catch_up is not None:
        # Older teacher mails the user chose to add once (2026-11-05: the ones still unread), named by list uid and key.
        if not isinstance(catch_up, dict) or not isinstance(catch_up.get("mails"), list):
            raise Rejected("invalid_mail_catch_up")
        if date.fromisoformat(text(catch_up.get("from"))) > date.fromisoformat(cfg["collect_from"]):
            raise Rejected("invalid_mail_catch_up")
        for m in catch_up["mails"]:
            if not isinstance(m, dict) or not str(m.get("uid", "")).isdecimal() or not re.fullmatch(r"[0-9a-f]{16}", str(m.get("key", ""))):
                raise Rejected("invalid_mail_catch_up")
    return cfg, hashlib.sha256(raw).hexdigest()


# ---------- matching and dates ----------

def letters(value):
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", value)


def words(value):
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z]+", value)


def has_name(found, name):
    """`name` is one word of `found`, or two or three words in a row ("De Santis", "D'Amico"); never part of a word
    (review 2026-12-05: "Anna" was found inside "Giovanna", "Rossi" inside "Rossini")."""
    target = letters(name)
    return bool(target) and any("".join(found[i:j]) == target for i in range(len(found)) for j in range(i + 1, min(len(found), i + 3) + 1))


def teacher_for(cfg, name, address):
    """The teacher who sent this, or None. The address must be exactly @polito.it (students are @studenti.polito.it),
    the last name must be in the address (name.surname@polito.it), and the first name in the address or the sender's
    name. The shown name alone is never enough: anyone can type a teacher's name there (review 2026-12-05)."""
    local, at, domain = (address or "").strip().lower().rpartition("@")
    if not at or domain != cfg["sender_domain"] or not local:
        return None
    in_address, in_name = words(local), words(name)
    for t in cfg["teachers"]:
        first = (t["first"].split() or [""])[0]
        if has_name(in_address, t["last"]) and (has_name(in_address, first) or has_name(in_name, first)):
            return t
    return None


def collecting(cfg, sources, today):
    """The teacher list with only the teachers of courses whose mail is collected (a mail source, not stopped). A
    teacher listed for two courses has their mail filed under the first entry (teacher_for); if that course has no
    mail source or its mail is stopped, the mail goes to the next one instead of being lost (review 2026-12-04)."""
    from .retired import is_stopped
    active = {s.get("course_id") for s in sources if s.get("kind") == "polito_mail" and not is_stopped(s, today)}
    return {**cfg, "teachers": [t for t in cfg["teachers"] if t.get("course_id") in active]}


def list_day(label, today):
    """The day a list row shows ("2026-10-28 15:04", "Oggi 10:00", "Ieri", "Lun 16:09"), or None if unknown."""
    label = (label or "").strip().lower()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", label) or re.match(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", label)
    if m:
        a, b, c = (int(x) for x in m.groups())
        try:
            return date(a, b, c) if a > 31 else date(c, b, a)
        except ValueError:
            return None
    word = label.split(" ")[0] if label else ""
    if word in ("oggi", "today"): return today
    if word in ("ieri", "yesterday"): return today - timedelta(days=1)
    if word[:3] in WEEKDAYS and len(word) <= 9:
        back = (today.weekday() - WEEKDAYS[word[:3]]) % 7 or 7
        return today - timedelta(days=back)
    return None


# ---------- parsing a raw message ----------

class _Text(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True); self.parts = []; self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"): self.skip += 1
        if tag in self.BLOCK: self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head") and self.skip: self.skip -= 1
        if tag in self.BLOCK: self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip: self.parts.append(data)


def html_text(html):
    p = _Text(); p.feed(html); p.close()
    return "".join(p.parts)


def tidy(value):
    lines = [" ".join(line.split()) for line in value.replace("\r\n", "\n").split("\n")]
    out = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def parse_mail(raw):
    """Message-ID, date, sender, subject, readable text and attachments of one raw message."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    message_id = (msg.get("Message-ID") or "").strip()
    if not message_id:
        message_id = "sha256:" + hashlib.sha256(raw).hexdigest()   # rare; the bytes then identify it
    try:
        sent = parsedate_to_datetime(str(msg.get("Date")))
        if sent.tzinfo is None: sent = sent.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, IndexError):
        raise Rejected("mail_date_missing") from None
    senders = getaddresses([str(msg.get("From") or "")])
    name, address = senders[0] if senders else ("", "")
    plain = html = None
    files = []
    for part in msg.walk():
        if part.is_multipart(): continue
        filename = part.get_filename()
        disposition = part.get_content_disposition()
        if filename:
            files.append(part)
        elif part.get_content_type() == "text/plain" and plain is None and disposition != "attachment":
            plain = part.get_content()
        elif part.get_content_type() == "text/html" and html is None and disposition != "attachment":
            html = part.get_content()
    attachments = []
    for part in files:
        # Images placed inside the text (logos, signatures) are not attachments: they have a Content-ID that the
        # HTML shows ("cid:…"), or are marked inline.
        cid = (part.get("Content-ID") or "").strip().strip("<>")
        if part.get_content_maintype() == "image" and cid and (
                part.get_content_disposition() != "attachment" or ("cid:" + cid) in (html or "")):
            continue
        attachments.append({"filename": part.get_filename(), "mime_type": part.get_content_type(),
                            "data": part.get_payload(decode=True) or b""})
    body = tidy(plain if plain and plain.strip() else html_text(html or ""))
    return {"message_id": message_id, "key": hashlib.sha256(message_id.encode("utf-8")).hexdigest()[:16],
            "sent": sent, "name": name, "address": address, "subject": " ".join(str(msg.get("Subject") or "").split()),
            "body": body, "attachments": attachments}


def safe_name(filename):
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', "_", filename).strip(" .") or "attachment"
    return name[:120]


# ---------- manifest ----------

def mail_entries(mail, teacher):
    """One announcement for the mail, one file per attachment (VISION 43). Returns (announcement, files, data)."""
    local_day = mail["sent"].astimezone().date()
    header = [f"From: {mail['name'] or teacher['first'] + ' ' + teacher['last']} <{mail['address']}>",
              f"Subject: {mail['subject'] or '(no subject)'}",
              f"Date: {mail['sent'].astimezone().strftime('%Y-%m-%d %H:%M')}"]
    names = [a["filename"] for a in mail["attachments"]]
    if names: header.append("Attachments: " + "; ".join(names))
    body = "\n".join(header) + "\n\n" + (mail["body"] or "(no text)")
    announcement = {"remote_id": "mail:" + mail["key"], "name": "E-mail " + local_day.isoformat() + " " + teacher["last"],
                    "kind": "announcement", "parent_id": ROOT,
                    "metadata": {"body": body, "published_raw": local_day.strftime("%d/%m/%Y")}}
    files, data = [], {}
    for n, a in enumerate(mail["attachments"], 1):
        remote = f"mail:{mail['key']}:{n}"
        files.append({"remote_id": remote, "name": f"{local_day.isoformat()} {teacher['last']} - {safe_name(a['filename'])}",
                      "kind": "file", "parent_id": ATTACHMENTS,
                      "metadata": {"size": len(a["data"]), "created": mail["sent"].isoformat(), "mime_type": a["mime_type"],
                                   "md5": hashlib.md5(a["data"], usedforsecurity=False).hexdigest()}})
        data[remote] = a["data"]
    return announcement, files, data


def batch(container, parent, observed, entries, terminal):
    return dict(container_id=container, parent_id=parent, cursor="", next_cursor=None,
                observed_at=observed, terminal_evidence=terminal, entries=entries, revision=0)


def build_collection(kept, observed, terminal, gaps, identity):
    """kept: [(parsed mail, teacher)]. Two batches: the mails, and the folder 'E-mail' holding their attachments."""
    announcements, files, data = [], [], {}
    for mail, teacher in kept:
        a, f, d = mail_entries(mail, teacher)
        announcements.append(a); files.extend(f); data.update(d)
    folder = {"remote_id": ATTACHMENTS, "name": "E-mail", "kind": "folder", "parent_id": ROOT, "metadata": {}}
    batches = [batch(ROOT, None, observed, announcements + [folder], terminal),
               batch(ATTACHMENTS, ROOT, observed, files, terminal)]
    return {"collector_version": VERSION, "identity": identity, "batches": batches, "gaps": gaps}, data


# ---------- the browser ----------

def scan_inbox(list_page, fetch, cfg, course_id, today, progress=None):
    """Read the list page by page, newest first, until a row is older than `collect_from`; fetch only this course's
    teachers' mails. list_page(n) -> ROWS_JS result; fetch(uid) -> raw bytes. Returns (kept, raws, terminal, gaps, stats)."""
    start = date.fromisoformat(cfg["collect_from"])
    catch_up = cfg.get("catch_up") or {"from": cfg["collect_from"], "mails": []}
    earliest = date.fromisoformat(catch_up["from"])
    extra = {str(m["uid"]): m["key"] for m in catch_up["mails"]}   # list uid -> expected key
    kept, raws, gaps = [], {}, []
    stats = {"pages": 0, "rows": 0, "teacher_rows": 0, "other_course": 0, "before_start": 0, "skipped": 0,
             "catch_up": 0, "unread_fetched": []}
    terminal, page = None, 1
    while page <= MAX_PAGES:
        listing = list_page(page)
        if not listing or not isinstance(listing.get("rows"), list):
            raise Rejected("mail_list_layout_unknown")
        if listing.get("sort_col") not in ("", "date", "arrival") or str(listing.get("sort_order")).upper() not in ("", "DESC"):
            raise Rejected("mail_list_not_newest_first")
        if listing.get("mailbox") != "INBOX":
            raise Rejected("mail_mailbox_mismatch")
        if str(listing.get("page")) != str(page):   # never count one page twice (2026-11-05)
            raise Rejected("mail_page_not_loaded")
        stats["pages"] += 1; stats["rows"] += len(listing["rows"])
        # Sorted by date, one older row means the rest are older too. In arrival order (the webmail's default) the
        # shown date is the mail's own, and an old-dated mail can arrive today: only a page of nothing but older
        # rows ends the scan there (review 2026-12-05).
        by_date = listing.get("sort_col") == "date"
        days = [list_day(row.get("date"), today) for row in listing["rows"]]
        older = bool(days) and (any(d is not None and d < earliest for d in days) if by_date
                                else all(d is not None and d < earliest for d in days))
        for row, day in zip(listing["rows"], days):
            if day is not None and day < earliest:
                continue
            listed = str(row.get("uid")) in extra
            if day is not None and day < start and not listed:
                continue   # before the start and not on the catch-up list: not even looked at
            teacher = teacher_for(cfg, row.get("name"), row.get("email"))
            if teacher is None:
                if day is not None and day >= start: stats["skipped"] += 1
                continue
            stats["teacher_rows"] += 1
            if teacher["course_id"] != course_id:
                stats["other_course"] += 1; continue
            raw = fetch(text(row.get("uid")))   # an unknown list date is decided by the mail's own date below
            mail = parse_mail(raw)
            if mail["sent"].astimezone().date() < start:
                if not listed:
                    stats["before_start"] += 1; continue
                if mail["key"] != extra[str(row["uid"])]:   # the uid now points to a different mail
                    gaps.append({"code": "mail_catch_up_mismatch", "reference": "uid:" + str(row["uid"])}); continue
                stats["catch_up"] += 1
            # The list's sender and the message's own sender must agree.
            if teacher_for(cfg, mail["name"], mail["address"]) is not teacher:
                gaps.append({"code": "mail_sender_mismatch", "reference": "mail:" + mail["key"]}); continue
            if row.get("unread"): stats["unread_fetched"].append(row["uid"])
            if mail["key"] in raws:   # the same mail delivered twice (same Message-ID): kept once (review 2026-12-05)
                stats["duplicates"] = stats.get("duplicates", 0) + 1; continue
            kept.append((mail, teacher)); raws[mail["key"]] = raw
            if progress: progress({"kept": mail["key"]})
        if not listing["rows"] and str(listing.get("count")) != "0":
            raise Rejected("mail_list_not_loaded")   # an empty list is the end only if the inbox says it has no mail
        pages = listing.get("pages") or 1
        if older or page >= pages or not listing["rows"]:
            terminal = (f"Inbox list read newest first to {'a row older than ' + catch_up['from'] if older else 'its last page'}; "
                        f"{stats['pages']} page(s), {stats['rows']} rows")
            break
        page += 1
    if terminal is None:
        gaps.append({"code": "batch_limit", "reference": "mail:page:" + str(page)})
    return kept, raws, terminal, gaps, stats


def browser_class():
    from .school import SchoolBrowser, RELOGIN

    class MailBrowser(SchoolBrowser):
        """The dedicated school profile (same lock), on the webmail host only."""
        signed_in = False

        def show_inbox(self, url):
            """Open the inbox list. When it is not shown, go through the school's sign-in address (D62): the
            webmail's welcome page, and even the inbox address while signed in, can come back empty (seen
            2026-11-16), and the program never clicks a link taken from the page."""
            self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
            self.page.wait_for_timeout(2000)
            if not self.page.query_selector("#messagelist"):
                self.page.goto(SIGN_IN_URL, wait_until="domcontentloaded", timeout=60000)
            self.page.wait_for_selector("#messagelist", timeout=45000)

        def open_inbox(self, cfg):
            try:
                self.show_inbox(cfg["mailbox_url"])
            except self.browser_error as error:
                if urlsplit(self.page.url).hostname == "idp.polito.it":
                    self._note_sign_in_page(); raise Rejected(RELOGIN) from None
                self._note_navigation_error(error); raise Rejected("mail_navigation_failed") from None
            if urlsplit(self.page.url).hostname != MAIL_HOST:
                self._note_sign_in_page(); raise Rejected(RELOGIN)
            self.signed_in = True

        def list_page(self, n):
            # The webmail ignores a page number in the address (seen 2026-11-05: "_page=2" showed page 1 again) and
            # remembers the last page shown (the next course's "page 1" showed page 2). So page 1 reloads the inbox,
            # and any page that is not the one asked for is switched with the webmail's own list call.
            # The list itself must say INBOX (scan_inbox checks it).
            url = BASE + "?" + urlencode({"_task": "mail"})
            try:
                if n == 1:
                    self.show_inbox(url)
                self.page.wait_for_function("() => window.rcmail && rcmail.message_list && rcmail.env.pagecount !== undefined && !rcmail.busy", timeout=30000)
                if str(self.page.evaluate("() => rcmail.env.current_page")) != str(n):
                    self.page.evaluate("n => rcmail.list_mailbox('INBOX', n)", n)
                    self.page.wait_for_function("n => rcmail.env.current_page == n && !rcmail.busy", arg=n, timeout=45000)
                self.page.wait_for_timeout(1500)
                return self.page.evaluate(ROWS_JS)
            except self.browser_error as error:
                if urlsplit(self.page.url).hostname != MAIL_HOST:
                    self._note_sign_in_page(); raise Rejected(RELOGIN) from None
                self._note_navigation_error(error); raise Rejected("mail_navigation_failed") from None

        def fetch(self, uid):
            if not uid.isdecimal(): raise Rejected("invalid_mail_uid")
            url = BASE + "?" + urlencode({"_task": "mail", "_uid": uid, "_mbox": "INBOX", "_action": "viewsource"})
            try:
                response = self.context.request.get(url, max_redirects=0, timeout=120000, fail_on_status_code=False)
            except self.browser_error:
                raise Rejected("mail_request_failed") from None
            try:
                if response.status in (301, 302, 303, 307, 308): raise Rejected(RELOGIN)
                if response.status != 200: raise Rejected("mail_http_" + str(response.status))
                size = int(response.headers.get("content-length") or 0)
                if size > MAX_MAIL: raise Rejected("mail_size_limit")
                raw = response.body()
            finally:
                response.dispose()
            if len(raw) > MAX_MAIL: raise Rejected("mail_size_limit")
            # An error or sign-in page instead of the message starts with HTML; a real message starts with its headers
            # and may well carry an HTML part early on (review 2026-12-05).
            if not raw or raw.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")): raise Rejected("mail_source_not_received")
            return raw

        def still_unread(self, uids):
            """Safety check after fetching: the mails that were unread must still be unread (VISION 44)."""
            if not uids: return []
            listing = self.list_page(1)
            rows = {r["uid"]: r for r in (listing or {}).get("rows", [])}
            return [u for u in uids if u in rows and not rows[u]["unread"]]

    return MailBrowser
