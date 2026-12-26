"""Search knows each passage's page title and section name. All text is made up."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import search


def passage(page, text, title=None, section=None):
    return {"source": "a.pdf", "page": page, "text": text, "needs_check": False,
            "title": title, "section": section}


class Headings(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        (self.data / "a-1").mkdir()
        self.write([passage(1, "Water them daily.", "Tomatoes", "growing-1"),
                    passage(2, "Water them weekly."),
                    passage(3, "Water them never.", "Growing", "growing-1")])
        (self.data / "a-1" / "sections.json").write_text(json.dumps(
            {"method": "bookmarks", "sections": [
                {"id": "growing-1", "name": "Growing", "first_page": 1, "last_page": 3}]}), encoding="utf-8")
        self.embed = mock.Mock(side_effect=lambda texts: [[1.0] for _ in texts])
        for patch in (mock.patch.object(search, "DATA", self.data), mock.patch.object(search, "embed", self.embed)):
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, passages):
        (self.data / "a-1" / "passages.json").write_text(json.dumps(passages), encoding="utf-8")

    def test_the_section_name_and_title_are_embedded_each_once(self):
        passages, _ = search.load_index()
        self.embed.assert_called_once_with([
            "search_document: Growing - Tomatoes\nWater them daily.",
            "search_document: Water them weekly.",
            "search_document: Growing\nWater them never."])
        self.assertEqual([p["text"] for p in passages],
                         ["Water them daily.", "Water them weekly.", "Water them never."])

    def test_a_word_only_in_the_title_finds_the_passage(self):
        passages, vectors = search.load_index()
        self.assertEqual(search.search("How are tomatoes watered?", passages, vectors)[0][1]["page"], 1)
        scores = search.keyword_scores("tomatoes", passages)
        self.assertEqual([s > 0 for s in scores], [True, False, False])


if __name__ == "__main__":
    unittest.main()
