import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import guide  # noqa: E402
from grounding import circular  # noqa: E402

PAGE = ("B - Batch Baking\nThese doughs can sit overnight and still rise well.\n"
        'Ask: "Is this dough sticky, or can it take more flour?" If it can take more flour, it might be\n'
        "Batch Baking.")


def kept(line):
    passage = {"source": "bakery.pdf", "page": 3, "text": PAGE, "needs_check": False}
    return guide.backed(line, [passage])


class Asked(unittest.TestCase):
    def test_a_question_is_not_said_as_fact(self):
        self.assertIsNone(kept("Batch Baking applies if the dough is sticky or can take more flour."))

    def test_what_the_page_states_or_asks_is_kept(self):
        self.assertTrue(kept("If a dough can take more flour, it might be Batch Baking."))
        self.assertTrue(kept("Ask whether this dough is sticky or can take more flour."))

    def test_a_heading_letter_is_not_a_name(self):
        self.assertIsNone(kept("B doughs can sit overnight and still rise well."))
        self.assertTrue(kept("Batch Baking doughs can sit overnight and still rise well."))

    def test_only_a_question_that_opens_is_taken_as_asked(self):
        for page, line in (
                ("What is composting?\nComposting is how scraps turn into soil in a heap.",
                 "Composting is how scraps turn into soil in a heap."),
                ("Loaves are kept under glass\nWorms are good for heavy soil\nWhich bed needs them?",
                 "Worms are good for heavy soil."),
                ("Mulch can keep the roots cool in summer\nWhy?",
                 "Mulch can keep the roots cool in summer.")):
            self.assertEqual(guide.only_asked(line, page), False, line)
        for page in ("Is the dough sticky?", "- Is the dough sticky?", "Check first. Is the dough sticky?",
                     "Ask: \u201cIs the dough\nSticky?\u201d"):
            self.assertEqual(guide.only_asked("The dough is sticky.", page), True, page)

    def test_a_letter_the_page_uses_as_a_name_is_kept(self):
        for page, line in (
                ("C - Climbing beans\nC beans need a tall support.", "C beans need a tall support."),
                ("V - Volume of water\nV = area times depth", "V equals area times depth."),):
            self.assertEqual(guide.lettered(line, page), False, line)
        self.assertEqual(guide.lettered("S beds are watered daily.",
                                        "Plan (M, S, C)\nS - Sunny\nThese beds are watered daily."), True)


class CircularWordings(unittest.TestCase):
    def test_other_ways_of_asking_how_to_tell(self):
        for question in ("What criteria determine if a loaf is considered proved?",
                         "Which test shows whether a loaf counts as proved?",
                         "How can I tell if a loaf is deemed proved?",
                         "What criteria are used to determine if a loaf is proved?"):
            self.assertTrue(circular("Proof is determined by being proved in feel.", question), question)
            self.assertFalse(circular("It springs back at a touch.", question), question)

    def test_a_condition_that_comes_first_ends_at_its_comma(self):
        question = "How do I check whether a loaf counts as proved?"
        self.assertFalse(circular("If it springs back at a touch, the loaf is proved.", question))
        self.assertTrue(circular("If it is proved in feel, bake it.", question))

    def test_other_questions_are_left_alone(self):
        self.assertFalse(circular("A loaf that is proved.", "What shows that a loaf is proved?"))


if __name__ == "__main__":
    unittest.main()
