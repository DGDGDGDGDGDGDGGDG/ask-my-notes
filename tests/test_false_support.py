"""Ways an answer was labelled Supported without the notes supporting it."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import answer as answer_module  # noqa: E402
from grounding import MIN_SUPPORT, support, unbacked, unnamed  # noqa: E402
from scope import Scope  # noqa: E402

CHART = "Lane load\n\n[Text read from the page picture]\nLane Kestrel 280\nLane Osprey 275"
PASSAGE = {"source": "a.pdf", "page": 1, "text": CHART, "lines": [1, 5],
           "kinds": [[1, 2, "text"], [3, 5, "picture"]], "needs_check": True}
QUESTION = "What is the load of lane Kestrel?"
CLAIM = "The load of lane Kestrel is 280."


def share(claim, passage=PASSAGE, question=QUESTION):
    return support(claim, question, [(1, passage)])[0]


class PictureNumbers(unittest.TestCase):
    def test_a_number_only_read_from_a_picture_is_not_supported(self):
        for passage in (PASSAGE, {"page": 1, "text": CHART}):  # with and without kinds
            self.assertEqual(share(CLAIM, passage), 0.0)
        found = unbacked(CLAIM, QUESTION, [(1, PASSAGE)])
        self.assertEqual([CLAIM[a:b] for a, b in found["spans"]], ["280"])
        self.assertEqual(found["reasons"], ["picture"])

    def test_yes_does_not_confirm_it(self):
        self.assertEqual(share("Yes, 280.", question="Is lane Kestrel 280?"), 0.0)

    def test_a_printed_number_is_still_supported(self):
        text = CHART.replace("Lane load", "Lane Kestrel carries 280")
        self.assertGreaterEqual(share(CLAIM, dict(PASSAGE, text=text)), MIN_SUPPORT)

    def test_picture_words_without_numbers_are_still_supported(self):
        self.assertGreaterEqual(share("Lane Osprey.", question="Which lane is named?"), MIN_SUPPORT)

    def test_a_line_the_student_corrected_is_trusted(self):
        kinds = [[1, 3, "text"], [4, 4, "unknown"], [5, 5, "picture"]]
        self.assertGreaterEqual(share(CLAIM, dict(PASSAGE, kinds=kinds)), MIN_SUPPORT)

    def test_a_kind_filter_does_not_hide_that_it_was_a_picture(self):
        for kinds in (("picture",), ("text",), ("picture", "text")):
            trimmed = Scope(kinds=kinds)._of_kinds(PASSAGE)
            if trimmed and "280" in trimmed["text"]:
                self.assertEqual(share(CLAIM, trimmed), 0.0)
        mixed = dict(PASSAGE, kinds=[[1, 2, "text"], [3, 4, "picture"], [5, 5, "notes"]])
        self.assertEqual(share(CLAIM, Scope(kinds=("picture", "notes"))._of_kinds(mixed)), 0.0)


    def test_a_number_the_question_holds_is_still_only_from_the_picture(self):
        self.assertEqual(share("It is 280.", question="Is the load of lane Kestrel 280?"), 0.0)
        self.assertEqual(share("Yes, lane Kestrel carries that load.",
                               question="Is the load of lane Kestrel 280?"), 0.0)

    def test_a_picture_in_another_passage_does_not_vouch(self):
        cited = {"page": 2, "text": "The load of lane Kestrel is shown on the chart."}
        self.assertEqual(support(CLAIM, QUESTION, [(1, cited), (1, PASSAGE)])[0], 0.0)

    def test_the_same_number_on_a_chart_axis_does_not_vouch(self):
        axis = CHART.replace("Lane load", "Lane load\n0 140 280 420")
        passage = dict(PASSAGE, text=axis, lines=[1, 6], kinds=[[1, 3, "text"], [4, 6, "picture"]])
        for found in (passage, {"page": 1, "text": axis}):
            self.assertEqual(share(CLAIM, found), 0.0)


class BareAnswers(unittest.TestCase):
    def test_yes_and_no_are_never_supported(self):
        notes = {"page": 1, "text": "The load is 280. It is true that this is correct."}
        for claim in ("Yes.", "No.", "Yes, it is.", "No, it isn't.", "True.", "Correct.",
                      "No, it does not. (page 1)"):
            self.assertEqual(share(claim, notes, "Is the load 999?"), 0.0, claim)
            self.assertEqual(unbacked(claim, "Is the load 999?", [(1, notes)])["reasons"], ["bare"])


class UnclearFollowUps(unittest.TestCase):
    def test_questions_that_name_nothing(self):
        for question in ("What is the second one?", "And the third one?", "Why is that?",
                         "What about it?", "Explain the second one in more detail",
                         "What is the other one in the list?",
                         "How does the second one work?", "Why is the second one important?",
                         "When is it due?", "What about the last one?"):
            self.assertTrue(unnamed(question), question)

    def test_questions_that_say_what_they_mean(self):
        for question in ("What is the second of the 3 R's?", "What is Reuse?",
                         "What is the second one of the 3 R's?", "What is it that a relay needs?",
                         "What is the first normal form?", "Which one comes after analysis?",
                         "What is IT?", "What is the last one in the OSI model?"):
            self.assertFalse(unnamed(question), question)

    def test_an_answer_to_one_is_not_verified(self):
        notes = {"page": 1, "source": "a.pdf", "text": "Unhappy Paths"}
        with mock.patch.object(answer_module, "chat", return_value="Unhappy Paths"):
            reply = answer_module.generate("What is the second one?", [(1, notes)])
        self.assertEqual((reply["status"], reply["text"]), ("unverified", "Unhappy Paths"))
        self.assertIn("reference", reply["unbacked"]["reasons"])



class GapsFromTheThirdReview(unittest.TestCase):
    def check(self, claim, question, *texts):
        results = [(1, {"source": "a.pdf", "page": n, "text": text})
                   for n, text in enumerate(texts, start=1)]
        return support(claim, question, results)[0]

    def test_a_wrong_number_copied_from_the_question(self):
        notes = "The project deadline was moved to 2026."
        question = "Was the project deadline moved to 2027?"
        for claim in ("Yes, the project deadline was moved to 2027.",
                      "The project deadline was moved to 2027.",
                      "Yes, the project deadline was moved."):
            self.assertEqual(self.check(claim, question, notes), 0.0, claim)
        self.assertGreaterEqual(self.check("Yes, the project deadline was moved to 2026.",
                                           "Was the project deadline moved to 2026?", notes), MIN_SUPPORT)

    def test_a_number_on_another_page_does_not_count(self):
        self.assertEqual(self.check("Yes, the deadline moved to 2027.", "Did the deadline move to 2027?",
                                    "The deadline moved to 2026.", "Enrolment opens in 2027."), 0.0)

    def test_a_place_named_by_number_is_not_a_claim(self):
        self.assertGreaterEqual(self.check("Yes, the exam room is locked.",
                                           "In lecture 3, is the exam room locked?",
                                           "The exam room is locked."), MIN_SUPPORT)

    def test_a_yes_made_of_question_words(self):
        notes = "The exam room is on the second floor."
        for claim in ("Yes, the exam room.", "Correct, the exam room."):
            self.assertEqual(self.check(claim, "Is the exam room locked?", notes), 0.0, claim)
        found = unbacked("Yes, the exam room.", "Is the exam room locked?", [(1, {"page": 1, "text": notes})])
        self.assertEqual(found["reasons"], ["premise"])
        self.assertGreaterEqual(self.check("Yes, the exam room.", "Is the exam room on the second floor?",
                                           notes), MIN_SUPPORT)

    def test_where_to_look_does_not_say_what_is_meant(self):
        for place in ("in the lecture", "in the notes", "on the slide", "on the last slide"):
            self.assertTrue(unnamed(f"What is the second one {place}?"), place)
        for question in ("When is the first workshop?", "What is due next?",
                         "What does the last lecture cover?"):
            self.assertFalse(unnamed(question), question)

    def test_a_two_letter_answer(self):
        notes = "The field is called AI. It is not ML."
        question = "What is the field called?"
        self.assertEqual(self.check("AI.", question, notes), 1.0)
        for claim in ("OS.", "No, AI.", "NO."):
            self.assertEqual(self.check(claim, question, notes), 0.0, claim)
        self.assertEqual(self.check("IT.", question, "The field is new and it grows."), 0.0)


class GapsFromTheFourthReview(GapsFromTheThirdReview.__base__):
    check = GapsFromTheThirdReview.check

    def test_a_two_letter_answer_needs_the_question_in_its_sentence(self):
        notes = "Botany studies plants. ML is a field."
        self.assertEqual(self.check("ML.", "Which field studies plants?", notes), 0.0)
        self.assertEqual(self.check("ML.", "Which field studies data?",
                                    "ML is the field that studies data."), 1.0)

    def test_agreeing_without_a_plain_yes(self):
        notes = "The exam room is on the second floor."
        for claim in ("**Yes**, the exam room.", "It is, the exam room.", "The exam room."):
            self.assertEqual(self.check(claim, "Is the exam room locked?", notes), 0.0, claim)
            self.assertEqual(self.check(claim, "According to the notes, is the exam room locked or not?",
                                        notes), 0.0, claim)

    def test_a_choice_is_not_yes_or_no(self):
        self.assertGreaterEqual(self.check("The front door.", "Is the front door or the gate locked?",
                                           "The front door is locked."), MIN_SUPPORT)

    def test_more_places_to_look_do_not_say_what_is_meant(self):
        for place in ("in the lecture slides", "in the lecture notes", "in the tutorial",
                      "in week 3", "in week three", "covered in the lecture"):
            self.assertTrue(unnamed(f"What is the second one {place}?"), place)
        for question in ("What is the first topic in week 3?", "What is covered in the next lecture?",
                         "What is the last step in the lab?"):
            self.assertFalse(unnamed(question), question)

class OtherLimits(unittest.TestCase):
    PAGE = {"source": "a.pdf", "page": 1, "needs_check": False,
            "text": "Heat the syrup to 60 degrees. Above 70 degrees it turns brown."}

    def test_a_limit_the_page_does_not_give(self):
        claim = "It turns brown."
        self.assertEqual(share(claim, self.PAGE, "What happens above 60 degrees?"), 0.0)
        self.assertGreaterEqual(share(claim, self.PAGE, "What happens above 70 degrees?"), MIN_SUPPORT)

    def test_limits_worded_other_ways(self):
        for question, page in (
                ("What happens above 60 degrees?", "Heat to 60. Above seventy degrees it turns brown."),
                ("What happens below 60 degrees?", "Heat to 60. Above 60 degrees it turns brown."),
                ("What happens to scores under 50?", "Pass mark is 50. Toast up to 40 and it turns brown."),
                ("What happens above -5 degrees?", "Keep it at -5 degrees. Above 5 degrees it turns brown."),
                ("What happens after 60 minutes?", "Leave it 60 minutes. After 90 minutes it turns brown."),
                ("What happens above 80 degrees?", "Above 70 it turns brown. At 80 degrees it burns.")):
            self.assertIn("pairing", unbacked("It turns brown.", question,
                                              [(1, {**self.PAGE, "text": page})])["reasons"], page)

    def test_a_limit_that_the_page_covers(self):
        for question, page in (
                ("What happens above 80 degrees?", "Above 70 degrees it turns brown."),
                ("What happens above 70 degrees?", "Past 70 degrees it turns brown. Never go above 90 degrees."),
                ("What happens above 70 degrees?", "At 70 degrees or more it turns brown. Never go over 90."),
                ("What happens above 70 degrees?", "Above seventy degrees it turns brown. Not above 90.")):
            self.assertGreaterEqual(share("It turns brown.", {**self.PAGE, "text": page}, question),
                                    MIN_SUPPORT, page)


class Extremes(unittest.TestCase):
    PAGE = {"source": "a.pdf", "page": 1, "needs_check": False,
            "text": "Sandy soil drains fastest. Clay soil holds the most water and warms slowly."}

    def test_the_other_end_of_a_scale(self):
        for claim in ("Clay soil drains slowest.", "Clay soil holds the least water.",
                      "Sandy soil warms quickly."):
            self.assertLess(share(claim, self.PAGE, "Which soil?"), MIN_SUPPORT, claim)
        for claim in ("Sandy soil drains fastest.", "Clay soil holds the most water."):
            self.assertGreaterEqual(share(claim, self.PAGE, "Which soil?"), MIN_SUPPORT, claim)


class LimitsAndScalesThatStillHold(unittest.TestCase):
    def label(self, question, answer, text):
        return share(answer, {"source": "a.pdf", "page": 1, "needs_check": False, "text": text}, question)

    def test_right_answers(self):
        for question, answer, text in (
                ("What happens if fewer than 5 sign up?", "The class is cancelled.",
                 "At least 5 must sign up or the class is cancelled."),
                ("Can I borrow more than one book?", "Yes, you can borrow up to 10 books.",
                 "You can borrow up to 10 books."),
                ("What do groups of more than 4 do?", "They book room B.", "Groups of 5 or more book room B."),
                ("What is the maximum booking?", "The maximum booking is 4 hours.",
                 "The minimum booking is 1 hour. You may book up to 4 hours."),
                ("Which paint dries slowest?", "Oil paint dries slowest.",
                 "Oil paint takes longer to dry than any other. Acrylic dries fastest.")):
            self.assertGreaterEqual(self.label(question, answer, text), MIN_SUPPORT, question)

    def test_wrong_answers(self):
        for question, answer, text in (
                ("Is borrowing blocked at 10 dollars?", "Yes, borrowing is blocked once fines exceed 10 dollars.",
                 "Borrowing is blocked once fines exceed 10 dollars."),
                ("What happens within 60 minutes?", "The clay cracks.",
                 "Leave it 60 minutes. Within 90 minutes the clay cracks."),
                ("Which grade is finest?", "Grade 40 is the finest.",
                 "Grade 40 is the coarsest. Grade 400 is used last."),
                ("Which soil drains slowest?", "Clay soil drains slowest.",
                 "Sandy soil drains fastest. Clay soil holds water.")):
            self.assertLess(self.label(question, answer, text), MIN_SUPPORT, question)

    def test_a_yes_where_the_page_states_the_number_itself(self):
        self.assertGreaterEqual(self.label(
            "Is parking free for 2 hours?", "Yes, parking is free for 2 hours.",
            "Parking is free for 2 hours. Stays over 2 hours cost 3 dollars."), MIN_SUPPORT)

    def test_a_rule_for_something_else(self):
        for question, answer, text in (
                ("What happens above 5 kg?", "A fee applies.", "A fee applies above 5 lb."),
                ("What happens after week 4?", "The project is due.",
                 "The quiz is in week 4. The project is due after week 9."),
                ("What happens if I am 5 minutes late?", "You are not let in.",
                 "If you are more than 10 minutes late you are not let in."),
                ("Can I join if I am 5 minutes late?",
                 "No, you cannot join because if you are more than 10 minutes late you cannot join.",
                 "If you are more than 10 minutes late you cannot join."),
                ("Can I use a 20 feet hose?", "Yes, hoses may be up to 20 metres long.",
                 "Hoses may be up to 20 metres long."),
                ("Are beans sown before the last frost?", "Yes, beans are sown after the last frost.",
                 "Beans are sown after the last frost."),
                ("What happens if I am 5 minutes late?", "You are not let in.",
                 "Anyone over 10 minutes late is not let in."),
                ("What happens after day 3?", "The seeds sprout.", "Water daily. The seeds sprout after day 8."),
                ("What happens if I am 5 minutes late?", "You lose a mark.",
                 "If you are more than 10 minutes late you lose a mark unless you have a note."),
                ("What happens if I am 5 minutes late?", "You are not let in.",
                 "You are let in unless you are more than 10 minutes late, in which case you are not let in."),
                ("What happens if I am 15 minutes late?", "You are let in.",
                 "You are let in unless you are more than 10 minutes late."),
                ("What happens if my book is 2 days overdue?", "You are fined.",
                 "You are not fined unless your book is more than 7 days overdue."),
                ("What happens if my book is 9 days overdue?", "You are not fined.",
                 "You are not fined unless your book is more than 7 days overdue."),
                ("What happens if I am 5 minutes late?", "You are refused entry.",
                 "You are let in unless you are more than 10 minutes late, when you are refused entry."),
                ("What happens if I am 5 minutes late?", "You lose a mark.",
                 "You are let in unless you are more than 10 minutes late, and then you lose a mark."),
                ("What is due before week 4?", "The project is due.",
                 "The project is due before week 9."),
                ("Do we eat before the talk?", "Yes, we eat after the talk and then leave.",
                 "We eat after the talk and then leave.")):
            self.assertLess(self.label(question, answer, text), MIN_SUPPORT, question)

    def test_a_rule_that_covers_what_is_asked(self):
        for question, answer, text in (
                ("Are beans sown after the last frost?", "Yes, beans are sown after the last frost.",
                 "Beans are sown after the last frost."),
                ("What happens above 5 kg?", "A fee applies.", "A fee applies above 5 kg (11 lb)."),
                ("What happens after week 10?", "The project is due.", "The project is due after week 9."),
                ("What happens if I am 15 minutes late?", "You are not let in.",
                 "If you are more than 10 minutes late you are not let in."),
                ("What happens if I am 5 minutes late?", "You are let in.",
                 "You are let in unless you are more than 10 minutes late."),
                ("What happens if I am 15 minutes late?", "You lose a mark.",
                 "You are let in unless you are more than 10 minutes late, in which case you lose a mark."),
                ("What is due before week 4?", "The proposal is due.", "The proposal is due before week 2."),
                ("Do we eat before the talk?", "Yes, we eat before the talk and again after the talk.",
                 "We eat before the talk and again after the talk."),
                ("What happens if my book is 9 days overdue?", "You are fined.",
                 "You are not fined unless your book is more than 7 days overdue."),
                ("What happens if my book is 2 days overdue?", "You are not fined.",
                 "You are not fined unless your book is more than 7 days overdue."),
                ("What happens if I am 15 minutes late?", "You are refused entry.",
                 "You are let in unless you are more than 10 minutes late, when you are refused entry."),
                ("What happens if I am 15 minutes late?", "You must wait outside.",
                 "Unless you have a note, if you are more than 10 minutes late you must wait outside.")):
            self.assertGreaterEqual(self.label(question, answer, text), MIN_SUPPORT, question)

    def test_an_answer_that_opens_with_no_and_a_rule_with_two_halves(self):
        fined = "No penalty applies unless the assignment is more than 5 days late."
        late = ("Late submissions are accepted unless they are more than 3 days late, "
                "in which case they receive zero.")
        for days, answer, text in ((2, "No penalty applies.", fined),
                                   (5, "Late submissions receive zero.", late)):
            question = f"What happens if my assignment is {days} days late?"
            self.assertGreaterEqual(self.label(question, answer, text), MIN_SUPPORT, question)
        question = "What happens if my assignment is 6 days late?"
        self.assertLess(self.label(question, "No penalty applies.", fined), MIN_SUPPORT)

    def test_a_rule_at_its_own_limit_or_followed_by_after_which(self):
        deducted = "No penalty is applied unless the report is more than 3 days late, after which 20% is deducted."
        for days, answer, text in (
                (5, "No penalty is applied.", deducted),
                (1, "20% is deducted.", deducted),
                (1, "Submissions lose 10%.", "Submissions are not penalised unless they are more than "
                                             "1 day late, in which case they lose 10%.")):
            question = f"What happens if my report is {days} day{'s' if days > 1 else ''} late?"
            self.assertLess(self.label(question, answer, text), MIN_SUPPORT, question)

    def test_a_question_that_repeats_the_rule_s_more_than(self):
        barred = "Students more than 10 minutes late will not be admitted."
        over = "Anyone over 10 minutes late will not be admitted."
        zero = "Assignments more than 3 days late receive zero."
        unless = "Students may enter the lab unless they are more than 10 minutes late."
        for question, answer, text in (
                ("What happens if I am more than 10 minutes late?", "You will not be admitted.", barred),
                ("What happens if I am over 10 minutes late?", "You will not be admitted.", barred),
                ("What happens if I am more than 10 minutes late?", "You will not be admitted.", over),
                ("What happens to students more than 10 minutes late?", "They will not be admitted.", barred),
                ("Can I get in if I am over 10 minutes late?", "No, you will not be admitted.", barred),
                ("What happens if my assignment is more than 3 days late?", "It receives zero.", zero),
                ("What mark do assignments more than 3 days late get?", "They receive zero.", zero)):
            self.assertGreaterEqual(self.label(question, answer, text), MIN_SUPPORT, question)
        for question, answer, text in (
                ("What happens if I am more than 10 minutes late?", "Students may enter the lab.", unless),
                ("What happens if I am more than 5 minutes late?", "You will not be admitted.", barred),
                ("What happens if I am at least 10 minutes late?", "You will not be admitted.", barred),
                ("What happens if I am not more than 10 minutes late?", "You will not be admitted.", barred),
                ("What happens if I am no more than 10 minutes late?", "You will not be admitted.", barred)):
            self.assertLess(self.label(question, answer, text), MIN_SUPPORT, question)


if __name__ == "__main__":
    unittest.main()
