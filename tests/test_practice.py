"""Practising missed flashcards, on made-up notes. No model is called."""
import json
import shutil
import subprocess
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import practice  # noqa: E402
import quiz  # noqa: E402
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
        return [(c["source"], c["page"], c.get("weak"))
                for c in server.weak_cards(list(sources), scope)["cards"]]

    def missed_on_map(self, scope=None):
        reply = server.mind_map(["a.pdf", "b.pdf"], scope)
        return {f["source"]: f.get("missed_pages") for f in reply["files"]}

    def test_the_mind_map_marks_missed_pages_until_they_are_learnt(self):
        card = self.card("a.pdf", 2)
        server.mark_card(card, False)
        server.mark_card(self.card("a.pdf", 1), True)  # got right, never missed: not marked
        self.assertEqual({"a.pdf": {2: 1}, "b.pdf": None}, self.missed_on_map())
        self.assertEqual({"a.pdf": None}, self.missed_on_map({"pages": {"from": 1, "to": 1},
                                                              "files": ["a.pdf"]}))
        server.mark_card(card, True)
        self.assertEqual({2: 1}, self.missed_on_map()["a.pdf"])
        server.mark_card(card, True)
        self.assertIsNone(self.missed_on_map()["a.pdf"])

    def test_a_quiz_question_got_right_counts_only_if_it_is_kept(self):
        card = self.card()
        self.assertEqual({"weak": None, "days": None}, server.mark_card(card, True, True))
        self.assertEqual([], practice.load())
        server.mark_card(card, False)
        self.assertEqual(1, server.mark_card(card, True, True)["weak"])

    def test_the_mind_map_is_drawn_though_the_saved_cards_are_damaged(self):
        (self.data / "weak_cards.json").write_text("{", encoding="utf-8")
        reply = server.mind_map(["a.pdf", "b.pdf"])
        self.assertEqual(2, len(reply["files"]))
        self.assertIn("weak_cards.json", " ".join(reply["warnings"]))

    def test_a_missed_card_stays_until_got_right_twice_in_a_row(self):
        card = self.card()
        self.assertEqual(server.mark_card(card, False)["weak"], 0)
        self.assertEqual(server.mark_card(card, True)["weak"], 1)
        self.assertEqual(server.mark_card(card, False)["weak"], 0)  # the count starts again
        self.assertEqual(server.mark_card(card, True)["weak"], 1)
        self.assertEqual(self.weak(), [("a.pdf", 1, 1)])
        self.assertEqual(server.mark_card(card, True), {"weak": None, "days": 1})
        self.assertEqual(self.weak(), [])  # due tomorrow

    def on(self, day):
        """Act as if it is this many days from now."""
        fake = mock.Mock(wraps=date, min=date.min)
        fake.today.return_value = date.today() + timedelta(day)
        return mock.patch.object(practice, "date", fake)

    def due_and_later(self):
        reply = server.weak_cards(["a.pdf", "b.pdf"])
        return ([c["page"] for c in reply["cards"]],
                [(c["page"], c["days"]) for c in reply["later"]])

    def test_a_known_card_comes_back_after_longer_gaps(self):
        card = self.card()
        self.assertEqual(server.mark_card(card, True), {"weak": None, "days": 3})
        self.assertEqual(self.due_and_later(), ([], [(1, 3)]))
        day = 0
        for wait, next_gap in ((3, 7), (7, 16), (16, 35), (35, 90), (90, 90)):
            day += wait
            with self.on(day):
                self.assertEqual(self.due_and_later(), ([1], []))
                self.assertEqual(server.mark_card(card, True)["days"], next_gap)

    def test_right_before_it_is_due_changes_nothing_and_a_miss_starts_again(self):
        card = self.card()
        server.mark_card(card, True)
        with self.on(1):
            self.assertEqual(server.mark_card(card, True)["days"], 2)
        with self.on(3):
            self.assertEqual(server.mark_card(card, True)["days"], 7)
            self.assertEqual(server.mark_card(card, False), {"weak": 0, "days": None})
            self.assertEqual(self.due_and_later(), ([1], []))
            server.mark_card(card, True)
            self.assertEqual(server.mark_card(card, True)["days"], 1)

    def test_missed_cards_come_first_and_cards_saved_without_a_date_are_due(self):
        server.mark_card(self.card("a.pdf", 2), True)
        server.mark_card(self.card("a.pdf", 1), False)
        path = self.data / "weak_cards.json"
        saved = json.loads(path.read_text(encoding="utf-8"))["cards"]
        for entry in saved:
            del entry["due"]  # as written by the version before
        path.write_text(json.dumps({"cards": saved}), encoding="utf-8")
        self.assertEqual(self.due_and_later(), ([1, 2], []))
        self.assertEqual(self.weak(), [("a.pdf", 1, 0), ("a.pdf", 2, None)])

    def test_a_card_made_with_a_kind_filter_on_can_be_marked(self):
        mixed = {"source": "a.pdf", "page": 1, "text": "Printed words.\nWords in a picture.",
                 "lines": [1, 2], "kinds": [[1, 1, "text"], [2, 2, "picture"]]}
        for kind, shown in (("text", "Printed words."), ("picture", "Words in a picture.")):
            card = dict(self.card(), question=kind, text=shown, quote=shown)
            self.assertEqual(practice.mark(card, False, [mixed])["weak"], 0, kind)
        self.assertEqual(len(practice.load()), 2)
        with self.assertRaises(ValueError):
            practice.mark(dict(self.card(), text="Printed"), False, [mixed])

    def test_a_card_from_a_page_with_links_or_a_long_page_can_be_marked(self):
        words = " ".join(["The nucleus of a made-up cell keeps the plans for every protein."] * 40)
        self.add("c.pdf", "The quiet vacuole keeps water and salts apart from the rest of the made-up "
                 "plant cell, and presses outward so that the soft stem holds itself upright in a "
                 "breeze.\n\n[Links and notes]\nLink: https://example.org/cells", words)
        passages = search.notes()["c.pdf"][1]
        parts = quiz.usable(passages)
        self.assertGreater(len(parts), 2)  # the long page is split
        for part in parts:
            card = dict(self.card(), source="c.pdf", page=part["page"], quote=part["text"],
                        text=part["text"])
            self.assertEqual(server.mark_card(card, False)["weak"], 0)
        with self.assertRaisesRegex(ValueError, "text has changed"):
            server.mark_card(dict(card, text=card["text"] + " More."), False)

    def test_past_the_cap_missed_cards_are_kept(self):
        card = self.card()
        with mock.patch.object(practice, "MAX_CARDS", 3):
            for question, right in (("missed", False), ("known", True), ("later", True), ("new", True)):
                server.mark_card(dict(card, question=question), right)
            self.assertEqual([e["card"]["question"] for e in practice.load()], ["missed", "later", "new"])
            for question in ("m2", "m3", "m4"):  # all missed: the oldest of them goes
                server.mark_card(dict(card, question=question), False)
            server.mark_card(dict(card, question="just marked"), True)
            self.assertEqual([e["card"]["question"] for e in practice.load()], ["m3", "m4", "just marked"])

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


