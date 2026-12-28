"""Answering from a passage the student picked, and reporting it as the right one."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import answer  # noqa: E402
import grounding  # noqa: E402
import reports  # noqa: E402
import server  # noqa: E402

FIRST = {"source": "a.pdf", "page": 3, "needs_check": False,
         "text": "The membrane controls what enters the cell."}
SECOND = {"source": "a.pdf", "page": 8, "needs_check": False,
          "text": "The wall gives the cell its shape."}
QUESTION = "What gives the cell its shape?"
RIGHT = "The wall gives the cell its shape."
LISTED = [(p["source"], p["page"], p["text"]) for p in (FIRST, SECOND)]


class Generate(unittest.TestCase):
    def ask(self, *said, only=SECOND, results=((2, FIRST), (1, SECOND))):
        with mock.patch.object(answer, "chat", side_effect=list(said)) as chat:
            return answer.generate(QUESTION, list(results), only=only), chat

    def test_the_model_sees_only_the_picked_passage(self):
        reply, chat = self.ask(RIGHT, "YES")
        self.assertEqual((reply["status"], reply["page"]), ("supported", 8))
        for call in chat.call_args_list:
            self.assertNotIn(FIRST["text"], call.args[1])

    def test_only_the_picked_passage_can_back_the_answer(self):
        # The words are in the other passage, so the full search would cite that one.
        reply, _ = self.ask(RIGHT, RIGHT, only=FIRST)
        self.assertEqual((reply["status"], reply["page"]), ("unverified", None))
        self.assertIn("words", reply["unbacked"]["reasons"])

    def test_a_page_lacking_a_word_found_elsewhere_is_not_enough(self):
        late = dict(FIRST, text="Late quizzes cannot be handed in late.")
        reports_page = dict(SECOND, text="Reports lose 5% for each day late.")
        results = ((2, late), (1, reports_page))
        with mock.patch.object(answer, "chat", side_effect=["5% for each day late."] * 2):
            reply = answer.generate("What is the penalty for a late quiz?", list(results),
                                    only=reports_page)
        self.assertEqual(reply["status"], "unverified")
        self.assertIn("passed_over", reply["unbacked"]["reasons"])

    def test_the_rest_of_the_picked_page_counts(self):
        heading = dict(SECOND, text="Shape")
        body = dict(SECOND, text="The wall does that for the cell.")
        elsewhere = [(2, dict(FIRST, text="Shape")), (1, body)]
        self.assertTrue(grounding.passed_over("What shape is the cell?", body, elsewhere))
        self.assertFalse(grounding.passed_over("What shape is the cell?", body,
                                               [*elsewhere, (1, heading)]))

    def test_the_second_check_still_decides(self):
        reply, _ = self.ask(RIGHT, "NO")
        self.assertEqual((reply["status"], reply["unbacked"]["reasons"]), ("unverified", ["second"]))


class AskPassage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        for target, name, value in (
                (server, "HISTORY", data / "history.json"), (server, "use_ollama", lambda: None),
                (server, "notes", lambda: {"a.pdf": (data, [FIRST, SECOND])}),
                (server, "catalog", lambda added: {"a.pdf": {"pages": 8, "sections": {"sections": []}}}),
                (reports, "DATA", data)):
            patched = mock.patch.object(target, name, value)
            patched.start()
            self.addCleanup(patched.stop)

    def request(self, **changes):
        body = {"question": QUESTION, "asked": "what about its shape?", "pick": 1, "scope": None,
                "passages": [dict(zip(("source", "page", "text"), p)) for p in LISTED], **changes}
        return server.read_request("/api/ask-passage", json.dumps(body))

    def test_the_answer_says_which_passage_and_is_saved(self):
        with mock.patch.object(answer, "chat", side_effect=[RIGHT, "YES"]):
            reply = server.ask_passage(*self.request())
        self.assertEqual((reply["status"], reply["picked"], reply["page"]), ("supported", 2, 8))
        self.assertEqual(reply["read_as"], QUESTION)
        self.assertEqual([p["page"] for p in reply["passages"]], [3, 8])
        (saved,) = server.load_history()
        self.assertEqual(saved["question"], "what about its shape?")

    def test_the_scope_it_was_asked_in_still_applies(self):
        with mock.patch.object(answer, "chat", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "have changed"):
                server.ask_passage(*self.request(scope={"pages": {"from": 1, "to": 4}}))

    def test_text_that_is_not_in_the_notes_is_refused(self):
        made_up = [{"source": "a.pdf", "page": 8, "text": "The nucleus gives the cell its shape."}]
        with mock.patch.object(answer, "chat", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "have changed"):
                server.ask_passage(*self.request(passages=made_up, pick=0))

    def test_a_pick_outside_the_list_is_refused(self):
        for pick in (-1, 2, "1", None, True):
            with self.assertRaisesRegex(ValueError, "could not be read", msg=pick):
                self.request(pick=pick)

    def test_a_report_keeps_the_passage_said_to_be_right(self):
        better = {"source": "a.pdf", "page": 8, "text": SECOND["text"], "rank": 2}
        request = {"question": QUESTION, "answer": "x", "label": "unverified", "cites": [],
                   "better": better}
        (report,) = server.change_reports("POST", [], json.dumps(request).encode())
        self.assertEqual(report["better"],
                         {"source": "a.pdf", "page": 8, "quote": SECOND["text"], "rank": 2})
        for bad in (dict(better, rank=0), dict(better, page="8"), {"rank": 1}, "a.pdf"):
            with self.assertRaisesRegex(ValueError, "could not be read", msg=bad):
                server.change_reports("POST", [], json.dumps(dict(request, better=bad)).encode())


if __name__ == "__main__":
    unittest.main()
