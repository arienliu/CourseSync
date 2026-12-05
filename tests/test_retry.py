"""D69: which paused downloads are tried again, when, and how often."""
import http.client
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coursesync import retry
from coursesync.common import Rejected
from coursesync.school import RELOGIN
from coursesync.transport import Transport

T0 = "2026-11-10T09:17:00.000Z"
LATER = "2026-12-04T09:00:00.000Z"


def attempt(code, ended=T0, state="failed"):
    return {"state": state, "error_code": code, "ended_at": ended}


class RetryCase(unittest.TestCase):
    def test_temporary_codes(self):
        for code in ("school_request_failed", "network_unavailable", "incomplete_download", "http_503", "school_http_502", "http_429"):
            self.assertTrue(retry.temporary(code), code)
        # these need a person, or retrying cannot help: full disk, file too big, wrong content, gone, no access, sign-in
        for code in ("disk_limit", "file_limit", "html_instead_of_file", "invalid_zip_signature", "http_404", "school_http_403",
                     "partial_candidate_requires_review", "download_admission_storage_or_contract_error", RELOGIN, None, ""):
            self.assertFalse(retry.temporary(code), code)

    def test_due_after_the_gap_only(self):
        self.assertFalse(retry.due(attempt("school_request_failed"), 0, "2026-11-10T21:16:59.999Z"))
        self.assertTrue(retry.due(attempt("school_request_failed"), 0, "2026-11-10T21:17:00.000Z"))
        self.assertFalse(retry.due(attempt("disk_limit"), 0, LATER))

    def test_at_most_three_retries(self):
        # a 175 MB zip that never fits the school's 60 s limit must not cost a minute every 12 h for ever
        self.assertTrue(retry.due(attempt("school_request_failed"), retry.MAX_RETRIES - 1, LATER))
        self.assertFalse(retry.due(attempt("school_request_failed"), retry.MAX_RETRIES, LATER))
        self.assertFalse(retry.retryable(attempt("school_request_failed"), retry.MAX_RETRIES))

    def test_only_a_finished_failure_counts(self):
        self.assertFalse(retry.due(None, 0, LATER))
        self.assertFalse(retry.due(attempt("school_request_failed", state="running"), 0, LATER))
        self.assertFalse(retry.due(attempt("school_request_failed", ended=None), 0, LATER))

    def test_retries_are_counted_by_the_recorded_evidence(self):
        sql, args = retry.retries_of("T123")
        self.assertEqual(args, ("resume:D69 retry of T123:%",))
        self.assertTrue(("resume:" + retry.evidence("T123", "network_unavailable", "listed again now")).startswith(args[0][:-1]))


class CutOffCase(unittest.TestCase):
    """transport.download: a Drive transfer cut off mid-way is temporary, and its own partial bytes are not kept."""
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cutoff-")).resolve()   # macOS: /var is a link

    def tearDown(self):
        for f in sorted(self.dir.rglob("*"), reverse=True):
            f.unlink() if f.is_file() else f.rmdir()
        self.dir.rmdir()

    def transport(self, read, length="10"):
        class Response(io.RawIOBase):
            headers = {"Content-Length": length}
            def read(self, n=-1): return read()
            def __enter__(self): return self
            def __exit__(self, *a): return False
        t = Transport({"drive.google.com"}); t.open = lambda url, method="GET", headers=None: Response()
        return t

    def test_a_dropped_connection_is_a_temporary_network_failure(self):
        """Review 2026-12-05: urllib does not wrap RemoteDisconnected or an SSL error mid-read; they escaped raw."""
        import ssl
        class Opener:
            def open(self, request, timeout=None): raise http.client.RemoteDisconnected("closed")
        t = Transport({"drive.google.com"}, opener=Opener())
        with self.assertRaises(Rejected) as caught:
            t.body("https://drive.google.com/x")
        self.assertEqual(caught.exception.code, "network_unavailable")
        def broken(): raise ssl.SSLError("bad record mac")
        self.assertEqual(self.download(self.transport(broken))[0], "network_unavailable")
        self.assertTrue(retry.temporary("network_unavailable"))

    def download(self, t):
        target = self.dir / "A1" / "original.pdf"
        with self.assertRaises(Rejected) as caught:
            t.download("https://drive.google.com/uc?id=x", target)
        return caught.exception.code, target

    def test_reset_mid_transfer_is_network_unavailable_and_leaves_nothing(self):
        chunks = [b"12345"]
        def read():
            if chunks: return chunks.pop()
            raise ConnectionResetError()
        code, target = self.download(self.transport(read))
        self.assertEqual(code, "network_unavailable")
        self.assertFalse(target.exists()); self.assertFalse(target.with_suffix(".pdf.part").exists())

    def test_short_transfer_leaves_nothing(self):
        chunks = [b"", b"12345"]
        code, target = self.download(self.transport(lambda: chunks.pop()))
        self.assertEqual(code, "incomplete_download"); self.assertFalse(target.with_suffix(".pdf.part").exists())

    def test_incomplete_read_is_network_unavailable(self):
        def read(): raise http.client.IncompleteRead(b"12")
        self.assertEqual(self.download(self.transport(read))[0], "network_unavailable")

    def test_a_crash_leftover_is_still_kept_for_review(self):
        target = self.dir / "A1" / "original.pdf"; target.parent.mkdir(parents=True)
        target.with_suffix(".pdf.part").write_bytes(b"old")
        with self.assertRaisesRegex(Rejected, "partial_candidate_requires_review"):
            self.transport(lambda: b"").download("https://drive.google.com/uc?id=x", target)
        self.assertEqual(target.with_suffix(".pdf.part").read_bytes(), b"old")


if __name__ == "__main__": unittest.main()
