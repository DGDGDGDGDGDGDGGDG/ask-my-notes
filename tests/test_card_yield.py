"""Cards that good drafts were refused for, and the wrong ones that must stay refused. All text is made up."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import grounding
import quiz
from quiz import acceptable, usable


def page(title, body):
    return {"source": "a.pdf", "page": 1, "needs_check": False, "title": title, "text": f"{title}\n{body}"}


STORIES = page("Independent and Negotiable",
               "• Independent: stories should not depend on one another, so they can be scheduled in any\n"
               "order.\n• Negotiable: a story is not a contract; its details are agreed between the customer "
               "and the developers.")
EPICS = page("Epics", "• An epic is a large user story that cannot be completed in one iteration.\n"
                      "• Epics are split into smaller stories before they are planned and estimated.")
MOSCOW = page("MoSCoW", "• Must have\n• Should have\n• Could have\n• Won't have (this time)")
INVEST = page("INVEST", "• Good user stories are:\n• Independent\n• Negotiable\n• Valuable\n• Small")


def listed(slide):
    return usable([slide])[0]


class NotInTheQuestion(unittest.TestCase):
    def test_the_answer_may_carry_the_not(self):
        self.assertTrue(acceptable("What does Independent mean for stories?",
                                   "stories should not depend on one another, so they can be scheduled "
                                   "in any order", STORIES))
        self.assertTrue(acceptable("What is an epic?",
                                   "An epic is a large user story that cannot be completed in one iteration",
                                   EPICS))

    def test_a_dropped_not_is_still_refused(self):
        for question, answer, slide in (
                ("Which stories depend on one another?", "Independent", STORIES),
                ("What can be completed in one iteration?", "An epic", EPICS),
                ("What is an epic?", "a large user story that can be completed in one iteration", EPICS)):
            self.assertFalse(acceptable(question, answer, slide), question)


class ShortLists(unittest.TestCase):
    def test_a_slide_that_is_only_a_list_is_used(self):
        self.assertTrue(listed(MOSCOW)["listed"])
        self.assertTrue(acceptable("What are the four categories in the MoSCoW method?",
                                   "Must have, Should have, Could have, Won't have", listed(MOSCOW)))
        self.assertTrue(acceptable("What are the characteristics of good user stories?",
                                   "Independent, Negotiable, Valuable, Small", listed(INVEST)))

    def test_the_answer_is_the_whole_list_and_nothing_else(self):
        for answer in ("Must have, Should have, Won't have", "Must have, Could have, Should have, Won't have",
                       "Must have, Should have, Could have, Will have",
                       "Must not have, Should have, Could have, Won't have",
                       "Must have, Should have, Could have, Won't have and Might have"):
            self.assertFalse(acceptable("What are the categories of MoSCoW?", answer, listed(MOSCOW)), answer)

    def test_the_question_asks_for_the_list(self):
        for question in ("What is the purpose of good user stories?", "What are the benefits of good user stories?",
                         "Which user stories are not good?", "What are the characteristics of epics?",
                         "What are the five characteristics of good user stories?"):
            self.assertFalse(acceptable(question, "Independent, Negotiable, Valuable, Small", listed(INVEST)),
                             question)

    def test_two_lists_or_points_under_points_are_not_one_list(self):
        for body in ("Pros:\n• Fast\n• Cheap\nCons:\n• Rigid\n• Risky",
                     "• Unit testing\n  • Mocks\n  • Stubs\n• System testing"):
            self.assertEqual(usable([page("Testing", body)]), [], body)

    def test_an_item_that_ran_on_is_wanted_whole(self):
        slide = listed(page("Sign off", "• Tests run by the\nCustomer\n• A demo\n• A report"))
        self.assertEqual(quiz.items(slide["text"]), ["Tests run by the Customer", "A demo", "A report"])

    def test_slides_about_the_class_are_left_out(self):
        for title in ("Before Next Week", "Questions?", "Lecture 6", "Overview"):
            self.assertEqual(usable([page(title, "• Testing\n• Teams\n• Requirements")]), [], title)


class Drafts(unittest.TestCase):
    TEXT = page("Velocity", "Velocity is the number of story points a team completes in one iteration. Only "
                            "stories that are fully done count towards it, and it forecasts later work.")
    BAD = "Q: What is shown in the passage?\nA: Velocity"
    GOOD = "Q: What is velocity?\nA: the number of story points a team completes in one iteration"

    def draft(self, **wanted):
        with mock.patch.object(quiz, "chat", side_effect=[self.BAD, self.GOOD]) as chat, \
                mock.patch.object(quiz, "search"), mock.patch.object(quiz, "generate"), \
                mock.patch.object(quiz, "agrees", return_value=True):
            return quiz.next_question(([self.TEXT], None), **wanted), chat.call_count

    def test_a_page_asked_for_gets_a_second_draft(self):
        item, calls = self.draft(page=("a.pdf", 1))
        self.assertEqual((item["question"], calls), ("What is velocity?", 2))

    def test_a_quiz_question_moves_to_another_page_instead(self):
        self.assertEqual(self.draft(), (None, 1))


class Blanks(unittest.TestCase):
    def test_one_line_of_a_template_is_no_card(self):
        slide = page("Acceptance criteria format", "• Given <some initial context>\n• When <an event occurs>\n"
                     "• Then <ensure some outcomes>\nCriteria are written before development starts.")
        self.assertFalse(acceptable("What follows When in acceptance criteria?", "Then <ensure some outcomes>", slide))
        self.assertTrue(acceptable("What is the format of acceptance criteria?",
                                   "Given <some initial context>, When <an event occurs>, "
                                   "Then <ensure some outcomes>", slide))


def bullets(*items):
    return "\n".join("• " + item for item in items)


class MisleadingCards(unittest.TestCase):
    THREE = ("Unit", "Integration", "System")

    def test_part_of_a_list_is_no_card(self):
        for title in ("Types of testing (1/2)", "Types of testing (2 of 3)", "Types of testing (cont.)",
                      "Types of testing (cont)", "Types of testing (2)", "Types of testing, Part 2",
                      "Some types of testing"):
            self.assertEqual(usable([page(title, bullets(*self.THREE))]), [], title)
        for last in ("etc.", "...", "and more"):
            self.assertEqual(usable([page("Types of testing", bullets("Unit", "System", last))]), [], last)

    def test_the_question_keeps_the_word_saying_which_list(self):
        costs = bullets("Cost", "Fatigue", "Conflict")
        for slide in (page("Disadvantages of pair programming", costs),
                      page("Pair programming", "Disadvantages:\n" + costs)):
            self.assertFalse(acceptable("What are the characteristics of pair programming?",
                                        "Cost, Fatigue, Conflict", listed(slide)))
            self.assertTrue(acceptable("What are the disadvantages of pair programming?",
                                       "Cost, Fatigue, Conflict", listed(slide)))

    def test_a_question_against_the_page_is_refused(self):
        slide = page("Mocks", "• Unit tests should not call the real database, because this makes them slow.\n"
                              "• Integration tests may call the real database once each night.")
        self.assertFalse(acceptable("Why should unit tests call the real database?",
                                    "Unit tests should not call the real database, because this makes them slow",
                                    slide))

    def test_a_generic_type_is_not_a_template_blank(self):
        self.assertFalse(quiz.only_blank("List<String>"))
        self.assertTrue(quiz.only_blank("Then <ensure some outcomes>"))


class RefusedOnRealShapes(unittest.TestCase):
    ELEMENTS = page("State Diagram", "A state diagram records how a thing changes.\n"
                    "It is drawn with these parts:\n1. States\n2. Events\n3. Transitions")
    LETTERS = page("A checklist for stories", "A model by Ann Poe to remember what a good story is.\n"
                   "I - Independent\nN - Negotiable\nS - Small")

    def test_a_kind_of_diagram_may_be_asked_about(self):
        self.assertTrue(acceptable("What are the parts of a state diagram?",
                                   "States, Events, Transitions", self.ELEMENTS))
        for question in ("What are the parts in the diagram?", "What does this state diagram record?",
                         "What does the following diagram record?", "What are the parts of a class diagram?",
                         "What are the parts of the example state diagram?",
                         "What are the parts in the state diagram?", "What are the parts in diagram 2?"):
            self.assertFalse(acceptable(question, "States, Events, Transitions", self.ELEMENTS), question)

    def test_stand_for_and_who_made_it(self):
        self.assertTrue(acceptable("What does the I stand for in the checklist?", "Independent", self.LETTERS))
        self.assertTrue(acceptable("Who created the model for what a good story is?", "Ann Poe", self.LETTERS))

    def test_who_made_it_needs_the_page_to_name_the_maker(self):
        self.assertFalse(acceptable("Who created the checklist?", "Independent", self.LETTERS))
        self.assertFalse(acceptable("When was the model created?", "Ann Poe", self.LETTERS))

    def test_the_maker_is_of_what_the_heading_names(self):
        slide = page("Story checklist", "A checklist by Ann Poe for good stories in Scrum projects.\n"
                     "I - Independent\nN - Negotiable\nS - Small")
        self.assertTrue(acceptable("Who created the story checklist?", "Ann Poe", slide))
        self.assertFalse(acceptable("Who created Scrum?", "Ann Poe", slide))

    def test_an_answer_repeating_the_question_is_no_card(self):
        self.assertTrue(quiz.echoes("What does the team agree will not be delivered?",
                                    "Requirements the team agrees will not be delivered in this release"))
        # Words that say little are a whole answer when none comes from the question.
        self.assertFalse(quiz.echoes("What does the product backlog hold?", "Requirements"))
        self.assertFalse(quiz.echoes("What does each iteration end with?", "A release"))
        self.assertFalse(quiz.echoes("What is a Must Have?", "A need the product cannot launch without"))
        self.assertFalse(quiz.echoes("What does the first organelle release?",
                                     "The first organelle releases energy"))

    def test_a_numbered_item_is_not_refused_before_the_second_answer(self):
        # The opening sentence holds more of the question than the line that answers it, which
        # the neighbouring-statement rules take for an answer from beside what was asked.
        slide = page('The "3 Entries"',
                     "Three things go on every bread card (after Bo Lind).\n"
                     "A) Flour: the named blend of the loaf. One line.\n"
                     "B) Method: the steady, ordered steps that the baker, the helper,\n"
                     "and the apprentice follow to shape the loaf.\n"
                     "C) Yield: how the baker can tell the batch came out in full.\n"
                     "This is the Oven Check.")
        question = 'What does "Method" mean on a bread card?'
        answer = ("The steady, ordered steps that the baker, the helper and the apprentice follow "
                  "to shape the loaf.")
        self.assertEqual(grounding.support(answer, question, [(1, slide)])[0], 0)
        self.assertTrue(acceptable(question, answer, slide))

    def test_a_short_template_slide_is_used(self):
        slide = page("Story template", "As a <type of user>,\nI want <some goal>,\nSo that <some reason>.")
        self.assertEqual(len(usable([slide])), 1)
        self.assertNotIn("listed", usable([slide])[0])
