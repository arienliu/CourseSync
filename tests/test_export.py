"""Exporting Google Docs/Sheets/Slides (R2, C11): export links and the narrow address rule for Google's export servers."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync.common import Rejected
from coursesync.collectors import export_url, public_drive_listing
from coursesync.transport import allowed_url, GOOGLE_HOSTS, SCHOOL_HOSTS


class ExportAddressCase(unittest.TestCase):
    def test_google_export_servers_are_allowed(self):
        for host in ("doc-08-cc-docstext.googleusercontent.com", "doc-0k-24-sheets.googleusercontent.com", "doc-0g-1k-slides.googleusercontent.com"):
            self.assertTrue(allowed_url("https://" + host + "/export/abc", GOOGLE_HOSTS))

    def test_look_alikes_are_refused(self):
        for url in ("https://evil.googleusercontent.com/x", "https://doc-08-cc-docstext.googleusercontent.com.evil.com/x",
                    "https://xdoc-08-cc-docstext.googleusercontent.com/x", "https://doc-08-cc-photos.googleusercontent.com/x",
                    "http://doc-08-cc-docstext.googleusercontent.com/x", "https://user@doc-08-cc-docstext.googleusercontent.com/x"):
            with self.assertRaises(Rejected, msg=url): allowed_url(url, GOOGLE_HOSTS)

    def test_rule_only_applies_where_docs_google_com_is_allowed(self):
        with self.assertRaises(Rejected): allowed_url("https://doc-08-cc-docstext.googleusercontent.com/x", SCHOOL_HOSTS)


class ExportLinkCase(unittest.TestCase):
    def test_one_repeatable_format_per_type(self):
        self.assertTrue(export_url("document", "D1").endswith("/document/d/D1/export?format=pdf"))
        self.assertTrue(export_url("presentation", "P1").endswith("/presentation/d/P1/export?format=pdf"))
        self.assertTrue(export_url("spreadsheets", "S1").endswith("/spreadsheets/d/S1/export?format=xlsx"))

    def test_listing_gives_native_files_an_export_link(self):
        html = ('<html><body><div class="flip-entries"><div class="flip-entry" id="entry-D1"><a href="https://docs.google.com/document/d/D1/edit">'
                '<div class="flip-entry-title">INSTRUCTION</div></a></div></div></body></html>').encode()
        batch, downloads = public_drive_listing(html, "root", None, "2026-10-20T10:00:00.000Z")
        self.assertEqual(batch["entries"][0]["metadata"]["mime_type"], "application/vnd.google-apps.document")
        self.assertEqual(downloads["D1"], export_url("document", "D1"))


if __name__ == "__main__": unittest.main()
