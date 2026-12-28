"""The guards on splitting a two-part question (evaluation/two_part.py). No model is used."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "evaluation"))
from two_part import grade, split


def says(reply):
    return lambda instructions, question: reply


def test_two_separate_questions_are_split():
    question = "What is a heap and what is a queue used for?"
    assert split(question, says("What is a heap?\nWhat is a queue used for?")) == [
        "What is a heap?", "What is a queue used for?"]


def test_a_list_or_a_comparison_is_never_shown_to_the_model():
    def never(*_):
        raise AssertionError("the model was asked")

    assert split("What is the order of push, peek and pop?", never) is None
    assert split("What is a heap and how is it different from a queue?", never) is None


def test_a_half_that_still_points_at_something_is_refused():
    assert split("What is a heap and how is it built?",
                 says("What is a heap?\nHow is it built?")) is None


def test_a_half_with_a_word_the_student_did_not_use_is_refused():
    assert split("What is a heap and what is a queue?",
                 says("What is a binary heap?\nWhat is a queue?")) is None


def test_one_line_or_a_repeat_is_refused():
    question = "What is a heap and what is a queue?"
    assert split(question, says(question)) is None
    assert split(question, says("What is a heap?\nWhat is a heap?")) is None


def test_grading():
    assert grade({"status": "supported", "text": "A tree."}, None) == "INVENTED"
    assert grade({"status": "supported", "text": "A tree."}, ["list"]) == "WRONG, supported"
    assert grade({"status": "unverified", "text": "A tree."}, ["tree"]) == "right, not supported"
