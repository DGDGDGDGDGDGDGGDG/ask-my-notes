"""The watched folder, on made-up files. No converter, no model."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ingest  # noqa: E402
import server  # noqa: E402
import watch  # noqa: E402

SRT = b"1\n00:00:01,500 --> 00:00:03,000\nHello there.\n"


class Watching(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder, self.data = Path(held.name) / "Downloads", Path(held.name) / "data"
        self.folder.mkdir()
        for patch in (mock.patch.object(watch, "DATA", self.data),
                      mock.patch.object(watch, "default_folder", lambda: self.folder),
                      mock.patch.object(server, "notes", lambda: {})):
            patch.start()
            self.addCleanup(patch.stop)

    def put(self, name, data=SRT):
        (self.folder / name).write_bytes(data)
        return self.folder / name

    def names(self):
        return sorted(file["name"] for file in server.watched()["files"])

    def test_only_caption_files_directly_in_the_folder_are_offered(self):
        self.put("a.srt")
        self.put("b.vtt", b"WEBVTT\n\n00:01.000 --> 00:02.000\nHi.\n")
        self.put("c.TXT", SRT.decode().encode("utf-16"))
        self.put("shopping.txt", b"milk\neggs --> fridge\n")
        self.put("lecture.pdf")
        (self.folder / "inner").mkdir()
        (self.folder / "inner" / "d.srt").write_bytes(SRT)
        self.assertEqual(self.names(), ["a.srt", "b.vtt", "c.TXT"])

    def test_other_files_are_not_opened(self):
        self.put("secret.docx")
        opened, real = [], Path.open
        def spy(path, *args, **kwargs):
            opened.append(path.name)
            return real(path, *args, **kwargs)
        with mock.patch.object(Path, "open", spy):
            self.assertEqual(self.names(), [])
        self.assertNotIn("secret.docx", opened)

    def test_captions_with_times_and_no_words_are_not_offered(self):
        silent = "1\n00:00:01,000 --> 00:00:02,000\n\n2\n00:00:03,000 --> 00:00:04,000\n\n"
        self.put("silent.srt", silent.encode())
        self.put("later.srt", (silent * 80 + "3\n00:00:05,000 --> 00:00:06,000\nWords at last.\n").encode())
        self.put("packed.srt", "".join(f"{n}\n00:00:0{n},000 --> 00:00:0{n},500\n" for n in range(1, 5)).encode())
        self.assertEqual(self.names(), ["later.srt"])

    def test_a_file_already_added_is_not_offered_but_a_changed_one_is(self):
        path = self.put("a.srt")
        kept = ingest.folder_for("a.srt", SRT)
        with mock.patch.object(server, "notes", lambda: {"a.srt": (kept, [])}):
            self.assertEqual(self.names(), [])
            path.write_bytes(SRT + b"\n")
            self.assertEqual(self.names(), ["a.srt"])

    def test_a_file_turned_down_stays_so_until_it_changes(self):
        path = self.put("a.srt")
        watch.turn_down("a.srt")
        self.assertEqual(self.names(), [])
        path.write_bytes(SRT + b"\n")
        os.utime(path, (1, 1))
        self.assertEqual(self.names(), ["a.srt"])

    def test_the_folder_can_be_changed_or_watching_stopped(self):
        other = self.folder.parent / "Captions"
        other.mkdir()
        self.put("a.srt")
        watch.set_folder(f'"{other}"')
        self.assertEqual(server.watched(), {"folder": str(other), "files": [], "problem": ""})
        watch.set_folder("")
        self.assertEqual((watch.folder(), server.watched()["folder"]), (None, ""))
        for bad in ("relative/path", str(other / "missing"), None):
            with self.assertRaises(ValueError):
                watch.set_folder(bad)

    def test_a_folder_that_has_gone_is_reported(self):
        self.folder.rmdir()
        self.assertTrue(server.watched()["problem"])

    def test_nothing_is_added_until_asked_and_only_an_offered_file(self):
        self.put("a.srt")
        self.put("list.txt", b"milk\n")
        (self.folder.parent / "outside.srt").write_bytes(SRT)
        with mock.patch.object(server, "add_notes") as add:
            server.watched()
            add.assert_not_called()
            for name in ("../outside.srt", str(self.folder.parent / "outside.srt"), "list.txt"):
                with self.assertRaises(ValueError):
                    server.add_watched(name)
            add.assert_not_called()
            server.add_watched("a.srt")
            add.assert_called_once_with("a.srt", SRT)


if __name__ == "__main__":
    unittest.main()
