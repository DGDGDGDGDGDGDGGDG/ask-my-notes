"""A date, time or room must belong to the event that was asked about."""
import pytest

from events import other_event
from grounding import support, unbacked


def passage(text):
    return (1.0, {"source": "a.pdf", "page": 1, "needs_check": False, "text": text})


LAB = ("Lab Exam\nReal PE in Week 9:\nMonday, 3 March\n2 pm to 4 pm\nMakeup PE in Week 10:\n7\n"
       "Friday, 14 March\n5 pm to 6 pm")
LIST = "Final Exam: 27 May, 9 am, Hall B\nMidterm Test: 3 March, 2 pm, LT4\nProject report due: 10 April"


@pytest.mark.parametrize("question, text, answer", [
    ("When is the final exam?", LAB, "The final exam is on Friday, 14 March."),
    ("When is the final exam?", LAB, "The final exam is on Monday, 3 March."),
    ("When is the final exam?", LAB, "The final exam is in Week 10."),
    ("When is the real practical exam?", LAB, "The real PE is on 14 March."),
    ("When is the makeup practical exam?", LAB, "The makeup PE is on 3 March."),
    ("When is the final exam?", LIST, "The final exam is on 3 March."),
    ("When is the final exam?", LIST, "The final exam is on 10 April."),
    ("Where is the final exam?", LIST, "LT4"),
    ("When is the midterm test?", LIST, "The midterm test is on 27 May."),
    ("When is quiz 2?", "Quiz 1: 5 Feb\nQuiz 2: 19 Mar", "5 February"),
    ("When is the practical exam?", "Practical Exam\nMock: 3 March\nActual: 17 March", "3 March"),
    ("Which week is the final exam?", "Week 13 | Revision\nWeek 14 | Final exam", "Week 13"),
])
def test_another_events_date_is_refused(question, text, answer):
    assert other_event(answer, question, text)
    assert not support(answer, question, [passage(text)])[0]


@pytest.mark.parametrize("question, text, answer", [
    ("When is the real practical exam?", LAB, "The real PE is on Monday, 3 March, 2 pm to 4 pm."),
    ("When is the makeup practical exam?", LAB, "The makeup PE is on Friday, 14 March."),
    ("When is the practical exam?", LAB, "The practical exam is in Week 9."),
    ("When is the real PE?", LAB, "The real PE is on 3 March; the makeup is on 14 March."),
    ("When is the final exam?", LIST, "The final exam is on 27 May at 9 am."),
    ("Where is the final exam?", LIST, "Hall B"),
    ("When is the final exam?", "27 May: Final Exam\n3 Mar: Midterm", "27 May"),
    ("When is the final exam?", "3 Mar is the midterm and 27 May is the final exam.", "27 May"),
    ("When is the final exam?", "The final exam covers lectures 1 to 9 and is on 27 May.", "27 May"),
    ("When is the final exam?", "The final exam will be in the usual lecture slot on 27 May.", "27 May"),
    ("When is the PE briefing?", "Briefing and Mock PE in Week 8", "Week 8"),
    ("When is the project demo?", "Project demo in class on 5 April", "5 April"),
    ("When is the final exam?", "The exam is on 27 May.", "27 May"),
    ("What changed on 3 March?", LAB, "The real PE."),
])
def test_the_asked_events_date_is_kept(question, text, answer):
    assert not other_event(answer, question, text)


def test_the_reason_is_a_wrong_pairing():
    found = unbacked("The final exam is on 3 March.", "When is the final exam?", [passage(LIST)])
    assert "pairing" in found["reasons"]
