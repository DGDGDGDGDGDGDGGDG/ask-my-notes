"""Word and PowerPoint notes, with the converter replaced by a fake. Needs PyMuPDF, no model."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import ingest  # noqa: E402
import pictures  # noqa: E402


def fake_office(slides, pdf_pages=None, reasons=None, fail=None):
    """A stand-in for running the converter's office.py: writes what it would write."""
    reasons = reasons or {}

    def run(command, **kwargs):
        import pymupdf

        source, out = Path(command[2]), Path(command[3])
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.json").write_text("{}", encoding="utf-8")  # a half-written folder
        if fail:
            return subprocess.CompletedProcess(command, 1, "", f"Traceback\nRuntimeError: {fail}\n")
        records = [{"page": n, "text": text, "tables": [], "flags": [], "reasons": reasons.get(n, []),
                    "notes": [], "ocr": [], "markdown": f"## Page {n}\n\n{text}"}
                   for n, text in enumerate(slides, 1)]
        (out / "pages.json").write_text(json.dumps(records), encoding="utf-8")
        (out / "extracted.md").write_text("\n\n".join(r["markdown"] for r in records), encoding="utf-8")
        (out / "report.json").write_text(json.dumps({"pages": [
            {"page": r["page"], "reasons": r["reasons"], "image": None} for r in records]}), encoding="utf-8")
        with pymupdf.open() as copy:
            for text in slides[:pdf_pages] if pdf_pages is not None else slides:
                copy.new_page().insert_text((72, 72), text)
            copy.save(out / f"{source.stem}.pdf")
        return subprocess.CompletedProcess(command, 0, "", "")
    return run


class OfficeNotes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data = root / "data"
        self.deck = root / "deck.pptx"
        self.deck.write_bytes(b"PK\x03\x04 a pretend slide deck")
        for patch in (mock.patch.object(ingest, "DATA", self.data),
                      mock.patch.object(ingest, "converter_dir", lambda: root / "converter"),
                      mock.patch.object(pictures, "MODEL", "off")):
            patch.start()
            self.addCleanup(patch.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def run_ingest(self, run):
        with mock.patch.object(ingest.subprocess, "run", run), mock.patch("builtins.print"):
            return ingest.ingest(self.deck)

    def test_slides_keep_their_numbers_and_a_page_copy(self):
        slides = ["Queues: first in, first out.", "Stacks: last in, first out.", "Trees have a root."]
        passages = self.run_ingest(fake_office(slides, reasons={2: ["picture: code cannot tell what it shows"]}))
        self.assertEqual([(p["source"], p["page"]) for p in passages],
                         [("deck.pptx", 1), ("deck.pptx", 2), ("deck.pptx", 3)])
        self.assertIn("last in", passages[1]["text"])
        self.assertEqual([p["needs_check"] for p in passages], [False, True, False])
        folder = ingest.folder_for(self.deck.name, self.deck.read_bytes())
        self.assertTrue((folder / "source.pdf").exists())  # the web page shows cited pages from it

    def test_copy_with_other_page_count_is_refused(self):
        with self.assertRaises(SystemExit) as raised:
            self.run_ingest(fake_office(["One.", "Two.", "Three."], pdf_pages=2))
        self.assertIn("would not match", str(raised.exception))

    def test_failed_conversion_leaves_no_folder_to_reuse(self):
        with self.assertRaises(SystemExit) as raised:
            self.run_ingest(fake_office([], fail="LibreOffice is needed to make the PDF copy"))
        self.assertIn("LibreOffice is needed", str(raised.exception))
        self.assertFalse(ingest.folder_for(self.deck.name, self.deck.read_bytes()).exists())

    def test_office_needs_the_converter(self):
        with mock.patch.object(ingest, "converter_dir", lambda: None), self.assertRaises(SystemExit) as raised:
            self.run_ingest(fake_office(["One."]))
        self.assertIn("need the converter", str(raised.exception))

    def test_other_kinds_are_refused(self):
        with self.assertRaises(SystemExit):
            ingest.ingest(self.deck.with_suffix(".odp"))

    def test_powerpoint_flags_send_slides_to_the_picture_readers(self):
        for reason in ("picture: code cannot tell what it shows", "3 drawn shapes and 1 lines; their "
                       "arrangement may carry meaning", "chart: check its appearance",
                       "SmartArt diagram: its text is written out, its structure is not"):
            self.assertTrue(any(word in reason for word in pictures.NEEDS_PICTURE), reason)


class Upload(unittest.TestCase):
    def test_only_real_pdf_word_and_powerpoint_files(self):
        import server

        for name, data in (("notes.txt", b"text"), ("notes.docx", b"%PDF-1.7"), ("notes.pdf", b"PK\x03\x04"),
                           ("notes.xlsx", b"PK\x03\x04")):
            with self.assertRaises(ValueError, msg=name):
                server.add_notes(name, data)


if __name__ == "__main__":
    unittest.main()
