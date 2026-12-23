"""Practising missed flashcards, on made-up notes. No model is called."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import practice  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
from test_find import Notes  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


class Missed(Notes):
    def setUp(self):
        super().setUp()
        for module in (search, practice):
            patch = mock.patch.object(module, "DATA", self.data)
            patch.start()
            self.addCleanup(patch.stop)
        self.add("a.pdf", "The first organelle releases energy.", "The second one stores water.")
        self.add("b.pdf", "The third one builds proteins.")

    def card(self, source="a.pdf", page=1):
        passage = next(p for p in search.notes()[source][1] if p["page"] == page)
        return {"question": "What does it do?", "answer": "It works.", "quote": passage["text"],
                "source": source, "page": page, "needs_check": False, "text": passage["text"],
                "corrected": False}

    def weak(self, sources=("a.pdf", "b.pdf"), scope=None):
        return [(c["source"], c["page"], c["weak"])
                for c in server.weak_cards(list(sources), scope)["cards"]]

    def test_a_missed_card_stays_until_got_right_twice_in_a_row(self):
        card = self.card()
        self.assertIsNone(server.mark_card(card, True)["weak"])  # never missed: nothing kept
        self.assertEqual(self.weak(), [])
        self.assertEqual(server.mark_card(card, False)["weak"], 0)
        self.assertEqual(server.mark_card(card, True)["weak"], 1)
        self.assertEqual(server.mark_card(card, False)["weak"], 0)  # the count starts again
        self.assertEqual(server.mark_card(card, True)["weak"], 1)
        self.assertEqual(self.weak(), [("a.pdf", 1, 1)])
        self.assertIsNone(server.mark_card(card, True)["weak"])
        self.assertEqual(self.weak(), [])

    def test_a_card_made_with_a_kind_filter_on_can_be_marked(self):
        mixed = {"source": "a.pdf", "page": 1, "text": "Printed words.\nWords in a picture.",
                 "lines": [1, 2], "kinds": [[1, 1, "text"], [2, 2, "picture"]]}
        for kind, shown in (("text", "Printed words."), ("picture", "Words in a picture.")):
            card = dict(self.card(), question=kind, text=shown, quote=shown)
            self.assertEqual(practice.mark(card, False, [mixed]), 0, kind)
        self.assertEqual(len(practice.load()), 2)
        with self.assertRaises(ValueError):
            practice.mark(dict(self.card(), text="Printed"), False, [mixed])

    def test_only_cards_of_what_is_chosen_are_given(self):
        server.mark_card(self.card("a.pdf", 2), False)
        server.mark_card(self.card("b.pdf"), False)
        self.assertEqual(self.weak(["b.pdf"]), [("b.pdf", 1, 0)])
        self.assertEqual(self.weak(scope={"files": ["a.pdf"]}), [("a.pdf", 2, 0)])

    def test_a_card_of_a_changed_or_removed_page_is_not_given(self):
        old = self.card()
        server.mark_card(old, False)
        self.add("a.pdf", "Something else entirely.", "The second one stores water.")
        self.assertEqual(self.weak(), [])
        with self.assertRaises(ValueError):
            server.mark_card(old, False)
        server.mark_card(self.card("b.pdf"), False)
        practice.forget("b.pdf")
        self.assertNotIn("b.pdf", [e["card"]["source"] for e in practice.load()])

    def test_the_request_is_checked_and_a_damaged_file_is_left(self):
        for body in ({"card": [], "right": True}, {"card": {}, "right": "no"}):
            with self.assertRaises(ValueError):
                server.read_request("/api/card-mark", json.dumps(body))
        (self.data / "weak_cards.json").write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            server.mark_card(self.card(), False)
        self.assertEqual((self.data / "weak_cards.json").read_text(encoding="utf-8"), "{")


@unittest.skipUnless(NODE, "Node is not installed")
class Order(unittest.TestCase):
    def shown(self, cards, steps, missed=()):
        """The cards shown, when those in missed are missed each time they are turned."""
        script = (f"const {{ nextCard }} = require({json.dumps(str(ROOT / 'web' / 'practice.js'))});"
                  f"const deck = {{ cards: {json.dumps(cards)}, at: 0, turn: 0, from: 0 }};"
                  f"const seen = [0]; for (let i = 0; i < {steps}; i++) {{"
                  f"if ({json.dumps(list(missed))}.includes(deck.at)) deck.cards[deck.at].weak = 0;"
                  "deck.at = nextCard(deck); seen.push(deck.at); }"
                  "process.stdout.write(JSON.stringify(seen));")
        return json.loads(subprocess.run([NODE, "-e", script], capture_output=True, check=True,
                                         encoding="utf-8").stdout)

    def test_without_misses_cards_go_round_in_order(self):
        self.assertEqual(self.shown([{}, {}, {}], 5), [0, 1, 2, 0, 1, 2])

    def test_a_missed_card_comes_back_after_two_others(self):
        seen = self.shown([{} for _ in range(8)], 9, missed=[0])
        self.assertEqual(seen, [0, 1, 2, 0, 3, 4, 0, 5, 6, 0])

    def test_many_misses_do_not_hide_the_other_cards(self):
        seen = self.shown([{} for _ in range(10)], 40, missed=[0, 1, 2, 3])
        self.assertEqual(set(seen), set(range(10)))

    def test_cards_missed_before_come_first_and_never_twice_running(self):
        seen = self.shown([{"weak": 0}, {"weak": 1}, {}, {}], 12)
        self.assertEqual(seen[:2], [0, 1])
        self.assertTrue(all(a != b for a, b in zip(seen, seen[1:])))
        self.assertEqual(set(seen), {0, 1, 2, 3})

    def test_one_card_stays(self):
        self.assertEqual(self.shown([{}], 2, missed=[0]), [0, 0, 0])


if __name__ == "__main__":
    unittest.main()
