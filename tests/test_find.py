"""Find in notes on made-up passages. No converter, no model."""
import json
import random
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import find  # noqa: E402
import server  # noqa: E402
from scope import Scope  # noqa: E402


class Notes(unittest.TestCase):
    """Made-up saved notes in a folder of their own."""

    def setUp(self):
        # A word check started by listing the sources may still be writing here at the end.
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        for patch in (mock.patch.object(find, "DATA", self.data),
                      mock.patch.dict(find._cache, clear=True),
                      mock.patch("urllib.request.urlopen",
                                 side_effect=AssertionError("Find must not call a model"))):
            patch.start()
            self.addCleanup(patch.stop)

    def add(self, name, *pages, folder=None, **extra):
        """One passage per text; a (page, text) pair sets the page."""
        passages = []
        for n, item in enumerate(pages, 1):
            page, text = item if isinstance(item, tuple) else (n, item)
            count = text.count("\n") + 1
            passages.append({"source": name, "page": page, "needs_check": False, "text": text,
                             "title": None, "section": None, "lines": [1, count],
                             "kinds": [[1, count, "text"]], **extra})
        out = self.data / (folder or Path(name).stem)
        out.mkdir(exist_ok=True)
        (out / "passages.json").write_text(json.dumps(passages), encoding="utf-8")
        return out

    def pages(self, query, **options):
        reply = find.search(query, **options)
        return [h["page"] for h in reply["exact"]], [h["page"] for h in reply["endings"]]

