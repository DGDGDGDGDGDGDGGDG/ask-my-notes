"""An item of a list is checked against the place asked for, however the question is worded."""
import unittest

from agreement import arrows
from grounding import MIN_SUPPORT, support

TENT = "Features of a good tent\n1. Light to carry\n2. Quick to pitch\n3. Sheds heavy rain\n4. Stands in wind"
BULLETS = TENT.replace("1. ", "- ").replace("2. ", "- ").replace("3. ", "- ").replace("4. ", "- ")
INDENTED = BULLETS.replace("- ", "  - ")
TWO = TENT + "\nFeatures of a good stove\n1. Burns clean\n2. Folds flat\n3. Boils fast"


def supported(answer, question, page):
    return support(answer, question, [(1, {"page": 1, "text": page})])[0] >= MIN_SUPPORT


class Places(unittest.TestCase):
    def test_another_item_is_rejected_in_every_wording(self):
        for question in ("What is the 3rd feature?", "What's the third feature?",
                         "What is the third feature listed?", "What is the third key feature?",
                         "What is the third characteristic?", "What is feature 3?",
                         "What is feature number 3?", "Name the third feature.",
                         "Which is the third feature?", "What is the third item on the list?",
                         "What is the third feature of a good tent according to the notes?",
                         "What are the third and fourth features?", "What is the second-last feature?"):
            for page in (TENT, BULLETS, INDENTED):
                self.assertFalse(supported("Quick to pitch.", question, page), (question, page))

    def test_the_item_asked_for_is_still_accepted(self):
        for question in ("What is the 3rd feature?", "Name the third feature.", "What is feature 3?",
                         "What is the second-last feature?", "What are the third and fourth features?"):
            for page in (TENT, BULLETS, INDENTED):
                self.assertTrue(supported("Sheds heavy rain.", question, page), (question, page))

    def test_two_lists_and_whole_items(self):
        self.assertFalse(supported("Quick to pitch.", "What is the third feature of a good tent?", TWO))
        self.assertTrue(supported("Folds flat.", "What is the second feature of a good stove?", TWO))
        self.assertFalse(supported("Quick to pitch and sheds heavy rain.", "What is the third feature?", TENT))
        self.assertFalse(supported("The third feature of a good tent is quick to pitch.",
                                   "What is the third feature of a good tent?", TENT))

    def test_bullets_do_not_overrule_a_name_written_on_the_page(self):
        page = ("Newton's first law: objects keep moving.\nWords to know\n- Momentum\n"
                "- Objects keep moving unless pushed")
        self.assertTrue(supported("Objects keep moving.", "What is the first law?", page))

    def test_lists_that_are_not_the_one_asked_about_do_not_reject(self):
        for answer, question, page in (
                ("Test the code.", "What is step 2?",
                 "Step 1: Write the code\nStep 2: Test the code\nNotes\n- Test the code twice\n- Ask"),
                ("George Washington.", "Name the first president.",
                 "Presidents of the USA\n- John Adams (1797)\n- George Washington (1789)"),
                ("Light to carry and quick to pitch.", "What are the first two features?", TENT)):
            self.assertTrue(supported(answer, question, page), question)

    def test_blank_lines_and_sub_bullets_do_not_shift_places(self):
        for page in ("Features\n- Light to carry\n\n- Quick to pitch\n- Sheds heavy rain",
                     "Features\n\u2022 Light\n\u2013 under 2 kg\n\u2022 Quick\n\u2022 Sheds heavy rain\n\u2013 taped"):
            self.assertTrue(supported("Sheds heavy rain.", "What is the third feature?", page), page)

    def test_a_repeated_bullet_or_a_version_number_does_not_excuse_it(self):
        page = "1. Boil water\n2. Add tea\n3. Pour\nSteps again\n- Boil water fresh\n- Rest"
        self.assertFalse(supported("Boil water.", "What is the third step?", page))
        page = "Python 3.12 features\n1. Faster startup\n2. Better errors"
        self.assertFalse(supported("Faster startup.", "What is the second feature of Python 3.12?", page))


class Names(unittest.TestCase):
    def test_a_lower_case_name_the_page_lacks_is_rejected(self):
        page = "Is it ready for the picnic?\nThe basket is packed and the rug is rolled."
        self.assertFalse(supported("The basket is packed and the rug is rolled.",
                                   "What is the definition of ready?", page))

    def test_other_uses_of_done_are_not_its_definition(self):
        for page in ("Well done means the meat is brown inside.",
                     "Work done is defined as force times distance."):
            self.assertFalse(supported(page, "What is the Definition of Done?", page), page)
        page = "Done means the work is tested and merged."
        self.assertTrue(supported(page, "What is the Definition of Done?", page))

    def test_a_question_about_something_is_not_a_name(self):
        self.assertTrue(supported("The heart pumps blood.", "What is the Function of Heart?",
                                  "Heart\nThe heart pumps blood."))
        self.assertFalse(supported("The liver cleans blood.", "What is the Function of Heart?",
                                   "The liver cleans blood."))


class Memory(unittest.TestCase):
    def test_a_count_is_not_an_amount_of_memory(self):
        page = "The pantry cache serves 5 items and takes 8 MB."
        for question in ("How much space does the pantry cache take?",
                         "How many bytes does the pantry cache take?",
                         "What is the memory use of the pantry cache?"):
            self.assertFalse(supported("The cache serves 5 items.", question, page), question)
        page = "The pantry cache serves twenty items and takes 8 MB."
        self.assertFalse(supported(page.split(" and")[0] + ".", "How much memory does the pantry cache take?", page))


class Labels(unittest.TestCase):
    def test_a_break_inside_a_box_label_is_a_space(self):
        self.assertEqual(arrows("A[File\\nexists] --> B[Low\\nmid]")[1], {("fileexists", "lowmid", True)})


if __name__ == "__main__":
    unittest.main()
