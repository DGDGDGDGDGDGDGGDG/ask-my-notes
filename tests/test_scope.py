"""Narrowing the notes by file, page range, section and kind. No model."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import search  # noqa: E402
from scope import Scope  # noqa: E402

CACHING = {"id": "caching-2", "name": "Caching", "first_page": 2, "last_page": 3}
QUEUES = {"id": "queues-5", "name": "Queues", "first_page": 5, "last_page": 6}
CATALOG = {"a.pdf": {"pages": 6, "sections": {"method": "bookmarks", "sections": [CACHING, QUEUES]}},
           "b.pdf": {"pages": 4, "sections": {"method": "none", "sections": []}}}


def passage(source, page, text="Words", kinds=None):
    count = len(text.splitlines())
    return {"source": source, "page": page, "needs_check": False, "text": text, "lines": [1, count],
            "kinds": kinds or [[1, count, "text"]]}


ALL = [passage(name, page) for name, info in CATALOG.items() for page in range(1, info["pages"] + 1)]
MIXED = passage("a.pdf", 2, "Slide words\n\n[Table rows]\nUnit: Vor\n\n[Links and notes]\nspeaker notes: Say",
                [[1, 2, "text"], [3, 5, "table"], [6, 7, "notes"]])


class Scoping(unittest.TestCase):
    def pages(self, **data):
        return [(p["source"][0], p["page"]) for p in Scope.from_dict(data).apply(ALL, CATALOG)]

    def test_no_filter_changes_nothing(self):
        self.assertFalse(Scope.from_dict(None).filtered)
        self.assertEqual(Scope().apply(ALL, CATALOG), ALL)
        self.assertEqual(Scope().describe(CATALOG), "")

    def test_files(self):
        self.assertEqual(self.pages(files=["b.pdf"]), [("b", n) for n in range(1, 5)])

    def test_page_range_includes_its_ends_in_each_file(self):
        self.assertEqual(self.pages(pages={"from": 3, "to": 4}), [("a", 3), ("a", 4), ("b", 3), ("b", 4)])

    def test_range_past_a_shorter_file(self):
        self.assertEqual(self.pages(pages={"from": 5, "to": 99}), [("a", 5), ("a", 6)])

    def test_bad_ranges(self):
        for first, last in ((4, 3), (0, 3), (1.5, 3), (7, 9)):
            with self.assertRaises(ValueError):
                self.pages(pages={"from": first, "to": last})
        with self.assertRaises(ValueError):
            self.pages(files=["b.pdf"], pages={"from": 5, "to": 6})

    def test_unreadable_filters(self):
        for data in ({"pages": {"from": 1}}, {"sections": ["caching-2"]}, {"kinds": ["video"]}):
            with self.assertRaises(ValueError):
                Scope.from_dict(data)

    def test_sections_keep_a_file_without_reliable_sections(self):
        chosen = [{"file": "a.pdf", "id": "queues-5"}]
        self.assertEqual(self.pages(sections=chosen),
                         [("a", 5), ("a", 6)] + [("b", n) for n in range(1, 5)])
        self.assertIn("all of b.pdf (no reliable sections)",
                      Scope.from_dict({"sections": chosen}).describe(CATALOG))

    def test_pages_in_no_section(self):
        self.assertEqual(self.pages(files=["a.pdf"], sections=[{"file": "a.pdf", "id": None}]),
                         [("a", 1), ("a", 4)])

    def test_filters_combine(self):
        self.assertEqual(self.pages(files=["a.pdf"], pages={"from": 3, "to": 5},
                                    sections=[{"file": "a.pdf", "id": "caching-2"}]), [("a", 3)])

    def test_a_section_that_no_longer_exists_is_reported(self):
        for gone in ({"file": "a.pdf", "id": "old-9"}, {"file": "removed.pdf", "id": "caching-2"}):
            with self.assertRaisesRegex(ValueError, "Section not found"):
                self.pages(sections=[{"file": "a.pdf", "id": "caching-2"}, gone])

    def test_empty_scope(self):
        self.assertEqual(self.pages(files=[]), [])
        self.assertEqual(self.pages(kinds=["picture"]), [])

    def test_kinds_trim_a_mixed_passage(self):
        [only] = Scope.from_dict({"kinds": ["table"]}).apply([MIXED], CATALOG)
        self.assertEqual(only["text"], "[Table rows]\nUnit: Vor")
        self.assertEqual(only["lines"], [3, 5])
        [two] = Scope.from_dict({"kinds": ["notes", "text"]}).apply([MIXED], CATALOG)
        self.assertEqual(two["text"], "Slide words\n\n[Links and notes]\nspeaker notes: Say")
        self.assertEqual(two["kinds"], [[1, 2, "text"], [6, 7, "notes"]])
        self.assertIn("Unit: Vor", MIXED["text"])  # the stored passage is not altered

    def test_a_marker_alone_is_nothing(self):
        only = passage("a.pdf", 2, "Words\n[Table rows]", [[1, 1, "text"], [2, 2, "table"]])
        self.assertEqual(Scope(kinds=("table",)).apply([only], CATALOG), [])

    def test_unknown_kind_is_left_out_and_counted(self):
        old = dict(passage("a.pdf", 2), lines=None, kinds=[[None, None, "unknown"]])
        scope = Scope(kinds=("text",))
        self.assertEqual(scope.apply([old], CATALOG), [])
        self.assertEqual(scope.unknown_kind([old, MIXED]), (1, 0))
        self.assertEqual(Scope().apply([old], CATALOG), [old])

    def test_describe(self):
        scope = Scope.from_dict({"files": ["a.pdf"], "pages": {"from": 2, "to": 3}, "kinds": ["notes"],
                                 "sections": [{"file": "a.pdf", "id": "caching-2"}]})
        self.assertEqual(scope.describe(CATALOG),
                         "files: a.pdf; pages 2 to 3; sections: Caching (a.pdf); only speaker notes")


class Index(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        (data / "a-1").mkdir()
        passages = [passage("a.pdf", 1, "One"), passage("a.pdf", 2, "Two")]
        (data / "a-1" / "passages.json").write_text(json.dumps(passages), encoding="utf-8")
        self.embed = mock.Mock(side_effect=lambda texts: [[float(len(t))] for t in texts])
        for patch in (mock.patch.object(search, "DATA", data), mock.patch.object(search, "embed", self.embed)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_without_a_scope_the_index_is_unchanged(self):
        self.assertEqual(search.load_index(["a.pdf"]), search.load_index(["a.pdf"], None))
        self.assertEqual([p["text"] for p in search.load_index()[0]], ["One", "Two"])

    def test_only_passages_in_scope_are_embedded(self):
        passages, vectors = search.load_index(None, Scope(pages=(2, 2)))
        self.assertEqual(([p["text"] for p in passages], len(vectors)), (["Two"], 1))
        self.embed.assert_called_once_with(["search_document: Two"])

    def test_empty_scope_embeds_nothing(self):
        self.assertEqual(search.load_index(None, Scope(files=())), ([], []))
        self.embed.assert_not_called()


if __name__ == "__main__":
    unittest.main()
