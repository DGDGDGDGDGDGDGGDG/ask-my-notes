"""Lines given as mistakes are not facts, and a group size belongs to its own activity."""
import pytest

from grounding import MIN_SUPPORT, support
from quiz import acceptable, question_backed

BEES = ("Bee biology\nThe cluster keeps the queen warm in winter.\nWrong ideas about bees\n"
        "• Bees sleep through summer\n• Drones collect most of the nectar")
MISTAKES = "Common mistakes\nPainting the fence while the wood is wet\nUsing one coat on bare wood"
THEN_FACTS = ("Beekeeping\nMyths:\nSmoke puts bees to sleep\nFacts:\nSmoke makes bees eat honey")
TASTING = "Tasting activity\nForm groups of 6-7.\nTaste the three soups."


def supported(answer, question, text, beside=True, **extra):
    results = [(1, {"source": "a.pdf", "page": 1, "text": text, "needs_check": False, **extra})]
    return support(answer, question, results, beside=beside)[0] >= MIN_SUPPORT


@pytest.mark.parametrize("question, answer, text", [
    ("When do bees sleep?", "Bees sleep through summer.", BEES),
    ("Who collects most of the nectar?", "Drones collect most of the nectar.", BEES),
    ("Do bees sleep through summer?", "Yes.", BEES),
    ("When should you paint the fence?", "While the wood is wet.", MISTAKES),
    ("How many coats go on bare wood?", "Using one coat on bare wood.", MISTAKES),
    ("What does smoke do to bees?", "Smoke puts bees to sleep.", THEN_FACTS),
    ("What do seeds need to sprout?", "Seeds need light to sprout.",
     "Myth: seeds need light to sprout.\nFact: seeds need water to sprout."),
])
def test_a_mistake_is_not_a_fact(question, answer, text):
    assert not supported(answer, question, text)


@pytest.mark.parametrize("question, answer, text", [
    ("What keeps the queen warm in winter?", "The cluster keeps the queen warm in winter.", BEES),
    ("What is a wrong idea about drones?", "Drones collect most of the nectar.", BEES),
    ("What are the common mistakes with bare wood?", "Using one coat on bare wood.", MISTAKES),
    ("What should you avoid when painting the fence?", "Painting the fence while the wood is wet.", MISTAKES),
    ("What does smoke make bees do?", "Smoke makes bees eat honey.", THEN_FACTS),
    ("What should you wear near a hive?", "Wear a veil near the hive.",
     "How to avoid mistakes\nWear a veil near the hive."),
])
def test_what_is_so_or_asked_for_is_still_given(question, answer, text):
    # The second model check may overrule the rules about neighbouring lines (answer.generate).
    assert supported(answer, question, text, beside=False)


def test_a_page_title_covers_a_later_passage():
    assert not supported("Bees sleep through summer.", "When do bees sleep?",
                         "Bees sleep through summer", title="Common misconceptions")


@pytest.mark.parametrize("question", [
    "How big should the groups be for the project?",
    "How big should the project groups be?",
    "How large must the groups be for the walk?",
])
def test_a_group_size_of_another_activity(question):
    assert not supported("The groups should be of 6-7 people.", question, TASTING)


def test_a_group_size_under_the_other_heading():
    page = TASTING + "\nCooking contest\nTeams of three cook one dish."
    assert not supported("Groups of 6-7.", "How big are the groups for the cooking contest?", page)


@pytest.mark.parametrize("question", [
    "How big should the groups be for tasting?",
    "How big should the groups be for the tasting activity?",
    "How big should the groups be?",
])
def test_the_group_size_of_this_activity(question):
    assert supported("The groups should be of 6-7 people.", question, TASTING)


PASSAGE = ("A saga is a long tale told over several evenings by the fire. "
           "A seed bed is a place for young plants.")


@pytest.mark.parametrize("question", [
    "What is the formal name for a long tale?",
    "What valuable tale is told by the fire?",
    "What is the format of a saga?",
    "Which reference is a place for young plants?",
])
def test_a_word_that_only_starts_like_a_framing_word(question):
    assert not question_backed(question, PASSAGE)


def test_framing_words_in_full_are_allowed():
    assert question_backed("What is the meaning and value of a saga?", PASSAGE)


def test_a_bare_letter_is_not_a_card():
    assert not acceptable("What is the probability that X equals 1?", "Half.",
                          {"text": "The probability that X equals 1 is half."})
