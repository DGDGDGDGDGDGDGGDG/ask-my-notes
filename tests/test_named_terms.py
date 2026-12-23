"""Three kinds of answer found wrong, on made-up text."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dates  # noqa: E402
from grounding import MIN_SUPPORT, support  # noqa: E402

TRIPS = """Viewing a flat
Near & Bright: Is work a short ride away? Does sun reach the
kitchen in winter?
Dry & Calm: Are the walls free of damp? Can I sleep despite the
traffic?"""
PICK = "Which two words are about a short ride to work and sun in the kitchen?"
PARTS = """Family chart
Two things go on the chart
1. People
2. Ties between people"""


def supported(answer, question, text):
    return support(answer, question, [(1, {"page": 1, "text": text})])[0] >= MIN_SUPPORT


class Terms(unittest.TestCase):
    def test_a_name_taken_from_another_terms_line_is_not_supported(self):
        self.assertFalse(supported("Near and Dry.", PICK, TRIPS))
        self.assertTrue(supported("Near & Bright.", PICK, TRIPS))

    def test_a_second_sentence_still_belongs_to_its_term(self):
        self.assertTrue(supported("Can I sleep despite the traffic?",
                                  "How do I check whether a flat counts as calm?", TRIPS))

    def test_a_kind_of_line_needs_a_page_that_speaks_of_lines(self):
        question = "What kind of line joins one person to another?"
        self.assertFalse(supported("Ties between people.", question, PARTS))
        self.assertTrue(supported("A dotted line.", question, PARTS + "\nA dotted line shows a tie by marriage."))


class Dates(unittest.TestCase):
    def test_software_tests_do_not_call_off_an_exam(self):
        self.assertEqual(dates._events("Pick the pytest test case over the plain test case."), set())
        self.assertEqual(dates._events("Unit test 2 is cancelled."), {("test", 2)})

    def test_a_code_review_names_its_date(self):
        self.assertEqual(dates.event("Please finish the code review by that day."),
                         (True, "code review"))


if __name__ == "__main__":
    unittest.main()
