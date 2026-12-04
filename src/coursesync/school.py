"""School-only Chrome context, owned by CourseSync; never exports authentication.

The application uses a dedicated persistent profile, not Codex's browser or the
user's Chrome profile. Passwords are entered by the user in school-login only.
"""
import json
import os
import re
import shutil
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit, urljoin

from .common import Paths, Rejected, encoded, now, sha, integer
from .collectors import school_identity, school_listing, school_news
from .storage import preflight, MAX_FILE
from .transport import SCHOOL_HOSTS, allowed_url

VERSION = "coursesync-school-chrome-1"
PORTAL = "https://didattica.polito.it/pls/portal30/"
RELOGIN = "school_needs_relogin"
# How long the remembered PoliTo sign-on may take before we conclude the login is gone.
# Usually ~1-3 s; seen at ~20 s on 2026-10-20, so 15 s gave false "please log in again".
SSO_WAIT_MS = 45000
# The browser's own reason for a page that did not open, e.g. net::ERR_CERT_DATE_INVALID (2026-10-25:
# an expired certificate on login.didattica.polito.it showed only as "navigation failed").
BROWSER_ERROR = re.compile(r"net::ERR_[A-Z0-9_]+")
# The portal's own sign-on: a signed-out browser goes to idp.polito.it and back to the target page, never
# through login.didattica.polito.it. That sign-in lasts only while the window is open (D48), so only the
# attended run uses it (D49).
SIGN_ON = "https://didattica.polito.it/Shibboleth.sso/Login?"
MAX_LIST = 16 * 1024**2
MAX_CONTAINERS = 49  # Ledger admits at most 50 batches including notices.
MAX_ENTRIES = 20000

IDENTITY_JS = """() => ({
 heading: document.querySelector('#poliCustomContent h1,#poliCustomContent h2')?.innerText || '',
 selected: [...document.querySelectorAll('select option:checked')].map(x => ({text:x.innerText,value:x.value}))
})"""
NEWS_JS = """() => {
 const area=document.querySelector('#poliCustomContent');
 if (!area) return {known:false,rows:[],pagination:false};
 const rows=[...area.querySelectorAll('table tr')].map(row => {
   const node=row.querySelector('div[id]');
   return node && /^\\d+$/.test(node.id) ? {id:node.id,text:row.innerText.replace(/\\s+/g,' ').trim()} : null;
 }).filter(Boolean);
 const empty=/no (news|announcements|notices)|nessun[oa]? (avvis|notizi)|non sono presenti/i.test(area.innerText);
 const pagination=[...area.querySelectorAll('a')].some(x=>x.rel==='next'||/^(next|successiv[oa]|avanti)$/i.test(x.innerText.trim()));
 return {known:rows.length>0||empty,rows,pagination};
}"""


def settings_for(root, configuration_ref, source_id):
    from .common import parse
    cfg = parse(Paths(root).input(configuration_ref).read_bytes())
    settings = next((s for s in cfg["sources"] if s["source_id"] == source_id), None)
    if not settings or settings["kind"] != "polito_course":
        raise Rejected("school_source_required")
    allowed_url(settings["course_entry_url"], {"didattica.polito.it"})
    if not str(settings["teaching_assignment_id"]).isdecimal():
        raise Rejected("invalid_school_id")
    return settings


def profile_directory(root):
    """Only our fixed profile is allowed. Never inspect Chrome's other files."""
    from .system import app_data
    local = app_data()   # %LOCALAPPDATA% on Windows; ~/Library/Application Support on macOS (M12, untested on a Mac)
    if local is None:
        raise Rejected("local_appdata_unavailable")
    candidate = local / "CourseSync" / "school-profile"
    for part in (candidate, *candidate.parents):
        if part.is_symlink() or (part.exists() and getattr(part, "is_junction", lambda: False)()):
            raise Rejected("school_profile_redirected")
    profile = candidate.resolve()
    project = Path(root).resolve()
    if profile.is_relative_to(project) or project.is_relative_to(profile):
        raise Rejected("school_profile_must_be_external")
    marker = profile / "coursesync-profile.json"
    expected = encoded({"owner": "CourseSync", "purpose": "school-only", "version": 1})
    try:
        profile.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        if not marker.is_file() or marker.is_symlink() or marker.read_bytes() != expected:
            raise Rejected("unowned_school_profile")
    else:
        with marker.open("xb") as stream:
            stream.write(expected)
    return profile


def list_url(settings, container="material:root"):
    query = {"p_id_inc": str(settings["teaching_assignment_id"])}
    if container != "material:root":
        if not str(container).isdecimal():
            raise Rejected("invalid_school_id")
        query["p_node"] = container
    return PORTAL + "sviluppo.filemanager.list?" + urlencode(query)


