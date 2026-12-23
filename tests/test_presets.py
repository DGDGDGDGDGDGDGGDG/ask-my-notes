"""Which preset the drop-down shows, and opening a source's original file. No model, no
converter. The matching rule is the page's own script, run with Node where there is one."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server  # noqa: E402
import subjects  # noqa: E402
from ingest import folder_for  # noqa: E402
from test_subjects import SubjectNotes  # noqa: E402

NODE = shutil.which("node")


def key(file, section):
    return json.dumps([file, section], separators=(",", ":"))


@unittest.skipUnless(NODE, "Node is not installed")
class Matching(SubjectNotes):
    def matches(self, use, files, pages=(None, None), sections=(), kinds=(), known=()):
        now = {"files": list(files), "pages": {"from": pages[0], "to": pages[1]},
               "sections": [key(*s) for s in sections], "kinds": list(kinds),
               "known": [key(*s) for s in known]}
        script = (f"const {{ presetMatches }} = require({json.dumps(str(ROOT / 'web' / 'match.js'))});"
                  f"process.stdout.write(String(presetMatches({json.dumps(use)}, {json.dumps(now)})));")
        return subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                              check=True).stdout == "true"

    def test_the_same_filters_match_and_any_difference_does_not(self):
        use = self.preset(files=["a.pdf"], pages={"from": 2, "to": None}, kinds=["text"])["use"]
        same = {"files": ["a.pdf"], "pages": (2, None), "kinds": ["text"]}
        self.assertTrue(self.matches(use, **same))
        for change in ({"files": ["a.pdf", "b.pdf"]}, {"files": []}, {"pages": (3, None)},
                       {"pages": (2, 4)}, {"pages": (None, None)}, {"kinds": []},
                       {"kinds": ["text", "table"]}):
            self.assertFalse(self.matches(use, **dict(same, **change)), change)

    def test_an_end_page_alone_means_from_page_one(self):
        use = self.preset(pages={"from": 1, "to": 4})["use"]
        self.assertTrue(self.matches(use, ["b.pdf", "a.pdf"], pages=(None, 4)))

    def test_a_preset_that_cannot_be_applied_matches_nothing(self):
        self.assertFalse(self.matches(None, ["a.pdf"]))

    def test_whole_subject_after_a_file_is_added(self):
        self.preset("all", "whole-subject")
        self.preset("these")
        self.add("d.pdf", "shared term delta")
        self.move(self.one, "a.pdf", "b.pdf", "d.pdf")
        every, these = self.shown()["presets"]
        everything = ["a.pdf", "b.pdf", "d.pdf"]  # a new file starts ticked
        self.assertTrue(self.matches(every["use"], everything))
        self.assertFalse(self.matches(these["use"], everything))
        self.assertTrue(self.matches(these["use"], ["a.pdf", "b.pdf"]))

    def test_whole_subject_with_sections_after_a_file_is_added(self):
        self.add_sections("a.pdf", "intro-1")
        self.preset("all", "whole-subject", sections=[{"file": "a.pdf", "id": "intro-1"}])
        self.add_sections("c.pdf", "other-1")
        self.move(self.one, "a.pdf", "b.pdf", "c.pdf")
        use = self.shown()["presets"][0]["use"]
        files = ["a.pdf", "b.pdf", "c.pdf"]
        known = [("a.pdf", "intro-1"), ("c.pdf", "other-1")]
        # Applied, both are ticked; c has no pages outside its section, so no such choice.
        self.assertTrue(self.matches(use, files, sections=known, known=known))
        # Just after adding, the new file's section is not ticked, so it is not the preset.
        self.assertFalse(self.matches(use, files, sections=known[:1], known=known))


class Renaming(SubjectNotes):
    def test_renaming_a_preset_keeps_its_filters(self):
        first = self.preset(files=["a.pdf"])
        self.preset("Final")
        server.change_subjects("PATCH", [self.one, "presets", first["id"]], b'{"name": "Mock"}')
        renamed = self.shown()["presets"][0]
        self.assertEqual((renamed["name"], renamed["use"]), ("Mock", first["use"]))
        with self.assertRaisesRegex(ValueError, "already used"):
            subjects.rename_preset(self.one, first["id"], "final")


class Originals(SubjectNotes):
    def put(self, name, data):
        """Notes read from a file with these bytes, and the upload kept."""
        folder = folder_for(name, data).name
        self.add(name, "words")
        (self.data / Path(name).stem).rename(self.data / folder)
        (self.data / "uploads").mkdir(exist_ok=True)
        (self.data / "uploads" / name).write_bytes(data)
        return self.data / folder

    def test_a_held_file_is_sent_as_it_was_added(self):
        self.put("w.docx", b"PK\x03\x04 made up")
        body, kind = server.original("w.docx")
        self.assertEqual(body, b"PK\x03\x04 made up")
        self.assertIn("wordprocessingml", kind)

    def test_only_held_files_can_be_fetched(self):
        (self.data / "uploads").mkdir()
        (self.data / "uploads" / "stray.pdf").write_bytes(b"%PDF stray")
        (self.data / "subjects.json").write_text('{"subjects": []}', encoding="utf-8")
        for name in ("stray.pdf", "../subjects.json", "..\\subjects.json", "subjects.json", ""):
            with self.assertRaises(ValueError, msg=name):
                server.original(name)

    def test_a_different_file_of_the_same_name_is_not_passed_off_as_it(self):
        self.put("w.docx", b"PK\x03\x04 first")
        (self.data / "uploads" / "w.docx").write_bytes(b"PK\x03\x04 other")
        with self.assertRaisesRegex(ValueError, "no longer has"):
            server.original("w.docx")
        self.assertFalse(next(n for n in server.list_notes() if n["name"] == "w.docx")["has_original"])

    def test_a_pdf_added_without_an_upload_uses_its_page_copy(self):
        (self.data / "a" / "source.pdf").write_bytes(b"%PDF copy")
        self.assertEqual(server.original("a.pdf"), (b"%PDF copy", "application/pdf"))


if __name__ == "__main__":
    unittest.main()
