"""Priority names ("Should Have", "Could Have") that are otherwise ignored words."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grounding import MIN_SUPPORT, priorities, support, unbacked  # noqa: E402

RELEASE = "Tour plan\nLeg 1.1 has the MVP and some Should-Haves such as guest passes."
MOSCOW = ("MoSCoW\nMust Have\n- a permit and a van are needed to set off.\n"
          "Should Have\n- printed maps help but phones can stand in.\n"
          "Could Have\n- team shirts are fun if money is left.")


def results(text):
    return [(1, {"source": "a.pdf", "page": 1, "needs_check": False, "text": text})]


def backed(text, question, answer):
    return support(answer, question, results(text))[0] >= MIN_SUPPORT


class Priorities(unittest.TestCase):
    def test_another_priority_than_the_page_names(self):
        for answer in ("Leg 1.1 has the MVP and some Could-Haves.",
                       "Leg 1.1 has the MVP and some could haves.",
                       "Leg 1.1 has the MVP and some Could Have items.",
                       "Leg 1.1 has the MVP and some Must-Haves.",
                       "Leg 1.1 has the MVP and some Won't Haves."):
            with self.subTest(answer):
                self.assertFalse(backed(RELEASE, "What does Leg 1.1 have?", answer))
        reasons = unbacked("Leg 1.1 has the MVP and some Could-Haves.",
                           "What does Leg 1.1 have?", results(RELEASE))
        self.assertEqual(reasons["reasons"], ["priority"])
        self.assertEqual(len(reasons["spans"]), 1)

    def test_the_priority_the_page_names(self):
        for answer in ("Leg 1.1 has the MVP and some Should-Haves.",
                       "Leg 1.1 has the MVP and some Should Have guest passes."):
            with self.subTest(answer):
                self.assertTrue(backed(RELEASE, "What does Leg 1.1 have?", answer))

    def test_one_priority_given_for_another_on_the_same_page(self):
        question = "What does Should Have cover?"
        self.assertTrue(backed(MOSCOW, question, "Printed maps help but phones can stand in."))
        self.assertFalse(backed(MOSCOW, question, "Team shirts are fun if money is left."))

    def test_the_answer_names_the_wrong_priority_for_an_item(self):
        question = "Which category can phones stand in for?"
        self.assertTrue(backed(MOSCOW, question, "Should Have: printed maps help but phones can stand in."))
        self.assertFalse(backed(MOSCOW, question, "Could Have: printed maps help but phones can stand in."))
        self.assertFalse(backed(MOSCOW, "Are team shirts a Should Have?", "Yes, team shirts are a Should Have."))
        self.assertTrue(backed(MOSCOW, "Are team shirts a Could Have?", "Yes, team shirts are a Could Have."))

    def test_ordinary_verbs_are_not_priorities(self):
        for text in ("The van should carry tents.", "Could this fail? It must not.",
                     "You should have a backup.", "Should the server stop, users wait.",
                     "A driver could list the risks that will not happen."):
            with self.subTest(text):
                self.assertEqual(priorities(text), set())
        page = "Bookings\nThe clerk writes every booking in the ledger."
        self.assertTrue(backed(page, "What does the clerk do with bookings?",
                               "The clerk writes every booking in the ledger, as it should."))

    def test_ways_a_slide_writes_a_priority(self):
        for text in ("Priority: Should", "| Tent | Should |", "Should: bring a stove",
                     "It is a should-have.", "Rated 'should'.", "MoSCoW: Must, Should, Could"):
            with self.subTest(text):
                self.assertIn("should", priorities(text))

    def test_a_heading_with_a_small_h(self):
        for heading in ("Must have:", "Must have", "Must have (MVP):"):
            page = (f"Scope\n{heading}\n- a permit and a van are needed to set off.\n"
                    "Should have:\n- printed maps help but phones can stand in.")
            question = "What is needed to set off?"
            with self.subTest(heading):
                self.assertIn("must", priorities(page))
                self.assertTrue(backed(page, question, "Must Have: a permit and a van are needed to set off."))
                self.assertFalse(backed(page, question, "Should Have: a permit and a van are needed to set off."))

        self.assertIn("must", priorities("1. Must have:"))

    def test_a_priority_in_a_table_row(self):
        page = ("Kit list\n| Item | Priority |\n|---|---|\n| Tent | Must |\n"
                "| Tent pegs | Could |\n| Lantern | Could Have |")
        question = "Which priority does the item have?"
        for answer in ("Tent is a Must.", "Tent pegs is a Could.", "Lantern is a Could Have."):
            with self.subTest(answer):
                self.assertTrue(backed(page, question, answer))
        for answer in ("Tent is a Could Have.", "Tent pegs is a Must.", "Lantern is a Must."):
            with self.subTest(answer):
                self.assertFalse(backed(page, question, answer))
