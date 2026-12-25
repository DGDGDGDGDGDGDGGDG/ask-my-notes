"""Suggestions for words a transcript may have heard wrongly, on made-up text. No model."""
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import corrections  # noqa: E402
import misheard  # noqa: E402
import server  # noqa: E402
import subjects  # noqa: E402
import transcript  # noqa: E402
from test_find import Notes  # noqa: E402

SLIDES = ["Each table has rows and columns. A primary key identifies every row of a table.",
          "A foreign key points to the primary key of another table."]
SAID = ["Every table has many rows.", "The cable needs a primary key.", "Plug in the blue lead."]
CAPTIONS = "\n\n".join(f"{n + 1}\n00:00:{n * 10:02},000 --> 00:00:{n * 10 + 5:02},000\n{line}"
                       for n, line in enumerate(SAID)).encode()


def found(said, documents):
    return [(word, term) for _, word, term in misheard.suspects(said, documents)]


class Suspects(unittest.TestCase):
    def test_a_rare_word_like_a_common_term_in_its_company_is_suggested(self):
        self.assertEqual(found(SAID, SLIDES), [("cable", "table")])

    def test_nothing_is_suggested_without_the_company_or_when_the_documents_use_the_word(self):
        self.assertEqual(found(["The cable is under the desk."], SLIDES), [])
        self.assertEqual(found(SAID, [*SLIDES, "A cable has a primary key."]), [])

    def test_a_word_said_often_is_taken_as_meant(self):
        self.assertEqual(found(["The cable needs a primary key."] * 3, SLIDES), [])

    def test_a_word_said_twice_or_two_letters_from_the_term_is_left_alone(self):
        self.assertEqual(found(["The cable needs a primary key."] * 2, SLIDES), [])
        self.assertEqual(found(["The maple needs a primary key."], SLIDES), [])

    def test_the_word_beside_it_must_be_in_one_clause_with_the_term(self):
        documents = ["A table has rows. A primary index is fast.", "A table is wide. The table is new."]
        self.assertEqual(found(["The cable needs a primary key."], documents), [])

    def test_other_forms_of_a_term_are_not_suggested(self):
        documents = ["The process has memory. A process has a state.", "One process, one memory."]
        self.assertEqual(found(["The processor runs a process in memory."], documents), [])

    def test_a_plural_is_suggested_for_a_plural(self):
        said = ["The cables need a primary key."]
        self.assertEqual(found(said, SLIDES), [("cables", "tables")])

    def test_plural_forms(self):
        for one, many in (("cache", "caches"), ("batch", "batches"), ("query", "queries"),
                          ("index", "indexes"), ("series", "series"), ("movie", "movies"),
                          ("database", "databases")):
            self.assertEqual((misheard.singular(many), misheard.plural(one)), (one, many))

    def test_a_term_heard_as_two_words(self):
        documents = ["A firewall filters ports. The firewall blocks a port."]
        self.assertEqual(found(["A fire wall can block a port."], documents),
                         [("fire wall", "firewall")])


class InAPart(Notes):
    def setUp(self):
        super().setUp()
        for module in (server, subjects):
            patch = mock.patch.object(module, "DATA", self.data)
            patch.start()
            self.addCleanup(patch.stop)
        self.folder = self.data / "lecture"
        transcript._save("lecture.srt", self.folder, transcript.parts(transcript.cues(CAPTIONS)))
        slides = self.data / "slides"
        slides.mkdir()
        (slides / "passages.json").write_text(json.dumps(
            [{"source": "slides.pdf", "page": n, "text": text} for n, text in enumerate(SLIDES, 1)]),
            encoding="utf-8")

    def test_flagged_with_its_time_and_still_listed_once_corrected(self):
        self.assertIn("possibly misheard \u201ccable\u201d", corrections.reasons(self.folder)[1])
        with mock.patch.object(server, "folder_of", lambda name: self.folder):
            page = server.timed("lecture.srt", corrections.page(self.folder, 1))
        self.assertEqual([(i["word"], i["term"], i["start"]) for i in page["misheard"]],
                         [("cable", "table", 10)])
        self.assertEqual(corrections.waiting(self.folder), [1])
        corrections.save(self.folder, 1, "fixed", page["text"].replace("cable", "table"), page["text"])
        self.assertEqual(corrections.waiting(self.folder), [])
        self.assertEqual([p["status"] for p in corrections.overview(self.folder)], ["fixed"])

    def test_the_list_does_not_wait_for_the_check(self):
        held = threading.Event()
        self.addCleanup(held.set)
        real = misheard.suspects

        def slow(lines, documents):
            held.wait(10)
            return real(lines, documents)

        passages = json.loads((self.folder / "passages.json").read_text(encoding="utf-8"))
        held_notes = {"lecture.srt": (self.folder, passages)}
        with mock.patch.object(misheard, "suspects", slow), \
                mock.patch.object(server, "notes", lambda: held_notes):
            note = server.list_notes()[0]
            self.assertEqual((note["checking_words"], note["to_check"]), (True, []))
            held.set()
            until = time.monotonic() + 10
            while server.word_checks and time.monotonic() < until:
                time.sleep(0.01)
            note = server.list_notes()[0]
        self.assertEqual((note["checking_words"], note["to_check"]), (False, [1]))

    def test_the_check_does_not_save_while_a_folder_is_removed(self):
        with misheard.saving:
            check = threading.Thread(target=misheard.find, args=(self.folder,))
            check.start()
            check.join(0.5)
            self.assertTrue(check.is_alive())
            self.assertFalse((self.folder / misheard.SAVED).exists())
        check.join(10)
        self.assertTrue((self.folder / misheard.SAVED).exists())

    def test_kept_between_starts_until_a_file_it_rests_on_changes(self):
        first = misheard.find(self.folder)
        misheard._found.clear()  # as after closing the app
        with mock.patch.object(misheard, "suspects", side_effect=AssertionError("judged again")):
            self.assertEqual(misheard.ready(self.folder), first)
            self.assertEqual(misheard.find(self.folder), first)
        (self.data / "slides" / "passages.json").write_text(json.dumps(
            [{"source": "slides.pdf", "page": 1, "text": "Nothing alike."}]), encoding="utf-8")
        self.assertIsNone(misheard.ready(self.folder))
        self.assertEqual(misheard.find(self.folder), {})

    def test_a_damaged_saved_check_is_worked_out_again(self):
        first = misheard.find(self.folder)
        misheard._found.clear()
        (self.folder / misheard.SAVED).write_text("{", encoding="utf-8")
        self.assertIsNone(misheard.ready(self.folder))
        self.assertEqual(misheard.find(self.folder), first)

    def test_the_transcript_is_not_changed_by_looking(self):
        before = (self.folder / "passages.json").read_bytes()
        corrections.reasons(self.folder)
        self.assertEqual((self.folder / "passages.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
