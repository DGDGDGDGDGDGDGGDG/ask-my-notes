"""One file of all the ticked sources for an exam, on made-up notes. No converter, no model."""
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

import pymupdf
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).parent.parent))
import examfile  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
import transcript  # noqa: E402
from test_find import Notes  # noqa: E402


class ExamFile(Notes):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(search, "DATA", self.data), mock.patch.object(server, "DATA", self.data),
                      mock.patch.object(server.jobs, "listed", return_value=[])):
            patch.start()
            self.addCleanup(patch.stop)
        self.add("a.pdf", "Routing tables list subnet masks", "Congestion control slows a sender")
        self.add("b.pdf", "Subnet masks split an address space")
        for name, turns in (("a", (90, 180)), ("b", (270,))):
            document = pymupdf.open()
            for number, turn in enumerate(turns, 1):
                page = document.new_page()
                page.insert_text((50, 80), f"slide {name}{number} original words on the page")
                page.set_rotation(turn)
            document.save(self.data / name / "source.pdf")

    def make(self, kind="pdf", sources=("a.pdf", "b.pdf")):
        made = server.make_exam_file(json.dumps({"kind": kind, "sources": list(sources)}).encode())
        return made, server.exam_file(kind)

    def test_pdf_has_contents_original_pages_numbers_index_bookmarks_and_links(self):
        made, data = self.make()
        document = pymupdf.open(stream=data)
        self.assertEqual(made["pages"], len(document))
        self.assertEqual(len(document), 5)  # contents, three slides, index
        for number, page in enumerate(document, 1):
            self.assertEqual(page.get_text().split()[-1], str(number))
        self.assertIn("slide a2 original words", document[2].get_text())
        self.assertEqual([page.rotation for page in document][1:4], [90, 180, 270])
        self.assertIn("subnet masks 2, 4", document[4].get_text())
        self.assertEqual([entry[1] for entry in document.get_toc()], ["Contents", "a.pdf", "b.pdf", "Index"])
        self.assertEqual({link["page"] for link in document[0].get_links()}, {1, 3})
        self.assertTrue(document[4].get_links())
        self.assertEqual(len(PdfReader(io.BytesIO(data)).pages), 5)

    def test_web_page_searches_offline_and_shows_each_page(self):
        made, data = self.make("html")
        text = data.decode()
        self.assertEqual(text.count("<section "), 3)
        self.assertEqual(text.count("data:image/jpeg;base64,"), 3)
        self.assertIn('href="#p4"', text)
        self.assertIn("default-src 'none'", text)
        self.assertNotRegex(text, r"(src|href)=\"(https?:)?//")

    def test_a_pdf_with_filled_in_form_fields_keeps_what_was_typed(self):
        document = pymupdf.open()
        for number in (1, 2):
            page = document.new_page()
            page.insert_text((50, 80), "a form with enough words of its own on it")
            field = pymupdf.Widget()
            field.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
            field.field_name, field.field_value = f"answer{number}", f"typed{number}"
            field.rect = pymupdf.Rect(50, 100, 250, 130)
            page.add_widget(field)
        document.save(self.data / "b" / "source.pdf")
        for _ in range(3):
            _, data = self.make(sources=("b.pdf",))
        text = " ".join(page.get_text() for page in pymupdf.open(stream=data))
        self.assertIn("typed1", text)
        self.assertIn("typed2", text)

    def test_only_ticked_files_and_what_is_left_out_is_said(self):
        with mock.patch.object(server.jobs, "listed", return_value=[{"name": "talk.mp3"}]):
            made, data = self.make(sources=("b.pdf", "gone.pdf"))
        text = " ".join(page.get_text() for page in pymupdf.open(stream=data)).split()
        self.assertNotIn("a.pdf", text)
        for name in ("talk.mp3", "gone.pdf"):
            self.assertTrue(any(w.startswith(f"{name}: not included") for w in made["warnings"]), made)
            self.assertIn(f"{name}:", text)

    def test_a_transcript_and_a_missing_original_go_in_as_text(self):
        with mock.patch.object(transcript, "print", create=True):
            transcript.ingest_segments("talk.mp3", self.data / "talk", [
                {"start": 0.0, "end": 5.0, "text": "Cells divide by mitosis <b>.", "logprob": 0.0,
                 "no_speech": 0.0, "compression": 1.0}], 5.0)
        (self.data / "b" / "source.pdf").unlink()
        made, data = self.make(sources=("b.pdf", "talk.mp3"))
        text = " ".join(page.get_text() for page in pymupdf.open(stream=data))
        self.assertIn("Cells divide by mitosis", text)
        self.assertIn("Subnet masks split", text)
        self.assertEqual(len(made["warnings"]), 2, made)
        self.assertIn("&lt;b&gt;", self.make("html", ("talk.mp3",))[1].decode())

    def test_long_contents_and_index_keep_links_right(self):
        self.add("long.pdf", *(f"topicnumber{n} " + " ".join(f"word{n}x{i}" for i in range(12))
                               for n in range(90)))
        path = self.data / "long" / "passages.json"
        passages = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps([dict(p, title=f"Title {p['page']}") for p in passages]), encoding="utf-8")
        _, data = self.make(sources=("long.pdf",))
        document = pymupdf.open(stream=data)
        entry = next(e for e in document.get_toc() if e[1] == "Title 90")
        self.assertIn("topicnumber89", document[entry[2] - 1].get_text())
        front = next(n for n, page in enumerate(document) if "topicnumber0 " in page.get_text())
        self.assertGreater(front, 1)
        self.assertEqual(document[front - 1].get_links()[-1]["page"] + 1, entry[2])

    def test_nothing_ticked_and_bad_requests_are_refused(self):
        for body in (b"{}", b"[]", json.dumps({"kind": "pdf", "sources": []}).encode()):
            with self.assertRaises(ValueError):
                server.make_exam_file(body)
        with self.assertRaises(ValueError):
            server.exam_file("../x")

    def write_notes(self, reply, sources=("a.pdf", "b.pdf")):
        body = json.dumps({"sources": list(sources), "write": True}).encode()
        with mock.patch.object(server, "use_ollama"), mock.patch.object(server.guide, "chat", return_value=reply):
            made = server.change_exam_notes(body)
            while made["left"]:
                made = server.change_exam_notes(body)
        return made

    def make_with_notes(self, kind="pdf"):
        made = server.make_exam_file(json.dumps(
            {"kind": kind, "sources": ["a.pdf", "b.pdf"], "notes": True}).encode())
        return made, server.exam_file(kind)

    def test_ai_notes_are_checked_marked_apart_and_removable(self):
        made = self.write_notes("Subnet masks split an address space.\nThe moon is made of green cheese.")
        self.assertEqual([n["text"] for n in made["notes"]], ["Subnet masks split an address space."])
        self.assertEqual((made["notes"][0]["source"], made["left_out"]), ("b.pdf", 5))
        _, data = self.make_with_notes()
        document = pymupdf.open(stream=data)
        self.assertEqual(len(document), 6)
        notes = document[4].get_text()
        self.assertIn("AI-written notes - b.pdf", notes)
        self.assertIn("AI-written: Subnet masks split", notes)
        self.assertIn("From page 1 of the file, page 4 here; same words on 2", notes)
        self.assertEqual(document[4].get_links()[0]["page"], 3)
        self.assertNotIn("AI-written", "".join(document[n].get_text() for n in (1, 2, 3)))
        page = self.make_with_notes("html")[1].decode()
        self.assertIn('class="ai"', page)
        self.assertIn("AI-written: Subnet masks split", page)
        # Left out unless asked for, and gone once removed.
        self.assertNotIn(b"AI-written: ", self.make("html")[1])
        server.remove_exam_note(made["notes"][0]["id"])
        warned, data = self.make_with_notes("html")
        self.assertNotIn(b"AI-written: ", data)
        self.assertIn("AI-written notes: none passed the check.", warned["warnings"])

    def test_notes_not_yet_written_are_said_and_the_switch_is_respected(self):
        warned, _ = self.make_with_notes()
        self.assertIn("AI-written notes: not written for 2 of 2 parts of the ticked files.", warned["warnings"])
        body = json.dumps({"sources": ["a.pdf"], "write": True}).encode()
        with mock.patch.object(server.switch, "on", False), mock.patch.object(server.guide, "chat") as chat:
            with self.assertRaises(server.switch.Off):
                server.change_exam_notes(body)
            chat.assert_not_called()
            self.make_with_notes()  # the file itself needs no model

    def test_pages_with_no_note_are_named(self):
        made = self.write_notes("Subnet masks split an address space.")
        self.assertTrue(made["uncovered"])
        warned, _ = self.make_with_notes("html")
        for entry in made["uncovered"]:
            self.assertIn(f"AI-written notes: no note for these pages of {entry['source']}: {entry['pages']}.",
                          warned["warnings"])
        self.assertEqual(examfile.page_list({5, 1, 3, 4}), "1, 3-5")

    def test_notes_from_an_older_check_are_shown_and_written_again(self):
        self.write_notes("Subnet masks split an address space.")
        saved = server.saved_exam_notes()
        for part in saved.values():
            del part["check"]
        server.save_exam_notes(saved)
        body = json.dumps({"sources": ["a.pdf", "b.pdf"], "write": False}).encode()
        made = server.change_exam_notes(body)
        self.assertEqual((made["left"], made["old"], made["unwritten"], len(made["notes"])), (2, 2, 0, 1))
        self.assertEqual(self.write_notes("Subnet masks split an address space.")["old"], 0)

    def test_every_page_of_ai_notes_says_they_are_ai_written(self):
        notes = [{"text": f"Note number {n}. " + "long words here " * 20, "page": 1, "needs_check": False}
                 for n in range(40)]
        pages = examfile._note_pages(examfile._Font(), "a.pdf", notes, {1: 0})
        self.assertGreater(len(pages), 2)
        for page in pages:
            self.assertIn(examfile.AI_MARK, " ".join(line for _, _, line, _ in page))

    def test_made_pages_are_searchable_as_typed(self):
        """With the font this computer has: Arial gives spaces and hyphens a second meaning."""
        _, data = self.make()
        document = pymupdf.open(stream=data)
        text = document[0].get_text() + document[-1].get_text()
        for wrong in ("\xa0", "\xad", "\u037e"):
            self.assertNotIn(wrong, text)
        self.assertIn("subnet masks", text)

    def test_common_words_are_not_indexed(self):
        texts = {n: f"protocol the word{n}" for n in range(1, 41)}
        found = dict(examfile.keywords(texts, []))
        self.assertNotIn("protocol", found)
        self.assertNotIn("the", found)
        self.assertEqual(found["word7"], [7])


if __name__ == "__main__":
    unittest.main()
