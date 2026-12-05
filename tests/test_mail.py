"""mail-check (D56): teacher filter, list dates, raw-mail parsing, inbox scan and ledger admission."""
import sys
import unittest
from datetime import date, datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Rejected, encoded, parse
from coursesync.mail import list_day, mail_settings, parse_mail, scan_inbox, teacher_for, teacher_list
from coursesync.mail_runtime import collect_mail, mail_check, save_attachments
from coursesync import pages
import test_m2 as fixtures

CFG = {"schema_version": 1, "source_id": "polito_student_mail", "mailbox_url": "https://mail.studenti.polito.it/?_task=mail&_mbox=INBOX",
       "collect_from": "2026-10-15", "sender_domain": "polito.it",
       "teachers": [{"first": "Mario", "last": "Rossi", "course_id": "geomatics", "basis": "test"},
                    {"first": "Anna", "last": "Lo Bianco", "course_id": "building_physics_1", "basis": "test"},
                    {"first": "Wei", "last": "Zhang", "course_id": "geomatics", "basis": "test"}]}


def message(sender="Mario Rossi <mario.rossi@polito.it>", sent=datetime(2026, 10, 18, 9, 30, tzinfo=timezone.utc),
            subject="Exercise 3", text="Dear students,\nthe report is due on 2026-11-20.", attachment=b"%PDF-1.7\n%%EOF\n",
            html=None, logo=True, message_id="<abc@polito.it>"):
    m = EmailMessage()
    m["From"] = sender; m["To"] = "s123@studenti.polito.it"; m["Subject"] = subject
    m["Date"] = format_datetime(sent); m["Message-ID"] = message_id
    if logo and not html: html = "<p>" + text.replace("\n", "</p><p>") + '</p><img src="cid:logo1">'
    if html: m.set_content(html, subtype="html")
    else: m.set_content(text)
    if logo:   # a signature logo shown inside the HTML, as mail programs send it
        m.add_related(b"\x89PNG logo", maintype="image", subtype="png", cid="<logo1>", filename="logo.png")
    if attachment is not None:
        m.add_attachment(attachment, maintype="application", subtype="pdf", filename="Brief exercise 3.pdf")
    return m.as_bytes()


class FilterAndDates(unittest.TestCase):
    def test_teacher_needs_polito_domain_and_both_names(self):
        self.assertEqual(teacher_for(CFG, "Mario Rossi", "mario.rossi@polito.it")["last"], "Rossi")
        self.assertEqual(teacher_for(CFG, "ROSSI MARIO", "mario.rossi@polito.it")["last"], "Rossi")
        self.assertEqual(teacher_for(CFG, "", "anna.lobianco@polito.it")["last"], "Lo Bianco")
        self.assertEqual(teacher_for(CFG, "Zhang Wei", "wei_zhang@polito.it")["last"], "Zhang")
        self.assertIsNone(teacher_for(CFG, "Mario Rossi", "s123456@studenti.polito.it"))   # a student using the name
        self.assertIsNone(teacher_for(CFG, "Mario Rossi", "mario.rossi@gmail.com"))
        self.assertIsNone(teacher_for(CFG, "Luca Rossi", "luca.rossi@polito.it"))        # first name differs
        self.assertIsNone(teacher_for(CFG, "Segreteria", "didattica@polito.it"))
        # Review 2026-12-05: the shown name alone is not enough, and names are whole words.
        self.assertIsNone(teacher_for(CFG, "Mario Rossi", "someone.else@polito.it"))
        self.assertIsNone(teacher_for(CFG, "Mario Rossini", "mario.rossini@polito.it"))
        cfg = {**CFG, "teachers": [{"first": "Anna", "last": "Rossi", "course_id": "a"}, {"first": "Giovanna", "last": "Rossi", "course_id": "b"}]}
        self.assertEqual(teacher_for(cfg, "Giovanna Rossi", "giovanna.rossi@polito.it")["course_id"], "b")
        self.assertEqual(teacher_for(CFG, "Mario Rossi", "rossi.m@polito.it")["last"], "Rossi")   # first name from the shown name

    def test_list_day(self):
        today = date(2026, 11, 5)   # a Thursday
        self.assertEqual(list_day("2026-10-28 15:04", today), date(2026, 10, 28))
        self.assertEqual(list_day("28/10/2026 15:04", today), date(2026, 10, 28))
        self.assertEqual(list_day("Oggi 10:00", today), today)
        self.assertEqual(list_day("Ieri 09:12", today), date(2026, 11, 4))
        self.assertEqual(list_day("Lun 16:09", today), date(2026, 11, 2))
        self.assertEqual(list_day("Gio 08:00", today), date(2026, 10, 29))   # same weekday = one week back
        self.assertIsNone(list_day("", today)); self.assertIsNone(list_day("soon", today))

    def test_parse_mail_keeps_attachments_not_inline_logos(self):
        mail = parse_mail(message())
        self.assertEqual(mail["address"], "mario.rossi@polito.it"); self.assertEqual(mail["subject"], "Exercise 3")
        self.assertIn("due on 2026-11-20", mail["body"])
        self.assertEqual([a["filename"] for a in mail["attachments"]], ["Brief exercise 3.pdf"])
        self.assertEqual(len(mail["key"]), 16)
        self.assertEqual(parse_mail(message())["key"], mail["key"])   # same Message-ID, same key

    def test_html_only_mail_becomes_text(self):
        mail = parse_mail(message(html="<html><head><style>p{}</style></head><body><p>Hello <b>all</b></p><p>Due 20/11</p></body></html>", logo=False))
        self.assertEqual(mail["body"], "Hello all\n\nDue 20/11")

    def test_mail_without_date_is_refused(self):
        raw = message().replace(b"Date:", b"X-Old-Date:")
        with self.assertRaisesRegex(Rejected, "mail_date_missing"): parse_mail(raw)


