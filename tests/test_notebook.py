"""Notes saved from answers: kept apart from the sources, and an edited one loses its label."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import find  # noqa: E402
import notebook  # noqa: E402
import server  # noqa: E402
from test_find import Notes  # noqa: E402

NOTE = {"title": "What is FIFO?", "text": "The oldest item leaves first.", "label": "supported",
        "cites": [{"source": "a.pdf", "page": 2, "quote": "FIFO removes the oldest item."}]}


def change(method, parts=(), request=None, body=None):
    return server.change_notebook(method, list(parts),
                                  json.dumps(request).encode() if body is None else body)


def edit(wanted, title, text, version=0, editor="one", seq=1):
    return change("PUT", [wanted], {"title": title, "text": text, "version": version,
                                    "editor": editor, "seq": seq})


class Notebook(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        patched = mock.patch.object(notebook, "DATA", self.data)
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_note_keeps_its_question_answer_label_and_citation(self):
        (note,) = change("POST", request=NOTE)
        self.assertEqual(note, dict(NOTE, id=note["id"], edited=False))
        self.assertEqual(notebook.load(), [note])

    def test_an_edit_drops_the_label_and_keeps_the_citation(self):
        (note,) = change("POST", request=NOTE)
        for title, text in ((NOTE["title"], "The newest item leaves first."),
                            ("What is LIFO?", NOTE["text"])):
            change("POST", request=NOTE)
            wanted = notebook.load()[-1]["id"]
            edited = edit(wanted, title, text)
            self.assertEqual((edited["title"], edited["text"]), (title, text))
            self.assertIsNone(edited["label"])
            self.assertTrue(edited["edited"])
            self.assertEqual(edited["cites"], NOTE["cites"])
        self.assertEqual(notebook.load()[0], note)  # the others are as they were

    def test_a_note_keeps_that_its_answer_rested_on_a_correction_until_edited(self):
        (note,) = change("POST", request=dict(NOTE, corrected="used"))
        self.assertEqual(note["corrected"], "used")
        self.assertNotIn("corrected", edit(note["id"], note["title"], "My own words."))
        change("POST", request=dict(NOTE, corrected="anything"))
        self.assertNotIn("corrected", notebook.load()[-1])

    def test_saving_without_a_change_keeps_the_label(self):
        (note,) = change("POST", request=NOTE)
        same = edit(note["id"], note["title"], note["text"])
        self.assertEqual((same["label"], same["edited"]), ("supported", False))

    def test_an_edit_from_an_older_copy_does_not_overwrite_a_newer_one(self):
        (note,) = change("POST", request=NOTE)
        edit(note["id"], "newer", "text", editor="one")
        with self.assertRaises(notebook.Conflict) as refused:
            edit(note["id"], "older", "text", editor="two")
        self.assertEqual(refused.exception.note["title"], "newer")
        self.assertEqual(notebook.load()[0]["title"], "newer")
        # Having seen the newer copy, the other tab may replace it.
        edit(note["id"], "chosen", "text", version=1, editor="two", seq=2)
        self.assertEqual(notebook.load()[0]["title"], "chosen")
        with self.assertRaises(notebook.Conflict):
            edit(note["id"], "again", "text", version=1, editor="one", seq=2)

    def test_one_tab_may_send_edits_before_hearing_back_and_a_late_one_is_ignored(self):
        (note,) = change("POST", request=NOTE)
        edit(note["id"], "a", "text", seq=1)
        edit(note["id"], "ab", "text", seq=2)  # still from version 0
        edit(note["id"], "a", "text", seq=1)
        self.assertEqual(notebook.load()[0]["title"], "ab")
        # The last edit undoes the change and overtakes the one before it.
        (_, other) = change("POST", request=NOTE)
        edit(other["id"], NOTE["title"], NOTE["text"], seq=4)
        edit(other["id"], "typo", NOTE["text"], seq=3)
        self.assertEqual(notebook.load()[1]["title"], NOTE["title"])

    def test_delete(self):
        (note,) = change("POST", request=NOTE)
        self.assertEqual(change("DELETE", [note["id"]], body=b""), [])
        with self.assertRaisesRegex(ValueError, "no longer exists"):
            change("DELETE", [note["id"]], body=b"")
        with self.assertRaisesRegex(ValueError, "no longer exists"):
            edit(note["id"], "", "")

    def test_a_badly_formed_request_changes_nothing(self):
        for request in ({}, dict(NOTE, label="not found"), dict(NOTE, label=None), dict(NOTE, text=5),
                        dict(NOTE, text="x" * 20001), dict(NOTE, cites="a.pdf"),
                        dict(NOTE, cites=[{"source": "a.pdf", "page": "2"}]),
                        dict(NOTE, cites=[{"page": 2}]), dict(NOTE, cites=[5]), []):
            with self.assertRaises(ValueError, msg=request):
                change("POST", request=request)
        with self.assertRaises(ValueError):
            change("POST", body=b"{")
        self.assertEqual(notebook.load(), [])

    def test_a_damaged_file_is_reported_and_not_overwritten(self):
        for damaged in ("{", '{"notes": 5}', '{"notes": [5]}', "[]"):
            (self.data / "notes.json").write_text(damaged, encoding="utf-8")
            for attempt in (notebook.load, lambda: change("POST", request=NOTE)):
                with self.assertRaisesRegex(ValueError, "damaged"):
                    attempt()
            self.assertEqual((self.data / "notes.json").read_text(encoding="utf-8"), damaged)


class NeverSearched(Notes):
    def test_find_does_not_read_saved_notes(self):
        self.add("a.pdf", "FIFO removes the oldest item first.")
        with mock.patch.object(notebook, "DATA", self.data):
            notebook.add("Zebra", "A zebra is in this note only.", "supported", [])
        self.assertTrue(find.search("FIFO")["exact"])
        found = find.search("zebra")
        self.assertEqual((found["exact"], found["endings"]), ([], []))


if __name__ == "__main__":
    unittest.main()
