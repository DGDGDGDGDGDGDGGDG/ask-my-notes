"""A numbered item asked for by its place, and a name the page does not hold, on made-up text."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agreement import arrows  # noqa: E402
from grounding import MIN_SUPPORT, support  # noqa: E402

TENT = """Features of a good tent
1. Light to carry
2. Quick to pitch
3. Sheds heavy rain
4. Stands in wind"""
PICNIC = """Is it ready for the picnic?
The basket is packed and the rug is rolled."""


def supported(answer, question, text):
    return support(answer, question, [(1, {"page": 1, "text": text})])[0] >= MIN_SUPPORT


class Places(unittest.TestCase):
    def test_another_item_of_the_list_is_not_supported(self):
        for question in ("What is the third feature?", "What is the third feature of a good tent?",
                         "Which feature is third?"):
            self.assertFalse(supported("Quick to pitch.", question, TENT), question)
            self.assertTrue(supported("Sheds heavy rain.", question, TENT), question)

    def test_the_answer_may_repeat_the_place(self):
        self.assertTrue(supported("The third feature is sheds heavy rain.",
                                  "What is the third feature?", TENT))


class Names(unittest.TestCase):
    def test_a_name_the_page_lacks_is_not_supported(self):
        answer = "The basket is packed and the rug is rolled."
        self.assertFalse(supported(answer, "What is the Definition of Ready?", PICNIC))
        self.assertTrue(supported(answer, "What is the Definition of Ready?",
                                  "Definition of Ready\n" + answer))

    def test_a_definition_given_by_what_the_word_means(self):
        self.assertTrue(supported("Done means the basket is packed.", "What is the Definition of Done?",
                                  "Done means the basket is packed."))

    def test_initials_in_capitals(self):
        self.assertTrue(supported("The BOM lists every peg.", "What is the Bill of Materials?",
                                  "The BOM lists every peg."))


class OrdinalNames(unittest.TestCase):
    def test_an_item_named_by_its_own_place(self):
        laws = "Camp laws\n1. Zeroth law of camping\n2. First law of camping\n3. Second law of camping"
        self.assertTrue(supported("Second law of camping.", "What is the second law?", laws))

    def test_the_word_used_about_something_else_changes_nothing(self):
        text = TENT + "\nThe tent door opens in one second."
        self.assertFalse(supported("Sheds heavy rain.", "What is the second feature?", text))


class Sizes(unittest.TestCase):
    def test_a_count_is_not_an_amount_of_memory(self):
        text = "The pantry cache serves 5 items and takes 8 MB."
        question = "How much memory does the pantry cache take?"
        self.assertFalse(supported("The pantry cache serves 5 items.", question, text))
        self.assertTrue(supported("The pantry cache takes 8 MB.", question, text))

    def test_other_ways_of_saying_how_much(self):
        question = "How much memory does the pantry cache take?"
        for answer in ("The pantry cache takes 8-MB.", "The pantry cache takes 3 times as much."):
            self.assertTrue(supported(answer, question, answer), answer)


class LatexSigns(unittest.TestCase):
    def test_not_equal_is_not_read_as_a_line_break(self):
        self.assertEqual(arrows("x \\neq 0\nTall\\ntent \\notin S")[0], "x ≠ 0\nTall tent \\notin S")


if __name__ == "__main__":
    unittest.main()
