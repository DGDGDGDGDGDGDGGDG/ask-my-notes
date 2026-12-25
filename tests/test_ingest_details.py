"""The details recorded with each passage, with the converter replaced by made-up records.
fixtures/before_details.json holds the passages those records gave before details were
recorded, so the text and where it is cut must not have changed. No model."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import grounding  # noqa: E402
import ingest  # noqa: E402

BEFORE = json.loads((Path(__file__).parent / "fixtures" / "before_details.json").read_text(encoding="utf-8"))


class SlideTitle(unittest.TestCase):
    def titles(self, slides, header=None):
        """The titles recorded for slides with these titles, each over a bullet of its own."""
        records, lines = [], []
        for n, title in enumerate(slides, 1):
            words = [header] * bool(header) + [title, f"Bullet {n}"]
            records.append({"page": n, "text": "\n".join(words), "tables": [], "notes": []})
            lines.append([(header, 10.0, 8)] * bool(header) + [(title, 28.0, 6), (f"Bullet {n}", 14.0, 60)])
        with tempfile.TemporaryDirectory() as folder, \
             mock.patch.object(ingest, "convert", lambda pdf: Path(folder)), \
             mock.patch.object(ingest, "structured_pages", lambda out: records), \
             mock.patch.object(ingest, "read_pictures", lambda *args: {}), \
             mock.patch.object(ingest, "check_page_count", lambda *args: None), \
             mock.patch.object(ingest.pdfdoc, "page_lines", lambda path: lines), \
             mock.patch.object(ingest.shutil, "copyfile", lambda *args: None), \
             mock.patch("builtins.print"):
            (Path(folder) / "extracted.md").write_text("x", encoding="utf-8")
            (Path(folder) / "report.json").write_text(json.dumps(
                {"pages": [{"page": r["page"], "reasons": []} for r in records]}), encoding="utf-8")
            return [p["title"] for p in ingest.ingest(Path(folder) / "made-up.pptx")]

    def test_a_title_shared_by_most_slides_is_still_the_title(self):
        slides = ["Caching"] * 5 + ["Queues"]
        self.assertEqual(self.titles(slides), slides)

    def test_a_small_header_above_the_title_is_not_the_title(self):
        slides = ["One", "Two", "Three", "Four", "Five"]
        self.assertEqual(self.titles(slides, header="Made-up Module"), slides)


class ConverterPictureText(unittest.TestCase):
    def test_words_only_the_converter_read_are_added_as_picture_text(self):
        records = [{"page": 1, "text": "How bread is made", "tables": [], "notes": [], "picture_text": [
            {"kind": "ocr", "text": "How bread is made\nKneading\nProving takes 90 minutes\nBaking"},
            {"kind": "diagram", "text": "Kneading -> Baking"}]}]
        with tempfile.TemporaryDirectory() as folder, \
             mock.patch.object(ingest, "convert", lambda pdf: Path(folder)), \
             mock.patch.object(ingest, "structured_pages", lambda out: records), \
             mock.patch.object(ingest, "read_pictures",
                               lambda *args: {1: "[Text read from the page picture]\nKneading"}), \
             mock.patch.object(ingest, "check_page_count", lambda *args: None), \
             mock.patch.object(ingest.pdfdoc, "page_lines", lambda path: []), \
             mock.patch.object(ingest.shutil, "copyfile", lambda *args: None), \
             mock.patch("builtins.print"):
            (Path(folder) / "extracted.md").write_text("x", encoding="utf-8")
            (Path(folder) / "report.json").write_text(
                json.dumps({"pages": [{"page": 1, "reasons": []}]}), encoding="utf-8")
            passage, = ingest.ingest(Path(folder) / "made-up.pptx")
        self.assertIn("How bread is made\nKneading\nProving takes 90 minutes\nBaking", grounding.picture_text(passage))
        self.assertNotIn("->", passage["text"])
        self.assertIn("Proving takes 90 minutes", grounding.picture_text(passage))
        self.assertNotIn("Proving", grounding.printed(passage))
        claim, question = "Proving takes 90 minutes.", "How long does proving take?"
        self.assertEqual(grounding.pictured(claim, question, passage, [(1.0, passage)]), {"90"})


class ConverterPictureTables(unittest.TestCase):
    def test_a_table_read_one_cell_to_a_line_keeps_every_cell_in_order(self):
        table = "Structure\nSearch\nMemory\nArray\nSlow\nLow\nTree\nLow\n-\nLinked list\nSlow\nHigh"
        record = {"picture_text": [{"kind": "ocr", "text": table + "\nArray -> Tree"}]}
        read = ingest.converter_picture_text(record, "Each structure is Slow or Low on memory. Array")
        self.assertEqual(read, table)

    def test_a_picture_with_no_new_word_is_left_out(self):
        record = {"picture_text": [{"kind": "ocr", "text": "Array\nSlow\nArray -> Tree"}]}
        self.assertEqual(ingest.converter_picture_text(record, "Array search is slow"), "")


class Details(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        out = self.out = Path(folder.name)
        records = BEFORE["records"]
        (out / "extracted.md").write_text("x", encoding="utf-8")
        (out / "report.json").write_text(json.dumps({"pages": [
            {"page": r["page"], "reasons": r["reasons"]} for r in records]}), encoding="utf-8")
        source = out / "made-up.pdf"
        source.write_bytes(b"x")
        lines = [[(f"Title {r['page']}", 24.0, 6), ("Words of the page", 11.0, 90)] for r in records]
        read = {int(n): text for n, text in BEFORE["read"].items()}
        with mock.patch.object(ingest, "convert", lambda pdf: out), \
             mock.patch.object(ingest, "structured_pages", lambda folder: records), \
             mock.patch.object(ingest, "read_pictures", lambda *args: dict(read)), \
             mock.patch.object(ingest.pdfdoc, "problem", lambda path: None), \
             mock.patch.object(ingest.pdfdoc, "page_lines", lambda path: lines), \
             mock.patch.object(ingest.pdfdoc, "bookmarks", lambda path: [(0, "First", 1), (0, "Second", 3)]), \
             mock.patch.object(ingest.shutil, "copyfile", lambda *args: None), \
             mock.patch("builtins.print"):
            self.passages = ingest.ingest(source)

    def lines_of(self, page, kind):
        """The text of the lines of one kind on a page, from the passages' runs."""
        found = []
        for p in (p for p in self.passages if p["page"] == page):
            text = p["text"].splitlines()
            for first, last, k in p["kinds"]:
                if k == kind:
                    found += [l for l in text[first - p["lines"][0]:last - p["lines"][0] + 1] if l]
        return found

    def test_text_and_cuts_are_unchanged(self):
        self.assertEqual([[p["page"], p["needs_check"], p["text"]] for p in self.passages], BEFORE["passages"])

    def test_runs_cover_each_passage_exactly(self):
        for p in self.passages:
            first, last = p["lines"]
            self.assertLessEqual(first, last)
            covered = [n for a, b, _ in p["kinds"] for n in range(a, b + 1)]
            self.assertEqual(covered, list(range(first, last + 1)))

    def test_line_numbers_match_the_page(self):
        first, second = [p for p in self.passages if p["page"] == 4][:2]
        self.assertEqual(first["lines"][0], 1)
        self.assertEqual(second["lines"][0], first["lines"][1] + 1)
        self.assertEqual(first["lines"][1], len(first["text"].splitlines()))

    def test_each_kind_holds_its_own_lines(self):
        self.assertEqual(self.lines_of(2, "notes"),
                         ["[Links and notes]", "speaker notes: Say this aloud.", "Then pause.", "Then go on."])
        self.assertEqual(self.lines_of(2, "table"),
                         ["[Table rows]", "Unit: Vor; Load: 40 kg"])
        self.assertEqual(self.lines_of(2, "picture"),
                         ["[Text read from the page picture]", "A sticky note."])
        self.assertIn("comment: check the loads", self.lines_of(2, "text"))
        self.assertIn("Loads", self.lines_of(2, "text"))
        self.assertIn("Policy: FIFO; Hits: 3", self.lines_of(5, "table"))

    def test_title_and_section(self):
        self.assertEqual({(p["page"], p["title"], p["section"]) for p in self.passages},
                         {(n, f"Title {n}", "first-1" if n < 3 else "second-3") for n in range(1, 6)})
        saved = json.loads((self.out / "sections.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["method"], "bookmarks")


if __name__ == "__main__":
    unittest.main()
