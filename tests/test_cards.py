"""Flashcards, on made-up notes with a stand-in model. No model is called."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import quiz  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
from test_find import Notes  # noqa: E402


def lecture(word):
    return (f"The {word} organelle releases energy for the cell and keeps it working through the "
            "whole day, using oxygen and sugar taken in from the fluid that surrounds it on "
            "every side of the outer wall.")


GOOD = {word: (f"Q: What does the {word} organelle release?\nA: The {word} organelle releases energy.")
        for word in ("first", "second", "third")}


class Cards(Notes):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(search, "DATA", self.data),
                      mock.patch.object(server, "use_ollama"),
                      mock.patch.object(server, "load_index", self.load),
                      mock.patch.object(quiz, "search", lambda question, *index: []),
                      mock.patch.object(quiz, "chat", self.draft),
                      mock.patch.object(quiz, "generate", self.answer)):
            patch.start()
            self.addCleanup(patch.stop)
        self.add("a.pdf", lecture("first"), lecture("second"))
        self.add("b.pdf", lecture("third"))
        self.backed = True

    def load(self, sources, scope=None):
        passages = [p for name, (_, group) in search.notes().items() if name in sources for p in group]
        passages = scope.apply(passages, server.catalog(search.notes())) if scope else passages
        return passages, []

    def draft(self, instructions, message):
        self.drafting = next(word for word in GOOD if f"The {word} organelle" in message)
        return GOOD[self.drafting]

    def answer(self, question, results):
        return {"status": "supported" if self.backed else "unverified",
                "text": f"The {self.drafting} organelle releases energy."}

    def deck(self, sources=("a.pdf", "b.pdf"), scope=None):
        used, cards = [], []
        while True:
            reply = server.card(list(sources), used, scope)
            if reply.get("page"):
                used.append(reply["page"])
            if reply.get("card"):
                cards.append(reply["card"])
            if not reply.get("left"):
                return reply, cards, used

    def test_each_page_gives_one_card_and_none_is_repeated(self):
        _, cards, used = self.deck()
        self.assertEqual(sorted((c["source"], c["page"]) for c in cards),
                         [("a.pdf", 1), ("a.pdf", 2), ("b.pdf", 1)])
        after = server.card(["a.pdf", "b.pdf"], used)
        self.assertEqual((after["card"], after["page"], after["left"]), (None, None, 0))

    def test_a_card_that_fails_the_check_is_never_shown(self):
        self.backed = False
        _, cards, used = self.deck()
        self.assertEqual((cards, len(used)), ([], 3))

    def test_a_page_asked_again_gives_a_different_question(self):
        first = server.card(["b.pdf"], [])["card"]
        have = [("b.pdf", 1, first["question"], first["answer"])]
        again = server.card(["b.pdf"], [], have=have)
        self.assertEqual((again["card"], again["page"]), (None, ("b.pdf", 1)))  # the model repeated it
        sent = []

        def other(instructions, message):
            sent.append(message)
            self.drafting = "third"
            return "Q: What releases energy for the cell?\nA: The third organelle."

        with mock.patch.object(quiz, "chat", other), mock.patch.object(
                quiz, "generate", lambda *a: {"status": "supported", "text": "The third organelle."}):
            card = server.card(["b.pdf"], [], have=have)["card"]
        self.assertEqual(card["question"], "What releases energy for the cell?")
        self.assertIn(first["question"], sent[0])

    def test_cards_stay_inside_the_scope(self):
        reply, cards, _ = self.deck(scope={"files": ["b.pdf"]})
        self.assertEqual([(c["source"], c["page"]) for c in cards], [("b.pdf", 1)])
        self.assertIn("b.pdf", reply["scope_text"])
        _, cards, _ = self.deck(sources=["a.pdf"])
        self.assertEqual({c["source"] for c in cards}, {"a.pdf"})

    def test_an_empty_scope_asks_no_model(self):
        with mock.patch.object(server, "use_ollama", side_effect=AssertionError):
            reply = server.card(["a.pdf"], [], {"kinds": ["table"]})
        self.assertTrue(reply["scope_empty"])

    def test_a_mock_exam_is_planned_by_topic_without_a_model(self):
        with mock.patch.object(server, "use_ollama", side_effect=AssertionError):
            plan = server.mock_plan(["a.pdf", "b.pdf"])
            empty = server.mock_plan(["a.pdf"], {"kinds": ["table"]})
        self.assertEqual([(t["source"], t["name"], t["pages"]) for t in plan["topics"]],
                         [("a.pdf", None, [1, 2]), ("b.pdf", None, [1])])
        self.assertTrue(empty["scope_empty"])

    def test_a_named_page_is_the_only_one_tried(self):
        reply = server.card(["a.pdf", "b.pdf"], [], wanted=("a.pdf", 2))
        self.assertEqual((reply["page"], reply["card"]["page"]), (("a.pdf", 2), 2))
        gone = server.card(["a.pdf"], [], wanted=("a.pdf", 9))
        self.assertEqual((gone["page"], gone["card"]), (None, None))

    def test_the_request_is_checked(self):
        body = json.dumps({"sources": ["a.pdf"], "asked": [["a.pdf", 1]]})
        self.assertEqual(server.read_request("/api/card", body)[:2], (["a.pdf"], [("a.pdf", 1)]))
        body = json.dumps({"sources": ["a.pdf"], "have": [["a.pdf", 1, "q", "a"]]})
        self.assertEqual(server.read_request("/api/card", body)[4], [("a.pdf", 1, "q", "a")])
        body = json.dumps({"sources": ["a.pdf"], "page": ["a.pdf", 2]})
        self.assertEqual(server.read_request("/api/card", body)[5], ("a.pdf", 2))
        for body in (b"[1]", b'{"sources": ["a.pdf"], "page": 2}'):
            with self.assertRaises(ValueError):
                server.read_request("/api/card", body)


if __name__ == "__main__":
    unittest.main()
