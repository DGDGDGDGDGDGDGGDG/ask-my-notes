"""Sources and presets as Markdown, on made-up passages. No converter, no model."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import server  # noqa: E402
import transcript  # noqa: E402
from test_subjects import SubjectNotes  # noqa: E402


class AsMarkdown(SubjectNotes):
    def copy(self, preset):
        return server.as_markdown({"subject": self.one, "preset": preset["id"]})

    def test_one_source_has_its_name_and_every_page(self):
        made = server.as_markdown({"source": "b.pdf"})
        self.assertEqual(made["name"], "b.md")
        self.assertEqual(made["text"], "# b.pdf\n\n## Page 1\n\nshared term beta\n\n## Page 2\n\nmore beta\n")

    def test_corrected_words_are_copied_and_an_emptied_page_is_marked(self):
        path = self.data / "b" / "passages.json"
        passages = json.loads(path.read_text(encoding="utf-8"))
        first = dict(passages[0], text="my own words", corrected=True)
        path.write_text(json.dumps([first]), encoding="utf-8")
        (self.data / "b" / "report.json").write_text('{"pages": [{"page": 2}]}', encoding="utf-8")
        self.assertEqual(server.as_markdown({"source": "b.pdf"})["text"],
                         "# b.pdf\n\n## Page 1\n\nmy own words\n\n## Page 2\n\n"
                         "(No text was read from this page.)\n")

    def test_a_preset_copies_its_files_only(self):
        made = self.copy(self.preset("Mid: term?"))
        self.assertEqual(made["name"], "Mid- term-.md")
        self.assertIn("# a.pdf\n\n## Page 1\n\nshared term alpha\n\n# b.pdf", made["text"])
        self.assertNotIn("gamma", made["text"])

    def test_a_preset_keeps_to_its_page_range_and_says_so(self):
        text = self.copy(self.preset(pages={"from": 2, "to": None}))["text"]
        self.assertTrue(text.startswith("Only part of these files: "), text)
        self.assertIn("# a.pdf\n\n(Nothing in this file is within the preset's filters.)", text)
        self.assertIn("## Page 2\n\nmore beta", text)
        self.assertNotIn("shared term", text)

    def test_a_filtered_preset_names_no_file_outside_it(self):
        text = self.copy(self.preset(files=["a.pdf"], pages={"from": 1, "to": 1}))["text"]
        self.assertTrue(text.startswith("Only part of these files: "), text)
        self.assertNotIn("b.pdf", text)

    def test_a_transcript_is_marked_by_part_and_time(self):
        with mock.patch.object(transcript, "print", create=True):
            transcript.ingest_segments("talk.mp3", self.data / "talk", [
                {"start": 0.0, "end": 5.0, "text": "Cells divide.", "logprob": 0.0,
                 "no_speech": 0.0, "compression": 1.0}], 5.0)
        text = server.as_markdown({"source": "talk.mp3"})["text"]
        self.assertIn("Machine transcript", text)
        self.assertIn("## Part 1 (0:00 to 0:05)\n\nCells divide.", text)

    def test_only_names_and_presets_the_app_holds(self):
        for query in ({"source": "../server.py"}, {"subject": self.one, "preset": "gone"},
                      {"subject": "gone", "preset": "gone"}):
            with self.assertRaises(ValueError):
                server.as_markdown(query)


if __name__ == "__main__":
    unittest.main()
