"""Checks that need no model. Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from grounding import MIN_SUPPORT, best_lines, support
from ingest import clean, page_text


def share(answer, question, text):
    return support(answer, question, [(1, {"text": text})])[0]


class Support(unittest.TestCase):
    def test_answer_taken_from_notes(self):
        self.assertGreaterEqual(share("Plants need light.", "What do plants need?",
                                      "Plants need light."), MIN_SUPPORT)

    def test_added_not_is_rejected(self):
        self.assertLess(share("Photosynthesis does not require light.", "What does photosynthesis require?",
                              "Photosynthesis requires light."), MIN_SUPPORT)

    def test_dropped_not_is_rejected(self):
        self.assertLess(share("Photosynthesis requires light.", "What does photosynthesis require?",
                              "Photosynthesis does not require light."), MIN_SUPPORT)

    def test_negation_elsewhere_in_passage_is_ignored(self):
        self.assertGreaterEqual(share("Photosynthesis requires light.", "What does photosynthesis require?",
                                      "Photosynthesis requires light.\nFungi do not photosynthesise."), MIN_SUPPORT)

    def test_cannot_until_states_a_requirement(self):
        self.assertGreaterEqual(share("You must add a card first.", "What comes before paying?",
                                      "You cannot pay until you add a card first."), MIN_SUPPORT)

    def test_number_with_another_unit_is_rejected(self):
        self.assertEqual(share("The exercise is worth 15 marks.", "How many marks is the exercise worth?",
                               "Group work (15 mins). Upload the exercise."), 0.0)

    def test_number_with_the_asked_unit_is_accepted(self):
        self.assertGreaterEqual(share("A sprint lasts 2 weeks.", "How many weeks does a sprint last?",
                                      "Each sprint lasts 2 weeks."), MIN_SUPPORT)

    def test_made_up_number_is_rejected(self):
        self.assertEqual(share("It takes 7 days.", "How long is it?", "It takes some days."), 0.0)

    def test_number_word_matches_digit(self):
        question = "How many times is a normal job retried?"
        wrong = {"page": 1, "text": "Jobs have three priorities: urgent, normal and idle."}
        right = {"page": 2, "text": "Priority: normal; Retry limit: 3"}
        result = support("A normal job is retried three times.", question, [(1, wrong), (2, right)])
        self.assertGreaterEqual(result[0], MIN_SUPPORT)
        self.assertEqual(result[1]["page"], 2)  # the table row, not the line that also says "three"

    def test_quote_prefers_the_line_with_the_question_words(self):
        passage = {"text": "Jobs have three priorities: urgent, normal and idle.\nPriority: normal; Retry limit: 3"}
        self.assertEqual(best_lines("3", passage, "What is the retry limit for normal jobs?"),
                         "Priority: normal; Retry limit: 3")

    def test_frequency_filler_word_does_not_count(self):
        self.assertGreaterEqual(share("Kelvar refreshes every 45 seconds.", "How often does Kelvar refresh?",
                                      "Kelvar refresh interval: 45 seconds"), MIN_SUPPORT)


class Cleaning(unittest.TestCase):
    def test_footer_removed_but_repeated_body_line_kept(self):
        body = "\n".join(f"line {c}" for c in "abc") + "\nAsk: is this vital?\n" + "\n".join(f"more {c}" for c in "abcdefg")
        pages = [(n, f"Title {n}\n{body}\nAll rights reserved.") for n in range(1, 6)]
        text = clean(pages)[0][1]
        self.assertNotIn("All rights reserved.", text)
        self.assertIn("Ask: is this vital?", text)


class ConverterOutput(unittest.TestCase):
    def test_table_rows_are_labelled_and_extra_notes_kept(self):
        text = page_text({
            "text": "Events\nType | Result\nState | Send alert",
            "tables": [{"header": ["Type", "Result"], "rows": [["State", "Send alert"]]}],
            "notes": ["colour #d73a49: State", "Link destination: example.org"],
        })
        self.assertIn("Type: State; Result: Send alert", text)
        self.assertNotIn("State | Send alert", text)
        self.assertIn("example.org", text)
        self.assertNotIn("colour", text)


if __name__ == "__main__":
    unittest.main()
