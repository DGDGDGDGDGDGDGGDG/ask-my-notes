import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from quiz import acceptable, agrees, parse, usable, vague
from search import best

PASSAGE = {"source": "a.pdf", "page": 1, "needs_check": False,
           "text": "A saga is a tale that is too long to tell in one evening."}


class Quiz(unittest.TestCase):
    def test_reads_the_two_lines(self):
        self.assertEqual(parse("Q: What is a saga?\nA: A tale too long for one evening."),
                         ("What is a saga?", "A tale too long for one evening."))
        self.assertIsNone(parse("SKIP"))

    def test_keeps_a_backed_up_question_only(self):
        answer = "A tale too long to tell in one evening."
        self.assertTrue(acceptable("What is a saga?", answer, PASSAGE))
        self.assertFalse(acceptable("What does this passage call a saga?", answer, PASSAGE))
        self.assertFalse(acceptable("What is a saga?", "A poem sorted by rhyme.", PASSAGE))
        self.assertFalse(acceptable("Is a tale too long to tell in one evening?",
                                    "A tale too long to tell in one evening.", PASSAGE))

    def test_a_question_stating_what_the_passage_does_not_is_dropped(self):
        answer = "A tale too long to tell in one evening."
        for question in ("What is a saga, first defined in 1999?", "What is a saga in a sailor's logbook?",
                         "What is a saga that is not a tale?"):
            self.assertFalse(acceptable(question, answer, PASSAGE), question)
        self.assertTrue(acceptable("What is the meaning of the term saga?", answer, PASSAGE))
        self.assertTrue(acceptable("Which tales are sagas?", answer, PASSAGE))

    def test_a_word_that_only_shapes_a_question_need_not_be_on_the_page(self):
        answer = "A tale too long to tell in one evening."
        for question in ("What does the term saga refer to?", "What is actually meant by a saga?",
                         "What is a saga, regarding its shape?"):
            self.assertTrue(acceptable(question, answer, PASSAGE), question)

    def test_a_card_that_only_points_at_something_is_dropped(self):
        passage = dict(PASSAGE, text="We hold two meetings. The first one shows the software. "
                                     "The second stage of a saga is the telling.")
        for question, answer in (("Which meeting shows the software?", "The first one"),
                                 ("What does the first one show?", "the software"),
                                 ("What is shown at the first meeting?", "the software"),
                                 ("What differs between the two meetings?", "one shows the software")):
            self.assertFalse(acceptable(question, answer, passage), question)
        self.assertTrue(acceptable("What is the second stage of a saga?", "the telling", passage))

    def test_cards_that_say_what_they_mean_are_kept(self):
        for question, answer in (
                ("What is discussed at a sprint retrospective?", "How the team worked"),
                ("What does a speaker convert electrical signals into?", "Sound"),
                ("Where are alternative paths described?", "In the extensions"),
                ("In test-driven development, what is the first step?", "Write a failing test"),
                ("In a user story, what does the first part state?", "The role"),
                ("What is the SI unit of time?", "The second"),
                ("Which item does a stack remove first?", "The last one"),
                ("What are the two types of requirement?", "Functional and non-functional")):
            self.assertFalse(vague(question, answer), question)

    def test_more_cards_that_only_point_are_vague(self):
        for question, answer in (("Which meeting shows the software?", "The first meeting"),
                                 ("Which is faster?", "The latter approach"),
                                 ("What do the two methods share?", "a goal"),
                                 ("What is the first step?", "planning"),
                                 ("At the first meeting, what is shown?", "the software")):
            self.assertTrue(vague(question, answer), question)

    def test_second_answer_must_say_the_same(self):
        answer = "A tale too long for one evening."
        self.assertTrue(agrees(answer, "What is a saga?",
                               {"status": "supported", "text": "A tale too long to tell in one evening."}))
        self.assertFalse(agrees(answer, "What is a saga?", {"status": "unverified", "text": answer}))

    def test_a_different_number_or_a_not_is_not_agreement(self):
        said = lambda text: {"status": "supported", "text": text}
        self.assertFalse(agrees("A match lasts 4 sets.", "How long is a match?", said("A match lasts 2 sets.")))
        self.assertFalse(agrees("Seats can be moved.", "What about seats?", said("Seats cannot be moved.")))

    def test_picture_text_running_into_the_next_passage_is_left_out(self):
        own = dict(PASSAGE, text="word " * 30 + "\n\n[Text read from the page picture]\nfragment one")
        rest = dict(PASSAGE, text="fragment " * 30)
        self.assertNotIn("fragment", " ".join(p["text"] for p in usable([own, rest])))

    def test_classwork_slides_are_not_asked_about(self):
        activity = dict(PASSAGE, text="Activity 4: trade your riddles (7 mins) " + "word " * 30)
        self.assertEqual(usable([activity]), [])


class RepeatedPassages(unittest.TestCase):
    def test_a_passage_repeating_a_better_one_is_skipped(self):
        page = lambda n, text: {"source": "a.pdf", "page": n, "text": text}
        first = page(1, "crisp golden hollow fragrant light")
        results = best([(3, first), (2, page(2, "crisp golden hollow")), (1, page(3, "cooling rack"))], 5, 2)
        self.assertEqual([p["page"] for _, p in results], [1, 3])

    def test_a_passage_saying_the_opposite_or_another_number_is_kept(self):
        page = lambda n, text: {"source": "a.pdf", "page": n, "text": text}
        base = "Seats in the front row can be moved by the usher"
        for other in (base.replace("can be", "cannot be"), base + " in row 5"):
            results = best([(2, page(1, base)), (1, page(2, other))], 5, 2)
            self.assertEqual(len(results), 2, other)


if __name__ == "__main__":
    unittest.main()
