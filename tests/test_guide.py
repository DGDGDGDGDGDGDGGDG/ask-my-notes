"""Study guide, on made-up notes with a stand-in model. No model is called."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import guide  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
from grounding import support  # noqa: E402
from test_find import Notes  # noqa: E402


def lecture(word):
    return f"The {word} organelle releases energy for the cell.\nIt holds 3 layers of membrane."


class Guide(Notes):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(search, "DATA", self.data),
                      mock.patch.object(server, "use_ollama"),
                      mock.patch.object(guide, "chat", self.draft)):
            patch.start()
            self.addCleanup(patch.stop)
        self.add("a.pdf", lecture("first"), lecture("second"))
        self.add("b.pdf", lecture("third"))
        self.extra = ""
        self.asked = []

    def draft(self, instructions, message):
        self.asked.append(message)
        words = [w for w in ("first", "second", "third") if f"The {w} organelle" in message]
        return "\n".join(f"- The {w} organelle releases energy for the cell." for w in words) + self.extra

    def make(self, sources=("a.pdf", "b.pdf"), scope=None):
        done, parts = [], []
        while True:
            reply = server.study_guide(list(sources), done, scope)
            if reply.get("part"):
                done.append(reply["part"]["key"])
                parts.append(reply["part"])
            if not reply.get("left"):
                return reply, parts

    def texts(self, parts):
        return [line["text"] for part in parts for line in part["lines"]]

    def test_headings_are_the_file_where_there_are_no_sections(self):
        _, parts = self.make()
        self.assertEqual([(p["source"], p["heading"], p["pages"]) for p in parts],
                         [("a.pdf", None, [1, 2]), ("b.pdf", None, [1])])
        self.assertEqual([(line["source"], line["page"]) for line in parts[0]["lines"]],
                         [("a.pdf", 1), ("a.pdf", 2)])
        self.assertNotIn("passages", parts[0])

    def test_headings_are_the_files_sections(self):
        files = {"a.pdf": {"sections": {"sections": [
            {"id": "cells-1", "name": "Cells", "first_page": 1, "last_page": 1},
            {"id": "walls-2", "name": "Walls", "first_page": 2, "last_page": 2}]}}}
        passages = [{"source": "a.pdf", "page": n, "text": lecture("first")} for n in (1, 2, 3)]
        self.assertEqual([p["heading"] for p in guide.parts(passages, files)], ["Cells", "Walls", None])

    def test_a_long_section_is_written_in_parts(self):
        files = {"a.pdf": {"sections": {"sections": []}}}
        passages = [{"source": "a.pdf", "page": n, "text": "word " * 180} for n in (1, 2, 3, 4)]
        made = guide.parts(passages, files)
        self.assertEqual([p["pages"] for p in made], [[1, 2], [3, 4]])
        self.assertEqual(len({p["key"] for p in made}), 2)

    def test_unsupported_lines_are_dropped_and_counted(self):
        self.extra = ("\nMitochondria were discovered by a German scientist."
                      "\nThe third organelle does not release energy for the cell."
                      "\nThe third organelle holds 7 layers of membrane."
                      "\nThe third organelle holds 3 layers of membrane.\n\nKey points:\nSKIP")
        _, parts = self.make(sources=["b.pdf"])
        self.assertEqual(self.texts(parts), ["The third organelle releases energy for the cell.",
                                             "The third organelle holds 3 layers of membrane."])
        self.assertEqual(parts[0]["left_out"], 3)

    def test_a_number_from_another_page_is_not_enough(self):
        passages = [{"source": "a.pdf", "page": 1, "needs_check": False,
                     "text": "The first organelle holds several layers of membrane."},
                    {"source": "a.pdf", "page": 2, "needs_check": False, "text": "Lecture 7 ends here."}]
        self.assertIsNone(guide.backed("The first organelle holds 7 layers of membrane.", passages))

    def test_a_number_joined_to_its_unit_is_checked(self):
        page = {"source": "a.pdf", "page": 1, "needs_check": False,
                "text": "The first organelle releases energy after 15ms of delay."}
        other = "The first organelle releases energy after {} of delay."
        self.assertIsNone(guide.backed(other.format("30ms"), [page]))
        self.assertIsNotNone(guide.backed(other.format("15ms"), [page]))
        for said, status in (("30ms", 0.0), ("15 ms", 0.75), ("15ms", 1.0)):
            share = support(other.format(said), "", [(1, page)])[0]
            self.assertTrue(share >= status if status else share == 0.0, (said, share))

    def test_a_word_from_a_corrected_page_is_tagged(self):
        passages = [{"source": "a.pdf", "page": 1, "needs_check": False,
                     "text": "The first organelle releases energy for the growing cell."},
                    {"source": "a.pdf", "page": 2, "needs_check": False, "corrected": True,
                     "text": "Lecture notes about the mitochondrion."}]
        line = "The first organelle mitochondrion releases energy for the growing cell."
        self.assertEqual(guide.backed(line, passages)["corrected"], "used")
        self.assertIsNone(guide.backed(passages[0]["text"], passages)["corrected"])

    def test_the_reply_lists_the_parts_there_are_now(self):
        first = server.study_guide(["a.pdf", "b.pdf"], [], None)
        self.assertEqual(first["keys"][0], first["part"]["key"])
        self.add("a.pdf", lecture("first"), lecture("fourth"))  # a correction changes the text
        later = server.study_guide(["a.pdf", "b.pdf"], first["keys"], None)
        self.assertNotIn(first["keys"][0], later["keys"])
        self.assertEqual((later["part"]["source"], later["keys"][1]), ("a.pdf", first["keys"][1]))

    def test_the_guide_stays_inside_the_scope(self):
        reply, parts = self.make(scope={"files": ["b.pdf"]})
        self.assertEqual({p["source"] for p in parts}, {"b.pdf"})
        self.assertIn("b.pdf", reply["scope_text"])
        self.assertNotIn("first organelle", " ".join(self.asked))

    def test_an_empty_scope_asks_no_model(self):
        with mock.patch.object(server, "use_ollama", side_effect=AssertionError):
            reply = server.study_guide(["a.pdf"], [], {"kinds": ["table"]})
        self.assertEqual((reply["scope_empty"], self.asked), (True, []))

    def test_the_request_is_checked(self):
        body = json.dumps({"sources": ["a.pdf"], "done": ["k"]})
        self.assertEqual(server.read_request("/api/guide", body)[:2], (["a.pdf"], ["k"]))
        for bad in (b"[1]", json.dumps({"sources": ["a.pdf"], "done": [1]})):
            with self.assertRaises(ValueError):
                server.read_request("/api/guide", bad)


if __name__ == "__main__":
    unittest.main()


def test_a_copied_speaker_notes_label_is_not_shown():
    assert list(guide.drafted("- speaker notes: Water the hedge in spring.")) == ["Water the hedge in spring."]
