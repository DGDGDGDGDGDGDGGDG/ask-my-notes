"""Marking a cited line on the page: only where the page's own text holds it, once.
Needs PyMuPDF to build the files."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import find  # noqa: E402
import pdfdoc  # noqa: E402
import server  # noqa: E402
from test_find import Notes  # noqa: E402

WRAPPED = ["The retention schedule keeps every back-", "up for ninety days before it is removed."]
LINES = ["Storage rules", "FIFO removes the oldest item first.", *WRAPPED,
         "Every unit must be labelled.", "Every unit must be labelled."]
ROW = ("Vor", "40 kg", "blue tag")


def make(path, rotation=0, crop=None, hidden=""):
    with pymupdf.open() as document:
        page = document.new_page(width=600, height=800)
        for n, line in enumerate(LINES):
            page.insert_text((72, 100 + 30 * n), line, fontsize=12)
        for n, cell in enumerate(ROW):
            page.insert_text((72 + 150 * n, 400), cell, fontsize=12)
        page.insert_text((72, 500), "A queue holds items in the order they came in.", fontsize=12)
        if hidden:
            page.insert_text((72, 2000), hidden, fontsize=12)
        if crop:
            page.set_cropbox(pymupdf.Rect(*crop))
        page.set_rotation(rotation)
        document.save(path)
    return path


def ink(png, box):
    """The share of the dark pixels of the page picture that fall inside a box."""
    picture = pymupdf.Pixmap(png)
    x, y, w, h = box
    inside = sum(picture.pixel(i, j)[0] < 128
                 for i in range(int(x * picture.width), int((x + w) * picture.width))
                 for j in range(int(y * picture.height), int((y + h) * picture.height)))
    return inside / ((w * picture.width) * (h * picture.height))


class Boxes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.pdf = make(self.tmp / "page.pdf")

    def boxes(self, quote, pdf=None):
        return pdfdoc.quote_boxes(pdf or self.pdf, 1, quote)

    def assertAt(self, box, baseline, left=72):
        """The box covers the line of 12 point text written at this baseline on a 600x800 page."""
        x, y, w, h = box
        self.assertAlmostEqual(x, left / 600, delta=0.01)
        self.assertTrue(y * 800 < baseline - 6 < (y + h) * 800, box)
        self.assertLess(h * 800, 24)

    def test_an_exact_line_whatever_marks_surround_it(self):
        for quote in ("FIFO removes the oldest item first.", "- **FIFO** removes the oldest item first"):
            (box,) = self.boxes(quote)
            self.assertAt(box, 130)

    def test_a_wrapped_line_gives_a_box_for_each_line(self):
        for quote in (" ".join(WRAPPED).replace("back- up", "backup"), "\n".join(WRAPPED)):
            boxes = self.boxes(quote)
            self.assertEqual(len(boxes), 2, quote)
            self.assertAt(boxes[0], 160)
            self.assertAt(boxes[1], 190)

    def test_a_table_row(self):
        boxes = self.boxes("| Vor | 40 kg | blue tag |")
        self.assertTrue(boxes)
        self.assertAt(boxes[0], 400)
        self.assertAlmostEqual(boxes[-1][1], boxes[0][1], places=3)

    def test_nothing_is_marked_when_the_place_is_not_certain(self):
        for quote in ("Every unit must be labelled.",  # there twice
                      "FIFO removes the newest item first.",  # not on the page
                      "items in the order",  # a few words from the middle of another sentence
                      "Storage", "", "| |"):
            self.assertEqual(self.boxes(quote), [], quote)
        self.assertTrue(self.boxes("holds items in the order they came"))  # long enough

    def test_text_outside_the_picture_is_not_marked(self):
        pdf = make(self.tmp / "off.pdf", hidden="This line is far below the page itself.")
        self.assertEqual(self.boxes("This line is far below the page itself.", pdf), [])

    def test_text_that_is_only_in_a_picture_is_not_marked(self):
        picture = pymupdf.open(self.pdf)[0].get_pixmap()
        with pymupdf.open() as document:
            document.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), pixmap=picture)
            document.save(self.tmp / "scan.pdf")
        self.assertEqual(self.boxes("FIFO removes the oldest item first.", self.tmp / "scan.pdf"), [])

    def test_rotated_and_cropped_pages_are_marked_where_the_words_show(self):
        quote = "FIFO removes the oldest item first."
        for rotation, crop in ((90, None), (180, None), (270, None), (0, (50, 60, 450, 600)), (90, (50, 60, 450, 600))):
            pdf = make(self.tmp / f"{rotation}-{bool(crop)}.pdf", rotation, crop)
            (box,) = self.boxes(quote, pdf)
            png = pdfdoc.page_png(pdf, 1)
            self.assertGreater(ink(png, box), 0.1, (rotation, crop))
            x, y, w, h = box
            self.assertEqual(w > h, rotation % 180 == 0, (rotation, crop))


class Near(unittest.TestCase):
    """Lines that differ only in a sign, a number's marks or where a word was split."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def marked(self, lines, quote):
        """The numbers of the lines of a page that are marked."""
        with pymupdf.open() as document:
            page = document.new_page(width=600, height=800)
            for n, line in enumerate(lines):
                page.insert_text((72, 100 + 30 * n), line, fontsize=12, fontname="china-s")
            document.save(self.tmp / "near.pdf")
        boxes = pdfdoc.quote_boxes(self.tmp / "near.pdf", 1, quote)
        return [round(((y + h / 2) * 800 - 96) / 30) for _, y, _, h in boxes]

    def test_a_sign_or_number_mark_that_differs_is_not_marked(self):
        for page, quote in (("Store the samples at 20 C overnight.", "Store the samples at -20 C overnight."),
                            ("Store the samples at -20 C overnight.", "Store the samples at 20 C overnight."),
                            ("Stop the loop when x > 5 is true.", "Stop the loop when x < 5 is true."),
                            ("The result is a + b for each row.", "The result is a - b for each row."),
                            ("The dose is 35 mg for each adult.", "The dose is 3.5 mg for each adult."),
                            ("The pass mark is 50 for this unit.", "The pass mark is 50% for this unit."),
                            ("The decay is y = -kt for each sample.", "The decay is y = kt for each sample."),
                            ("Then take a-b from the total.", "Then take a b from the total."),
                            ("-20 C", "20 C"), ("x > 5", "x < 5"),
                            ("Write the parser in C# for this task.", "Write the parser in C for this task."),
                            ("Write the parser in C for this task.", "Write the parser in C# for this task."),
                            ("The count of orders is n! for this set.", "The count of orders is n for this set."),
                            ("The count of orders is n for this set.", "The count of orders is n! for this set."),
                            ("The area grows as x\u00b2 for each step.", "The area grows as x2 for each step."),
                            ("The area grows as x2 for each step.", "The area grows as x\u00b2 for each step."),
                            ("The ratio a/b stays fixed over time.", "The ratio a b stays fixed over time."),
                            ("Pick t from [0,1) for every sample.", "Pick t from [0,1] for every sample."),
                            ("Pick t from (0, 1] for every sample.", "Pick t from [0, 1] for every sample."),
                            ("Then use rate-5 for the last run.", "Then use rate 5 for the last run.")):
            self.assertEqual(self.marked([page], quote), [], (page, quote))

    def test_the_line_with_the_same_signs_is_the_one_marked(self):
        lines = ["Freezer: store at 20 C overnight.", "Freezer: store at -20 C overnight."]
        self.assertEqual(self.marked(lines, "Freezer: store at -20 C overnight."), [1])
        self.assertEqual(self.marked(lines, "- Freezer: store at **20 C** overnight."), [0])
        lines = ["Stop when x > 5 in the loop.", "Stop when x < 5 in the loop."]
        self.assertEqual(self.marked(lines, "Stop when x &lt; 5 in the loop."), [1])

    def test_the_same_signs_written_another_way_are_marked(self):
        for page, quote in (("Keep it when n <= 10 and not before.", "Keep it when n \u2264 10 and not before."),
                            ("Read pages 10\u201320 before the class.", "Read pages 10-20 before the class."),
                            ("A well-known rule - first in, first out.", "A well known rule, first in first out."),
                            ("- 3 retries are allowed for each job.", "- 3 retries are allowed for each job."),
                            ("Use C#, n! and x\u00b2 on [0,1) now!",
                             "Use C#, n! and x\u00b2 on [0,1) now!"),
                            ("Stacks (last in, first out) are used here.", "Stacks, last in first out, are used here."),
                            ("Sorting keeps equal items in order.", "## Sorting keeps equal items in order.")):
            self.assertEqual(self.marked([page], quote), [0], (page, quote))

    def test_a_split_word_is_read_joined_or_apart(self):
        lines = ["The nightly job writes a back-", "up of every file in the store.",
                 "", "The nightly job writes a back up of the index."]
        for quote in ("The nightly job writes a back-up of every file in the store.",
                      "The nightly job writes a backup of every file in the store.",
                      "The nightly job writes a back-\nup of every file in the store."):
            self.assertEqual(self.marked(lines, quote), [0, 1], quote)
        # Both lines hold these words, one of them across the break: neither is certain.
        self.assertEqual(self.marked(lines, "The nightly job writes a back-up of"), [])


class Context(Notes):
    def test_boxes_come_with_the_page(self):
        self.add("a.pdf", "FIFO removes the oldest item first.")
        with mock.patch.object(find, "DATA", self.data):
            self.assertNotIn("boxes", find.context("a.pdf", 1))
            # No copy of the page is held, so there is nothing to mark.
            self.assertEqual(find.context("a.pdf", 1, quote="removes the oldest item")["boxes"], [])
            make(self.data / "a" / "source.pdf")
            self.assertEqual(len(find.context("a.pdf", 1, quote="FIFO removes the oldest item first.")["boxes"]), 1)


if __name__ == "__main__":
    unittest.main()
