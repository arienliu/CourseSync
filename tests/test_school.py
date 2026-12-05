import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from coursesync.common import Rejected, encoded, sha
from coursesync.school import SchoolBrowser, profile_directory, list_url, RELOGIN
from coursesync.school_runtime import collect_school, download_school, school_check
import test_m2 as fixtures


class Response:
    def __init__(self, body=b"[]", status=200, headers=None):
        self.data, self.status = body, status
        self.headers = headers or {"content-length": str(len(body))}
        self.disposed = False

    def body(self): return self.data
    def dispose(self): self.disposed = True


class SchoolCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="coursesync-school-")
        self.base = Path(self.temp.name).resolve()   # macOS: the temp folder is under /var, a link to /private/var
        self.root = self.base / "project"; self.root.mkdir()
        self.browser = SchoolBrowser(self.root, clock=lambda: "2026-10-19T10:00:00.000Z")
        self.browser.browser_error = RuntimeError
        self.calls = []

    def tearDown(self): self.temp.cleanup()

    def request(self, response):
        def fetch(url, **kwargs):
            self.calls.append((url, kwargs)); return response
        self.browser.context = SimpleNamespace(request=SimpleNamespace(fetch=fetch))

    def test_profile_is_dedicated_and_external(self):
        with patch("coursesync.system.app_data", return_value=self.base / "local"):   # LOCALAPPDATA, on any system
            profile = profile_directory(self.root)
            self.assertFalse(profile.is_relative_to(self.root))
            self.assertEqual(profile, profile_directory(self.root))
            self.assertEqual(profile.name, "school-profile")

    def test_refuse_unmarked_existing_profile(self):
        local = self.base / "local"
        (local / "CourseSync/school-profile").mkdir(parents=True)
        with patch("coursesync.system.app_data", return_value=local), self.assertRaisesRegex(Rejected, "unowned_school_profile"):
            profile_directory(self.root)

    def test_refuse_profile_inside_project(self):
        with patch("coursesync.system.app_data", return_value=self.root / "local"), self.assertRaisesRegex(Rejected, "school_profile_must_be_external"):
            profile_directory(self.root)

    def test_list_address_pins_assignment_and_parent(self):
        url = list_url({"teaching_assignment_id": "123456"}, "123")
        self.assertEqual(parse_qs(urlsplit(url).query), {"p_id_inc": ["123456"], "p_node": ["123"]})
        with self.assertRaises(Rejected): list_url({"teaching_assignment_id": "100"}, "../elsewhere")

    def test_html_requires_login_without_retry(self):
        response = Response(b"<html>Sign in</html>"); self.request(response)
        with self.assertRaisesRegex(Rejected, RELOGIN): self.browser.listing({"teaching_assignment_id": "100"})
        self.assertEqual(len(self.calls), 1); self.assertTrue(response.disposed)
        self.assertEqual(self.calls[0][1]["max_redirects"], 0)
        self.assertEqual(self.calls[0][1]["max_retries"], 0)

    def test_json_object_is_not_empty_directory(self):
        self.request(Response(b'{"error":"login"}'))
        with self.assertRaisesRegex(Rejected, RELOGIN): self.browser.listing({"teaching_assignment_id": "100"})

    def test_auth_redirect_not_followed(self):
        response = Response(status=302, headers={"location": "https://idp.polito.it/"}); self.request(response)
        with self.assertRaisesRegex(Rejected, RELOGIN): self.browser.head("https://file.didattica.polito.it/dl/MATDID/1")
        self.assertEqual(len(self.calls), 1); self.assertTrue(response.disposed)

    def test_listing_forbidden_needs_login_but_file_forbidden_is_per_resource(self):
        response = Response(status=403); self.request(response)
        head = self.browser.head("https://file.didattica.polito.it/dl/MATDID/1")
        self.assertEqual(head["status"], 403); self.assertIsNone(head["content_length"])
        response = Response(status=403); self.request(response)
        with self.assertRaisesRegex(Rejected, RELOGIN): self.browser.listing({"teaching_assignment_id": "100"})
        self.assertTrue(response.disposed)

    def test_head_retains_current_etag(self):
        response = Response(headers={"content-length": "194301", "last-modified": "date", "etag": '"abc"'})
        self.request(response)
        head = self.browser.head("https://file.didattica.polito.it/dl/MATDID/1")
        self.assertEqual(head["etag"], '"abc"'); self.assertEqual(head["content_length"], 194301)
        self.assertEqual(head["observed_at"], "2026-10-19T10:00:00.000Z")
        self.assertEqual(self.calls[0][1]["method"], "HEAD"); self.assertTrue(response.disposed)

    def test_program_download_exact_file_and_receipt(self):
        data = fixtures.PDF
        response = Response(data, headers={"content-length": str(len(data)), "etag": '"x"'})
        self.request(response); destination = self.root / "staging/A1/original.pdf"
        result = self.browser.download("https://file.didattica.polito.it/dl/MATDID/1", destination,
            {"status": 200, "content_length": len(data), "etag": '"x"'})
        self.assertEqual(destination.read_bytes(), data); self.assertEqual(result["sha256"], sha(data))
        self.assertFalse(destination.with_suffix(".pdf.part").exists()); self.assertTrue(response.disposed)

    def test_changed_get_revision_not_published(self):
        data = fixtures.PDF
        response = Response(data, headers={"content-length": str(len(data)), "etag": '"changed"'})
        self.request(response); destination = self.root / "staging/A1/original.pdf"
        with self.assertRaisesRegex(Rejected, "school_revision_changed"):
            self.browser.download("https://file.didattica.polito.it/dl/MATDID/1", destination,
                {"status": 200, "content_length": len(data), "etag": '"old"'})
        self.assertFalse(destination.exists()); self.assertTrue(response.disposed)

    def test_download_requires_head_before_get(self):
        self.request(Response())
        with self.assertRaisesRegex(Rejected, "school_download_requires_length"):
            self.browser.download("https://file.didattica.polito.it/dl/MATDID/1", self.root / "file.pdf", {"status": 200})
        self.assertFalse(self.calls)

    def test_recursive_listing_heads_and_news(self):
        settings = {"course_code": "01TEST", "academic_year": "2026/27", "teaching_assignment_id": "100",
                    "course_entry_url": "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100"}
        def row(key, folder, parent):
            return {"key": key, "name": key + ("" if folder else ".pdf"), "isDirectory": folder,
                    "parent": parent, "created": "today", "size": 1, "contentType": None,
                    "url": None if folder else "https://file.didattica.polito.it/dl/MATDID/" + key}
        roots = {"material:root": [row("2", True, "0"), row("1", False, "0")], "2": [row("3", False, "2")]}
        self.browser._goto = lambda *a, **kw: None
        self.browser.identity = lambda s: {"course_code": "01TEST", "academic_year": "2026/27", "teaching_assignment_id": "100", "evidence": "fixture"}
        self.browser.listing = lambda s, container: json.dumps(roots[container])
        observed_heads = []
        def head(url):
            observed_heads.append(url)
            return {"status": 200, "content_length": 1, "last_modified": None, "etag": '"x"', "observed_at": self.browser.clock()}
        self.browser.head = head
        self.browser.page = SimpleNamespace(url=settings["course_entry_url"], locator=lambda selector: SimpleNamespace(evaluate_all=lambda expression: ["sviluppo.pagina_corso_2023.main?t=1"]), evaluate=lambda expression: {"known": True, "rows": [{"id": "99", "text": "A notice [19/10/2026]"}], "pagination": False})
        raw = []; collection, links, heads = self.browser.collect(settings, raw.append, float("inf"))
        self.assertEqual(set(links), {"1", "3"}); self.assertEqual(len(observed_heads), 2)
        self.assertEqual(len(collection["batches"]), 3); self.assertEqual(len(raw), 2)
        self.assertEqual(collection["batches"][-1]["entries"][0]["metadata"]["body"], "A notice [19/10/2026]")

    def test_relogin_status_is_first_and_shared_session_not_retried(self):
        cfg = {"sources": [{"source_id": key, "kind": "polito_course", "teaching_assignment_id": "100",
            "course_entry_url": "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100"}
            for key in ("one", "two")]}
        (self.root / "config").mkdir(); (self.root / "config/test.json").write_bytes(encoded(cfg))
        events = []
        class FakeSession:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, op, **fields):
                events.append(op)
                return {"admission_state": "accepted", "run_id": "RUNtest", "check_id": "CKtest",
                        "configuration_revision": "config", "collection_attempt_id": "CAtest", "state": "partial"}
        class ExpiredBrowser:
            def __init__(self, headless=True): self.headless = headless
            def __enter__(self): events.append("browser_open" if self.headless else "visible_open"); return self
            def __exit__(self, *args): pass
            def close(self): pass
            def collect(self, *args): raise Rejected(RELOGIN)
            def login(self, *args): raise Rejected("school_login_timeout")   # the visible window does not sign in either
        with patch('coursesync.school_runtime.Session', side_effect=lambda root: FakeSession()), patch('coursesync.school_runtime.SchoolBrowser', side_effect=lambda root, **kw: ExpiredBrowser(**kw)):
            result = school_check(self.root, "config/test.json", ["one", "two"])
        self.assertTrue(Path(result["status_path"]).read_text(encoding="utf-8").startswith("学校需要重新登录"))
        self.assertEqual(result["sources"][1]["state"], "skipped")
        self.assertEqual((events.count("browser_open"), events.count("visible_open")), (1, 1))   # one visible try, no more
        self.assertEqual(result["sources"][0]["auto_sign_in"], {"state": "failed", "reason_code": "school_login_timeout"})

    def test_visible_sign_in_by_itself_then_retry(self):
        # 2026-10-23: the hidden check stopped at the sign-in page; a visible window of the same profile signed in alone
        cfg = {"sources": [{"source_id": key, "kind": "polito_course", "teaching_assignment_id": "100",
            "course_entry_url": "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100"}
            for key in ("one", "two")]}
        (self.root / "config").mkdir(); (self.root / "config/test.json").write_bytes(encoded(cfg))
        submitted, tries = [], {"one": 0, "two": 0}
        class FakeSession:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, op, **fields):
                submitted.append((op, fields.get("source_id"), fields.get("evidence", "")))
                return {"admission_state": "accepted", "run_id": "RUNtest", "state": "partial"}
        stuck = {"host": "idp.polito.it", "path": "/idp/profile/SAML2/Redirect/SSO", "title": "Accesso"}
        def collect(session, root, cfg_ref, source, limit, ids, deadline):
            tries[source] += 1
            if source == "one" and tries[source] == 1:
                return {"collection": {"state": "failed", "reason_code": RELOGIN}, "error": RELOGIN, "sign_in_page": stuck}, []
            return {"collection": {"scan_state": "complete"}}, []
        proof = {"school_login": "verified", "proof_path": "data/collection/login/x.json", "source_id": "one"}
        with patch('coursesync.school_runtime.Session', side_effect=lambda root: FakeSession()), \
             patch('coursesync.school_runtime.collect_source', side_effect=collect), \
             patch('coursesync.school_runtime.school_login', return_value=proof) as login, \
             patch('coursesync.school_runtime.wait_for_retry') as wait:
            result = school_check(self.root, "config/test.json", ["one", "two"])
        self.assertEqual(login.call_args.kwargs["timeout"], 60)
        wait.assert_called_once_with(self.root, "one")   # waits for the ledger's retry time before retrying
        resumes = [s for s in submitted if s[0] == "resume_source"]
        self.assertEqual([s[1] for s in resumes], ["one"]); self.assertIn("signed in by itself", resumes[0][2])
        self.assertEqual(tries, {"one": 2, "two": 1})   # retried once, then the next page as usual
        self.assertEqual(result["warnings"], [])
        first = result["sources"][0]
        self.assertEqual((first["sign_in_page"], first["auto_sign_in"]["state"], first["collection"]["scan_state"]), (stuck, "signed_in", "complete"))

    def test_refused_retry_keeps_the_stuck_page_and_the_sign_in_try(self):
        # 2026-10-27: the retry after the window signed in by itself was refused (retry_wait) and the result
        # showed only "blocked", hiding that the sign-in had worked
        cfg = {"sources": [{"source_id": "one", "kind": "polito_course", "teaching_assignment_id": "100",
            "course_entry_url": "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100"}]}
        (self.root / "config").mkdir(); (self.root / "config/test.json").write_bytes(encoded(cfg))
        class FakeSession:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, op, **fields): return {"admission_state": "accepted", "run_id": "RUNtest", "state": "partial"}
        stuck = {"host": "idp.polito.it", "path": "/idp/profile/SAML2/Redirect/SSO", "title": "Accesso"}
        tries = []
        def collect(*args):
            tries.append(1)
            if len(tries) == 1:
                return {"collection": {"state": "failed"}, "error": RELOGIN, "sign_in_page": stuck}, []
            raise Rejected("retry_wait")
        signed_in = {"state": "signed_in", "proof_path": "data/collection/login/x.json"}
        with patch('coursesync.school_runtime.Session', side_effect=lambda root: FakeSession()), \
             patch('coursesync.school_runtime.collect_source', side_effect=collect), \
             patch('coursesync.school_runtime.sign_in_visibly', return_value=signed_in):
            result = school_check(self.root, "config/test.json", ["one"])
        self.assertEqual(result["sources"], [{"source_id": "one", "sign_in_page": stuck, "auto_sign_in": signed_in,
                                              "state": "blocked", "reason_code": "retry_wait"}])

    def test_stuck_sign_in_page_is_noted_without_its_query(self):
        class Page:
            url = "https://idp.polito.it/idp/profile/SAML2/Redirect/SSO?SAMLRequest=SECRET&execution=e1s1"
            def goto(self, *args, **kwargs): pass
            def wait_for_url(self, *args, **kwargs): raise RuntimeError("timeout")
            def title(self): return "Accesso"
        self.browser.page = Page()
        with self.assertRaisesRegex(Rejected, RELOGIN):
            self.browser._goto("https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100")
        self.assertEqual(self.browser.sign_in_page, {"host": "idp.polito.it", "path": "/idp/profile/SAML2/Redirect/SSO", "title": "Accesso"})
        self.assertNotIn("SECRET", json.dumps(self.browser.sign_in_page))

    def test_browser_error_is_kept_without_the_url(self):
        # 2026-10-25: an expired certificate on login.didattica.polito.it showed only as "navigation failed"
        class Page:
            url = "chrome-error://chromewebdata/"
            def goto(self, url, **kwargs): raise RuntimeError("Page.goto: net::ERR_CERT_DATE_INVALID at " + url + "&token=SECRET")
        self.browser.page = Page()
        with self.assertRaisesRegex(Rejected, "school_navigation_failed"):
            self.browser._goto("https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100")
        self.assertEqual(self.browser.navigation_error, {"error": "net::ERR_CERT_DATE_INVALID", "host": "chromewebdata"})
        self.assertNotIn("SECRET", json.dumps(self.browser.navigation_error))
        self.assertIsNone(self.browser.sign_in_page)

    def test_browser_error_without_a_code_keeps_its_type(self):
        class Page:
            url = "https://www.polito.it/"
            def goto(self, *args, **kwargs): pass
            def wait_for_url(self, *args, **kwargs): raise RuntimeError("Timeout 45000ms exceeded.")
        self.browser.page = Page()
        with self.assertRaisesRegex(Rejected, "school_navigation_failed"):
            self.browser._goto("https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100")
        self.assertEqual(self.browser.navigation_error, {"error": "RuntimeError", "host": "www.polito.it"})

    def test_browser_error_reaches_result_and_status_log(self):
        cfg = {"sources": [{"source_id": key, "kind": "polito_course", "teaching_assignment_id": "100",
            "course_entry_url": "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100"}
            for key in ("one", "two")]}
        (self.root / "config").mkdir(); (self.root / "config/test.json").write_bytes(encoded(cfg))
        class FakeSession:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, op, **fields): return {"admission_state": "accepted", "run_id": "RUNtest", "state": "partial"}
        failed = {"error": "net::ERR_CERT_DATE_INVALID", "host": "chromewebdata"}
        def collect(session, root, cfg_ref, source, limit, ids, deadline):
            if source == "one":
                return {"collection": {"state": "failed", "reason_code": "school_navigation_failed"},
                        "error": "school_navigation_failed", "navigation_error": failed}, []
            return {"collection": {"scan_state": "complete"}}, []
        with patch('coursesync.school_runtime.Session', side_effect=lambda root: FakeSession()), \
             patch('coursesync.school_runtime.collect_source', side_effect=collect):
            result = school_check(self.root, "config/test.json", ["one", "two"])
        self.assertEqual(result["sources"][0]["navigation_error"], failed)
        self.assertNotIn("navigation_error", result["sources"][1])
        status = Path(result["status_path"]).read_text(encoding="utf-8")
        self.assertIn("one：见回执 — browser error net::ERR_CERT_DATE_INVALID", status)

    def test_unattended_check_lists_every_page_before_downloading(self):
        # D60: pages are listed with no downloads; then one hidden browser fetches small files first, and a
        # request that closes it gets a new one for the next page. Each download browser opens a course page
        # first: the school's file server refuses (403) a browser that has not (seen 2026-11-16).
        cfg = {"sources": [{"source_id": key, "kind": "polito_course", "teaching_assignment_id": "100",
            "course_entry_url": "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100"}
            for key in ("one", "two")]}
        (self.root / "config").mkdir(); (self.root / "config/test.json").write_bytes(encoded(cfg))
        events, browsers = [], []
        class FakeSession:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, op, **fields): return {"admission_state": "accepted", "run_id": "RUNtest", "state": "partial"}
        class Hidden:
            def __init__(self, root): self.context = "open"; browsers.append(self)
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def _goto(self, url): events.append(("open page", url[-12:]))
            def close(self): self.context = None
        def collect(session, root, cfg_ref, source, limit, ids, deadline):
            events.append(("collect", source, limit))
            return {"collection": {"scan_state": "complete"}, "heads": {"9": {}}, "source": source}, []
        def download(session, root, collected, browser, limit, ids, deadline, band):
            events.append(("download", collected["source"], band))
            if collected["source"] == "one" and band == "small":
                browser.context = None   # _request closes the browser on a failed request
                return [{"remote_id": "9", "state": "failed", "reason_code": "school_request_failed"}]
            return [{"remote_id": "8", "receipt": {}}] if band == "large" else []
        with patch('coursesync.school_runtime.Session', side_effect=lambda root: FakeSession()), \
             patch('coursesync.school_runtime.collect_source', side_effect=collect), \
             patch('coursesync.school_runtime.SchoolBrowser', side_effect=Hidden), \
             patch('coursesync.school_runtime.download_school', side_effect=download):
            result = school_check(self.root, "config/test.json", ["one", "two"], download_limit=5)
        self.assertEqual(events, [("collect", "one", 0), ("collect", "two", 0), ("open page", "incarico=100"),
            ("download", "one", "small"), ("open page", "incarico=100"), ("download", "two", "small"),
            ("download", "one", "large"), ("download", "two", "large")])
        self.assertEqual(len(browsers), 2)
        self.assertEqual([len(s["downloads"]) for s in result["sources"]], [2, 1])
        self.assertEqual(result["warnings"], [])
        # the course page does not open for the downloads (sign-in expired): nothing is downloaded, the run says why
        events.clear()
        Hidden._goto = lambda self, url: (_ for _ in ()).throw(Rejected("school_needs_relogin"))
        FakeSession.submit = lambda self, op, **fields: {"admission_state": "accepted", "run_id": "RUNtest2", "state": "partial"}
        with patch('coursesync.school_runtime.Session', side_effect=lambda root: FakeSession()),              patch('coursesync.school_runtime.collect_source', side_effect=collect),              patch('coursesync.school_runtime.SchoolBrowser', side_effect=Hidden),              patch('coursesync.school_runtime.download_school', side_effect=download):
            result = school_check(self.root, "config/test.json", ["one", "two"], download_limit=5)
        self.assertEqual([e for e in events if e[0] == "download"], [])
        self.assertEqual(len(result["warnings"]), 1); self.assertIn("school-login", result["warnings"][0])

    def test_reviewed_resume_is_sent_for_each_source_before_collecting(self):
        cfg = {"sources": [{"source_id": key, "kind": "polito_course", "teaching_assignment_id": "100",
            "course_entry_url": "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100"}
            for key in ("one", "two")]}
        (self.root / "config").mkdir(); (self.root / "config/test.json").write_bytes(encoded(cfg))
        events = []
        class FakeSession:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, op, **fields):
                events.append((op, fields.get("source_id"), fields.get("evidence", "")))
                return {"admission_state": "accepted", "run_id": "RUNtest", "check_id": "CKtest",
                        "configuration_revision": "config", "collection_attempt_id": "CAtest", "state": "partial"}
        class DownBrowser:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def close(self): pass
            def collect(self, *args): raise Rejected("school_navigation_failed")
        with patch('coursesync.school_runtime.Session', side_effect=lambda root: FakeSession()), patch('coursesync.school_runtime.SchoolBrowser', side_effect=lambda root: DownBrowser()):
            school_check(self.root, "config/test.json", ["one", "two"], resume_evidence="portal answers again")
        ops = [e[0] for e in events]
        self.assertEqual([e[1] for e in events if e[0] == "resume_source"], ["one", "two"])
        self.assertLess(ops.index("resume_source"), ops.index("begin_check"))   # resumed before collecting
        self.assertTrue(all("portal answers again" in e[2] for e in events if e[0] == "resume_source"))
        fails = [e for e in events if e[0] == "fail_collection"]
        self.assertEqual(len(fails), 2)

    def test_sign_on_login_starts_at_the_portal_sign_on_with_the_course_as_target(self):
        # D49: the course address sends a signed-out browser to login.didattica.polito.it (expired certificate
        # 2026-10-24); the portal's own sign-on goes to idp.polito.it and back to the course page
        course = "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100"
        opened = []
        class Page:
            url = "https://idp.polito.it/idp/profile/SAML2/Redirect/SSO"   # the user has not signed in yet
            def goto(self, url, **kwargs): opened.append(url)
            def wait_for_timeout(self, ms): pass
        self.browser.page, self.browser.headless = Page(), False
        for sign_on in (True, False):
            ticks = iter(range(0, 10_000, 100))
            self.browser.monotonic = lambda: next(ticks)
            with self.assertRaisesRegex(Rejected, "school_login_timeout"):
                self.browser.login({"source_id": "one", "course_entry_url": course}, timeout=300, sign_on=sign_on)
        start = urlsplit(opened[0])
        self.assertEqual((start.hostname, start.path), ("didattica.polito.it", "/Shibboleth.sso/Login"))
        self.assertEqual(parse_qs(start.query), {"target": [course]})
        self.assertEqual(opened[1:], [course])   # opened once each; school-login keeps the course page


