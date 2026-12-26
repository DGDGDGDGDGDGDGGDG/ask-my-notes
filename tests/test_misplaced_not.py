"""Answers that drop, add or move a "not" of the notes."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grounding import misplaced_not  # noqa: E402

SENTENCE = ("A bridge toll is not necessarily the same for every vehicle. The bridge is not open "
            "to lorries on weekdays.")
RULE = "We conclude that if the valve is not closed, then the tank does not stay full."
EXAMPLE = "Therefore, we conclude that the tank stays full."


def caught(claim, question, passage=SENTENCE, searched=None):
    return misplaced_not(claim, question, passage, searched or passage)


class MisplacedNot(unittest.TestCase):
    def test_a_not_left_out_or_put_in(self):
        question = "Is the bridge open to lorries on weekdays?"
        self.assertTrue(caught("No, the bridge is open to lorries on weekdays.", question))
        self.assertFalse(caught("No, the bridge is not open to lorries on weekdays.", question))
        self.assertFalse(caught("No, the bridge isn't open to lorries on weekdays.", question))

    def test_yes_to_must_with_not_necessarily(self):
        question = "Must a bridge toll be the same for every vehicle?"
        claim = "a bridge toll is not necessarily the same for every vehicle."
        self.assertTrue(caught("Yes, " + claim, question))
        self.assertFalse(caught("No, " + claim, question))

    def test_a_not_moved_within_a_condition(self):
        ask = "What happens to the tank?"
        self.assertFalse(caught("If the valve is not closed, the tank does not stay full.", ask, RULE))
        self.assertFalse(caught("If the tank stays full, then the valve is closed.", ask, RULE))
        for wrong in ("If the valve is closed, the tank does not stay full.",
                      "If the valve is not closed, the tank stays full.",
                      "If the tank does not stay full, then the valve is closed."):
            self.assertTrue(caught(wrong, ask, RULE), wrong)

    def test_the_question_gives_the_condition_and_the_rule_is_on_another_page(self):
        question = "If the valve is not closed, what happens to the tank?"
        searched = RULE + "\n\n" + EXAMPLE
        self.assertTrue(caught("The tank stays full.", question, EXAMPLE, searched))
        self.assertFalse(caught("The tank does not stay full.", question, RULE, searched))
        self.assertFalse(caught("We cannot conclude that the tank stays full.", question, RULE, searched))


if __name__ == "__main__":
    unittest.main()
