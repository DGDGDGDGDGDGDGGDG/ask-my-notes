"""Numbers are compared with their units, and one number is not two because it is spelled two ways."""
import unittest

import guide
import quiz
from grounding import MIN_SUPPORT, support, unbacked

LINE = "The first organelle releases energy after {} of delay."


def page(said, number=1):
    return {"source": "a.pdf", "page": number, "needs_check": False, "text": LINE.format(said)}


def share(answer, on_page, question="", others=()):
    passages = [page(on_page), *(page(o, n) for n, o in enumerate(others, start=2))]
    return support(LINE.format(answer), question, [(1, p) for p in passages])[0]


class Rejected(unittest.TestCase):
    def test_seconds_on_a_milliseconds_page(self):
        self.assertEqual(share("30 seconds", "30ms"), 0.0)

    def test_the_question_does_not_prove_a_quantity(self):
        self.assertEqual(share("30 ms", "15ms", "Is the delay 30ms?"), 0.0)

    def test_another_page_does_not_prove_a_quantity(self):
        self.assertEqual(share("30 ms", "15ms", others=["30min"]), 0.0)

    def test_units_are_compared(self):
        for said, written in (("30s", "30ms"), ("30KB", "30MB"), ("30 Mb", "30 MB"), ("30 min", "30 h"),
                              ("30%", "30 ms"), ("30 MB/s", "30 MB"), ("10 s", "10-20 ms"),
                              ("30 ms", "30 retries"), ("1.5 s", "1.50 ms")):
            self.assertEqual(share(said, written), 0.0, (said, written))

    def test_a_wrong_ordinal_or_value(self):
        for said, written in (("the 3rd try", "the second try"), ("the 21st try", "the 22nd try"),
                              ("3.5 ms", "3 ms"), ("12ms", "eleven ms")):
            self.assertEqual(share(said, written), 0.0, (said, written))

    def test_the_wrong_unit_is_marked(self):
        line = LINE.format("30 seconds")
        marked = unbacked(line, "", [(1, page("30ms"))])
        self.assertIn("number", marked["reasons"])
        self.assertTrue(any("30" in line[a:b] for a, b in marked["spans"]))

    def test_guide_and_quiz_and_cards(self):
        for said in ("30 seconds", "30s", "30 ms"):
            self.assertIsNone(guide.backed(LINE.format(said), [page("30min")]), said)
            self.assertFalse(quiz.question_backed(f"What releases energy after {said}?", LINE.format("30min")))
            self.assertFalse(quiz.acceptable("When does the organelle release energy?",
                                             f"After {said} of delay", page("30min")), said)
        self.assertNotEqual(quiz.numbers("30 s", ""), quiz.numbers("30 ms", ""))


class Accepted(unittest.TestCase):
    def test_one_value_spelled_two_ways(self):
        for said, written in (("2nd", "second"), ("second", "2nd"), ("1st", "first"), ("21st", "21st"),
                              ("1000ms", "1,000 ms"), ("1,000 ms", "1000ms"), ("3.0ms", "3 ms"),
                              ("3 ms", "3.0ms"), ("11ms", "eleven ms"), ("eleven ms", "11 ms"),
                              ("30 milliseconds", "30ms"), ("30 ms", "30 milliseconds"),
                              ("20 ms", "10-20 ms"), ("10 ms", "10 to 20 ms"), ("2 weeks", "2-week"),
                              ("30 MB per second", "30 MB/s")):
            self.assertGreaterEqual(share(said, written), MIN_SUPPORT, (said, written))

    def test_a_unit_named_once_in_brackets(self):
        passage = {"page": 1, "text": "Delay (ms) of the first organelle before it releases energy: 30"}
        self.assertGreaterEqual(support(LINE.format("30 ms"), "", [(1, passage)])[0], MIN_SUPPORT)


if __name__ == "__main__":
    unittest.main()