@unittest.skipUnless(NODE, "Node is not installed")
class Deck(unittest.TestCase):
    def run_cards(self, steps):
        """What steps gives back, run against web/cards.js with the page and server stood in for."""
        script = (
            "const vm = require('vm'), fs = require('fs');"
            "const node = { addEventListener() {}, setAttribute() {}, replaceChildren(...all) {"
            "  this.said = all[0]; } };"
            "const nodes = {};"
            "const context = { $: (id) => nodes[id] ??= { ...node }, window: node, document: node,"
            "  panelMode: '', subjectId: '', tickedSources: () => [], currentScope: () => null,"
            "  quizScope: () => 'all', inUse: () => true };"
            "vm.createContext(context);"
            f"vm.runInContext(fs.readFileSync({json.dumps(str(ROOT / 'web' / 'cards.js'))}, 'utf8'), context);"
            f"vm.runInContext({json.dumps(f'(async () => {{ {steps} }})()')}, context)"
            ".then((out) => process.stdout.write(JSON.stringify(out)));")
        return json.loads(subprocess.run([NODE, "-e", script], capture_output=True, check=True,
                                         encoding="utf-8").stdout)

    def test_a_corrected_page_loses_its_card_before_the_second_pass_reaches_it(self):
        self.assertEqual(self.run_cards(
            "Object.assign(deck, { scope: 'all', used: [], cards: [{ source: 'a', page: 1 }],"
            "  later: [{ source: 'a', page: 1 }, { source: 'b', page: 1 }] });"
            "forgetCards('a', 1);"
            "return [deck.cards.length, deck.later.map((card) => card.source)];"), [0, ["b"]])

    def test_a_topic_asks_only_for_its_own_pages_and_shows_only_their_cards(self):
        out = self.run_cards(
            "const card = (page) => ({ source: 'a', page, question: 'q' + page });"
            "const asked = [];"
            "api = async (path, options) => path === '/api/weak-cards'"
            "  ? { cards: [card(1), card(3)], later: [] }"
            "  : (asked.push(JSON.parse(options.body).page), { card: card(2), page: ['a', 2], left: 9 });"
            "textChanges = []; changedSince = () => false; workingLine = (t) => t; isTranscript = () => false;"
            "element = () => ({ ...$('made') }); notices = () => [];"
            "deck.focus = { name: 'Deltas', pages: [['a', 1], ['a', 2]], scope: 'all' };"
            "drawCardSource = () => {};"
            "await makeCards();"
            "return [asked, deck.cards.map((c) => c.page), deck.left];")
        # Page 1 has a saved card, so it is asked again only once the others have been tried.
        self.assertEqual([[["a", 2]], [1, 2], 0], out)

    def test_cards_held_that_become_due_go_to_the_front_and_are_counted(self):
        # In the deck: one never due, one due all along, one marked here and one shown early.
        out = self.run_cards(
            "const card = (question, more) => ({ source: 'a', page: 1, question, ...more });"
            "Object.assign(deck, { scope: 'all', day: 'yesterday', at: 1, cards: [card('new'),"
            "  card('waiting', { review: true }), card('marked'), card('early', { review: true, days: 1 })] });"
            "api = async () => ({ later: [], cards: ['waiting', 'marked', 'early']"
            "  .map((q) => card(q, { review: true })) });"
            "await checkDay();"
            "return [deck.cards.map((c) => c.question), deck.at, $('cards-status').said,"
            "  deck.cards.some((c) => 'days' in c)];")
        self.assertEqual(out, [["marked", "early", "new", "waiting"], 0,
                               "2 more cards are due today.", False])


if __name__ == "__main__":
    unittest.main()
