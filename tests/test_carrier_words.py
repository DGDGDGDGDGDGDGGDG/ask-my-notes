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


if __name__ == "__main__":
    unittest.main()