class AttendedCase(unittest.TestCase):
    """D49: one visible window, the user signs in, every school page is checked in that window."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="coursesync-attended-")
        self.root = Path(self.temp.name).resolve() / "project"; (self.root / "config").mkdir(parents=True)
        cfg = {"sources": [{"source_id": key, "kind": "polito_course", "teaching_assignment_id": "100",
            "course_entry_url": "https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100"}
            for key in ("one", "two", "three")] + [{"source_id": "drive", "kind": "google_drive_public_folder"}]}
        (self.root / "config/test.json").write_bytes(encoded(cfg))
        self.events, self.windows = [], []
        events, windows = self.events, self.windows
        class FakeSession:
            def __enter__(self): events.append(("session",)); return self
            def __exit__(self, *args): pass
            def submit(self, op, **fields):
                events.append((op, fields.get("source_id"), fields.get("evidence", "")))
                return {"admission_state": "accepted", "run_id": "RUNtest", "state": "partial"}
        class Window:
            def __init__(self, root, headless=True):
                self.headless, self.context = headless, "open"; windows.append(self)
            def __enter__(self): return self
            def __exit__(self, *args): events.append(("window_closed",))
            def login(self, settings, timeout, sign_on=False):
                events.append(("login", settings["source_id"], sign_on))
                return {"school_login": "verified", "source_id": settings["source_id"], "verified_at": "2026-10-25T14:00:00.000Z"}
        self.session, self.window = FakeSession, Window

    def tearDown(self): self.temp.cleanup()

    def attended(self, collect, downloads=lambda *args: [], window=None):
        from coursesync.school_runtime import school_attended
        def collected(session, root, cfg_ref, source, browser, deadline):
            self.events.append(("collect", source, browser)); return collect(source, browser)
        with patch('coursesync.school_runtime.Session', side_effect=lambda root: self.session()), \
             patch('coursesync.school_runtime.SchoolBrowser', side_effect=window or self.window), \
             patch('coursesync.school_runtime.collect_school', side_effect=collected), \
             patch('coursesync.school_runtime.download_school', side_effect=downloads):
            return school_attended(self.root, "config/test.json")

    def test_one_window_for_the_sign_in_and_every_school_page(self):
        result = self.attended(lambda source, browser: {"collection": {"scan_state": "complete"}})
        self.assertEqual(len(self.windows), 1); self.assertFalse(self.windows[0].headless)
        self.assertEqual(self.events[0], ("login", "one", True))   # signs in first, at the sign-on address
        collects = [e for e in self.events if e[0] == "collect"]
        self.assertEqual([e[1] for e in collects], ["one", "two", "three"])   # every school page, not the Drive source
        self.assertTrue(all(e[2] is self.windows[0] for e in collects))
        self.assertEqual(self.events[-1], ("window_closed",))
        self.assertEqual(result["warnings"], [])
        proof = json.loads(Path(result["proof_path"]).read_bytes())
        self.assertEqual((proof["school_login"], proof["configuration_sha256"]),
                         ("verified", sha((self.root / "config/test.json").read_bytes())))

    def test_the_users_sign_in_resumes_only_this_runs_pages_before_checking_them(self):
        self.attended(lambda source, browser: {"collection": {"scan_state": "complete"}})
        ops = [e[0] for e in self.events]
        resumes = [e for e in self.events if e[0] == "resume_source"]
        self.assertEqual([e[1] for e in resumes], ["one", "two", "three"])
        self.assertTrue(all("the user signed in" in e[2] and "data" in e[2] for e in resumes))   # proof path as evidence
        self.assertLess(ops.index("begin_run"), ops.index("resume_source"))
        self.assertLess(max(i for i, op in enumerate(ops) if op == "resume_source"), ops.index("collect"))

    def test_sign_in_page_in_the_middle_stops_the_rest_without_a_second_window(self):
        stuck = {"host": "idp.polito.it", "path": "/idp/profile/SAML2/Redirect/SSO", "title": "Accesso"}
        def collect(source, browser):
            if source == "two":
                browser.context = None   # collect_school closes the window on a failure
                return {"collection": {"state": "failed"}, "error": RELOGIN, "sign_in_page": stuck}
            return {"collection": {"scan_state": "complete"}}
        result = self.attended(collect)
        self.assertEqual(len(self.windows), 1)
        self.assertEqual([e[1] for e in self.events if e[0] == "collect"], ["one", "two"])
        self.assertEqual(result["sources"][1]["sign_in_page"], stuck)
        self.assertEqual(result["sources"][2], {"source_id": "three", "state": "skipped", "reason_code": RELOGIN})
        self.assertIn("not checked", result["warnings"][0])
        self.assertTrue(Path(result["status_path"]).read_text(encoding="utf-8").startswith("The school sign-in ended"))

    def listed(self, source, browser):
        return {"collection": {"scan_state": "complete"}, "heads": {"9": {}}, "source": source}

    def test_a_download_back_at_the_sign_in_stops_the_downloads_not_the_listing(self):
        # D60: every page is listed before any download, so a sign-in lost while downloading costs only files
        def downloads(session, root, collected, browser, limit, ids, deadline, band):
            self.events.append(("download", collected["source"], band)); self.assertEqual(limit, 100)
            return [{"remote_id": "9", "state": "failed", "reason_code": RELOGIN}]
        result = self.attended(self.listed, downloads)
        self.assertEqual([e[1] for e in self.events if e[0] == "collect"], ["one", "two", "three"])
        self.assertEqual([e for e in self.events if e[0] == "download"], [("download", "one", "small")])
        self.assertEqual([s.get("reason_code") for s in result["sources"]], [None, None, None])
        self.assertIn("were not downloaded", result["warnings"][0])

    def test_every_page_is_listed_then_small_files_from_every_page_before_big_ones(self):
        # 2026-11-12..15: Geomatics' big photo archives used up the run's time before five pages were opened
        def downloads(session, root, collected, browser, limit, ids, deadline, band):
            self.events.append(("download", collected["source"], band)); return []
        self.attended(self.listed, downloads)
        steps = [e for e in self.events if e[0] in ("collect", "download")]
        self.assertEqual([e[:2] for e in steps[:3]], [("collect", s) for s in ("one", "two", "three")])
        self.assertEqual(steps[3:], [("download", s, band) for band in ("small", "large") for s in ("one", "two", "three")])

    def test_a_closed_window_stops_the_rest_and_keeps_the_browser_error(self):
        failed = {"error": "net::ERR_CERT_DATE_INVALID", "host": "chromewebdata"}
        def collect(source, browser):
            browser.context = None
            return {"collection": {"state": "failed"}, "error": "school_navigation_failed", "navigation_error": failed}
        result = self.attended(collect)
        self.assertEqual(result["sources"][0]["navigation_error"], failed)
        self.assertEqual([s.get("reason_code") for s in result["sources"][1:]], ["school_attended_window_closed"] * 2)
        self.assertIn("browser error net::ERR_CERT_DATE_INVALID", Path(result["status_path"]).read_text(encoding="utf-8"))

    def test_no_sign_in_means_no_run_and_no_proof(self):
        class NoSignIn(self.window):
            def login(self, *args, **kwargs): raise Rejected("school_login_timeout")
        with self.assertRaisesRegex(Rejected, "school_login_timeout"):
            self.attended(lambda source, browser: {"collection": {}}, window=NoSignIn)
        self.assertEqual(self.events, [("window_closed",)])   # no ledger run was started
        self.assertFalse((self.root / "data/collection/login").exists())


class SchoolLedgerCase(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.CollectionCase("runTest"); self.fixture.setUp()

    def tearDown(self): self.fixture.tearDown()

    def test_etag_only_change_requires_download_before_seven_days(self):
        c = self.fixture
        def file(etag):
            item = c.file(); item["metadata"]["head"]["etag"] = etag; return item
        c.import_(c.school_batches([file('"a"')]))
        c.download(); c.new_run("2026-10-19T11:00:00.000Z")
        unchanged = c.import_(c.school_batches([file('"a"')]))
        check = unchanged["check_id"]
        self.assertEqual(c.l.one("SELECT count(*) FROM verification_obligations WHERE check_id=?", (check,))[0], 0)
        changed = c.import_(c.school_batches([file('"b"')]))
        self.assertEqual(c.l.one("SELECT count(*) FROM verification_obligations WHERE check_id=? AND state='pending'", (changed["check_id"],))[0], 1)

    def test_relogin_failure_ends_action_and_drive_can_continue(self):
        c = self.fixture
        session = SimpleNamespace(submit=lambda op, **kw: c.call(op, **kw))
        def failed(*args): raise Rejected(RELOGIN)
        browser = SimpleNamespace(collect=failed)
        result = collect_school(session, c.root, "config/test.json", c.school, browser, float("inf"))
        self.assertEqual(result["error"], RELOGIN)
        self.assertEqual(c.l.one("SELECT count(*) FROM external_actions WHERE state!='ended'")[0], 0)
        self.assertEqual(c.l.one("SELECT paused_reason FROM sources WHERE source_id=?", (c.school,))[0], "authentication")
        check = c.check(c.drive); attempt = c.ok("start_collection", check_id=check["check_id"], kind="fixture", evidence="Independent Drive fixture")
        result = c.import_([fixtures.batch("root", None, c.time, [], "fixture Drive end")], check, attempt)
        self.assertNotEqual(result["admission_state"], "rejected")
        self.assertIsNone(c.l.one("SELECT paused_reason FROM sources WHERE source_id=?", (c.drive,))[0])
        self.assertEqual(c.l.one("SELECT state FROM collection_attempts WHERE collection_attempt_id=?", (attempt["collection_attempt_id"],))[0], "completed")

    def test_unreachable_portal_is_temporary_but_other_failures_pause(self):
        c = self.fixture
        session = SimpleNamespace(submit=lambda op, **kw: c.call(op, **kw))
        state = lambda: c.l.one("SELECT state FROM collection_tasks WHERE source_id=?", (c.school,))[0]
        # Review 2026-12-05: a timeout, a busy server and the time budget are temporary too.
        for n, code in enumerate(("school_navigation_failed", "school_request_failed", "school_http_503", "school_collection_budget")):
            def down(*args): raise Rejected(code)
            if n: c.new_run(f"2026-10-19T1{n}:00:00.000Z")
            if n == 3: c.call("resume_source", source_id=c.school, evidence="Reviewed: three failed runs pause it")
            result = collect_school(session, c.root, "config/test.json", c.school, SimpleNamespace(collect=down), float("inf"))
            self.assertEqual(result["error"], code)
            self.assertEqual(result["collection"]["category"], "temporary", code)
            if n == 0:
                self.assertNotEqual(state(), "paused")   # retried next run (paused only after three failed runs)
                self.assertIsNone(c.l.one("SELECT paused_reason FROM sources WHERE source_id=?", (c.school,))[0])
        c.call("resume_source", source_id=c.school, evidence="Reviewed by the user: portal back")
        def broken(*args): raise ValueError("unexpected page")
        c.new_run("2026-10-19T15:00:00.000Z")   # the next run may try again
        collect_school(session, c.root, "config/test.json", c.school, SimpleNamespace(collect=broken), float("inf"))
        self.assertEqual(state(), "paused")   # unknown failure: wait for a reviewed resume
        c.call("resume_source", source_id=c.school, evidence="Reviewed by the user: fixed")
        self.assertEqual(state(), "pending")

    def test_retry_waits_for_the_ledgers_own_retry_time(self):
        # inventory.fail_collection: 10 s after a source's first attempt, 30 s after later ones (2026-10-27:
        # a fixed 11 s pause was refused with retry_wait)
        from coursesync.school_runtime import wait_for_retry
        c = self.fixture
        session = SimpleNamespace(submit=lambda op, **kw: c.call(op, **kw))
        def down(*args): raise Rejected("school_navigation_failed")
        slept = []
        def failed_then_wait():
            collect_school(session, c.root, "config/test.json", c.school, SimpleNamespace(collect=down), float("inf"))
            wait_for_retry(c.root, c.school, clock=lambda: c.time, sleep=slept.append)
        failed_then_wait()
        c.new_run("2026-10-19T11:00:00.000Z")
        failed_then_wait()
        self.assertEqual(slept, [11.0, 31.0])   # the ledger's wait plus one second

    def test_program_flow_uses_manifest_attempt_staging_and_m1_archive(self):
        c = self.fixture
        session = SimpleNamespace(submit=lambda op, **kw: c.call(op, **kw))
        item = c.file(remote="123"); item["metadata"]["head"]["etag"] = '"x"'
        collection = {"collector_version": "school-fixture", "identity": {"course_code": "01TEST", "academic_year": "2026/27", "teaching_assignment_id": "100", "evidence": "fixture"},
                      "batches": c.school_batches([item]), "gaps": []}
        def download(url, destination, head):
            destination.parent.mkdir(parents=True); destination.write_bytes(fixtures.PDF)
            self.assertEqual(destination.parent.name[:1], "A")
            return {"path": str(destination), "size": len(fixtures.PDF), "sha256": sha(fixtures.PDF), "acquired_at": c.time}
        browser = SimpleNamespace(collect=lambda *args: (collection, {"123": "https://file.didattica.polito.it/dl/MATDID/123"}, {"123": item["metadata"]["head"]}), download=download)
        collected = collect_school(session, c.root, "config/test.json", c.school, browser, float("inf"))
        self.assertEqual(download_school(session, c.root, collected, browser, 1, ["123"], None, "large"), [])   # D60: a small file waits for the small round
        self.assertEqual(c.l.one("SELECT state FROM verification_obligations")[0], "pending")
        result = download_school(session, c.root, collected, browser, 1, ["123"], None, "small")
        self.assertEqual(result[0]["receipt"]["admission_state"], "accepted")
        self.assertEqual(c.l.one("SELECT state FROM verification_obligations")[0], "satisfied")
        self.assertEqual(c.l.one("SELECT count(*) FROM resource_versions")[0], 1)
        self.assertEqual(c.l.one("SELECT count(*) FROM external_actions WHERE state!='ended'")[0], 0)

    def test_paused_temporary_failure_is_retried_once_after_gap(self):
        # D69 (2026-12-04): GR_04.zip and GR_05.zip were paused after one cut-off transfer and never tried again.
        c = self.fixture
        session = SimpleNamespace(submit=lambda op, **kw: c.call(op, **kw))
        outcome = [Rejected("school_request_failed")]
        def download(url, destination, head):
            if outcome: raise outcome.pop()
            destination.parent.mkdir(parents=True); destination.write_bytes(fixtures.PDF)
            return {"path": str(destination), "size": len(fixtures.PDF), "sha256": sha(fixtures.PDF), "acquired_at": c.time}
        def check():
            item = c.file(remote="123")
            collection = {"collector_version": "school-fixture", "identity": {"course_code": "01TEST", "academic_year": "2026/27", "teaching_assignment_id": "100", "evidence": "fixture"},
                          "batches": c.school_batches([item]), "gaps": []}
            browser = SimpleNamespace(collect=lambda *args: (collection, {"123": "https://file.didattica.polito.it/dl/MATDID/123"}, {"123": item["metadata"]["head"]}), download=download)
            with patch("coursesync.retry.now", side_effect=lambda: c.time):
                return download_school(session, c.root, collect_school(session, c.root, "config/test.json", c.school, browser, float("inf")), browser, 5)
        self.assertEqual(check()[0]["reason_code"], "school_request_failed")
        self.assertEqual(c.l.one("SELECT state FROM tasks WHERE stage='download'")[0], "paused")
        c.time = "2026-10-19T10:01:00.000Z"
        self.assertEqual(check(), [])   # too soon: at most one try per 12 hours
        c.new_run("2026-10-20T10:00:00.000Z")
        result = check()
        self.assertEqual(result[0]["receipt"]["admission_state"], "accepted", result)
        self.assertEqual(c.l.one("SELECT count(*) FROM resource_versions")[0], 1)


if __name__ == "__main__": unittest.main()
