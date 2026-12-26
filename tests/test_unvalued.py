"""An answer that only names the event does not say how probable it is."""
import unittest

from grounding import support, unbacked

PAGE = {"source": "made-up.pdf", "page": 3, "needs_check": False,
        "text": "Calls at the desk\nP(X > 15) = 0.0487\nThe number of calls in an hour is X."}


def share(answer, question):
    return support(answer, question, [(1.0, PAGE)])[0]


class Unvalued(unittest.TestCase):
    def test_the_event_alone_is_not_supported(self):
        question = "What is the probability that there are more than 15 calls in an hour?"
        for answer in ("P(X > 15)", "$P(X > 15)$.", "The probability is P(X > 15) (page 3).",
                       "Pr(15 < X)"):
            self.assertEqual(share(answer, question), 0.0, answer)
            self.assertEqual(unbacked(answer, question, [(1.0, PAGE)])["reasons"], ["novalue"])

    def test_answers_with_a_value_or_asked_for_the_wording_are_left_alone(self):
        for answer, question in (
                ("P(X > 15) = 0.0487", "What is the probability that there are more than 15 calls?"),
                ("P(X > 15)", "How is the probability of more than 15 calls written?"),
                ("P(X > 15)", "What is the probability notation for more than 15 calls?"),
                ("P(X > 15)", "Which probability is found for the busy hour?")):
            self.assertNotEqual(unbacked(answer, question, [(1.0, PAGE)])["reasons"], ["novalue"], answer)


if __name__ == "__main__":
    unittest.main()
