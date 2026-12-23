"""A numbered item asked for by its place, and a name the page does not hold, on made-up text."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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


if __name__ == "__main__":
    unittest.main()