def row(uid, name, email, day, unread=True):
    return {"uid": uid, "name": name, "email": email, "date": day, "unread": unread}


def listing(rows, page=1, pages=1, sort=""):
    return {"rows": rows, "page": page, "pages": pages, "count": len(rows), "sort_col": sort, "sort_order": "DESC", "mailbox": "INBOX"}


class Scan(unittest.TestCase):
    def test_only_this_courses_teachers_are_fetched_and_older_rows_end_the_list(self):
        pages_ = {1: listing([row("9", "Mario Rossi", "mario.rossi@polito.it", "Oggi 10:00"),
                              row("8", "A Student", "s1@studenti.polito.it", "Ieri 10:00"),
                              row("7", "Anna Lo Bianco", "anna.lobianco@polito.it", "2026-10-20 10:00")], 1, 3),
                  2: listing([row("6", "Mario Rossi", "mario.rossi@polito.it", "2026-10-16 10:00", unread=False),
                              row("5", "Mario Rossi", "mario.rossi@polito.it", "2026-10-01 10:00")], 2, 3, sort="date")}
        asked, fetched = [], []
        def list_page(n): asked.append(n); return pages_[n]
        def fetch(uid):
            fetched.append(uid)
            return message(sent=datetime(2026, 11, 5, 9, tzinfo=timezone.utc) if uid == "9" else datetime(2026, 10, 16, 9, tzinfo=timezone.utc),
                           message_id=f"<{uid}@polito.it>")
        kept, raws, terminal, gaps, stats = scan_inbox(list_page, fetch, CFG, "geomatics", date(2026, 11, 5))
        self.assertEqual(asked, [1, 2])          # page 3 never read: page 2 reached mail older than collect_from
        self.assertEqual(fetched, ["9", "6"])    # not the student, not Physics, not the older one
        self.assertEqual(len(kept), 2); self.assertTrue(terminal); self.assertEqual(gaps, [])
        self.assertEqual(stats["unread_fetched"], ["9"]); self.assertEqual(stats["other_course"], 1); self.assertEqual(stats["skipped"], 1)

    def test_in_arrival_order_an_old_dated_mail_does_not_end_the_list(self):
        """Review 2026-12-05: a resent mail dated last year sat on page 1; the scan stopped and missed page 2."""
        pages_ = {1: listing([row("10", "A Student", "s1@studenti.polito.it", "Oggi 10:00"), row("9", "Newsletter", "news@polito.it", "2025-01-01 10:00")], 1, 3),
                  2: listing([row("6", "Mario Rossi", "mario.rossi@polito.it", "2026-10-16 10:00")], 2, 3),
                  3: listing([row("2", "Mario Rossi", "mario.rossi@polito.it", "2026-08-20 10:00")], 3, 3)}
        asked = []
        kept, _, terminal, gaps, _ = scan_inbox(lambda n: asked.append(n) or pages_[n],
                                                lambda uid: message(sent=datetime(2026, 10, 16, 9, tzinfo=timezone.utc)), CFG, "geomatics", date(2026, 11, 5))
        self.assertEqual(asked, [1, 2, 3]); self.assertEqual(len(kept), 1); self.assertTrue(terminal); self.assertEqual(gaps, [])

    def test_an_empty_list_with_mail_in_the_inbox_is_not_the_end(self):
        with self.assertRaisesRegex(Rejected, "mail_list_not_loaded"):
            scan_inbox(lambda n: {**listing([]), "count": 120, "pages": 3}, lambda uid: b"", CFG, "geomatics", date(2026, 11, 5))
        _, _, terminal, _, _ = scan_inbox(lambda n: listing([]), lambda uid: b"", CFG, "geomatics", date(2026, 11, 5))
        self.assertTrue(terminal)   # an empty inbox

    def test_the_same_mail_delivered_twice_is_kept_once(self):
        pages_ = {1: listing([row("9", "Mario Rossi", "mario.rossi@polito.it", "Oggi 10:00"), row("8", "Mario Rossi", "mario.rossi@polito.it", "Oggi 09:00")])}
        kept, _, _, gaps, stats = scan_inbox(lambda n: pages_[n], lambda uid: message(sent=datetime(2026, 11, 5, 9, tzinfo=timezone.utc)),
                                             CFG, "geomatics", date(2026, 11, 5))
        self.assertEqual(len(kept), 1); self.assertEqual(stats["duplicates"], 1); self.assertEqual(gaps, [])

    def test_mail_dated_before_start_is_dropped_by_its_own_date(self):
        pages_ = {1: listing([row("4", "Mario Rossi", "mario.rossi@polito.it", "Ieri 10:00")])}
        kept, _, terminal, _, stats = scan_inbox(lambda n: pages_[n], lambda uid: message(sent=datetime(2026, 10, 10, tzinfo=timezone.utc)),
                                                 CFG, "geomatics", date(2026, 10, 16))
        self.assertEqual(kept, []); self.assertEqual(stats["before_start"], 1); self.assertTrue(terminal)

    def test_catch_up_keeps_only_listed_older_mails(self):
        key = parse_mail(message(message_id="<old@polito.it>"))["key"]
        cfg = {**CFG, "collect_from": "2026-11-05", "catch_up": {"from": "2026-09-01", "mails": [{"uid": "5", "key": key}]}}
        pages_ = {1: listing([row("9", "Mario Rossi", "mario.rossi@polito.it", "Oggi 10:00"),
                              row("6", "Mario Rossi", "mario.rossi@polito.it", "2026-10-16 10:00", unread=False),
                              row("5", "Mario Rossi", "mario.rossi@polito.it", "2026-10-01 10:00")], 1, 2),
                  2: listing([row("2", "Mario Rossi", "mario.rossi@polito.it", "2026-08-20 10:00")], 2, 2)}
        fetched = []
        def fetch(uid):
            fetched.append(uid)
            if uid == "5": return message(sent=datetime(2026, 10, 1, 8, tzinfo=timezone.utc), message_id="<old@polito.it>")
            return message(sent=datetime(2026, 11, 5, 9, tzinfo=timezone.utc), message_id=f"<{uid}@polito.it>")
        kept, _, terminal, gaps, stats = scan_inbox(lambda n: pages_[n], fetch, cfg, "geomatics", date(2026, 11, 5))
        self.assertEqual(fetched, ["9", "5"])   # the read older mail (6) is not even fetched
        self.assertEqual(stats["catch_up"], 1); self.assertEqual(len(kept), 2); self.assertEqual(gaps, [])
        self.assertIn("older than 2026-09-01", terminal)

    def test_catch_up_uid_pointing_to_another_mail_is_a_gap(self):
        cfg = {**CFG, "collect_from": "2026-11-05", "catch_up": {"from": "2026-09-01", "mails": [{"uid": "5", "key": "0" * 16}]}}
        pages_ = {1: listing([row("5", "Mario Rossi", "mario.rossi@polito.it", "2026-10-01 10:00")])}
        kept, _, _, gaps, _ = scan_inbox(lambda n: pages_[n], lambda uid: message(sent=datetime(2026, 10, 1, tzinfo=timezone.utc)),
                                         cfg, "geomatics", date(2026, 11, 5))
        self.assertEqual(kept, []); self.assertEqual(gaps[0]["code"], "mail_catch_up_mismatch")

    def test_a_page_shown_twice_is_refused(self):
        rows = [row("8", "A Student", "s1@studenti.polito.it", "Oggi 10:00")]
        same = {1: listing(rows, 1, 2), 2: listing(rows, 1, 2)}   # page 2 asked, page 1 shown (seen 2026-11-05)
        with self.assertRaisesRegex(Rejected, "mail_page_not_loaded"):
            scan_inbox(lambda n: same[n], lambda uid: b"", CFG, "geomatics", date(2026, 11, 5))

    def test_list_not_sorted_newest_first_is_refused(self):
        bad = {**listing([]), "sort_col": "subject", "sort_order": "ASC"}
        with self.assertRaisesRegex(Rejected, "mail_list_not_newest_first"):
            scan_inbox(lambda n: bad, lambda uid: b"", CFG, "geomatics", date(2026, 11, 5))

    def test_sender_in_list_and_in_mail_must_agree(self):
        pages_ = {1: listing([row("3", "Mario Rossi", "mario.rossi@polito.it", "Oggi 10:00")])}
        kept, _, _, gaps, _ = scan_inbox(lambda n: pages_[n], lambda uid: message(sender="Someone <someone@polito.it>",
                                         sent=datetime(2026, 11, 5, tzinfo=timezone.utc)), CFG, "geomatics", date(2026, 11, 5))
        self.assertEqual(kept, []); self.assertEqual(gaps[0]["code"], "mail_sender_mismatch")


