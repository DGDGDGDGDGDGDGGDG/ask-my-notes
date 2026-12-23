"""Answers reported as wrong: saved on this computer, listed and deleted."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reports  # noqa: E402
import server  # noqa: E402

REPORT = {"question": "What is FIFO?", "answer": "The newest item leaves first.",
          "label": "supported", "note": " It is the oldest. ",
          "cites": [{"source": "a.pdf", "page": 2, "quote": "FIFO removes the oldest item."}]}


def change(method, parts=(), request=None, body=None):
    return server.change_reports(method, list(parts),
                                 json.dumps(request).encode() if body is None else body)


class Reports(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        patched = mock.patch.object(reports, "DATA", self.data)
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_not_verified_report_keeps_its_pages_and_reasons(self):
        cites = [{"source": "a.pdf", "page": n, "quote": None} for n in (2, 5)]
        (report,) = change("POST", request=dict(REPORT, label="unverified", cites=cites,
                                                reasons=["mixed"]))
        self.assertEqual((report["cites"], report["reasons"]), (cites, ["mixed"]))
        with self.assertRaisesRegex(ValueError, "could not be read"):
            change("POST", request=dict(REPORT, reasons=[1]))

    def test_a_report_is_kept_listed_and_deleted(self):
        (report,) = change("POST", request=REPORT)
        self.assertEqual(report, dict(REPORT, note="It is the oldest.", id=report["id"],
                                      time=report["time"]))
        self.assertEqual(reports.load(), [report])
        self.assertEqual(change("DELETE", [report["id"]], body=b""), [])
        with self.assertRaisesRegex(ValueError, "no longer exists"):
            change("DELETE", [report["id"]], body=b"")

    def test_a_not_found_answer_can_be_reported_without_a_note_or_citation(self):
        request = {"question": "q", "answer": "Not found.", "label": "not found", "cites": []}
        (report,) = change("POST", request=request)
        self.assertEqual((report["label"], report["note"], report["cites"]), ("not found", "", []))

    def test_a_badly_formed_request_changes_nothing(self):
        for request in ({}, dict(REPORT, label="edited"), dict(REPORT, answer=5),
                        dict(REPORT, note="x" * 2001), dict(REPORT, cites="a.pdf"),
                        dict(REPORT, cites=[{"page": 2}]), []):
            with self.assertRaises(ValueError, msg=request):
                change("POST", request=request)
        with self.assertRaises(ValueError):
            change("POST", body=b"{")
        self.assertEqual(reports.load(), [])

    def test_a_damaged_file_is_reported_and_not_overwritten(self):
        (self.data / "reports.json").write_text("{", encoding="utf-8")
        for attempt in (reports.load, lambda: change("POST", request=REPORT)):
            with self.assertRaisesRegex(ValueError, "damaged"):
                attempt()
        self.assertEqual((self.data / "reports.json").read_text(encoding="utf-8"), "{")


if __name__ == "__main__":
    unittest.main()