class Find(Notes):
    def test_exact_word_only_ignoring_case(self):
        self.add("a.pdf", "Gherkin syntax", "Gherkins in a jar", "We write GHERKIN.", "Ghe rkin")
        self.assertEqual(self.pages("gherkin"), ([1, 3], [2]))

    def test_both_words(self):
        self.add("a.pdf", "story points", "story only", "points only", "Points for a story")
        self.assertEqual(self.pages("story points")[0], [1, 4])

    def test_phrase_in_order_across_a_line_break(self):
        self.add("a.pdf", "acceptance\ncriteria", "criteria for acceptance", "Acceptance, criteria",
                 "acceptance test criteria", "acceptance criterias")
        self.assertEqual(self.pages('"acceptance criteria"'), ([1, 3], []))
        self.assertEqual(self.pages("\u201cacceptance criteria\u201d"), ([1, 3], []))

    def test_joined_word_stays_together(self):
        self.add("a.pdf", "Version 3.5 is out", "3 of 5", "a user-story map", "a story for the user")
        self.assertEqual(self.pages("3.5")[0], [1])
        self.assertEqual(self.pages("user-story")[0], [3])

    def test_no_match(self):
        self.add("a.pdf", "words")
        reply = find.search("kanban")
        self.assertEqual((reply["exact_total"], reply["endings_total"], reply["scope_empty"]),
                         (0, 0, False))

    def test_other_endings_listed_apart(self):
        self.add("a.pdf", "one requirement", "two requirements", "it stopped", "we stop",
                 "caching data", "a cache", "stories", "a story")
        self.assertEqual(self.pages("requirement"), ([1], [2]))
        self.assertEqual(self.pages("stop"), ([4], [3]))
        self.assertEqual(self.pages("cache"), ([6], [5]))
        self.assertEqual(self.pages("story"), ([8], [7]))
        self.assertEqual(self.pages('"requirement"'), ([1], []))
        self.add("b.pdf", "a thing", "using it")
        self.assertEqual(self.pages("the", scope=Scope(files=("b.pdf",))), ([], []))
        self.assertEqual(self.pages("use", scope=Scope(files=("b.pdf",))), ([], [2]))

    def test_empty_or_punctuation_only_query(self):
        self.add("a.pdf", "words ... !")
        for query in ("", "   ", "?!", '""'):
            reply = find.search(query)
            self.assertEqual((reply["exact"], reply["endings"], reply["warnings"]), ([], [], []))

    def test_common_word_is_searched(self):
        self.add("a.pdf", "the end", "no article")
        self.assertEqual(self.pages("the")[0], [1])

    def test_cjk(self):
        self.add("a.pdf", "需求分析很重要", "需求。分析", "需求分\n析", "用FIFO队列", "한국어를 배운다")
        self.assertEqual(self.pages("求分析")[0], [1, 3])
        self.assertEqual(self.pages("队列")[0], [4])
        self.assertEqual(self.pages("fifo")[0], [4])
        self.assertEqual(self.pages("FIFO队列")[0], [4])
        self.assertEqual(self.pages("한국")[0], [5])

    def test_accents_and_full_width(self):
        self.add("a.pdf", "cafe\u0301 menu", "ＦＩＦＯ queue", "naïve")
        self.assertEqual(self.pages("café")[0], [1])
        self.assertEqual(self.pages("fifo")[0], [2])
        self.assertEqual(self.pages("na")[0], [])

    def test_order_by_file_page_and_position_with_counts(self):
        self.add("b.pdf", (2, "term second"), (1, "term first"))
        self.add("A.pdf", (3, "term"), (3, "term again"))
        reply = find.search("term")
        self.assertEqual([(h["source"], h["page"], h["snippet"]) for h in reply["exact"]],
                         [("A.pdf", 3, "term"), ("A.pdf", 3, "term again"),
                          ("b.pdf", 1, "term first"), ("b.pdf", 2, "term second")])
        self.assertEqual(reply["exact_total"], 4)

    def test_only_chosen_files(self):
        self.add("a.pdf", "term")
        self.add("b.pdf", "term")
        self.assertEqual([h["source"] for h in find.search("term", Scope(files=("b.pdf",)))["exact"]], ["b.pdf"])
        self.assertTrue(find.search("term", Scope(files=()))["scope_empty"])
        self.assertIn("gone.pdf", find.search("term", Scope(files=("gone.pdf",)))["warnings"][0])

    def test_limit_keeps_true_totals(self):
        self.add("a.pdf", *["term"] * 120, *["terms"] * 3)
        first, last = find.search("term"), find.search("term", offset=100)
        self.assertEqual((len(first["exact"]), first["exact_total"], first["endings_total"]), (50, 120, 3))
        self.assertEqual([h["page"] for h in last["exact"]], list(range(101, 121)))

    def test_snippet_marks_the_words(self):
        text = "filler words here " * 40 + "the Gherkin line " + "more filler " * 30
        self.add("a.pdf", text)
        [found] = find.search("gherkin")["exact"]
        self.assertLess(len(found["snippet"]), find.SNIPPET + 10)
        self.assertEqual([found["snippet"][a:b] for a, b in found["matches"]], ["Gherkin"])

    def test_details_of_a_result(self):
        out = self.add("a.pdf", "heading\nA | b row", section="queues-1", title="Queues",
                       kinds=[[1, 1, "text"], [2, 2, "table"]])
        (out / "sections.json").write_text(json.dumps(
            {"method": "bookmarks", "sections": [{"id": "queues-1", "name": "Queues",
                                                  "first_page": 1, "last_page": 1}]}), encoding="utf-8")
        [found] = find.search("row")["exact"]
        self.assertEqual({k: found[k] for k in ("title", "section_name", "lines", "kind")},
                         {"title": "Queues", "section_name": "Queues", "lines": [1, 2], "kind": "table"})

    def test_notes_without_details_are_still_found(self):
        self.add("a.pdf", "old words", lines=None, kinds=[[None, None, "unknown"]])
        [found] = find.search("old")["exact"]
        self.assertEqual((found["lines"], found["kind"], found["section_name"]), (None, None, None))

    def test_hard_pages_warn_even_without_text(self):
        out = self.add("a.pdf", "clear words")
        self.assertEqual(find.search("absent")["warnings"], [])
        (out / "report.json").write_text(json.dumps(
            {"pages": [{"page": 2, "reasons": ["image"]}]}), encoding="utf-8")
        self.assertEqual(find.search("absent")["warnings"], [find.HARD_WARNING])

    def test_replaced_and_removed_files(self):
        out = self.add("a.pdf", "old words")
        self.assertEqual(self.pages("old")[0], [1])
        self.add("a.pdf", "new and longer words")
        self.assertEqual((self.pages("old")[0], self.pages("new")[0]), ([], [1]))
        (out / "passages.json").unlink()
        self.assertEqual(self.pages("new")[0], [])

    def test_damaged_files_do_not_stop_the_search(self):
        bad = self.add("bad.pdf", "term")
        (bad / "passages.json").write_text("[{", encoding="utf-8")
        out = self.add("a.pdf", "term")
        (out / "sections.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.pages("term")[0], [1])

    def test_context(self):
        out = self.add("a.pdf", (1, "one"), (2, "two"), (2, "more"), (3, "three"))
        (out / "sections.json").write_text(json.dumps(
            {"method": "bookmarks", "sections": [{"id": "s-2", "name": "S", "first_page": 2,
                                                  "last_page": 3}]}), encoding="utf-8")
        page = find.context("a.pdf", 2)
        self.assertEqual((page["text"], page["pages"], page["section_pages"]), ("two\nmore", 3, [2, 3]))
        self.assertEqual(find.context("a.pdf", 1)["section"], None)
        for bad in (("a.pdf", 4), ("a.pdf", 0), ("a.pdf", 1, "gone"), ("b.pdf", 1)):
            with self.assertRaises(ValueError):
                find.context(*bad)

    def test_thousand_pages_in_under_a_second(self):
        choose = random.Random(1)
        vocabulary = [f"word{n}" for n in range(3000)] + ["the", "naïve", "café"]
        texts = [" ".join(choose.choices(vocabulary, k=130)) + " the" for _ in range(1000)]
        self.add("big.pdf", *texts)
        for query in ("the", '"the word1"', "word7 word8"):
            start = time.perf_counter()  # the first one also builds the index
            find.search(query)
            self.assertLess(time.perf_counter() - start, 1, query)

    def test_punctuation_typed_in_a_term_must_be_there(self):
        self.add("a.pdf", "version 3.5", "pages 3, 5", "3 | 5", "items 3 5", "3\uff0e5")
        self.assertEqual(self.pages("3.5")[0], [1, 5])
        self.add("a.pdf", "a user\u2011story", "a user story", "user, story", "don\u2019t")
        self.assertEqual(self.pages("user-story")[0], [1])
        self.assertEqual(self.pages("don't")[0], [4])

    def test_symbols_that_make_another_word(self):
        self.add("a.pdf", "C++ and Java", "vitamin C", "written in C#.", "the .NET runtime", "net profit",
                 "x+y")
        self.assertEqual(self.pages("C++")[0], [1])
        self.assertEqual(self.pages("c#")[0], [3])
        self.assertEqual(self.pages("C")[0], [2])
        self.assertEqual(self.pages(".net")[0], [4])
        self.assertEqual(self.pages("net")[0], [4, 5])
        self.assertEqual(self.pages("x")[0], [6])
        self.assertEqual(self.pages("java.")[0], [1])  # a full stop behind a word is not part of it

    def test_symbols_before_a_version_number(self):
        self.add("a.pdf", "C++11 added auto", "C#7 added tuples", "plain C", "C+1 more")
        self.assertEqual(self.pages("C++")[0], [1])
        self.assertEqual(self.pages("C#")[0], [2])
        self.assertEqual(self.pages("C")[0], [3, 4])

    def test_word_hyphenated_across_a_line_break(self):
        self.add("a.pdf", "the require-\nments list", "require - ments", "pages 3-\n5", "soft\u00adware",
                 "a well-\nknown fact", "two require-\nment")
        self.assertEqual(self.pages("requirements"), ([1], [6]))
        self.assertEqual(self.pages("requirement"), ([6], [1]))
        self.assertEqual(self.pages('"the requirements list"')[0], [1])
        self.assertEqual(self.pages("software")[0], [4])
        self.assertEqual(self.pages("well-known")[0], [5])
        self.assertEqual(self.pages("35")[0], [])
        [found] = find.search("requirements")["exact"]
        [[a, b]] = found["matches"]
        self.assertEqual(found["snippet"][a:b], "require-\nments")

    def test_sections_record_of_the_wrong_shape(self):
        out = self.add("a.pdf", "term", section="s-1")
        for saved in ({}, None, [], 3, {"method": "x"}, {"method": "x", "sections": None},
                      {"method": "x", "sections": [None]}, {"method": "x", "sections": [{"id": "s-1"}]}):
            (out / "sections.json").write_text(json.dumps(saved), encoding="utf-8")
            self.assertEqual(self.pages("term")[0], [1], saved)
            self.assertIsNone(find.context("a.pdf", 1)["section"])

    def test_repeated_terms_are_looked_for_once(self):
        self.assertEqual(len(find.parse("the The THE " * 100)), 1)
        self.add("big.pdf", *["the " * 130] * 1000)
        start = time.perf_counter()
        self.assertEqual(find.search("the " * 250)["exact_total"], 1000)
        self.assertLess(time.perf_counter() - start, 2)

    def test_server_refuses_badly_formed_requests(self):
        for path, body in (("/api/find", "[]"), ("/api/find", "{"), ("/api/find", "[" * 100000),
                           ("/api/quiz", "{}"), ("/api/quiz", '{"sources": [1]}'),
                           ("/api/quiz", '{"sources": [], "asked": [[1]]}'),
                           ("/api/quiz", '{"sources": [], "asked": [["a", 1e999]]}'),
                           ("/api/ask", '{"question": 3, "sources": []}'),
                           ("/api/ask", '{"question": "q", "sources": "a"}'),
                           ("/api/ask", '{"question": "q", "sources": [], "history": [1]}')):
            with self.assertRaises(ValueError, msg=body[:80]):
                server.read_request(path, body)
        for request in ({"query": 3}, {"scope": 3}, {"scope": {"files": [[1]]}}, {"scope": {"files": "a"}},
                        {"scope": {"sections": [{"file": [], "id": 1}]}}, {"scope": {"kinds": [{}]}},
                        {"scope": {"pages": [1, 2]}}, {"offset": "1"}):
            with self.assertRaises(ValueError, msg=request):
                server.find_in_notes(request)


class FindInScope(Notes):
    """Filtering scenarios."""

    def setUp(self):
        super().setUp()
        patch = mock.patch("pdfdoc.page_count", return_value=12)
        patch.start()
        self.addCleanup(patch.stop)
        a = self.add("a.pdf", *[f"term on page {n}" for n in range(1, 13)])
        sections = [{"id": "one-3", "name": "One", "first_page": 3, "last_page": 4},
                    {"id": "two-5", "name": "Two", "first_page": 5, "last_page": 9},
                    {"id": "three-10", "name": "Three", "first_page": 10, "last_page": 12}]
        (a / "sections.json").write_text(json.dumps({"method": "bookmarks", "sections": sections}),
                                         encoding="utf-8")
        self.add("b.pdf", "term in prose\nRow | term\nspeaker notes: say term",
                 kinds=[[1, 1, "text"], [2, 2, "table"], [3, 3, "notes"]])
        self.add("c.pdf", "term from old notes", lines=None, kinds=[[None, None, "unknown"]])

    def found(self, **data):
        reply = find.search("term", Scope.from_dict(data))
        return [(h["source"][0], h["page"]) for h in reply["exact"]], reply

    def test_one_file(self):
        hits, reply = self.found(files=["b.pdf"])
        self.assertEqual(hits, [("b", 1)])
        self.assertEqual(reply["scope_text"], "files: b.pdf")

    def test_every_file_is_not_a_filter(self):
        self.assertEqual(self.found(files=["a.pdf", "b.pdf", "c.pdf"])[1]["scope_text"], "")

    def test_page_range(self):
        hits, _ = self.found(files=["a.pdf"], pages={"from": 4, "to": 9})
        self.assertEqual(hits, [("a", n) for n in range(4, 10)])

    def test_two_sections_and_the_pages_before_the_first(self):
        chosen = [{"file": "a.pdf", "id": "one-3"}, {"file": "a.pdf", "id": "three-10"}]
        hits, _ = self.found(files=["a.pdf"], sections=chosen)
        self.assertEqual(hits, [("a", n) for n in (3, 4, 10, 11, 12)])
        hits, _ = self.found(files=["a.pdf"], sections=[{"file": "a.pdf", "id": None}])
        self.assertEqual(hits, [("a", 1), ("a", 2)])

    def test_only_table_content(self):
        hits, reply = self.found(kinds=["table"])
        self.assertEqual(hits, [("b", 1)])
        [hit] = reply["exact"]
        self.assertEqual((hit["snippet"], hit["lines"], hit["kind"], hit["matches"]),
                         ("Row | term", [2, 2], "table", [[6, 10]]))
        self.assertIn("left out by the kind filter: 1.", " ".join(reply["warnings"]))
        self.assertEqual(find.search("prose", Scope(kinds=("table",)))["exact_total"], 0)
        self.assertEqual(find.search('"prose row"', Scope(kinds=("text", "table")))["exact_total"], 1)
        self.assertEqual(find.search('"term speaker"', Scope(kinds=("text", "notes")))["exact_total"], 0)

    def test_filters_combine(self):
        hits, _ = self.found(files=["a.pdf"], pages={"from": 4, "to": 11},
                             sections=[{"file": "a.pdf", "id": "one-3"}], kinds=["text"])
        self.assertEqual(hits, [("a", 4)])

    def test_empty_scopes_say_nothing_in_scope(self):
        for data in ({"files": ["a.pdf"], "kinds": ["table"]}, {"files": ["c.pdf"], "kinds": ["text"]},
                     {"pages": {"from": 1, "to": 2}, "sections": [{"file": "a.pdf", "id": "two-5"}],
                      "files": ["a.pdf"]}):
            hits, reply = self.found(**data)
            self.assertEqual((hits, reply["scope_empty"]), ([], True), data)
            self.assertNotIn("Not found", json.dumps(reply))

    def test_hard_page_warning_follows_the_scope(self):
        (self.data / "a" / "report.json").write_text(json.dumps(
            {"pages": [{"page": 11, "reasons": ["image"]}]}), encoding="utf-8")
        for pages, warned in (((1, 2), False), ((10, 12), True)):
            reply = find.search("absent", Scope(files=("a.pdf",), pages=pages))
            self.assertEqual(find.HARD_WARNING in reply["warnings"], warned, pages)

    def test_unknown_kind_notice(self):
        self.add("d.pdf", "term unmatched\nterm in prose", "term only unmatched",
                 kinds=[[1, 1, "unknown"], [2, 2, "text"]])
        passages = json.loads((self.data / "d" / "passages.json").read_text(encoding="utf-8"))
        passages[1].update(lines=[1, 1], kinds=[[1, 1, "unknown"]])
        (self.data / "d" / "passages.json").write_text(json.dumps(passages), encoding="utf-8")
        hits, reply = self.found(files=["d.pdf"], kinds=["text"])
        self.assertEqual(hits, [("d", 1)])
        self.assertEqual(reply["warnings"], ["Passages holding lines of unknown kind: 2. The kind "
                                             "filter did not search those lines."])
        warnings = " ".join(self.found(files=["c.pdf"], kinds=["text"])[1]["warnings"])
        self.assertIn("left out by the kind filter: 1. Add the file again", warnings)

    def test_one_damaged_original_does_not_stop_filtered_searches(self):
        (self.data / "c" / "source.pdf").write_bytes(b"not a PDF")
        with mock.patch("pdfdoc.page_count", side_effect=RuntimeError("damaged")):
            for data in ({"files": ["b.pdf"], "kinds": ["table"]}, {"pages": {"from": 1, "to": 3}}):
                self.assertTrue(self.found(**data)[0], data)

    def test_listed_last_page_is_the_files_own(self):
        d = self.add("d.pdf", "only the first page has text")
        (d / "source.pdf").write_bytes(b"%PDF")
        (d / "report.json").write_text(json.dumps({"pages": [{"page": 12, "reasons": ["image"]}]}),
                                       encoding="utf-8")
        with mock.patch("search.DATA", self.data):
            listed = {note["name"]: note for note in server.list_notes()}
        self.assertEqual((listed["d.pdf"]["pages"], listed["d.pdf"]["last_page"]), (1, 12))
        reply = find.search("absent", Scope(files=("d.pdf",), pages=(2, listed["d.pdf"]["last_page"])))
        self.assertIn(find.HARD_WARNING, reply["warnings"])

    def test_listing_of_notes(self):
        with mock.patch.object(server, "notes", lambda: __import__("search").notes()), \
                mock.patch("search.DATA", self.data):
            a, b, c = server.list_notes()
        self.assertEqual((len(a["sections"]), a["outside"], a["last_page"], a["has_details"]),
                         (3, [1, 2], 12, True))
        self.assertEqual((b["sections"], b["outside"]), (None, []))
        self.assertTrue(c["has_details"])  # backfilled, as unknown


if __name__ == "__main__":
    unittest.main()
