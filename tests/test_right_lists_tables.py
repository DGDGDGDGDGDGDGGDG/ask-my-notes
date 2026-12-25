"""Right answers taken from a table cell, a list line with a ", no ..." item, or a sentence
that ends before a colon, and the wrong ones standing beside them."""
import pytest

from grounding import MIN_SUPPORT, support

ROOMS = ("Rooms\nRoom | Seats | Booking limit\nA1 | 4 | 2 hours\nB2 | 8 | 3 hours\n"
         "C3 | 12 | 1 hour\nBottled water is allowed.")
PLANS = ("Membership plans\n- Basic: 25 visits, no bringing your own guest\n"
         "- Plus: 100 visits, may bring guests\n- Trial: open, no longer free")
HALL = ("Booking note: the small hall is used by the chess club.\n"
        "The small upstairs hall holds 12 tables: rows 1\nand 2.\nOnly one table is by the window.")
BOOKED = "Rooms\nRoom | Booked seats | Limit\nA1 | 4 | 2 hours\nB2 | 8 | 3 hours"
BONUS = ("Quiz marks\nQuiz | Marks\nQuiz 1 | 10\nQuiz 2 | 15\n\n"
         "Quiz bonus\nQuiz | Bonus marks\nQuiz 1 | 2\nQuiz 2 | 3")
COHORT = "Section | Students 2023 | Capacity\nLab A | 20 | 25\nLab B | 30 | 40"
SCHEMES = ("Old scheme\nTask | Marks\nEssay | 20\nTalk | 30\n"
           "New scheme\nTask | Marks\nEssay | 40\nTalk | 60")


def supported(answer, question, passage):
    return support(answer, question, [(1, {"page": 1, "text": passage})])[0] >= MIN_SUPPORT


@pytest.mark.parametrize("question, answer, passage", [
    ("How many seats does room B2 have?", "Room B2 has 8 seats.", ROOMS),
    ("How many visits does a Basic plan allow?", "A Basic plan allows 25 visits.", PLANS),
    ("What is the most visits a Basic member gets?", "25 visits.", PLANS),
    ("How many tables does the small hall hold?", "The small hall holds 12 tables.", HALL),
    ("How many booked seats does room B2 have?", "Room B2 has 8 booked seats.", BOOKED),
    ("How many seats does room B2 have?", "Room B2 has 8 seats.", ROOMS + "\n\n" + ROOMS),
])
def test_right_answers_are_supported(question, answer, passage):
    assert supported(answer, question, passage)


@pytest.mark.parametrize("question, answer, passage", [
    ("How many seats does room B2 have?", "Room B2 has 3 seats.", ROOMS),
    ("How many seats does room B2 have?", "Room B2 has 12 seats.", ROOMS),
    ("How many seats does room B2 have?", "Room A1 has 4 seats.", ROOMS),
    ("Can Basic members bring their own guest?", "Basic members may bring their own guest.", PLANS),
    ("Can Basic members bring a guest?", "Yes, a Basic plan allows 25 visits.", PLANS),
    ("Is the Trial plan free?", "The Trial plan is free.", PLANS),
    # the header says more than the question and answer do
    ("How many seats does room B2 have?", "Room B2 has 8 seats.", BOOKED),
    ("How many students can Lab A hold?", "Lab A can hold 20 students.", COHORT),
    # another table gives the same row a different value
    ("How many marks is Quiz 2 worth?", "Quiz 2 is worth 3 marks.", BONUS),
    ("How many marks is the essay in the new scheme?", "The essay is 20 marks in the new scheme.", SCHEMES),
])
def test_wrong_answers_stay_unsupported(question, answer, passage):
    assert not supported(answer, question, passage)
