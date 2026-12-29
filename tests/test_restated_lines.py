"""Answers that only put a slide's line into words are Supported; near misses are not."""
import json
from pathlib import Path

import pytest

from grounding import MIN_SUPPORT, support

CASES = json.loads((Path(__file__).parent / "fixtures/restated_cases.json").read_text(encoding="utf-8"))


def backed(question, answer, text, beside=True):
    return support(answer, question, [(1, {"page": 1, "text": text})], beside=beside)[0] >= MIN_SUPPORT


@pytest.mark.parametrize("case", CASES, ids=[f"{c['expected']}-{n}" for n, c in enumerate(CASES)])
def test_saved_case(case):
    args = case["question"], case["answer"], case["passage"]
    if case["expected"] == "right":
        assert backed(*args)
    else:  # neither by the code alone nor where the model would have the last word
        assert not backed(*args) and not backed(*args, beside=False)


def test_people_in_groups_is_left_to_the_model():
    assert backed("How big should the groups be for tasting?",
                  "The groups should be 6-7 people.",
                  "Tasting activity\nForm groups of 6-7.\nTaste the three soups.", beside=False)


def test_groups_of_people():
    page = "Tasting activity\nForm groups of 6-7.\nTaste the three soups."
    question = "How big should the groups be for tasting?"
    assert backed(question, "The groups should be of 6-7 people.", page, beside=False)
    assert not backed(question, "The groups should be of 5-6 people.", page, beside=False)
