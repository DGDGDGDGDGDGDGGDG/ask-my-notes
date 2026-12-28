import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import grounding  # noqa: E402
import ingest  # noqa: E402
import mathtext  # noqa: E402


def record(text="", tables=(), notes=()):
    return {"page": 1, "text": text, "tables": list(tables), "notes": list(notes)}


class Equations(unittest.TestCase):
    def test_latex_is_written_as_plain_text(self):
        cases = {
            r"$$W_{q}=\frac{\lambda }{\mu (\mu -\lambda )}$$": "W_q = λ/(μ (μ - λ))",
            r"$x^{2}+\sqrt{y}$": "x^2+√(y)",
            r"$\overline{A\cup B}$": "overline(A ∪ B)",
            r"$\left( \begin{matrix} 1 & 2 \\ 3 & 4 \end{matrix} \right)$": "([1, 2; 3, 4])",
            r"$\sum_{i=1}^{n} i$": "∑_(i = 1)^n i",
        }
        for latex, said in cases.items():
            self.assertEqual(mathtext.readable(latex), said, latex)

    def test_prices_and_unknown_commands_are_left_alone(self):
        for text in ("It costs $5 to $10 a day.", r"Pay \$5 or $\unknown{x}$ here."):
            self.assertEqual(mathtext.readable(text), text)


class Grouping(unittest.TestCase):
    def test_formulas_that_differ_do_not_read_the_same(self):
        for latex, said in (
            (r"x^{2}n", "x^2 n"), (r"{x^{2}}n", "x^2 n"), (r"x^{2n}", "x^(2n)"),
            (r"a_{n}1", "a_n 1"), (r"a_{n1}", "a_(n1)"), (r"x_{max}", "x_max"),
            (r"\frac{n}{2}", "n/2"), (r"\frac{1}{2n}", "1/(2n)"), (r"\frac{1}{2}n", "(1/2)n"),
            (r"a\frac{b}{c}", "a(b/c)"), (r"\frac{ab}{c}", "ab/c"),
            (r"\frac{a}{b}\frac{c}{d}", "(a/b)(c/d)"), (r"x/\frac{a}{b}", "x/(a/b)"),
            (r"\frac{\frac{a}{b}}{c}", "(a/b)/c"), (r"\frac{a}{\frac{b}{c}}", "a/(b/c)"),
            (r"{\frac{a}{b}}^{2}", "(a/b)^2"), (r"\frac{a}{b^{2}}", "a/(b^2)"),
            (r"f^{(n)}", "f^((n))"), (r"a\sin x", "a sin x"), (r"\|x\|", "‖x‖"),
            (r"\frac{1}{n}\sum_{i}x_{i}", "(1/n)∑_i x_i"),
        ):
            self.assertEqual(mathtext.plain(latex), said, latex)


class BareFormula(unittest.TestCase):
    PAGE = [(1, {"text": "Queue formulas\nW_q = λ/(μ (μ - λ))\nThe busy share is ρ = λ/μ"})]

    def backed(self, answer, question):
        return grounding.support(answer, question, self.PAGE)[0] == 1

    def test_a_formula_quoted_whole_is_backed(self):
        self.assertTrue(self.backed("W_q = λ/(μ (μ - λ))", "What is the formula for Wq?"))
        self.assertTrue(self.backed("ρ = λ/μ.", "What is ρ?"))

    def test_a_part_or_another_quantity_is_not(self):
        self.assertFalse(self.backed("W_q = λ/μ", "What is the formula for Wq?"))
        self.assertFalse(self.backed("ρ = λ/μ", "What is the formula for Wq?"))
        self.assertFalse(self.backed("λ = λ/μ", "What is λ?"))

    def test_a_symbol_that_differs_is_not_backed(self):
        page = [(1, {"text": "P(A|B) = P(A∩B)/P(B)"})]
        self.assertEqual(grounding.support("P(A∩B) = P(A∩B)/P(B)", "What is P(A∩B)?", page)[0], 0)


class StruckOut(unittest.TestCase):
    def test_struck_words_are_left_out(self):
        text = ("The pass mark is ~~40~~% 45%.\n~~Late work loses 5 marks~~.\n"
                "Due in week ~~10~~12.\nThe fee is $~~5~~ $8.")
        self.assertEqual(ingest.page_text(record(text)),
                         "The pass mark is 45%.\nDue in week 12.\nThe fee is $8.")

    def test_words_not_placed_are_noted_and_never_supported(self):
        page = record("Lab fee: 20 dollars.\n\n[Struck out in the Word file, so not current: ~~20 dollars~~]")
        self.assertEqual(ingest.page_text(page), page["text"])  # the note stays for the student to see
        self.assertEqual(ingest.struck_out(page), ["20 dollars"])
        passage = {"source": "a.docx", "page": 1, "text": page["text"], "struck": ["20 dollars"]}
        share, _ = grounding.support("The lab fee is 20 dollars.", "What is the lab fee?", [(1, passage)])
        self.assertEqual(share, 0)
        self.assertEqual(grounding.unbacked("The lab fee is 20 dollars.", "What is the lab fee?",
                                            [(1, passage)])["reasons"], ["struck"])
        self.assertFalse(grounding.struck("The lab opens at 9.", "When?", passage))

    def test_part_of_a_struck_phrase_or_a_rewording_is_refused(self):
        rule = "Phones are allowed with permission"
        passage = {"struck": [rule], "text": rule}
        for answer in ("Permission.", "Allowed with permission."):
            self.assertTrue(grounding.struck(answer, "When may phones be used?", passage), answer)
        self.assertFalse(grounding.struck("Phones must stay in bags.", "When may phones be used?", passage))


class Notes(unittest.TestCase):
    NOTES = ["Stacked fraction: (a)/(b)", "Superscript/subscript text: x<sup>2</sup>=y",
             "Superscript/subscript text: about 10<sup>6</sup> rows"]

    def test_notes_that_repeat_a_restored_equation_are_left_out(self):
        text = ingest.page_text(record(r"$v=\frac{a}{b}$", notes=self.NOTES))
        self.assertEqual(text, "v = a/b\n\n[Links and notes]\nSuperscript/subscript text: about 10<sup>6</sup> rows")

    def test_a_page_without_one_keeps_them(self):
        self.assertIn("Stacked fraction", ingest.page_text(record("v = a b", notes=self.NOTES)))


class Tables(unittest.TestCase):
    def test_lines_of_merged_cells_are_not_repeated(self):
        table = {"header": ["Part", "Item", "Weight"],
                 "rows": [["Course", "Quiz", "10%"], ["Course", "Lab", "20%"]]}
        text = ingest.page_text(record("Part | Item | Weight\nCourse | Quiz | 10%\n| Lab | 20%", [table]))
        self.assertEqual(text, "\n\n[Table rows]\nPart: Course; Item: Quiz; Weight: 10%\n"
                               "Part: Course; Item: Lab; Weight: 20%")

    def test_a_table_read_from_a_picture_is_picture_text(self):
        table = {"header": ["Sort", "Cost"], "rows": [["Merge", "77"]], "source": "ocr"}
        page = record("Sorting", [table], ["speaker notes: Compare them."])
        parts = ingest.page_parts(page)
        self.assertEqual(parts[-1], ("picture", f"\n\n{grounding.PICTURE_MARK}\nSort: Merge; Cost: 77"))
        passage = {"text": ingest.page_text(page)}
        self.assertNotIn("77", grounding.printed(passage))
        self.assertIn("77", grounding.picture_text(passage))


if __name__ == "__main__":
    unittest.main()
