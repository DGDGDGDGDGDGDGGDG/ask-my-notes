from answer import DECLINED
from grounding import MIN_SUPPORT, support


def pages(*texts):
    return [(1, {"text": text, "page": n, "source": "s"}) for n, text in enumerate(texts, start=1)]


def test_a_copied_sentence_is_cited_from_where_it_stands():
    results = pages("The gauge must show the mean tide as one of its readings. A reading is not necessarily exact.",
                    "Note\nThe mean tide is not necessarily a reading the gauge can show.")
    share, source = support("No, the mean tide is not necessarily a reading the gauge can show.",
                            "Must the mean tide be one of the readings the gauge can show?", results)
    assert share >= MIN_SUPPORT and source["page"] == 2


def test_the_sentence_wins_over_a_page_that_only_has_the_questions_words():
    results = pages("What can you conclude? We see that the ledge is not a flat shelf. So the pots and pans do not sit level.",
                    "We conclude that if the ledge is not a flat shelf, then the pots do not sit level.")
    share, source = support("If the ledge is not a flat shelf, then the pots do not sit level.",
                            "If the ledge is not a flat shelf, what can you conclude about the pots and pans?",
                            results)
    assert share >= MIN_SUPPORT and source["page"] == 2


def test_saying_the_passages_do_not_state_it_is_declining():
    assert DECLINED.search("The height of the tower is not explicitly stated in the provided passages.")
    assert not DECLINED.search("The fee is not stated on the ticket.")
