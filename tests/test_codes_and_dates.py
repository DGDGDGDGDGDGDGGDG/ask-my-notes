"""A course code repeated from the question, and a date under the line that names it."""
import pytest

from grounding import support


def passage(text, page=1):
    return (1.0, {"source": "a.pdf", "page": page, "needs_check": False, "text": text})


MARKS = ("Marks are split like this:\n| Group Essay | 45%\n| Oral Test | 15%\n"
         "Component: Group Essay; Weight: 45%\nComponent: Oral Test; Weight: 15%\n"
         "Stage: Last Assessment; Component: Written Exam (Closed Book); Weight: 40%")
COURSE = [passage(MARKS, 9), passage("HX1234 is a first course. HX1234 has one essay.", 2),
          passage("HX1234 leads to HX4321.", 3)]
QUESTION = "What percentage of the HX1234 grade is the group essay worth?"


def test_a_course_code_from_the_question_is_not_an_amount():
    assert support("The group essay is worth 45% of the HX1234 grade.", QUESTION, COURSE)[0] >= 0.75


@pytest.mark.parametrize("amount", ["15%", "40%", "1234%", "45% and 15%"])
def test_another_rows_percentage_is_still_refused(amount):
    assert not support(f"The group essay is worth {amount} of the HX1234 grade.", QUESTION, COURSE)[0]


@pytest.mark.parametrize("code", ["HX4321", "HX9999"])
def test_another_course_is_still_refused(code):
    assert not support(f"The group essay is worth 45% of the {code} grade.",
                       QUESTION.replace("HX1234", code), COURSE)[0]


EXAM = [passage("Lab Test\nSlots:\nReal test in Week 9:\nMonday, 3 March\n2 pm to 4 pm\n"
                "Resit test in Week 10:\n7\nFriday, 14 March\n2 pm to 4 pm")]


def test_a_date_under_its_label_belongs_to_the_label():
    assert support("The real test is on Monday, 3 March.", "When is the real lab test?", EXAM)[0] >= 0.75


@pytest.mark.parametrize("date", ["Friday, 14 March", "Friday, 3 March", "Monday, 4 March", "Monday, 3 April",
                                  "Monday, 14 March", "14 March"])
def test_any_other_date_is_still_refused(date):
    assert not support(f"The real test is on {date}.", "When is the real lab test?", EXAM)[0]


def test_the_date_is_not_given_to_the_other_test():
    assert not support("The resit test is on Monday, 3 March.", "When is the resit lab test?", EXAM)[0]
