"""Pages to check and the student's corrections, on made-up notes. No model."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import corrections  # noqa: E402
import find  # noqa: E402
import ingest  # noqa: E402
import pictures  # noqa: E402
import scope  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
from test_find import Notes  # noqa: E402

WRONG = "The 1argest organe1le is the nucleus."
RIGHT = "The largest organelle is the nucleus."


class Made(Notes):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(search, "DATA", self.data),
                      mock.patch.object(server, "DATA", self.data),
                      mock.patch.object(pictures, "MODEL", "first"),
                      mock.patch.object(pictures, "SECOND", "second"),
                      mock.patch.object(corrections, "page_total", lambda folder, passages: 3)):
            patch.start()
            self.addCleanup(patch.stop)
        self.folder = self.add("a.pdf", "Cells\nMembranes hold them.", WRONG)

    def passages(self):
        return json.loads((self.folder / "passages.json").read_text(encoding="utf-8"))

    def save(self, page, text, status="fixed", seen=None):
        if seen is None:
            seen = corrections.page(self.folder, page)["text"]
        corrections.save(self.folder, page, status, text, seen)


class Correcting(Made):
    def test_find_uses_the_corrected_text_and_undo_restores_the_reading(self):
        before = self.passages()
        self.save(2, RIGHT)
        self.assertEqual(self.pages("largest organelle")[0], [2])
        self.assertEqual(self.pages("1argest")[0], [])
        hit, = find.search("largest")["exact"]
        self.assertTrue(hit["corrected"])
        self.assertTrue(find.context("a.pdf", 2)["corrected"])
        self.assertFalse(find.context("a.pdf", 1)["corrected"])
        self.assertEqual(corrections.fixed(self.folder), [2])
        corrections.undo(self.folder, 2)
        self.assertEqual(self.passages(), before)
        self.assertEqual(corrections.load(self.folder), {})
        self.assertEqual(self.pages("1argest")[0], [2])

    def test_a_second_correction_keeps_the_first_reading_for_undo(self):
        before = self.passages()
        self.save(2, "one two")
        self.save(2, RIGHT)
        corrections.undo(self.folder, 2)
        self.assertEqual(self.passages(), before)

    def test_typing_the_reading_back_is_an_undo(self):
        before = self.passages()
        self.save(2, RIGHT)
        self.save(2, WRONG)
        self.assertEqual(self.passages(), before)
        self.assertEqual(corrections.fixed(self.folder), [])

    def test_looks_right_changes_no_text(self):
        before = self.passages()
        self.save(2, WRONG, status="ok")
        self.assertEqual(self.passages(), before)
        self.assertEqual(corrections.page(self.folder, 2)["status"], "ok")

    def test_an_edit_from_an_older_copy_is_refused(self):
        self.save(2, RIGHT)
        with self.assertRaises(corrections.Conflict):
            self.save(2, "something else", seen=WRONG)
        self.assertEqual(self.passages()[1]["text"], RIGHT)

    def test_an_unchanged_line_keeps_its_kind(self):
        kinds = [[1, 1, "text"], [2, 2, "table"]]
        self.add("a.pdf", "Cells", "Unit: Vor\nLoad: 4O kg")
        passages = self.passages()
        passages[1]["kinds"] = kinds
        (self.folder / "passages.json").write_text(json.dumps(passages), encoding="utf-8")
        self.save(2, "Unit: Vor\nLoad: 40 kg")
        self.assertEqual(self.passages()[1]["kinds"], [[1, 1, "text"], [2, 2, "unknown"]])

    def test_a_page_with_nothing_read_can_be_typed_in(self):
        (self.folder / "report.json").write_text(json.dumps(
            {"pages": [{"page": 3, "reasons": ["image"]}]}), encoding="utf-8")
        self.save(3, "Words from a scan")
        added = self.passages()[-1]
        self.assertEqual((added["source"], added["page"], added["needs_check"], added["corrected"]),
                         ("a.pdf", 3, True, True))
        corrections.undo(self.folder, 3)
        self.assertEqual([p["page"] for p in self.passages()], [1, 2])

    def test_a_file_cannot_be_left_with_no_text(self):
        folder = self.folder = self.add("b.pdf", "Only page")
        with self.assertRaisesRegex(ValueError, "no text at all"):
            corrections.save(folder, 1, "fixed", "  ", "Only page")
        self.assertEqual(self.passages()[0]["text"], "Only page")

    def failing(self, name):
        real = corrections._write

        def write(path, value):
            if path.name == name:
                raise OSError("disk full")
            real(path, value)
        return mock.patch.object(corrections, "_write", write)

    def test_a_half_failed_save_is_not_shown_as_corrected(self):
        with self.failing("passages.json"), self.assertRaises(OSError):
            self.save(2, RIGHT)
        self.assertEqual(corrections.fixed(self.folder), [])
        self.assertIsNone(corrections.page(self.folder, 2)["status"])
        self.save(2, WRONG, status="ok")  # the failed text is dropped
        self.assertEqual(corrections.load(self.folder)[2]["status"], "ok")
        self.assertNotIn("text", corrections.load(self.folder)[2])

    def test_a_save_that_works_after_a_failed_one_can_be_undone(self):
        before = self.passages()
        with self.failing("passages.json"), self.assertRaises(OSError):
            self.save(2, RIGHT)
        self.save(2, RIGHT)
        self.assertEqual(corrections.fixed(self.folder), [2])
        corrections.undo(self.folder, 2)
        self.assertEqual(self.passages(), before)

    def test_a_half_failed_undo_is_not_shown_as_corrected(self):
        self.save(2, RIGHT)
        with self.failing("corrections.json"), self.assertRaises(OSError):
            corrections.undo(self.folder, 2)
        self.assertEqual(corrections.fixed(self.folder), [])

    def test_an_emptied_page_still_says_it_was_corrected(self):
        self.save(1, "")
        self.assertEqual(corrections.fixed(self.folder), [1])
        self.assertTrue(find.context("a.pdf", 1)["corrected"])

    def test_a_damaged_record_is_not_overwritten(self):
        (self.folder / "corrections.json").write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "damaged"):
            corrections.save(self.folder, 2, "fixed", RIGHT, WRONG)
        self.assertEqual((self.folder / "corrections.json").read_text(encoding="utf-8"), "{")

    def test_a_fresh_reading_of_the_same_file_keeps_the_correction(self):
        fresh = self.passages()
        self.save(2, RIGHT)
        read_again = corrections.apply(self.folder, fresh)
        self.assertEqual([p["text"] for p in read_again], [fresh[0]["text"], RIGHT])
        (self.folder / "passages.json").write_text(json.dumps(read_again), encoding="utf-8")
        corrections.undo(self.folder, 2)
        self.assertEqual(self.passages(), fresh)

    def test_adding_the_file_again_puts_the_correction_back(self):
        out = self.folder
        records = [{"page": 1, "text": WRONG, "tables": [], "notes": []}]
        (out / "extracted.md").write_text("x", encoding="utf-8")
        (out / "report.json").write_text(json.dumps({"pages": [{"page": 1, "reasons": []}]}),
                                         encoding="utf-8")
        source = self.data / "made.pdf"
        source.write_bytes(b"x")

        def read():
            with mock.patch.object(ingest, "convert", lambda pdf: out), \
                 mock.patch.object(ingest, "structured_pages", lambda folder: records), \
                 mock.patch.object(ingest, "read_pictures", lambda *args: {}), \
                 mock.patch.object(ingest.pdfdoc, "problem", lambda path: None), \
                 mock.patch.object(ingest.pdfdoc, "page_lines", lambda path: [[]]), \
                 mock.patch.object(ingest.pdfdoc, "bookmarks", lambda path: []), \
                 mock.patch.object(ingest.shutil, "copyfile", lambda *args: None), \
                 mock.patch("builtins.print"):
                return ingest.ingest(source)

        read()
        self.save(1, RIGHT)
        again, = read()
        self.assertEqual((again["text"], again["corrected"]), (RIGHT, True))


class PagesToCheck(Made):
    def read(self, page_text, first, second=None, reasons=("image",)):
        (self.folder / "pages.json").write_text(json.dumps(
            [{"page": 2, "text": page_text, "tables": [], "notes": []}]), encoding="utf-8")
        (self.folder / "report.json").write_text(json.dumps(
            {"pages": [{"page": 2, "reasons": list(reasons)}]}), encoding="utf-8")
        for model, text in (("first", first), ("second", second)):
            cache = {} if text is None else {"2": text}
            (self.folder / f"pictures-{model}.json").write_text(json.dumps(cache), encoding="utf-8")
        return corrections.reasons(self.folder).get(2)

    def test_only_left_out_or_unread_picture_text_is_a_reason(self):
        label = "Mitochondria release energy here"
        self.assertIn("left out", self.read("Cells", f"Cells\n{label}", "Cells"))
        self.assertIn("left out", self.read("Cells", f"Cells\n{label}"))  # no second reading
        self.assertIsNone(self.read("Cells", f"Cells\n{label}", f"Cells\n{label}"))  # agreed
        # A table or picture page whose words the PDF text holds is not flagged.
        self.assertIsNone(self.read("Unit Load Vor", "| Unit | Load |\n|---|---|\n| Vor |  |",
                                    reasons=("table",)))
        self.assertIn("could not be read", self.read("Cells", None))
        self.assertIsNone(self.read("Cells", None, reasons=()))  # no picture to read
        long = " ".join(f"word{n}" for n in range(30))
        self.assertIn("Much", self.read("Cells", long, "Cells"))

    def test_a_dropped_arrow_or_an_empty_reading_is_a_reason(self):
        self.assertIn("arrow", self.read("Order Ship", "Order -> Ship", "Order -> Ship"))
        self.assertIn("arrow", self.read("Order Ship", "```mermaid\nA[Order] --> B[Ship]\n```"))
        self.assertIsNone(self.read("Order -> Ship", "Order -> Ship"))  # the text holds it
        self.assertIsNone(self.read("Order - Ship", "<!-- Order Ship -->\nOrder - Ship"))
        self.assertIn("could not be read", self.read("Cells", ""))
        self.assertIn("could not be read", self.read("Cells", "```\n```"))

    def test_nothing_is_flagged_when_pictures_are_switched_off(self):
        with mock.patch.object(pictures, "MODEL", "off"):
            self.assertIsNone(self.read("Cells", None))

    def test_a_checked_page_is_no_longer_waiting_but_stays_listed(self):
        self.read("Cells", "Hidden words in a picture")
        self.assertEqual(corrections.waiting(self.folder), [2])
        self.save(2, WRONG, status="ok")
        self.assertEqual(corrections.waiting(self.folder), [])
        self.assertEqual([(p["page"], p["status"]) for p in corrections.overview(self.folder)],
                         [(2, "ok")])


class Served(Made):
    def put(self, text, status="fixed", source="a.pdf", seen=WRONG):
        return server.change_checks(json.dumps(
            {"source": source, "page": 2, "status": status, "text": text, "seen": seen}))

    def test_a_page_is_corrected_and_undone(self):
        self.assertEqual(self.put(RIGHT)["text"], RIGHT)
        undone = server.checks("DELETE", {"source": "a.pdf", "page": "2"})
        self.assertEqual((undone["text"], undone["status"]), (WRONG, None))

    def test_only_added_files_and_well_formed_requests(self):
        for call in (lambda: self.put(RIGHT, source="../a.pdf"),
                     lambda: server.change_checks(b"[1]"),
                     lambda: self.put(RIGHT, status="maybe"),
                     lambda: server.checks("GET", {"source": "a.pdf", "page": "9"})):
            with self.assertRaises(ValueError):
                call()

    def ask(self, status, page):
        results = [(1.0, p) for p in self.passages()]
        reply = {"status": status, "text": "x", "page": page, "source": page and "a.pdf", "quote": None}
        with mock.patch.object(server, "use_ollama"), \
             mock.patch.object(server, "load_index", return_value=([], [])), \
             mock.patch.object(server, "search", return_value=results), \
             mock.patch.object(server, "generate", return_value=reply), \
             mock.patch.object(server, "HISTORY", self.data / "history.json"):
            return server.ask("q", ["a.pdf"]).get("corrected")

    def test_answers_resting_on_a_correction_say_so(self):
        self.assertIsNone(self.ask("supported", 2))
        self.put(RIGHT)
        self.assertEqual(self.ask("supported", 2), "cited")
        self.assertIsNone(self.ask("supported", 1))
        self.assertEqual(self.ask("unverified", None), "searched")
        self.assertIsNone(self.ask("not found", None))

    def test_an_answer_using_another_corrected_page_says_so(self):
        cited = {"source": "a.pdf", "page": 1, "text": "Jobs are retried after a failure."}
        other = {"source": "a.pdf", "page": 2, "text": "Retry limit: 5", "corrected": True}

        def used(text, question="How often are jobs retried?", status="supported"):
            return server.correction_used(
                {"status": status, "text": text, "source": "a.pdf", "page": 1},
                question, [(1, cited), (1, other)])

        self.assertEqual(used("Jobs are retried 5 times."), "used")
        self.assertIsNone(used("Jobs are retried after a failure."))
        self.assertEqual(used("Yes.", "Is the retry limit 5?"), "used")
        # An uncorrected page holds the same number: the answer may not rest on the correction.
        third = {"source": "a.pdf", "page": 3, "text": "Each worker retries 5 times."}
        self.assertIsNone(server.correction_used(
            {"status": "supported", "text": "Jobs are retried 5 times.", "source": "a.pdf", "page": 1},
            "How often are jobs retried?", [(1, cited), (1, other), (1, third)]))
        self.assertEqual(used("x", status="unverified"), "searched")
        self.assertIsNone(used("x", status="not found"))

    def test_removing_the_source_deletes_its_corrections(self):
        self.put(RIGHT)
        server.remove_notes("a.pdf")
        self.assertFalse(self.folder.exists())


if __name__ == "__main__":
    unittest.main()