class MailLedger(unittest.TestCase):
    """A mail source next to the fixture's school and Drive sources, through the real ledger."""

    def setUp(self):
        c = fixtures.CollectionCase("runTest")
        original = c.setUp
        def patched_setup():
            # Add a mail source to the fixture config before the ledger reads it.
            real_write = Path.write_bytes
            def write(path, data):
                if path.name == "test.json":
                    cfg = parse(data)
                    cfg["sources"].append({"source_id": "example_mail_geomatics", "kind": "polito_mail", "enabled": False,
                                           "course_id": "geomatics", "mailbox": "mail.studenti.polito.it"})
                    data = encoded(cfg)
                return real_write(path, data)
            with patch.object(Path, "write_bytes", write): original()
        c.setUp = patched_setup
        c.begin = lambda: setattr(c, "run", c.ok("begin_run", configuration_ref="config/test.json", scope="mail synthetic", trigger="test",
                                                 source_ids=[c.school, c.drive, "example_mail_geomatics"])["run_id"])
        c.setUp(); self.c = c
        (c.root / "config/mail.test.json").write_bytes(encoded({**CFG, "collect_from": "2026-10-15"}))
        self.cfg, self.cfg_sha = teacher_list(c.root, "config/mail.test.json")

    def tearDown(self): self.c.tearDown()

    def session(self):
        c = self.c
        return SimpleNamespace(submit=lambda op, **f: c.call(op, **f), call=lambda msg: c.l.query(msg["kind"], msg["ref"]))

    def browser(self, raw):
        rows = [row("9", "Mario Rossi", "mario.rossi@polito.it", "Oggi 09:00")] if raw else []
        return SimpleNamespace(signed_in=True, sign_in_page=None, navigation_error=None,
                               list_page=lambda n: listing(rows), fetch=lambda uid: raw)

    def collect(self, raw):
        c = self.c
        with patch("coursesync.mail_runtime.now", side_effect=lambda: c.time):
            collected = collect_mail(self.session(), c.root, "config/test.json", "example_mail_geomatics", self.browser(raw),
                                     self.cfg, self.cfg_sha, date(2026, 10, 19))
            saved = save_attachments(self.session(), c.root, collected, clock=lambda: c.time)
        return collected, saved

    def test_mail_becomes_announcement_and_attachment_a_versioned_file(self):
        c = self.c
        collected, saved = self.collect(message(sent=datetime(2026, 10, 19, 8, tzinfo=timezone.utc)))
        self.assertEqual(collected["collection"]["scan_state"], "complete", collected)
        self.assertEqual(len(saved), 1); self.assertEqual(saved[0]["receipt"]["admission_state"], "accepted", saved)
        version = c.l.one("""SELECT r.display_name, v.processing_policy FROM resource_versions v JOIN resources r ON r.resource_id=v.resource_id""")
        self.assertEqual(tuple(version), ("2026-10-19 Rossi - Brief exercise 3.pdf", "read"))
        items = pages.announcements(c.l.db, with_body=True, paths=c.l.paths)
        self.assertEqual(len(items), 1); self.assertEqual(items[0]["course"], "geomatics")
        self.assertRegex(items[0]["anchor"], r"^am[0-9a-f]{16}-[0-9a-f]{8}$")
        self.assertEqual(items[0]["date"], "2026-10-19")
        self.assertIn("Subject: Exercise 3", items[0]["body"]); self.assertIn("due on 2026-11-20", items[0]["body"])
        self.assertEqual(len(list((c.root / "data/collection/raw").glob("*.eml"))), 1)
        self.assertEqual(c.l.one("SELECT count(*) FROM external_actions WHERE state!='ended'")[0], 0)
        place = [p for p in __import__("coursesync.reading", fromlist=["placements"]).placements(c.l.db).values() if p["name"].endswith(".pdf")]
        self.assertEqual(place[0]["folder"], "E-mail")

    def test_a_teacher_of_two_courses_is_filed_under_one_that_collects_mail(self):
        """Review 2026-12-04: listed first for a course with no mail source, a teacher's mail still reaches geomatics."""
        self.cfg = {**self.cfg, "teachers": [{"first": "Mario", "last": "Rossi", "course_id": "building_physics_1", "basis": "test"},
                                             *self.cfg["teachers"]]}
        collected, saved = self.collect(message(sent=datetime(2026, 10, 19, 8, tzinfo=timezone.utc)))
        self.assertEqual((collected["stats"]["other_course"], len(saved)), (0, 1))

    def test_same_mail_next_run_needs_no_new_copy_and_earns_no_updates(self):
        c = self.c
        raw = message(sent=datetime(2026, 10, 19, 8, tzinfo=timezone.utc))
        self.collect(raw)
        c.new_run("2026-10-20T10:00:00.000Z")
        collected, saved = self.collect(raw)
        self.assertEqual(saved, [])      # the attachment's MD5 matches the saved bytes
        self.assertTrue(collected["collection"]["zero_update_supported"], collected)
        self.assertEqual(c.l.one("SELECT count(*) FROM resource_versions")[0], 1)

    def test_empty_inbox_is_a_complete_check(self):
        collected, saved = self.collect(None)
        self.assertEqual(collected["collection"]["scan_state"], "complete"); self.assertEqual(saved, [])

    def mail_check(self, browser):
        """mail_check through the fixture's open run: begin_run and finish_run are answered without a new run."""
        c = self.c
        def submit(op, **f):
            if op == "begin_run": return {"admission_state": "accepted", "run_id": c.run}
            if op == "finish_run": return {"admission_state": "accepted", "state": "partial"}
            return c.call(op, **f)
        session = SimpleNamespace(submit=submit, __enter__=None)
        class S:
            def __init__(self, root): pass
            def __enter__(self): return session
            def __exit__(self, *a): return False
        class B:
            def __enter__(self): return browser
            def __exit__(self, *a): return False
        with patch("coursesync.mail_runtime.Session", S), patch("coursesync.mail_runtime.now", side_effect=lambda: c.time):
            return mail_check(c.root, "config/test.json", ["example_mail_geomatics"], today=date(2026, 10, 19),
                              browser_factory=B, mail_config="config/mail.test.json")

    def test_webmail_that_cannot_be_opened_charges_and_pauses_no_mailbox(self):
        c = self.c
        broken = self.browser(None); broken.signed_in = False
        def refuse(cfg): raise Rejected("mail_login_page_unknown")
        broken.open_inbox = refuse
        result = self.mail_check(broken)
        self.assertEqual(result["webmail"]["reason_code"], "mail_login_page_unknown")
        self.assertEqual(result["sources"], [{"source_id": "example_mail_geomatics", "state": "skipped", "reason_code": "mail_login_page_unknown"}])
        self.assertEqual(c.l.one("SELECT count(*) FROM collection_attempts")[0], 0)   # nothing charged to the mailbox (D62)
        good = self.browser(message(sent=datetime(2026, 10, 19, 8, tzinfo=timezone.utc))); good.open_inbox = lambda cfg: None
        good.still_unread = lambda uids: []
        c.new_run("2026-10-20T10:00:00.000Z")   # the next day the webmail works: the mailbox is checked as usual
        result = self.mail_check(good)
        self.assertNotIn("webmail", result)
        self.assertEqual(result["sources"][0]["collection"]["scan_state"], "complete", result)

    def test_wrong_source_kind_is_refused(self):
        with self.assertRaisesRegex(Rejected, "mail_source_selection_required"):
            mail_settings(self.c.root, "config/test.json", self.c.school)


if __name__ == "__main__": unittest.main()
