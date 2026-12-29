"""Lines given as mistakes are not facts, and a group size belongs to its own activity."""
import pytest

from grounding import MIN_SUPPORT, support, unbacked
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


def kitchen(heading, *lines):
    return "Kitchen course\n" + heading + "\n" + "\n".join("• " + line for line in lines)


@pytest.mark.parametrize("heading", [
    "Ways to avoid cross-contamination", "Cooks who do not wash up", "Lessons from kitchen mistakes",
    "Recovering from mistakes", "What causes mistakes", "Do not disturb signs", "Logical fallacies",
])
def test_a_heading_that_only_mentions_mistakes(heading):
    assert supported("Sharp knives are stored in the block.", "Where are sharp knives stored?",
                     kitchen(heading, "Sharp knives are stored in the block"), beside=False)


@pytest.mark.parametrize("heading", [
    "Common errors", "Common misunderstandings", "What people get wrong", "Kitchen myths",
    "Things not to do", "Week 3: Common mistakes",
    "Common mistakes students make when describing rice in exams",
])
def test_a_heading_that_names_a_list_of_mistakes(heading):
    assert not supported("Rice is kept warm overnight on the counter.", "How is rice kept warm?",
                         kitchen(heading, "Rice is kept warm overnight on the counter"))


@pytest.mark.parametrize("question, answer, line", [
    ("What happens if you overfill the fryer?", "Oil spills over.",
     "Overfilling the fryer makes oil spill over"),
    ("What does adding salt early do to beans?", "It toughens the skins.",
     "Adding salt early toughens the skins of beans"),
    ("What is a boil over?", "A boil over is liquid escaping the pot.",
     "Boil over: liquid escaping the pot"),
])
def test_what_is_true_of_a_mistake_is_given(question, answer, line):
    assert supported(answer, question, kitchen("Common mistakes", line), beside=False)


def test_a_sentence_after_a_list_without_bullets():
    page = "Kitchen course\nMistakes to avoid\nRaw chicken on the board\nDeadlines\nThe menu is due in week 9."
    assert supported("The menu is due in week 9.", "When is the menu due?", page, beside=False)


@pytest.mark.parametrize("question", [
    "What is the ideal team size?", "How big is an effective team?", "How many people are in a good team?",
])
def test_an_adjective_is_not_an_activity(question):
    assert supported("A team has four to six cooks.", question,
                     "Staffing\nA team has four to six cooks.", beside=False)


@pytest.mark.parametrize("question", [
    "How many cooks should work together on the banquet?",
    "How big should the teams be to cook the banquet?",
    "For the banquet, how many of us per team?",
])
def test_other_ways_of_naming_the_activity(question):
    assert not supported("Groups of 8.", question, "Knife skills drill\nForm groups of 8.\nDice the onions.")


@pytest.mark.parametrize("question, answer, text, code", [
    ("How is rice kept warm?", "Rice is kept warm overnight on the counter.",
     kitchen("Common errors", "Rice is kept warm overnight on the counter"), "denied"),
    ("How big should the groups be for the banquet?", "Groups of 8.",
     "Knife skills drill\nForm groups of 8.", "other_group"),
])
def test_the_reason_is_given(question, answer, text, code):
    assert code in unbacked(answer, question, [(1, {"page": 1, "text": text})])["reasons"]


@pytest.mark.parametrize("question, answer, line", [
    ("What is a proofing error?", "A proofing error leaves the dough dense.",
     "A proofing error leaves the dough dense"),
    ("Define a proofing error.", "A proofing error leaves the dough dense.",
     "A proofing error leaves the dough dense"),
    ("What causes an oven fault?", "A broken seal.", "Oven fault: caused by a broken seal"),
    ("When does a proofing error occur?", "When the dough rises too long.",
     "A proofing error occurs when the dough rises too long"),
])
def test_a_named_error_under_common_errors(question, answer, line):
    assert supported(answer, question, kitchen("Common errors", line), beside=False)


@pytest.mark.parametrize("heading, question, answer, line", [
    ("Common errors", "What is yeast?", "Yeast is killed by sugar.", "Yeast is killed by sugar"),
    ("Common errors", "What is a proofing error?", "A proofing error leaves the dough dense.",
     "Thinking a proofing error leaves the dough dense"),
    ("Common errors", "What is the standard error?", "The standard error is the spread of the loaves.",
     "The standard error is the spread of the loaves"),
    ("Common mistakes", "What is a proofing error?", "A proofing error leaves the dough dense.",
     "A proofing error leaves the dough dense"),
    ("Common student errors", "What is a proofing error?", "A proofing error leaves the dough dense.",
     "A proofing error leaves the dough dense"),
])
def test_a_belief_listed_as_an_error_is_still_refused(heading, question, answer, line):
    assert not supported(answer, question, kitchen(heading, line))


@pytest.mark.parametrize("heading", ["Common Mistakes (Week 4)", "Frequently made mistakes"])
def test_more_headings_of_mistakes(heading):
    assert not supported("Rice is kept warm overnight on the counter.", "How is rice kept warm?",
                         kitchen(heading, "Rice is kept warm overnight on the counter"))
