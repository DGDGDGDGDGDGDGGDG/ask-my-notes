"""A question asking for a length is not answered by a date or a clock time."""
import unittest

from grounding import MIN_SUPPORT, no_length, support, unbacked

PAGE = """Pottery Course
The glazing test is on 27 Nov at 9am.
The glazing test lasts 2 hours, from 9 to 11am.
Kiln booking stays open until 27 Nov."""


def results(text):
    return [(1, {"source": "a.pdf", "page": 1, "text": text, "needs_check": False})]


class NoLength(unittest.TestCase):
    def test_date_or_time_only(self):
        for question in ("How long is the glazing test?", "How many hours is the glazing test?",
                         "What is the duration of the glazing test?", "What is the length of the glazing test?"):
            for answer in ("The glazing test is on 27 Nov.", "The glazing test is at 9am.",
                           "The glazing test is on 27 Nov at 9am. [1]"):
                self.assertLess(support(answer, question, results(PAGE))[0], MIN_SUPPORT, (question, answer))

    def test_says_why(self):
        why = unbacked("The glazing test is on 27 Nov.", "How long is the glazing test?", results(PAGE))
        self.assertIn("no_length", why["reasons"])

    def test_right_answers_still_pass(self):
        for question, answer in (("How long is the glazing test?", "The glazing test lasts 2 hours."),
                                 ("How long is the glazing test?", "The glazing test is from 9 to 11am."),
                                 ("How long does kiln booking stay open?", "Kiln booking stays open until 27 Nov."),
                                 ("When is the glazing test?", "The glazing test is on 27 Nov at 9am.")):
            self.assertGreaterEqual(support(answer, question, results(PAGE))[0], MIN_SUPPORT, answer)

    def test_wordings(self):
        question = "How long is it?"
        for answer in ("two weeks", "a 90-minute slot on 3 May", "all semester, from Monday", "9am-11am",
                       "from 9:00 to 11:00", "between 9 and 11am", "12-14 Nov", "12 Nov to 3 Dec",
                       "Monday to Friday", "it starts at 9am and ends at 11am", "an hour and a half, at 2pm", "until the 5 June"):
            self.assertFalse(no_length(answer, question), answer)
        for answer in ("on 27 November", "November 27", "at 14:00", "on Friday", "2026-11-27",
                       "in week 5 on 3 May", "from 9am"):
            self.assertTrue(no_length(answer, question), answer)
        self.assertFalse(no_length("It is due on 27 Nov", "How long do we have to submit?"))
        self.assertFalse(no_length("27 Nov", "What date is the long-duration walk?"))

    def test_a_length_beside_a_date_or_time(self):
        question = "How long is it?"
        for answer in ("fifteen minutes, starting at 9am", "thirteen weeks from 12 Jan", "2h30 on 27 Nov",
                       "1500 words, due 5 Nov", "10 pages, due 5 Nov", "9 a.m. to noon", "noon to 3pm",
                       "until midnight on 5 May", "From Mon, 21 Sep to Fri, 25 Sep", "21 Sep through 25 Sep",
                       "It is 1:45 long.", "01:45:00", "since 1 Jan 2001", "Each group gets 15, from 9am."):
            self.assertFalse(no_length(answer, question), answer)
        for question, answer in (("How long do we have?", "Submit no later than 27 Nov."),
                                 ("How long do we have?", "Submissions close on 27 Nov at 9am."),
                                 ("How long after the exam are results out?", "They are out on 5 Dec.")):
            self.assertFalse(no_length(answer, question), answer)

    def test_more_ways_to_give_only_a_date_or_time(self):
        for answer in ("at noon", "at 1400", "at 14.00", "at 9 o'clock", "in week 13", "27.11.2026",
                       "in November", "on 27 Nov 2026", "on 27 Nov, by 9am", "on 27 Nov in room 4"):
            self.assertTrue(no_length(answer, "How long is the exam?"), answer)
        self.assertTrue(no_length("on 4 May", "How long is quiz 3?"))
        self.assertTrue(no_length("on 4 May", "How much time is allowed for it?"))


if __name__ == "__main__":
    unittest.main()
