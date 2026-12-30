"""Mind map, on made-up notes. No model is called."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mindmap  # noqa: E402


def passage(page, title, source="rivers.pptx"):
    return {"source": source, "page": page, "title": title, "text": "made up"}


def files(*sections, source="rivers.pptx"):
    found = [{"id": name, "name": name, "first_page": first, "last_page": last}
             for name, first, last in sections]
    return {source: {"pages": 20, "sections": {"method": "none", "sections": found}}}


class MindMap(unittest.TestCase):
    def test_titles_carried_over_share_a_topic(self):
        titles = ["Deltas", "Deltas (cont'd)", "Meanders (1/2)", "Meanders (2/2)", "DELTAS - continued"]
        (branch,) = mindmap.build([passage(n, t) for n, t in enumerate(titles, 1)], files())
        self.assertEqual([{"name": "Deltas", "pages": [1, 2, 5]}, {"name": "Meanders", "pages": [3, 4]}],
                         branch["topics"])

    def test_a_number_that_is_part_of_the_name_is_kept(self):
        for title in ("Floods of (1931)", "Stage 2", "To be continued", "Evaluating f(2)",
                      "Exercise (1)", "Ratio x(1/2)"):
            self.assertEqual(title, mindmap.topic(title))

    def test_pages_with_no_title_are_listed_once_each(self):
        notes = [passage(1, None), passage(1, None), passage(2, "7"), passage(3, "Silt")]
        (branch,) = mindmap.build(notes, files())
        self.assertEqual([1, 2], branch["untitled"])
        self.assertEqual([{"name": "Silt", "pages": [3]}], branch["topics"])

    def test_sections_hold_their_own_pages(self):
        notes = [passage(1, "Welcome"), passage(2, "Erosion"), passage(3, "Banks"), passage(4, "Deposits")]
        (branch,) = mindmap.build(notes, files(("Erosion", 2, 3), ("Deposition", 4, 9), ("Unused", 10, 12)))
        self.assertEqual(["Welcome"], [t["name"] for t in branch["topics"]])
        first, second = branch["sections"]
        # The page titled as its section is opens from the section itself.
        self.assertEqual(("Erosion", 2, ["Banks"]),
                         (first["name"], first["page"], [t["name"] for t in first["topics"]]))
        self.assertEqual(["Deposits"], [t["name"] for t in second["topics"]])

    def test_later_pages_titled_as_their_section_are_listed(self):
        notes = [passage(n, t) for n, t in enumerate(["Erosion", "Erosion", "Banks", "Erosion"], 1)]
        (branch,) = mindmap.build(notes, files(("Erosion", 1, 4)))
        self.assertEqual([{"name": "Erosion", "pages": [2, 4]}, {"name": "Banks", "pages": [3]}],
                         branch["sections"][0]["topics"])

    def test_a_transcript_has_no_topics(self):
        (branch,) = mindmap.build([passage(1, None, "talk.vtt")], files(source="talk.vtt"))
        self.assertTrue(branch["transcript"])
        self.assertEqual(([], [], []), (branch["sections"], branch["topics"], branch["untitled"]))

    def test_missed_cards_are_counted_up_the_tree(self):
        notes = [passage(n, t) for n, t in enumerate(["Erosion", "Banks", "Banks", "Deposits", None], 1)]
        missed = [("rivers.pptx", 1), ("rivers.pptx", 2), ("rivers.pptx", 3), ("rivers.pptx", 3),
                  ("rivers.pptx", 5), ("lakes.pdf", 4)]
        (branch,) = mindmap.build(notes, files(("Erosion", 1, 3), ("Deposition", 4, 9)), missed)
        first, second = branch["sections"]
        self.assertEqual(5, branch["missed"])
        self.assertEqual({1: 1, 2: 1, 3: 2, 5: 1}, branch["missed_pages"])
        # Page 1 has no topic of its own: the section holds its card.
        self.assertEqual((4, 3), (first["missed"], first["topics"][0]["missed"]))
        self.assertEqual(1, second["missed"])
        self.assertNotIn("missed", second["topics"][0])
        # A marked node holds all its pages, for practising them.
        self.assertEqual(([1, 2, 3, 4, 5], [1, 2, 3], [2, 3]),
                         (branch["pages"], first["pages"], first["topics"][0]["pages"]))

    def test_a_transcript_counts_its_missed_cards(self):
        notes = [passage(1, None, "talk.vtt")]
        (branch,) = mindmap.build(notes, files(source="talk.vtt"), [("talk.vtt", 1)])
        self.assertEqual(1, branch["missed"])

    def test_each_file_has_its_own_branch(self):
        notes = [passage(1, "Silt"), passage(1, "Silt", "lakes.pdf")]
        both = {**files(), **files(source="lakes.pdf")}
        self.assertEqual(["rivers.pptx", "lakes.pdf"], [b["source"] for b in mindmap.build(notes, both)])


if __name__ == "__main__":
    unittest.main()
