"""Why an answer is not verified: which words are marked and what is said about the rest."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import answer  # noqa: E402
from grounding import MIN_SUPPORT, support, unbacked  # noqa: E402

NOTES = ("Cells\nThe membrane controls what enters the cell. It does not make energy.\n"
         "Group work (15 mins) has 3 roles. 队列先进先出")


def why(claim, question="What does the membrane do?", typed=None, text=NOTES):
    """(the marked words, the reasons)"""
    found = unbacked(claim, question, [(1, {"page": 1, "text": text})], typed)
    return [claim[start:end] for start, end in found["spans"]], found["reasons"]


class Marks(unittest.TestCase):
    def test_words_the_passage_does_not_hold_are_marked_together(self):
        self.assertEqual(why("The membrane controls what enters and produces glucose."),
                         (["produces glucose"], ["words"]))

    def test_a_number_found_nowhere(self):
        self.assertEqual(why("The membrane controls 47 things that enter the cell."),
                         (["47 things"], ["words", "number"]))

    def test_page_references_and_list_numbers_are_not_marked(self):
        claim = "1. The membrane controls what enters (page 9).\n2. It stores glucose."
        self.assertEqual(why(claim), (["stores glucose"], ["words"]))

    def test_chinese_marks_the_characters_that_are_missing(self):
        self.assertEqual(why("队列后进后出"), (["列后进后出"], ["words"]))

    def test_reasons_when_every_word_is_there(self):
        self.assertEqual(why("The membrane does make energy.", "What is made?",
                             text="The membrane does not make energy."), ([], ["not"]))
        self.assertEqual(why("It is worth 15 marks.", "How many marks is it?",
                             text="It is worth Group Work (15 mins)."), (["marks"], ["words", "pairing"]))
        self.assertEqual(why("It is 15 marks.", "How many marks is it?",
                             text="Group Work (15 mins). No marks here."), ([], ["pairing"]))

    def test_a_word_brought_in_from_an_earlier_answer(self):
        self.assertEqual(why("Yes.", "Does the membrane need estimation?", typed="Does it need that?",
                             text="Planning is needed for that."), ([], ["bare"]))
        self.assertEqual(why("Planning.", "Does the membrane need estimation?", typed="Does it need that?",
                             text="Planning is needed for that."), ([], []))


class LabelsUnchanged(unittest.TestCase):
    def test_what_support_returns(self):
        question = "What does the membrane do?"
        for claim, share in (("The membrane controls what enters the cell.", 1.0),
                             ("The membrane controls what enters and produces glucose.", 0.5),
                             ("The membrane controls 47 things that enter.", 0.0),
                             ("The membrane does make energy.", 0.0),
                             ("队列先进先出", 1.0), ("Yes.", 0.0)):
            got, _ = support(claim, question, [(1, {"page": 1, "text": NOTES})])
            self.assertAlmostEqual(got, share, msg=claim)

    def test_only_an_unverified_answer_says_why(self):
        results = [(1, {"source": "a.pdf", "page": 1, "text": NOTES})]
        for drafted, status in (("The membrane controls what enters the cell.", "supported"),
                                ("The membrane produces glucose.", "unverified"),
                                ("Not found in your notes.", "not found")):
            with mock.patch.object(answer, "chat",
                                   side_effect=lambda told, _: "YES" if told == answer.VERIFY else drafted):
                reply = answer.generate("What does the membrane do?", results)
            self.assertEqual(reply["status"], status)
            self.assertEqual("unbacked" in reply, status == "unverified")


if __name__ == "__main__":
    unittest.main()
