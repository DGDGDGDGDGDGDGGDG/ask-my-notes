import pytest

from grounding import MIN_SUPPORT, support

PAGE = ("Rules for totals\nLet c be a fee and d any number. Then T(cY + d) = cT(Y) + d.\n"
        "If the parts are unrelated, T(YZ) = T(Y)T(Z).\nIt is not true that T(Y/Z) = T(Y)/T(Z).\n"
        "M(Y) = M(Z) + M(W) = K(Y)")


def backed(question, answer, page=PAGE):
    share, _ = support(answer, question, [(1, {"text": page, "page": 1, "source": "s"})])
    return share >= MIN_SUPPORT


def test_an_equation_read_out_is_backed():
    assert backed("What does T(cY + d) equal?", "T(cY + d) equals cT(Y) + d.")


@pytest.mark.parametrize("question, answer", [
    ("What does T(cY + d) equal?", "T(cY + d) equals cT(Y)."),            # part of the right side
    ("What does T(cY + d) equal?", "T(cY + d) equals dT(Y) + c."),        # letters swapped
    ("What does T(Y) equal?", "T(cY + d) equals cT(Y) + d."),             # asks about something else
    ("What does T(YZ) equal?", "T(YZ) equals T(Y)T(Z)."),                 # only under a condition
    ("What does T(Y/Z) equal?", "T(Y/Z) equals T(Y)/T(Z)."),              # denied
    ("What does M(Y) equal?", "M(Y) equals M(Z) + M(W)."),                # a chain
])
def test_other_readings_stay_unbacked(question, answer):
    assert not backed(question, answer)
