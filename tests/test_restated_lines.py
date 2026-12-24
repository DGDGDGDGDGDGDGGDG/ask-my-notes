"""Answers that only put a slide's line into words are Supported; near misses are not."""
import pytest

from grounding import MIN_SUPPORT, support

PLAN = """Planning the garden
Spring bed = All early seeds
Summer bed = All early seeds + some tall plants
Autumn bed = Everything + some root crops"""


def backed(question, answer, text):
    return support(answer, question, [(1, {"page": 1, "text": text})])[0] >= MIN_SUPPORT


@pytest.mark.parametrize("question, answer", [
    ("After the Spring bed, what goes into Summer bed?", "Summer bed includes all early seeds plus some tall plants."),
    ("What is the Autumn bed made of?", "Autumn bed consists of everything plus some root crops."),
    ("Which bed equals everything plus some root crops?", "Autumn bed equals everything plus some root crops."),
])
def test_formula_line_put_into_words(question, answer):
    assert backed(question, answer, PLAN)


@pytest.mark.parametrize("question, answer", [
    ("What goes into Summer bed?", "Summer bed includes all early seeds plus some root crops."),
    ("What is Autumn bed made of?", "Autumn bed consists of all early seeds plus some tall plants."),
    ("What is Autumn bed made of?", "Summer bed consists of all early seeds plus some tall plants."),
    ("Which bed equals everything plus some root crops?", "Summer bed equals everything plus some root crops."),
    ("What goes into Summer bed?", "Summer bed includes all tall plants plus some early seeds."),
    ("What goes into Summer bed?", "Summer bed excludes all early seeds plus some tall plants."),
    ("When is Summer bed planted?", "Summer bed includes all early seeds plus some tall plants."),
])
def test_formula_near_misses(question, answer):
    assert not backed(question, answer, PLAN)


CONTRACT = "A menu is a short plan of a meal.\nIt is not a shopping list. It is an idea for the cook."


def test_but_rather_after_the_passage_s_own_not():
    assert backed("What is a menu not, and what is it?",
                  "A menu is not a shopping list but rather an idea for the cook.", CONTRACT)


def test_but_rather_turned_round():
    assert not backed("What is a menu not, and what is it?",
                      "A menu is not an idea for the cook but rather a shopping list.", CONTRACT)


GROUPS = "Tasting activity\nForm groups of 3-4.\nTaste the three soups."


def test_people_in_groups_is_left_to_the_model():
    question = "How big should the tasting groups be?"
    answer = "The groups should be 3-4 people."
    results = [(1, {"page": 1, "text": GROUPS})]
    assert support(answer, question, results, beside=False)[0] >= MIN_SUPPORT


@pytest.mark.parametrize("answer", ["The groups should be 4-5 people.", "The groups should be 3-4 teams."])
def test_other_group_sizes(answer):
    assert support(answer, "How big should the tasting groups be?",
                   [(1, {"page": 1, "text": GROUPS})], beside=False)[0] < MIN_SUPPORT
