"""An answer that only names the event does not say how probable it is."""
import unittest

from grounding import support, unbacked, unvalued

PAGE = {"source": "made-up.pdf", "page": 3, "needs_check": False,
        "text": "Calls at the desk\nP(X > 15) = 0.0487\nThe number of calls in an hour is X."}


def share(answer, question):
    return support(answer, question, [(1.0, PAGE)])[0]


class Unvalued(unittest.TestCase):
    def test_the_event_alone_is_not_supported(self):
        question = "What is the probability that there are more than 15 calls in an hour?"
        for answer in ("P(X > 15)", "$P(X > 15)$.", "The probability is P(X > 15) (page 3).",
                       "Pr(X > 15)", "P[X > 15]", "P(X > 15) =",
                       "The probability that there are more than 15 calls is P(X > 15)."):
            self.assertEqual(share(answer, question), 0.0, answer)
            self.assertEqual(unbacked(answer, question, [(1.0, PAGE)])["reasons"], ["novalue"])

    def test_other_ways_of_asking(self):
        for question in ("How likely is it that there are more than 15 calls?",
                         "What is the chance of more than 15 calls?",
                         "What is the exact probability of more than 15 calls?"):
            self.assertEqual(unbacked("P(X > 15)", question, [(1.0, PAGE)])["reasons"], ["novalue"], question)

    def test_saying_how_x_is_distributed_gives_no_value(self):
        question = "What is the probability that there are more than 15 calls in an hour?"
        for clause in (", where X ∼ Poisson(9).", ", where $X \\sim Poisson(9)$.", " where X follows a Poisson(9) distribution."):
            answer = "The probability that some calls have to wait is P(X > 15)" + clause
            self.assertTrue(unvalued(answer, question, PAGE["text"]), answer)
        self.assertFalse(unvalued("It is P(X > 15), where X ∼ Poisson(9), which is 0.0487.", question, PAGE["text"]))

    def test_the_value_may_end_a_line_of_working(self):
        for text in ("P(X > 15) = 1 - P(X <= 15)\n= 1 - 0.9513\n= 0.0487", "P(X>15) is about 4.87%.",
                     "$P(X > 15)$, is 0.0487"):
            self.assertTrue(unvalued("P(X > 15)", "What is the probability of more than 15 calls?", text), text)

    def test_the_event_is_left_alone_when_the_page_gives_it_no_value(self):
        question = "What is the probability shown by the busy hour curve?"
        for text in ("The busy hour curve shows P(X > 15).", "P(X > 15) = 1 - P(X <= 15)",
                     "P(X > 16) = 0.0221", "P(X <= 15) = 0.9513"):
            self.assertFalse(unvalued("P(X > 15)", question, text), text)

    def test_a_question_that_gives_the_value_asks_for_the_event(self):
        for question in ("Find the probability that equals 0.0487.",
                         "What is the probability shown by the shaded area?"):
            self.assertFalse(unvalued("P(X > 15)", question, PAGE["text"]), question)

    def test_answers_with_a_value_or_asked_for_the_wording_are_left_alone(self):
        for answer, question in (
                ("P(X > 15) = 0.0487", "What is the probability that there are more than 15 calls?"),
                ("P(X > 15)", "How is the probability of more than 15 calls written?"),
                ("P(X > 15)", "What is the probability notation for more than 15 calls?"),
                ("P(X > 15)", "Which probability is found for the busy hour?")):
            self.assertNotEqual(unbacked(answer, question, [(1.0, PAGE)])["reasons"], ["novalue"], answer)


if __name__ == "__main__":
    unittest.main()
