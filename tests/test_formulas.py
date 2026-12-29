"""A formula in an answer must be written as the page writes it. Made-up pages."""
import unittest

from formulas import miscopied
from grounding import MIN_SUPPORT, support, unbacked

# The way formulas come out of a PDF: powers flattened and every part of a fraction bracketed.
PAGE = """Queues and sampling
The addition rule is P(A ∪B) = P(A) + P(B) −P(A ∩B).
The variance is V (X) = E(X2) −[E(X)]2.
The number of permutations is nPr = (n!)/((n −r)!).
The number of combinations is C = (n!)/(r! (n −r)!).
The mean is 1/λ and the variance is 1/λ2. The density is f(x) = λe−λx.
The standard error is σ/√n.
Little's law - L = λ W
The reorder score is R = 3d + L2/4, where d is daily demand.
The waiting time is W_q = λ/(μ (μ - λ))
[Links and notes]
Whole equation line: P(X=x)=binom(n, x)p^x(1−p)^{n−x},
Sum, product or limit: S^2=1/(n−1)∑_{i=1}^n(X_i−X̄)^2."""


def wrong(answer, question=""):
    return miscopied(answer, question, PAGE) is not None


class Formulas(unittest.TestCase):
    def test_the_page_s_formulas_pass_however_they_are_spelled(self):
        for answer in [
                "P(A ∪B) = P(A) + P(B) −P(A ∩B).",
                "P(A∪B)=P(A)+P(B)-P(A∩B)",
                "V(X) equals E(X²) − [E(X)]².",
                "V(X) = E(X^2) - [E(X)]^2",
                "nPr = n!/(n − r)!",
                "C = n!/(r!(n − r)!)",
                "The variance is 1/λ².",
                "The density is f(x) = λe^(−λx).",
                "The standard error is σ/√n.",
                "Little's law states that L = λW.",
                "R = 3d + L^2/4",
                "$W_q = \\frac{\\lambda}{\\mu(\\mu-\\lambda)}$",
                "P(X = x) = (n choose x)p^x(1 −p)^(n−x).",
                "S^2 = 1/(n−1) ∑(X_i − X̄)^2",
        ]:
            self.assertFalse(wrong(answer), answer)

    def test_a_changed_sign_power_letter_or_missing_part_is_refused(self):
        for answer in [
                "P(A ∪B) = P(A) + P(B) + P(A ∩B).",
                "P(A ∪B) = P(A) + P(B).",
                "V(X) = E(X2) + [E(X)]2.",
                "V(X) equals E(X) − [E(X)]2.",
                "nPr = (n!)/((n + r)!).",
                "nPr = n!/(n − r).",
                "nPr = (n!)/(r!).",
                "The variance is 1/λ3.",
                "The density is f(x) = e−λx.",
                "The standard error is σ/n.",
                "R = 3d − L2/4.",
                "W_q = λ/(μ (μ + λ)).",
                "S^2 = 1/(n−1) ∑(X_i − X̄)",
        ]:
            self.assertTrue(wrong(answer), answer)

    def test_prose_is_not_taken_for_a_formula(self):
        for answer in ["The exam is on 3-4 May.", "Use the I/O and A/B tests.", "It is a two-sided test.",
                       "Submit by Friday - 2pm.", "The variance is the mean squared."]:
            self.assertFalse(wrong(answer), answer)

    def test_a_comparison_may_come_from_the_question(self):
        self.assertFalse(wrong("P(X > 15) is small.", "What is P(X > 15)?"))
        self.assertTrue(wrong("Yes, V(X) = E(X).", "Is V(X) = E(X)?"))

    def test_the_answer_is_not_marked_supported(self):
        results = [(1.0, {"source": "q.pdf", "page": 1, "text": PAGE})]
        question = "What is the reorder score?"
        self.assertGreaterEqual(support("The reorder score is R = 3d + L2/4.", question, results)[0], MIN_SUPPORT)
        answer = "The reorder score is R = 3d − L2/4."
        self.assertEqual(support(answer, question, results)[0], 0.0)
        self.assertEqual(unbacked(answer, question, results)["reasons"], ["formula"])



class Unplaced(unittest.TestCase):
    """The converter writes ^{?} or _{?} where it could not place a power or subscript."""
    TEXT = ("The score of a sample is\na + b 3\nK =\n(c)/(d) + 1\n[Links and notes]\n"
            "Whole equation line: K=((a+b)/(c/d+1))^{?}\nWhole equation line: T=(p/q)_{?}\n"
            "Whole equation line: A=P(1+r/m)^{mt}")

    def checked(self, answer):
        results = [(1.0, {"source": "q.pdf", "page": 1, "text": self.TEXT})]
        return support(answer, "What is the formula?", results)[0], unbacked(answer, "What is the formula?", results)

    def test_an_answer_with_that_formula_is_not_supported(self):
        for answer in ["K = ((a+b)/(c/d+1))", "K = ((a+b)/(c/d+1))^{?}", "K = ((a+b)/(c/d+1))^?",
                       "T = (p/q)", "T = (p/q)_{?}"]:
            share, why = self.checked(answer)
            self.assertLess(share, MIN_SUPPORT, answer)
            if answer.startswith("K"):  # "T = (p/q)" is too short to get that far: "bare"
                self.assertIn("unplaced", why["reasons"], answer)

    def test_a_very_short_formula_is_checked_too(self):
        text = "Charge\nK = a\n3\n[Links and notes]\nWhole equation line: K=a^{?}"
        results = [(1.0, {"source": "q.pdf", "page": 1, "text": text})]
        self.assertLess(support("K = a", "What is K =", results)[0], MIN_SUPPORT)

    def test_another_formula_of_the_page_still_is(self):
        self.assertGreaterEqual(self.checked("A = P(1+r/m)^{mt}")[0], MIN_SUPPORT)

if __name__ == "__main__":
    unittest.main()


def test_a_sign_typed_with_two_characters():
    for answer, page in (("The loop runs while x >= 5.", "The loop runs while x ≥ 5."),
                         ("The test passes if a != b.", "The test passes if a ≠ b."),
                         ("The limit is 60 km/h.", "The limit is 60 km per hour.")):
        results = [(1, {"page": 1, "text": page})]
        assert support(answer, "What does it say?", results)[0] >= MIN_SUPPORT, answer
