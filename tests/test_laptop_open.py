"""Problems left open after the laptop runs: an answer that only repeats what was asked how to
check, a date whose event is named below it, and exam notes that leave most of a page out."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import dates
import guide
from grounding import circular, support, unbacked

HOW = "How do I check whether a loaf counts as proved?"
LABELS = "PROVED in size and in feel"
PAGE = ("Bakery Opening\nThe first week sells nothing but plain bread.\n"
        "Cakes and coffee arrive some weeks afterwards.\n"
        "Opening bit by bit shows the baker what customers buy.")


class Circular(unittest.TestCase):
    def test_the_name_again_is_no_way_to_check(self):
        for said in ("A loaf is proved if it is proved in size and in feel.",
                     "You check it by ensuring it is proved in size and in feel.",
                     "Proved in size and in feel.",
                     "It is proved.",
                     "It is proved if it is proved in feel. If not, it is not proved."):
            self.assertTrue(circular(said, HOW), said)
        results = [(1, {"text": LABELS, "page": 1, "source": "a.pdf"})]
        said = "A loaf is proved if it is proved in size and in feel."
        self.assertEqual(support(said, HOW, results)[0], 0.0)
        self.assertIn("circular", unbacked(said, HOW, results)["reasons"])

    def test_a_real_test_and_other_questions_pass(self):
        for said in ("Does it spring back at a touch?",
                     "Proved loaves spring back at a touch.",
                     "Proved means it springs back at a touch.",
                     "Press it with a finger; if not, it is not proved.",
                     "Does it spring back at a touch? If it does not, it is not proved.",
                     "Press it with a finger. Otherwise it is not proved."):
            self.assertFalse(circular(said, HOW), said)
        self.assertFalse(circular("It is proved if it springs back.", "What is proved?"))


class DateNamedBelow(unittest.TestCase):
    def found(self, text):
        return list(dates.from_passage({"text": text, "page": 1, "source": "a.srt"}))

    def test_the_line_below_names_it_when_it_says_the_day_again(self):
        item, *_ = self.found("End of day Friday, 6 March, midnight.\nRight.\n"
                           "Your report goes in on Friday.")
        self.assertEqual(item["item"], "report")
        self.assertIn(dates.BELOW, item["flags"])
        self.assertIn("report goes in", item["quote"])

    def test_another_day_or_a_later_line_is_not_taken(self):
        for text in ("It is Tuesday, 3 March.\nThe quiz is on Friday.",
                     "It is Tuesday, 3 March.\nWe will talk about soil next.\n"
                     "Hand in the report on Tuesday."):
            self.assertIsNone(self.found(text)[0]["item"], text)


class ThinPages(unittest.TestCase):
    def notes(self, reply):
        part = {"passages": [{"text": PAGE, "page": 1, "source": "a.pdf", "needs_check": False}]}
        with mock.patch.object(guide, "chat", return_value=reply):
            return guide.write_pages(part, "")["lines"]

    def test_a_page_mostly_dropped_is_copied_beside_its_note(self):
        lines = self.notes("Opening bit by bit shows the baker what customers buy.\n"
                           "Penguins migrate across frozen oceans yearly.")
        self.assertEqual([n.get("quoted") for n in lines], [None, True])

    def test_nothing_dropped_means_no_copy(self):
        lines = self.notes("Opening bit by bit shows the baker what customers buy.")
        self.assertEqual([n.get("quoted") for n in lines], [None])


class NamedAgain(unittest.TestCase):
    ASKED = "How do I check whether a loaf counts as proved?"

    def test_the_name_said_again_after_the_subject(self):
        for said in ("A loaf is PROVED in minutes and in hours.", "The loaf is proved.",
                     "The loaf can be proved in a warm room."):
            self.assertTrue(circular(said, self.ASKED), said)

    def test_an_answer_that_says_how(self):
        for said in ("A loaf is proved when it springs back.", "A loaf is proved if a dent fills slowly.",
                     "A loaf is proved in that a dent fills slowly.", "A loaf is proved in size once it doubles.",
                     "A loaf is proved with a finger test.", "A loaf is proved at double its size.",
                     "A loaf is proved as a dent fills slowly.", "A loaf is proved on the second rise.",
                     "A loaf is proved in cases where a dent fills slowly.", "A loaf is proved in 2 hours.",
                     "A loaf is proved in the tin after a dent fills slowly.","A dent that fills slowly is proof."):
            self.assertFalse(circular(said, self.ASKED), said)


if __name__ == "__main__":
    unittest.main()