class SchoolBrowser:
    def __init__(self, root, *, headless=True, clock=now, monotonic=time.monotonic):
        self.root = Paths(root).root
        self.headless = headless
        self.clock = clock
        self.monotonic = monotonic
        self.context = self.playwright = self.lock = None
        self.sign_in_page = None   # where a check got stuck: host, path and title only (the query may hold sign-in tokens)
        self.navigation_error = None   # why a page did not open: the browser's error code and the page's host only

    def _note_navigation_error(self, error):
        found = BROWSER_ERROR.search(str(error))   # only the code: the message also holds the URL and its query
        self.navigation_error = {"error": found.group(0) if found else type(error).__name__,
                                 "host": urlsplit(self.page.url).hostname}

    def _note_sign_in_page(self):
        parts = urlsplit(self.page.url)
        try:
            title = self.page.title()
        except self.browser_error:
            title = None
        self.sign_in_page = {"host": parts.hostname, "path": parts.path, "title": title}

    def __enter__(self):
        from .guard import Mutex
        try:
            from playwright.sync_api import sync_playwright, Error
        except ImportError:
            raise Rejected("playwright_not_installed") from None
        self.browser_error = Error
        profile = profile_directory(self.root)
        self.lock = Mutex(profile)
        if not self.lock.acquired:
            self.lock.close()
            self.lock = None
            raise Rejected("school_profile_busy")
        try:
            self.playwright = sync_playwright().start()
            self.context = self.playwright.chromium.launch_persistent_context(
                user_data_dir=str(profile), channel="chrome", headless=self.headless,
                accept_downloads=False, timeout=60000,
            )
            self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
            self.page.set_default_timeout(15000)
            return self
        except Error:
            self.close()
            raise Rejected("school_chrome_launch_failed") from None

    def close(self):
        try:
            if self.context is not None:
                self.context.close()
                self.context = None
        finally:
            try:
                if self.playwright is not None:
                    self.playwright.stop()
                    self.playwright = None
            finally:
                if self.lock is not None:
                    self.lock.close()
                    self.lock = None

    def __exit__(self, *exc):
        self.close()

    def _goto(self, url, *, login=False):
        allowed_url(url, {"didattica.polito.it"})
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
            if not login:
                self.page.wait_for_url("https://didattica.polito.it/**", timeout=SSO_WAIT_MS)
        except self.browser_error as error:
            if urlsplit(self.page.url).hostname == "idp.polito.it":
                self._note_sign_in_page()
                raise Rejected(RELOGIN) from None
            self._note_navigation_error(error)
            raise Rejected("school_navigation_failed") from None
        if not login and urlsplit(self.page.url).hostname != "didattica.polito.it":
            self._note_sign_in_page()
            raise Rejected(RELOGIN)

    def _request(self, url, method="GET", *, allow_status=False):
        allowed_url(url, SCHOOL_HOSTS)
        if self.context is None:
            raise Rejected("school_context_closed")
        try:
            response = self.context.request.fetch(url, method=method,
                max_redirects=0, max_retries=0, timeout=60000,
                fail_on_status_code=False)
        except self.browser_error:
            self.close()
            raise Rejected("school_request_failed") from None
        if response.status in (301, 302, 303, 307, 308):
            response.dispose()
            raise Rejected(RELOGIN)
        if response.status != 200 and not allow_status:
            code = "school_http_" + str(response.status)
            response.dispose()
            raise Rejected(code)
        return response

    def identity(self, settings):
        try:
            self.page.locator("#poliCustomContent h1,#poliCustomContent h2").first.wait_for(state="visible")
            observed = self.page.evaluate(IDENTITY_JS)
        except self.browser_error:
            raise Rejected("school_identity_layout_unknown") from None
        return school_identity(settings, observed)

    def listing(self, settings, container="material:root"):
        response = self._request(list_url(settings, container), allow_status=True)
        try:
            if response.status in (401, 403): raise Rejected(RELOGIN)
            if response.status != 200: raise Rejected("school_http_" + str(response.status))
            if int(response.headers.get("content-length", "0")) > MAX_LIST:
                raise Rejected("response_size_limit")
            raw = response.body()
            if len(raw) > MAX_LIST:
                raise Rejected("response_size_limit")
            try:
                rows = json.loads(raw)
            except (ValueError, UnicodeError):
                raise Rejected(RELOGIN) from None
            if not isinstance(rows, list):
                raise Rejected(RELOGIN)
            return raw.decode("utf-8")
        finally:
            response.dispose()

    def login(self, settings, timeout=600, *, sign_on=False):
        integer(timeout, 1)
        if self.headless:
            raise Rejected("visible_school_login_required")
        start = settings["course_entry_url"]
        self._goto(SIGN_ON + urlencode({"target": start}) if sign_on else start, login=True)
        deadline = self.monotonic() + min(timeout, 900)
        while self.monotonic() < deadline:
            if urlsplit(self.page.url).hostname == "didattica.polito.it":
                try:
                    self.listing(settings)
                    identity = self.identity(settings)
                    return {"school_login": "verified", "source_id": settings["source_id"],
                            "identity": identity, "verified_at": self.clock()}
                except Rejected as error:
                    if error.code not in (RELOGIN, "source_identity_mismatch", "required_text", "school_selection_ambiguous"):
                        raise
            try:
                self.page.wait_for_timeout(2000)
            except self.browser_error:
                raise Rejected("school_login_cancelled") from None
        raise Rejected("school_login_timeout")

    def head(self, url):
        response = self._request(url, "HEAD", allow_status=True)
        try:
            if response.status != 200:
                return {"status": response.status, "content_length": None,
                        "last_modified": None, "etag": None, "observed_at": self.clock()}
            length = response.headers.get("content-length")
            try:
                length = int(length) if length is not None else None
                if length is not None: integer(length)
            except ValueError:
                raise Rejected("invalid_content_length") from None
            return {"status": response.status, "content_length": length,
                    "last_modified": response.headers.get("last-modified"),
                    "etag": response.headers.get("etag"), "observed_at": self.clock()}
        finally:
            response.dispose()

    def collect(self, settings, save_raw, deadline):
        self._goto(settings["course_entry_url"])
        identity = self.identity(settings)
        try:
            news_links = self.page.locator('a[href]').evaluate_all("""nodes => nodes.filter(
                x => /^(news|avvisi)$/i.test(x.innerText.trim())).map(x => x.getAttribute('href'))""")
        except self.browser_error:
            raise Rejected("school_navigation_layout_unknown") from None
        news_links = list(set(news_links))
        news_url = urljoin(self.page.url, news_links[0]) if len(news_links) == 1 else None
        if news_url: allowed_url(news_url, {"didattica.polito.it"})
        pending = [("material:root", None)]
        seen = set()
        batches, downloads, heads, gaps = [], {}, {}, []
        count = 0
        while pending:
            if self.monotonic() >= deadline:
                raise Rejected("school_collection_budget")
            container, parent = pending.pop(0)
            if container in seen or len(seen) >= MAX_CONTAINERS:
                raise Rejected("school_directory_cycle_or_limit")
            seen.add(container)
            raw = self.listing(settings, container)
            observed = self.clock()
            b, links = school_listing(raw, container, parent, observed)
            count += len(b["entries"])
            if count > MAX_ENTRIES:
                raise Rejected("school_entry_limit")
            save_raw(raw.encode("utf-8"))
            for item in b["entries"]:
                if item["kind"] == "folder":
                    pending.append((item["remote_id"], container))
                else:
                    if self.monotonic() >= deadline:
                        raise Rejected("school_collection_budget")
                    remote = item["remote_id"]
                    try:
                        head = self.head(links[remote])
                        item["metadata"]["head"] = head
                        heads[remote] = head
                    except Rejected as error:
                        if error.code in (RELOGIN, "school_request_failed", "school_context_closed"): raise
                        gaps.append({"code": "head_unavailable", "reference": remote})
            batches.append(b)
            downloads.update(links)
        if news_url is None:
            gaps.append({"code": "school_news_layout_unknown", "reference": "news:root"})
            return ({"collector_version": VERSION, "identity": identity,
                     "batches": batches, "gaps": gaps}, downloads, heads)
        self._goto(news_url)
        self.identity(settings)
        try:
            news = self.page.evaluate(NEWS_JS)
        except self.browser_error:
            raise Rejected("school_news_layout_unknown") from None
        if not news["known"] or news["pagination"]:
            gaps.append({"code": "school_news_layout_unknown", "reference": "news:root"})
        else:
            batches.append(school_news(news["rows"], self.clock()))
        return ({"collector_version": VERSION, "identity": identity,
                 "batches": batches, "gaps": gaps}, downloads, heads)

    def download(self, url, destination, head):
        expected = head.get("content_length")
        if head.get("status") != 200 or expected is None:
            raise Rejected("school_download_requires_length")
        integer(expected, 1)
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        preflight(expected, shutil.disk_usage(destination.parent).free)
        if destination.exists() or destination.with_suffix(destination.suffix + ".part").exists():
            raise Rejected("download_target_exists")
        response = self._request(url)
        try:
            headers = response.headers
            if int(headers.get("content-length", "-1")) != expected:
                raise Rejected("remote_size_changed")
            if any(head.get(key) != headers.get(header) for key, header in
                   (("etag", "etag"), ("last_modified", "last-modified")) if head.get(key) is not None):
                raise Rejected("school_revision_changed")
            data = response.body()
            if len(data) != expected or len(data) > MAX_FILE:
                raise Rejected("download_size_mismatch")
            preflight(len(data), shutil.disk_usage(destination.parent).free)
            partial = destination.with_suffix(destination.suffix + ".part")
            with partial.open("xb") as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
            partial.rename(destination)
            return {"path": str(destination), "size": len(data), "sha256": sha(data),
                    "acquired_at": self.clock()}
        finally:
            response.dispose()
