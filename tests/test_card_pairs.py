"""Cards that ask two things at once, and refusals that lost good cards. Made-up notes; no model."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quiz  # noqa: E402

LABELLED = ("Before You Start\nClear & Bounded: Does everyone read it the same way? Do we know\n"
            "where it stops?\nSmall: Can one person finish it?")
TERMS = ("Testing Terms\n• Verification: checking that the product is built to its specification.\n"
         "• Validation: checking that the product meets the user's real need.")
PROSE = ("The lungs take in oxygen from the air with every breath.\n"
         "The kidneys filter waste out of the blood all day.")
TIMED = "Alarms\nA sun-based alarm has its own timer, labelled SUN on the chart."


class Pairs(unittest.TestCase):
    def test_half_an_answer_is_refused(self):
        for question, answer, text in (
                ("What does it mean to be Clear and Bounded?", "Does everyone read it the same way?", LABELLED),
                ("What are Verification and Validation?",
                 "checking that the product is built to its specification", TERMS),
                # a heading naming both is not a statement about both, and a noun may be repeated
                ("What is the difference between a queue and a stack?", "removes the oldest item first",
                 "Queues and stacks\nA queue removes the oldest item first.\nA stack removes the newest item first."),
                ("What do unit tests and system tests check?", "one function",
                 "Testing\nUnit tests check one function.\nSystem tests check the whole product."),
                # the only word of one of them is on a first line that is not a heading
                ("What do pumps and valves do?", "move the water",
                 "Pumps move the water along the\nmain line.\nValves stop it from flowing back."),
                ("What do the lungs and kidneys do?", "take in oxygen from the air", PROSE)):
            self.assertTrue(quiz.half_answered(question, answer, text), question)

    def test_a_question_asking_two_things_is_refused(self):
        passage = {"source": "a.pdf", "page": 1, "needs_check": False, "title": "Testing",
                   "text": "Testing\nUnit tests check one function and are written by developers."}
        self.assertTrue(quiz.acceptable("What do unit tests check?", "one function", passage))
        self.assertFalse(quiz.acceptable("What do unit tests check and who writes them?",
                                         "one function", passage))

    def test_whole_answers_are_kept(self):
        for question, answer, text in (
                ("What does it mean to be Clear and Bounded?",
                 "Everyone reads it the same way and we know where it stops", LABELLED),
                ("What are Verification and Validation?",
                 "built to its specification, and meets the user's real need", TERMS),
                ("What does it mean to be Small?", "One person can finish it", LABELLED),
                ("What do the brain and spinal cord form?", "the central nervous system",
                 "The brain and spinal cord form the central nervous system.")):
            self.assertFalse(quiz.half_answered(question, answer, text), question)

    def test_a_name_in_capitals_is_not_given_away_by_a_compound(self):
        self.assertFalse(quiz.echoes("Which timer starts a sun-based alarm?", "SUN", TIMED))
        self.assertTrue(quiz.echoes("What does the SUN timer do?", "SUN", TIMED))

    def test_the_questions_not_may_be_said_back(self):
        question = "Why is the system never an actor?"
        drafted = "Because actors are external"
        said = lambda text: quiz.agrees(drafted, question, {"status": "supported", "text": text})
        self.assertTrue(said("The system is never an actor because actors are external."))
        self.assertFalse(said("Actors are not external."))
        drafted = "The system is never an actor because actors are external"
        self.assertTrue(said("The system is never an actor because actors are external."))

    def test_stand_in_words_may_be_added_but_not_claims(self):
        text = "Borrowers are adults or registered schools that take books home from the library."
        self.assertTrue(quiz.question_backed("Who is considered a borrower?", text))
        for question in ("Who is a valid borrower?", "How do borrowers help the library?",
                         "Which borrower is missing?", "Who is a borrower besides teachers?",
                         "What distinguishes schools from adults?"):
            self.assertFalse(quiz.question_backed(question, text), question)


if __name__ == "__main__":
    unittest.main()
