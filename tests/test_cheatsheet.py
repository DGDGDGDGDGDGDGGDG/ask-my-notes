"""Cheat sheet, on made-up notes. No model is called."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cheatsheet  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
import switch  # noqa: E402
from test_find import Notes  # noqa: E402

PAGE = """Stacks
A stack is a structure where the last item added is removed first.
Throughput: the number of requests served in each
second.
It is the best part of the course.
Example: push three items then pop them.
T = n / t + 2
Operations of a stack:
- push adds an item
- pop removes the top item
What is a queue?"""


def passage(text, page=1, **extra):
    return {"source": "a.pdf", "page": page, "needs_check": False, "text": text,
            "lines": [1, text.count("\n") + 1], **extra}


class Picking(unittest.TestCase):
    def test_definitions_formulas_and_lists_are_quoted(self):
        self.assertEqual([(i["kind"], i["text"]) for i in cheatsheet.items([passage(PAGE)])], [
            ("definition", "A stack is a structure where the last item added is removed first."),
            ("definition", "Throughput: the number of requests served in each second."),
            ("formula", "T = n / t + 2"),
            ("list", "Operations of a stack:\n- push adds an item\n- pop removes the top item")])

    def test_a_list_whose_bullet_marks_were_lost(self):
        text = "Operations of a stack:\npush adds an item\npop removes the top item\n\nPage footer"
        self.assertEqual([i["text"] for i in cheatsheet.items([passage(text)])],
                         ["Operations of a stack:\npush adds an item\npop removes the top item"])

    def test_each_item_has_its_page_and_is_listed_once(self):
        made = cheatsheet.items([passage("x = y + 1", 1), passage("x = y + 1", 2), passage("z = 2x", 3)])
        self.assertEqual([(i["source"], i["page"]) for i in made], [("a.pdf", 1), ("a.pdf", 3)])

    def test_table_rows_and_transcripts_are_not_used(self):
        rows = passage("[Table rows]\nPriority: a thing that must be done")
        heard = dict(passage("A heap is a tree kept in order."), source="talk.vtt")
        self.assertEqual(cheatsheet.items([rows, heard]), [])

    def test_text_from_a_picture_and_unchecked_pages_are_marked(self):
        made = cheatsheet.items([passage("E = m c\n[Text read from the page picture]\nF = m a",
                                         needs_check=True, corrected=True)])
        self.assertEqual([(i["picture"], i["needs_check"], i["corrected"]) for i in made],
                         [(False, True, True), (True, True, True)])


class CutQuotes(unittest.TestCase):
    def test_a_passage_with_no_line_numbers(self):
        unplaced = {"lines": None, "kinds": [[None, None, "unknown"]]}
        made = cheatsheet.items([
            passage("[Text read from the page picture]\nSprint: a fixed period of work.", **unplaced),
            passage("Backlog: the list of work not yet done.", **unplaced)])
        self.assertEqual([(i["text"], i["picture"]) for i in made],
                         [("Sprint: a fixed period of work.", True),
                          ("Backlog: the list of work not yet done.", True)])

    def quoted(self, text):
        return [(i["text"], i["cut"]) for i in cheatsheet.items([passage(text)])]

    def test_a_short_wrapped_line_is_put_back_together(self):
        self.assertEqual(self.quoted("A stack is a\nlast in, first out list."),
                         [("A stack is a last in, first out list.", False)])

    def test_half_a_sentence_is_marked_as_cut(self):
        for text in ("A process is a program in execution with an\nAddress space.",
                     "A port is a number from 0 to\n65535.",
                     "A socket is an endpoint named by\n\nfooter",
                     "Latency is the delay seen by one\nRequest on a link."):
            made = self.quoted(text)
            self.assertEqual([cut for _, cut in made], [True], (text, made))

    def test_a_sentence_started_on_the_line_above_is_marked(self):
        self.assertEqual(self.quoted("The word for a set of\nThreads: the units that share memory."),
                         [("Threads: the units that share memory.", True)])

    def test_whole_lines_are_not_marked(self):
        text = "A stack is a list kept in order\nA queue is a line of items.\n\nx = y + 1\nz = 2x"
        self.assertEqual([cut for _, cut in self.quoted(text)], [False] * 4)

    def test_a_formula_over_two_lines(self):
        self.assertEqual(self.quoted("T = n / t +\nq"), [("T = n / t + q", False)])
        self.assertEqual(self.quoted("T = n / t\n+ q"), [("T = n / t", True)])

    def test_a_wrapped_list_item_is_kept_with_its_list(self):
        self.assertEqual(self.quoted("Steps of a push:\n- check for room in the\narray\n- add the item"),
                         [("Steps of a push:\n- check for room in the array\n- add the item", False)])

    def test_a_list_broken_off_is_marked(self):
        made = self.quoted("Layers:\n- link\n- network\n- transport over\nIP networks\n- application")
        self.assertIn(("Layers:\n- link\n- network\n- transport over", True), made)

    def test_an_unmarked_list_longer_than_the_limit_is_marked(self):
        made = self.quoted("Planets:\n" + "\n".join(f"planet {n}" for n in range(12)))
        self.assertEqual([cut for _, cut in made], [True])


class SplitFractions(unittest.TestCase):
    def test_half_a_fraction_is_left_out(self):
        for text in ("P(B) = 2/4 = 1\n2.", "P(B|A) = 1 12.", "P(B|A) = 1 12", "P \u2248 1\n2.",
                     "P = 2 x 1\n2", "y = x + 1\n\n2.", "P = 1 /\n2", "P = 1\n365"):
            self.assertEqual(cheatsheet.items([passage(text)]), [], text)
        self.assertEqual(len(cheatsheet.items([passage("x = 12\nThe next line says something else.")])), 1)


class Served(Notes):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(search, "DATA", self.data),
                      mock.patch.object(server, "use_ollama", side_effect=AssertionError("a model was asked"))):
            patch.start()
            self.addCleanup(patch.stop)
        self.add("a.pdf", "A stack is a structure kept in order.", "x = y + 1")
        self.add("b.pdf", "A queue is a structure kept in order.")

    def test_it_works_with_the_model_off_and_keeps_to_the_ticked_pages(self):
        with mock.patch.object(switch, "on", False):
            reply = server.cheat_sheet(["a.pdf"])
            narrowed = server.cheat_sheet(["a.pdf", "b.pdf"], {"pages": {"from": 2, "to": 2}})
        self.assertEqual([i["source"] for i in reply["items"]], ["a.pdf", "a.pdf"])
        self.assertEqual([i["page"] for i in narrowed["items"]], [2])

    def test_the_request_is_checked(self):
        self.assertEqual(server.read_request("/api/cheatsheet", json.dumps({"sources": ["a.pdf"]}))[0],
                         ["a.pdf"])
        with self.assertRaises(ValueError):
            server.read_request("/api/cheatsheet", b"[1]")


if __name__ == "__main__":
    unittest.main()


def test_the_label_put_before_speaker_notes_is_not_a_term():
    text = ("Hedges\n\n[Links and notes]\nspeaker notes: Say more about hedges next time.\n"
            "comment: A hedge is a row of shrubs planted close together.")
    found = cheatsheet.items([{"source": "a.pptx", "page": 1, "needs_check": False, "text": text}])
    assert [i["text"] for i in found] == ["A hedge is a row of shrubs planted close together."]
