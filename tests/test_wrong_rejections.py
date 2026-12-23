import pytest

from grounding import MIN_SUPPORT, support

TREE = "Picture a map as a sketch of the land, not a photograph. It ages quickly."
IDIOM = "More often than not leaves fall first at the tips of the branches."
EVENTS = ("Kitchen Signals\nThe cook listens all through service.\n"
          "A bell is any sound that tells the cook to act.\n"
          "Three bells are used on a busy night.")
RISK = ("Planning the Trip\nTwo days, twelve guests and one boat.\n"
        "Should the Sunday ferry assumption prove wrong, the guests spend another night on the island.")


ERRORS = ("More often than not errors occur at the edge of the range than in the middle. "
          "Test both sides.")


def supported(answer, question, passage):
    return support(answer, question, [(1, {"page": 1, "text": passage})])[0] >= MIN_SUPPORT


@pytest.mark.parametrize("question, answer, passage", [
    ("What should you picture a map as?", "A sketch of the land rather than a photograph.", TREE),
    ("Where do leaves fall first?", "Leaves fall first at the tips of the branches.", IDIOM),
    ("In the kitchen, what is meant by a bell?",
     "A bell is any sound that tells the cook to act.", EVENTS),
    ("If the Sunday ferry assumption proves wrong, what could happen?",
     "The guests spend another night on the island.", RISK),
])
def test_right_answers_are_supported(question, answer, passage):
    assert supported(answer, question, passage)


@pytest.mark.parametrize("question, answer, passage", [
    ("What should you picture a map as?", "A photograph rather than a sketch of the land.", TREE),
    ("Where do errors occur?", "Errors occur in the middle of the range.", ERRORS),
    ("Where do leaves fall first?", "Leaves do not fall first at the tips of the branches.", IDIOM),
])
def test_turned_round_answers_are_not(question, answer, passage):
    assert not supported(answer, question, passage)


def test_another_terms_definition_is_still_not_taken():
    passage = ("Kinds\nA hardy plant is one that lives through frost.\n"
               "A tender plant is one that dies in frost.")
    assert not supported("A tender plant is one that dies in frost.",
                         "What is meant by a hardy plant?", passage)


@pytest.mark.parametrize("question, answer, passage", [
    ("Who are refunds for?", "Refunds are only for students.", "Refunds are not only for students."),
    ("Where do errors occur?", "Errors occur in the middle of the range.",
     "More often than not errors occur at the edge of the range. Few occur in the middle."),
    ("In chess, what is a check?", "A check is a paper slip from a bank.",
     "Chess\nPlayers answer each check at once.\nBanking\nA check is a paper slip from a bank."),
    ("In chess, what is a check?", "A check is a paper slip from a bank.",
     "Chess\nA check is an attack on the king.\nBanking\nA check is a paper slip from a bank."),
])
def test_review_cases_are_not_supported(question, answer, passage):
    assert not supported(answer, question, passage)
