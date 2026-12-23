"""Scoring checks for compare_readers.py. Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from compare_readers import agree, score

TRUTH = "Hit rate is 41.7%.\n\n| Policy | Hits |\n|---|---|\n| FIFO | 3 |\n| LRU | 5 |"


class Score(unittest.TestCase):
    def test_exact_copy_scores_perfectly(self):
        result = score(TRUTH, TRUTH)
        self.assertEqual(result["word_error"], 0)
        self.assertEqual(result["table_rows"], (3, 3))

    def test_markdown_marks_and_case_are_ignored(self):
        self.assertEqual(score("**Hit rate** is 41.7%", "hit rate is 41.7%")["word_error"], 0)

    def test_changed_number_is_reported_both_ways(self):
        result = score(TRUTH, TRUTH.replace("41.7", "47.1"))
        self.assertEqual(result["missed_numbers"], ["41.7"])
        self.assertEqual(result["invented_numbers"], ["47.1"])

    def test_swapped_cells_break_table_rows(self):
        swapped = TRUTH.replace("| FIFO | 3 |\n| LRU | 5 |", "| FIFO | 5 |\n| LRU | 3 |")
        result = score(TRUTH, swapped)
        self.assertEqual(result["table_rows"], (1, 3))
        self.assertEqual(result["word_error"] > 0, True)

    def test_html_and_fenced_output_score_like_markdown(self):
        html = ("<p>Hit rate is 41.7%.</p><table><tr><th>Policy<th>Hits"
                "<tr><td><b>FIFO</b><td>3<tr><td>LRU<td>5</table>")
        for output in (html, "```markdown\n" + TRUTH + "\n```"):
            result = score(TRUTH, output)
            self.assertEqual((result["word_error"], result["table_rows"]), (0, (3, 3)))

    def test_arrows_right_reversed_and_made_up(self):
        truth = "Role map\n\nChef -> Cook\nBaker -> Cook\nGuest -- Door"
        output = ("Role map\n\n- Chef → Cook\n- Cook -> Baker\n"
                  "- Door -- Guest\n- Guest -> Cook")
        result = score(truth, output)
        self.assertEqual(result["arrows"], (2, 1, 1, 3))
        self.assertEqual(result["word_error"], 0)  # arrow lines are scored apart from the text

    def test_arrow_with_a_note_after_it(self):
        result = score("Chef -> Cook", "- `Chef -> Cook` (subclass relationship)")
        self.assertEqual(result["arrows"], (1, 0, 0, 1))

    def test_note_in_brackets_is_not_a_mermaid_box(self):
        result = score("A -> B", "- A -> B (BRAIDED and very long)")
        self.assertEqual(result["arrows"], (1, 0, 0, 1))

    def test_mermaid_arrows(self):
        truth = "Head Baker -> Baker\nChef -> Cook\nGuest -- Door"
        output = ("graph TD\n    A[Cook] --&gt; B[Chef]\n    HeadBaker --> Baker\n"
                  "    C((Guest)) --- D[Door]\n    C --- B")
        self.assertEqual(score(truth, output)["arrows"], (2, 1, 1, 3))

    def test_ordinary_text_with_dashes_is_not_an_arrow(self):
        text = "Store these jars upright -- they leak easily and stain the shelf."
        self.assertIsNone(score(text, text)["arrows"])

    def test_agreement_drops_text_only_one_reader_wrote(self):
        first = ("Pin one label on every jar so anyone can tell what is inside.\n"
                 "Must have: food that spoils within a few days.\n"
                 "| FIFO | 3 |\nChef -> Cook\nGuest -> Cook")
        second = ("<p>Pin one label on every jar so anyone can tell\nwhat is inside.</p>"
                  "<table><tr><td>FIFO<td>3</table>\nChef -> Cook\nCook -> Guest")
        kept = agree(first, second)
        self.assertIn("label on every jar", kept)
        self.assertIn("| FIFO | 3 |", kept)
        self.assertNotIn("spoils within", kept)
        self.assertEqual(score("Chef -> Cook", kept)["arrows"], (1, 0, 0, 1))

    def test_added_text_counts_as_invented(self):
        self.assertGreater(score(TRUTH, TRUTH + "\nThis slide shows a cache.")["invented"], 0)


if __name__ == "__main__":
    unittest.main()
