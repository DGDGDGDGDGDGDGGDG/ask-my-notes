import pytest

from grounding import MIN_SUPPORT, support, unbacked

BRACKETS = "Before the walk, agree who it is meant for (runner, dog owner, birdwatcher)."
PROSE = "The route should suit a runner, a dog owner and a birdwatcher."
VIEWS = "Whose needs must the route meet?"


def supported(answer, question, passage):
    return support(answer, question, [(1, {"page": 1, "text": passage})])[0] >= MIN_SUPPORT


@pytest.mark.parametrize("passage", [BRACKETS, PROSE])
def test_one_of_a_list_is_not_enough(passage):
    results = [(1, {"page": 1, "text": passage})]
    assert not supported("The runner's.", VIEWS, passage)
    assert not supported("A runner and a birdwatcher.", VIEWS, passage)
    assert "partial" in unbacked("The runner's.", VIEWS, results)["reasons"]


@pytest.mark.parametrize("passage", [BRACKETS, PROSE])
def test_the_whole_list_is(passage):
    results = [(1, {"page": 1, "text": passage})]
    reasons = unbacked("Runner, dog owner and birdwatcher.", VIEWS, results)["reasons"]
    assert "partial" not in reasons


def test_asking_for_one_of_them_is_not_asking_for_all():
    assert supported("The runner.", "Whose needs come first?", BRACKETS)


def test_an_answer_that_says_more_than_items_is_left_alone():
    passage = "The system serves students, staff and visitors. Refunds take five days."
    assert supported("Refunds take five days.", "What are refunds like?", passage)


@pytest.mark.parametrize("question, answer, passage", [
    ("What does the server return?", "A token.", "The server returns a token. A request holds a header, a token and a body."),
    ("What causes the error?", "A timeout.", "A timeout causes the error. Logs record a timeout, a retry and a failure."),
    ("Which roles write code?", "Developers.", "Developers write code. The team has developers, testers and managers."),
])
def test_a_question_one_item_can_answer(question, answer, passage):
    assert "partial" not in unbacked(answer, question, [(1, {"page": 1, "text": passage})])["reasons"]


def test_a_stated_number_asks_for_several():
    assert not supported("The runner.", "What are the three walkers?", BRACKETS)
