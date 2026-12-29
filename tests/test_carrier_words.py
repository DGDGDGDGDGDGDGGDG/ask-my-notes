"""Words that only carry the answer ("lasts", "takes") do not count against it."""
import unittest

from grounding import MIN_SUPPORT, support

PAGE = """Workshop 1: Plant a Bed (20 mins)
Part A: Sketch Alone (5 mins)
Draw where each crop should go.
Part B: Plant in Pairs (15 mins)
Share the tools and set the seedlings out."""
def held(question, answer, text=PAGE):
    page = {"source": "a.pdf", "page": 1, "text": text, "needs_check": False}
    return support(answer, question, [(1, page)])[0] >= MIN_SUPPORT


class CarrierWords(unittest.TestCase):
    def test_how_long(self):
        question = "How long is sketching alone?"
        self.assertTrue(held(question, "Sketching alone lasts 5 mins."))
        self.assertTrue(held(question, "Sketching alone takes 5 minutes."))
        self.assertFalse(held(question, "Sketching alone lasts 15 mins."))
        self.assertFalse(held(question, "Sketching alone takes 20 minutes."))
        self.assertFalse(held(question, "Sketching alone takes 5 hours."))

    def test_lecture_says_is_not_a_claim(self):
        page = "A seed bed is not a lawn. It is a place for young plants."
        answer = "The lecture says a seed bed is not a lawn but a place for young plants."
        question = "What does the lecture say a seed bed is not, and is instead?"
        self.assertTrue(held(question, answer, page))
        self.assertFalse(held(question, "The lecture says a seed bed is a lawn.", page))
        self.assertFalse(held(question, "The lecture says a seed bed is not a place for young plants.", page))
        # Only for a question about the lecture or the notes.
        self.assertFalse(held("What is a seed bed not, and what is it instead?", answer, page))

    def test_start_time_is_not_a_length(self):
        for line, number in (("The break starts after 15 mins.", "15 minutes"),
                             ("The break is in 15 mins.", "15 minutes"),
                             ("The break is 20 mins late.", "20 minutes"),
                             ("The break is in 2 hours.", "2 hours"),
                             ("Arrive 30 mins before the break.", "30 minutes")):
            page = "Seminar\n" + line
            self.assertFalse(held("How long is the break?", f"The break lasts {number}.", page), line)
            self.assertFalse(held("How long is the break?", f"{number}.", page), line)

    def test_lengths_are_still_lengths(self):
        for line in ("The break lasts 15 mins.", "Stretch for 15 mins after the break.",
                     "The break is in 15 mins blocks.", "The break starts after 15 mins.\nIt is 15 mins long.",
                     "The break ends after 15 mins."):
            self.assertTrue(held("How long is the break?", "The break lasts 15 minutes.", "Seminar\n" + line), line)
        page = "Seminar\nThe break starts after 15 mins."
        self.assertTrue(held("How long until the break?", "15 minutes.", page))
        self.assertTrue(held("How long is it before the break?", "The break starts after 15 mins.", page))


if __name__ == "__main__":
    unittest.main()
