"""Exam notes are written a page at a time, and a page with no note is quoted. No model is
called: a stand-in replies."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import examfile  # noqa: E402
import guide  # noqa: E402

SHOULD = "Should Have\nImportant but not vital. The product still works without them."
WONT = "Won't Have (this time)\nFeatures the team agrees to leave out of this release."


def part(*pages, source="l.pdf"):
    return {"passages": [{"source": source, "page": n, "needs_check": False, "text": text}
                         for n, text in enumerate(pages, 1)]}


def written(made_part, reply):
    with mock.patch.object(guide, "chat", side_effect=reply) as chat:
        return guide.write_pages(made_part, "instructions"), chat


class NotePages(unittest.TestCase):
    def test_each_page_is_asked_for_alone(self):
        made, chat = written(part(SHOULD, WONT), ["SKIP", "SKIP"])
        self.assertEqual(chat.call_count, 2)
        self.assertNotIn("Won't", chat.call_args_list[0].args[1])
        self.assertEqual([n["page"] for n in made["lines"]], [1, 2])

    def test_a_page_with_no_note_is_quoted_and_a_wrong_line_stays_out(self):
        made, _ = written(part(SHOULD), ["Should Have items are vital and non-negotiable."])
        (note,), dropped = made["lines"], made["left_out"]
        self.assertEqual((note["text"], note["quoted"], dropped), (SHOULD, True, 1))

    def test_a_line_leaning_on_a_dropped_one_is_dropped_with_it(self):
        made, _ = written(part(SHOULD), ["Should Have items are vital.\nThe product still works without them."])
        self.assertEqual([n["text"] for n in made["lines"]], ["The product still works without them."])
        made, _ = written(part(SHOULD), ["Should Have items are vital.\nThey are important but not vital."])
        self.assertEqual([n.get("quoted") for n in made["lines"]], [True])

    def test_a_page_with_a_note_is_not_quoted(self):
        made, _ = written(part(SHOULD), ["Should Have items are important but not vital."])
        self.assertEqual([n.get("quoted") for n in made["lines"]], [None])

    def test_titles_transcripts_and_picture_text_are_not_quoted(self):
        self.assertIsNone(guide.quoted(part("Session 3\nStage Lighting")["passages"]))
        self.assertIsNone(guide.quoted(part(SHOULD, source="talk.vtt")["passages"]))
        pictured = SHOULD + "\n[Text read from the page picture]\nguessed words from a chart axis label"
        self.assertEqual(guide.quoted(part(pictured)["passages"])["text"], SHOULD)

    def test_a_long_page_is_cut_at_a_line_and_says_so(self):
        lines = [f"Requirement number {n} must be traced to its owner before release." for n in range(20)]
        text = guide.quoted(part("\n".join(lines))["passages"])["text"]
        self.assertLessEqual(len(text), guide.QUOTE_CHARS + len(" [cut]"))
        self.assertTrue(text.endswith("before release. [cut]"), text)

    def test_repeated_lines_are_all_copied(self):
        table = "Which protocols set up a connection first\nTCP\nYes\nUDP\nNo\nSCTP\nYes"
        self.assertEqual(guide.quoted(part(table)["passages"])["text"], table)

    def test_nothing_after_the_table_rows_mark_is_copied_from_a_later_passage(self):
        passages = [dict(part(SHOULD + "\n[Table rows]\na | b")["passages"][0]),
                    dict(part("c | d")["passages"][0])]
        self.assertEqual(guide.quoted(passages)["text"], SHOULD)

    def test_they_is_not_shown_after_a_line_from_another_page(self):
        passages = part(SHOULD, WONT)["passages"]
        reply = ("Should Have items are important but not vital.\n"
                 "However, they are features the team agrees to leave out of this release.")
        with mock.patch.object(guide, "chat", return_value=reply):
            made = guide.write({"passages": passages}, "instructions")
        self.assertEqual(([n["page"] for n in made["lines"]], made["left_out"]), ([1], 1))

    def test_a_quote_is_not_marked_as_ai_written(self):
        note = guide.quoted(part(SHOULD)["passages"])
        lines = [line for page in examfile._note_pages(examfile._Font(), "l.pdf", [note], {1: 0})
                 for _, _, line, _ in page]
        self.assertTrue(any(line.startswith("Copied from the page: Should Have") for line in lines), lines)
        self.assertFalse(any(line.startswith("AI-written:") for line in lines))


if __name__ == "__main__":
    unittest.main()
