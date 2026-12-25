"""Subjects and saved presets, on made-up passages. No converter, no model."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import search  # noqa: E402
import server  # noqa: E402
import subjects  # noqa: E402
from test_find import Notes  # noqa: E402

EVERYTHING = {"files": None, "pages": None, "sections": [], "kinds": []}


class SubjectNotes(Notes):
    """Three files and two subjects, for tests to start from."""

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(search, "DATA", self.data),
                      mock.patch.object(subjects, "DATA", self.data),
                      mock.patch.object(server, "DATA", self.data)):
            patch.start()
            self.addCleanup(patch.stop)
        self.add("a.pdf", "shared term alpha")
        self.add("b.pdf", "shared term beta", "more beta")
        self.add("c.pdf", "shared term gamma")
        self.one = subjects.create("Biology")
        self.two = subjects.create("History")
        self.move(self.one, "a.pdf", "b.pdf")

    def move(self, subject, *files):
        subjects.move(subject, list(files), search.notes())

    def add_sections(self, name, *ids):
        found = [{"id": i, "name": i, "first_page": n, "last_page": n} for n, i in enumerate(ids, 1)]
        (self.data / Path(name).stem / "sections.json").write_text(
            json.dumps({"method": "bookmarks", "sections": found}), encoding="utf-8")

    def shown(self, subject=None):
        listed = subjects.view(server.sections_of_notes())
        return next(s for s in listed if s["id"] == (subject or self.one))

    def preset(self, name="Midterm", mode="these-files", **scope):
        subjects.save_preset(self.one, None, name, dict(EVERYTHING, **scope), mode)
        return self.shown()["presets"][-1]

    def found(self, subject, **scope):
        reply = server.find_in_notes({"query": "shared", "subject": subject, "scope": scope or None})
        return [h["source"] for h in reply["exact"]]

class Subjects(SubjectNotes):
    def test_a_subject_limits_what_is_searched(self):
        self.assertEqual(self.found(self.one), ["a.pdf", "b.pdf"])
        self.assertEqual(self.found(None), ["a.pdf", "b.pdf", "c.pdf"])
        self.assertEqual(self.found(self.one, files=["b.pdf", "c.pdf"]), ["b.pdf"])
        for scope in ({}, {"files": ["c.pdf"]}):
            with self.assertRaisesRegex(ValueError, "Tick at least one"):
                self.found(self.two, **scope)

    def test_a_subject_limits_questions_and_quizzes(self):
        with mock.patch.object(server, "use_ollama"), \
                mock.patch.object(server, "standalone", lambda q, h: q), \
                mock.patch.object(server, "load_index") as load, \
                mock.patch.object(server, "search", return_value=[]), \
                mock.patch.object(server, "generate", return_value={"page": None, "quote": None}), \
                mock.patch.object(server, "next_question", return_value={"question": "q", "source": "a.pdf", "page": 1}), \
                mock.patch.object(server, "HISTORY", self.data / "history.json"):
            server.ask("q", ["a.pdf", "c.pdf"], subject=self.one)
            server.quiz(["a.pdf", "c.pdf"], [], subject=self.one)
        self.assertEqual([call.args[0] for call in load.call_args_list], [["a.pdf"], ["a.pdf"]])
        for call in (lambda: server.ask("q", ["c.pdf"], subject=self.one),
                     lambda: server.quiz(["c.pdf"], [], subject=self.one),
                     lambda: server.ask("q", ["a.pdf"], subject="gone")):
            with self.assertRaises(ValueError):
                call()

    def test_a_question_says_which_step_it_has_reached(self):
        seen = []

        def step(result):
            def call(*args):
                seen.append(server.progress["asking"])
                return result
            return call

        def answered(question, results, asked, told):
            told("Writing an answer")
            seen.append(server.progress["asking"])
            return {"page": None, "quote": None}

        with mock.patch.object(server, "use_ollama", step(None)), \
                mock.patch.object(server, "standalone", step("q")), \
                mock.patch.object(server, "load_index"), \
                mock.patch.object(server, "search", step([])), \
                mock.patch.object(server, "generate", answered), \
                mock.patch.object(server, "HISTORY", self.data / "history.json"):
            server.ask("q", ["a.pdf"], history=[{"question": "a", "answer": "b"}], turn="7")
        self.assertEqual(server.progress["turn"], "7")  # so only its own window shows the steps
        self.assertEqual([text.split(":")[0] for text in seen],
                         ["Starting the model", "Working out what your question refers to",
                          "Searching your notes", "Writing an answer"])
        self.assertIsNone(server.progress["asking"])
        with mock.patch.object(server, "use_ollama", side_effect=ValueError("no model")), \
                self.assertRaises(ValueError):
            server.ask("q", ["a.pdf"])
        self.assertIsNone(server.progress["asking"])  # a failed question leaves no step behind

    def test_a_file_is_in_one_subject_at_most(self):
        self.move(self.two, "b.pdf")
        self.assertEqual((self.shown()["files"], self.shown(self.two)["files"]), (["a.pdf"], ["b.pdf"]))
        self.move(self.two)
        self.assertNotIn("b.pdf", subjects.subject_of())

    def test_presets_are_kept_between_runs(self):
        self.preset(pages={"from": 2, "to": None}, kinds=["text"])
        saved = json.loads((self.data / "subjects.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["subjects"][0]["presets"][0]["name"], "Midterm")
        self.assertEqual(self.shown()["presets"][0]["use"],
                         {"files": ["a.pdf", "b.pdf"], "pages": {"from": 2, "to": None},
                          "sections": [], "kinds": ["text"]})

    def test_deleting_never_removes_notes(self):
        first = self.preset()["id"]
        self.preset("Final")
        subjects.delete_preset(self.one, first)
        subjects.delete(self.one)
        self.assertEqual(sorted(search.notes()), ["a.pdf", "b.pdf", "c.pdf"])
        self.assertEqual(subjects.subject_of(), {})

    def test_preset_modes_with_a_later_added_file(self):
        self.preset("only", files=["a.pdf", "b.pdf"])
        self.preset("all", "whole-subject", files=["a.pdf"])
        self.add("d.pdf", "shared term delta")
        self.move(self.one, "a.pdf", "b.pdf", "d.pdf")
        only, every = self.shown()["presets"]
        self.assertEqual((only["left_out"], only["use"]["files"]), (["d.pdf"], ["a.pdf", "b.pdf"]))
        self.assertEqual((every["left_out"], every["use"]["files"]), ([], ["a.pdf", "b.pdf", "d.pdf"]))

    def test_whole_subject_takes_a_later_file_whole_despite_chosen_sections(self):
        self.add_sections("a.pdf", "intro-1")
        self.preset("all", "whole-subject", sections=[{"file": "a.pdf", "id": "intro-1"}])
        self.add_sections("c.pdf", "other-1")
        self.move(self.one, "a.pdf", "b.pdf", "c.pdf")
        self.assertEqual(self.shown()["presets"][0]["use"]["sections"],
                         [{"file": "a.pdf", "id": "intro-1"}, {"file": "c.pdf", "id": None},
                          {"file": "c.pdf", "id": "other-1"}])

    def test_notes_from_before_are_in_no_subject_and_still_usable(self):
        (self.data / "subjects.json").unlink()
        self.assertEqual(subjects.view(server.sections_of_notes()), [])
        self.assertEqual({n["subject"] for n in server.list_notes()}, {None})
        self.assertEqual(self.found(None), ["a.pdf", "b.pdf", "c.pdf"])

    def test_a_missing_section_is_reported_not_widened(self):
        self.add_sections("a.pdf", "intro-1")
        self.preset(sections=[{"file": "a.pdf", "id": "intro-1"}])
        self.add_sections("a.pdf", "renamed-1")
        preset = self.shown()["presets"][0]
        self.assertIsNone(preset["use"])
        self.assertIn("intro-1 in a.pdf", preset["problem"])

    def test_pages_in_no_section_that_can_no_longer_be_ticked_are_reported(self):
        self.add_sections("b.pdf", "intro-1")  # its second page is in no section
        self.preset(sections=[{"file": "b.pdf", "id": None}])
        self.assertIsNotNone(self.shown()["presets"][0]["use"])
        record = self.data / "b" / "sections.json"
        for change in (lambda: self.add_sections("b.pdf", "intro-1", "end-2"),  # no page left over
                       record.unlink):  # no sections at all
            change()
            preset = self.shown()["presets"][0]
            self.assertIsNone(preset["use"])
            self.assertIn("pages in no section in b.pdf", preset["problem"])

    def test_removing_a_file_drops_its_name_without_widening(self):
        self.add_sections("a.pdf", "intro-1")
        self.preset("sections", sections=[{"file": "a.pdf", "id": "intro-1"}])
        self.preset("one file", files=["a.pdf"])
        server.remove_notes("a.pdf")
        self.assertEqual(self.shown()["files"], ["b.pdf"])
        for preset in self.shown()["presets"]:
            self.assertIsNone(preset["use"], preset["name"])
            self.assertTrue(preset["problem"])
        # A file added again under the same name is new to the preset.
        self.add("a.pdf", "shared term again")
        self.move(self.one, "a.pdf", "b.pdf")
        self.assertIn("a.pdf", self.shown()["presets"][1]["left_out"])

    def test_a_file_put_back_keeps_its_saved_sections(self):
        self.add_sections("a.pdf", "intro-1", "end-2")
        self.preset(mode="whole-subject", sections=[{"file": "a.pdf", "id": "intro-1"}])
        server.remove_notes("a.pdf")
        self.add("a.pdf", "shared term again")
        self.add_sections("a.pdf", "intro-1", "end-2")
        self.move(self.one, "a.pdf", "b.pdf")
        used = self.shown()["presets"][0]["use"]["sections"]
        self.assertEqual([s["id"] for s in used if s["file"] == "a.pdf"], ["intro-1"])

    def test_a_file_left_out_by_section_stays_out_when_added_again(self):
        self.add_sections("a.pdf", "intro-1")
        self.preset(mode="whole-subject", sections=[{"file": "a.pdf", "id": "intro-1"}])
        self.add_sections("b.pdf", "beta-1")
        server.remove_notes("b.pdf")
        self.add("b.pdf", "shared term beta")
        self.add_sections("b.pdf", "beta-1")
        self.move(self.one, "a.pdf", "b.pdf")
        used = self.shown()["presets"][0]["use"]
        self.assertEqual(used["sections"], [{"file": "a.pdf", "id": "intro-1"}])
        self.assertEqual(self.found(self.one, **used), ["a.pdf"])

    def test_names_and_requests_are_checked(self):
        self.preset()
        for bad in (lambda: subjects.create(" "), lambda: subjects.create("biology"),
                    lambda: subjects.rename(self.two, "Biology"), lambda: self.preset("midterm"),
                    lambda: self.preset("x", "everything"), lambda: self.preset("x", files=["c.pdf"]),
                    lambda: self.preset("x", pages={"from": 3, "to": 1}),
                    lambda: self.move(self.one, "gone.pdf"),
                    lambda: server.change_subjects("POST", [], b"[1]"),
                    lambda: server.change_subjects("PUT", [self.one, "files"], b'{"files": 3}'),
                    lambda: server.change_subjects("POST", [self.one, "presets"], b'{"name": "n"}')):
            with self.assertRaises(ValueError):
                bad()

    def test_a_damaged_record_is_not_overwritten(self):
        (self.data / "subjects.json").write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "damaged"):
            subjects.create("New")
        self.assertEqual((self.data / "subjects.json").read_text(encoding="utf-8"), "{")
        self.assertEqual(len(server.list_notes()), 3)


if __name__ == "__main__":
    unittest.main()
