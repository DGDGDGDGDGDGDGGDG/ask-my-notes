"""Checks for reading page pictures, with no model. Run: python -m unittest discover tests"""
import contextlib
import io
import http.client
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import pictures
from pictures import UNREADABLE_NOTE, needs_second, page_notes

PAGE_TEXT = "Pantry Board\nhttps://example.org/boards/pantry"
FIRST = """# Pantry Board
Pin one label on every jar so anyone can tell what is inside.
Fresh: food that spoils within a few days, so cook it early.
Chef -> Cook"""
SECOND = """<h1>Pantry Board</h1>
<p>Pin one label on every jar so anyone can tell what is inside.</p>
<pre class="mermaid">graph TD
A[Chef] --> B[Cook]</pre>"""


class PageNotes(unittest.TestCase):
    def notes(self, transcripts, page_text=PAGE_TEXT):
        return page_notes({pictures.MODEL: transcripts[0], pictures.SECOND: transcripts[1]}
                          if transcripts[1] is not None else {pictures.MODEL: transcripts[0]},
                          page_text)

    def test_text_both_readers_wrote_is_added(self):
        self.assertIn("label on every jar", self.notes((FIRST, SECOND)))

    def test_text_one_reader_made_up_is_left_out(self):
        self.assertNotIn("spoils within", self.notes((FIRST, SECOND)))

    def test_agreed_arrows_are_still_left_out(self):
        notes = self.notes((FIRST, SECOND))
        self.assertNotIn("->", notes)
        self.assertNotIn("Cook", notes)

    def test_arrow_with_a_long_note_is_left_out(self):
        first = "- A -> C (PROVED in size and in feel)"
        second = "<p>PROVED<br/>by size<br/>and by feel</p>"
        self.assertNotIn("->", self.notes((first, second)))

    def test_text_already_in_the_pdf_is_not_repeated(self):
        self.assertNotIn("Pantry Board", self.notes((FIRST, SECOND)))

    def test_page_marked_when_much_was_dropped(self):
        made_up = FIRST + "\n" + " ".join(["Prioritise by business value and user needs."] * 3)
        self.assertIn(UNREADABLE_NOTE, self.notes((made_up, SECOND)))
        self.assertNotIn(UNREADABLE_NOTE, self.notes((FIRST, FIRST)))

    def test_second_reading_skipped_only_when_picture_adds_nothing(self):
        self.assertTrue(needs_second(FIRST, PAGE_TEXT))  # sticky-note text is not in the PDF
        self.assertFalse(needs_second("# Pantry Board\nChef -> Cook", PAGE_TEXT))
        self.assertFalse(needs_second("<h1>Pantry Board</h1>", PAGE_TEXT))

    def test_skipping_gives_the_same_text(self):
        first = "# Pantry Board\n| Policy | Hits |\n|---|---|\n| FIFO | 3 |"
        page = PAGE_TEXT + "\nPolicy Hits FIFO 3"
        self.assertFalse(needs_second(first, page))
        self.assertEqual(self.notes((first, SECOND), page), self.notes((first, None), page))

    def test_one_reader_keeps_only_table_rows_checked_against_the_pdf(self):
        table = "| Policy | Hits |\n|---|---|\n| FIFO | 3 |\n| LRU | 9 |\nMade-up sentence here."
        notes = self.notes((table, None), page_text="Policy Hits FIFO 3")
        self.assertEqual(notes, "[Table rows]\nPolicy: FIFO; Hits: 3")


class ReadPictures(unittest.TestCase):
    def read(self, out, model_reply):
        with mock.patch.object(pictures, "read_with_restart", model_reply), \
             mock.patch.object(pictures, "unload"), \
             mock.patch.object(pictures.ollama_service, "ollama", contextlib.nullcontext), \
             mock.patch.object(pictures.pdfdoc, "page_png", lambda pdf, number: b"png"), \
             mock.patch("builtins.print"):
            return pictures.read_pictures(out / "a.pdf", out, {1: PAGE_TEXT}, [1])

    def test_both_readers_are_used_and_their_transcripts_reused(self):
        calls = []

        def reply(model, png):
            calls.append(model)
            return FIRST if model == pictures.MODEL else SECOND

        with tempfile.TemporaryDirectory() as folder:
            found = self.read(Path(folder), reply)
            self.assertIn("label on every jar", found[1])
            self.assertEqual(calls, [pictures.MODEL, pictures.SECOND])
            self.assertEqual(self.read(Path(folder), reply), found)
            self.assertEqual(len(calls), 2)

    def read_pages(self, out, model_reply):
        with mock.patch.object(pictures, "read_with_restart", model_reply), \
             mock.patch.object(pictures, "unload"), mock.patch.object(pictures, "SECOND", "off"), \
             mock.patch.object(pictures.ollama_service, "ollama", contextlib.nullcontext), \
             mock.patch.object(pictures.pdfdoc, "page_png", lambda pdf, number: number), \
             mock.patch("builtins.print"):
            pictures.read_pictures(out / "a.pdf", out, dict.fromkeys(range(1, 7), ""), list(range(1, 7)))
        return sorted(map(int, pictures.load_cache(out, pictures.MODEL)[1]))

    def test_a_hung_page_does_not_lose_the_others_and_is_tried_again(self):
        calls = []

        def reply(model, page):
            calls.append(page)
            if page == 2 and calls.count(2) == 1 or page == 4:
                raise TimeoutError("timed out")
            return FIRST

        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.read_pages(Path(folder), reply), [1, 2, 3, 5, 6])
        self.assertEqual(calls, [1, 2, 3, 4, 5, 6, 2, 4])

    def test_a_reply_cut_off_part_way_only_loses_that_page(self):
        calls = []

        def reply(model, page):
            calls.append(page)
            if page == 2:
                raise pictures.CutOff("cut off")
            return FIRST

        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.read_pages(Path(folder), reply), [1, 3, 4, 5, 6])
        self.assertEqual(calls, [1, 2, 3, 4, 5, 6, 2])

    def test_a_cut_off_reply_is_reported_as_one(self):
        for body in (http.client.IncompleteRead(b'{"mess'), None):
            response = io.BytesIO(b'{"message": {"cont')
            if body:
                response.read = mock.Mock(side_effect=body)
            with mock.patch.object(pictures.urllib.request, "urlopen", return_value=response):
                with self.assertRaises(pictures.CutOff):
                    pictures.call("/api/chat", {})

    def test_reading_stops_when_page_after_page_hangs(self):
        calls = []

        def reply(model, page):
            calls.append(page)
            raise TimeoutError("timed out")

        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.read_pages(Path(folder), reply), [])
        self.assertEqual(calls, [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
