"""Finding a file's sections, on the made-up files of fixtures/build_fixtures.py.
Needs PyMuPDF and python-pptx to build them; no converter and no model."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import build_fixtures  # noqa: E402
import pdfdoc  # noqa: E402
import sections  # noqa: E402


class Sections(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def pdf(self, pages, marks=(), name="made.pdf"):
        """A PDF with the given (large title or None, small text) on each page."""
        import pymupdf
        with pymupdf.open() as document:
            for title, text in pages:
                page = document.new_page()
                if title:
                    page.insert_text((72, 70), title, fontsize=24)
                for line, words in enumerate(text.splitlines()):
                    page.insert_text((72, 130 + 16 * line), words, fontsize=11)
            if marks:
                document.set_toc([list(mark) for mark in marks])
            document.save(self.tmp / name)
        return self.tmp / name

    def find(self, path, shown=None):
        with mock.patch("builtins.print"):
            return sections.find(path, shown or path)

    def runs(self, result):
        return result["method"], [(s["name"], s["first_page"], s["last_page"]) for s in result["sections"]]

    def test_bookmarks(self):
        path = build_fixtures.bookmarked(self.tmp / "a.pdf")
        self.assertEqual(self.runs(self.find(path)),
                         ("bookmarks", [("Caching", 1, 2), ("Queues", 3, 4), ("Testing", 5, 6)]))

    def test_lower_bookmark_level_when_the_top_is_the_whole_file(self):
        marks = [(1, "Lecture", 1), (2, "Caching", 1), (2, "Queues", 3)]
        self.assertEqual(self.runs(self.find(self.pdf([("Slide", "")] * 4, marks))),
                         ("bookmarks", [("Caching", 1, 2), ("Queues", 3, 4)]))

    def test_lower_bookmarks_end_where_their_chapter_does(self):
        marks = [(1, "Title", 1), (1, "One", 2), (2, "Caching", 2), (2, "Queues", 4), (1, "Testing", 6)]
        result = self.find(self.pdf([("Slide", "")] * 8, marks))
        self.assertEqual(self.runs(result),
                         ("bookmarks", [("Caching", 2, 3), ("Queues", 4, 5), ("Testing", 6, 8)]))
        self.assertIsNone(sections.section_of(result, 1))

    def test_a_chapters_opening_page_is_not_given_to_a_neighbour(self):
        marks = [(1, "One", 1), (2, "Caching", 1), (2, "Queues", 3), (1, "Two", 5), (2, "Testing", 6),
                 (1, "End", 8), (1, "Index", 9)]
        result = self.find(self.pdf([("Slide", "")] * 10, marks))
        self.assertEqual(self.runs(result), ("bookmarks", [
            ("Caching", 1, 2), ("Queues", 3, 4), ("Testing", 6, 7), ("Index", 9, 10)]))
        self.assertIsNone(sections.section_of(result, 5))

    def test_a_bookmark_per_slide_is_not_sections(self):
        marks = [(1, f"Slide {n}", n) for n in range(1, 5)]
        self.assertEqual(self.runs(self.find(self.pdf([("Slide", "")] * 4, marks))), ("none", []))

    def test_dividers(self):
        path = build_fixtures.dividers(self.tmp / "b.pdf")
        result = self.find(path)
        self.assertEqual(self.runs(result), ("dividers", [("Caching", 2, 4), ("Queues", 5, 7)]))
        self.assertIsNone(sections.section_of(result, 1))  # before the first section
        self.assertEqual(sections.section_of(result, 4), "caching-2")

    def test_none(self):
        self.assertEqual(self.runs(self.find(build_fixtures.unsectioned(self.tmp / "c.pdf"))), ("none", []))

    def word(self, *pages):
        """The fixture Word file and a stand-in for its PDF copy."""
        original = build_fixtures.headings_docx(self.tmp / "d.docx")
        return self.find(original, self.pdf([(None, text) for text in pages]))

    def test_word_headings(self):
        self.assertEqual(self.runs(self.word("1. Caching\nwords", "words", "Queues\nwords", "words")),
                         ("word-headings", [("Caching", 1, 2), ("Queues", 3, 4)]))

    def test_word_heading_that_cannot_be_placed_gives_no_sections(self):
        self.assertEqual(self.runs(self.word("Caching", "words", "words", "words")), ("none", []))
        self.assertEqual(self.runs(self.word("Caching", "Queues", "words", "Queues")), ("none", []))

    def test_powerpoint_sections(self):
        original = build_fixtures.sectioned_pptx(self.tmp / "e.pptx")
        copy = self.pdf([(f"Slide {n}", "") for n in range(1, 7)])
        self.assertEqual(self.runs(self.find(original, copy)),
                         ("pptx-sections", [("Caching", 1, 2), ("Queues", 3, 4), ("Testing", 5, 6)]))

    def test_no_overlap(self):
        found = sections.runs([("B", 5), ("A", 2)], 9)
        self.assertEqual([(s["first_page"], s["last_page"]) for s in found], [(2, 4), (5, 9)])

    def test_same_file_added_again_keeps_its_ids(self):
        first = self.find(build_fixtures.bookmarked(self.tmp / "a.pdf"))
        sections.write(self.tmp, self.find(build_fixtures.bookmarked(self.tmp / "again.pdf")))
        self.assertEqual(sections.read(self.tmp), first)
        self.assertEqual([s["id"] for s in first["sections"]], ["caching-1", "queues-3", "testing-5"])

    def test_damaged_file_reads_as_unknown_and_a_stopped_write_keeps_the_old_one(self):
        (self.tmp / "sections.json").write_text("{", encoding="utf-8")
        self.assertEqual(sections.read(self.tmp), {"method": "unknown", "sections": []})
        sections.write(self.tmp, {"method": "none", "sections": []})
        with mock.patch.object(sections.os, "replace", side_effect=OSError("stopped")):
            with self.assertRaises(OSError):
                sections.write(self.tmp, {"method": "dividers", "sections": []})
        self.assertEqual(sections.read(self.tmp)["method"], "none")

    def test_missing_file_of_sections_reads_as_none(self):
        self.assertEqual(sections.read(self.tmp)["method"], "none")

    def test_unreadable_file_does_not_stop_ingest(self):
        broken = self.tmp / "broken.docx"
        broken.write_bytes(b"not a zip")
        self.assertEqual(self.runs(self.find(broken, self.pdf([(None, "words")]))), ("none", []))
        self.assertTrue(pdfdoc.page_lines(self.tmp / "made.pdf"))


if __name__ == "__main__":
    unittest.main()
