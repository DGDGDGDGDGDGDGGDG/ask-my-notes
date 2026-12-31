"""Adding the files of a zip, on made-up files. No converter, no model."""
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ingest  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
import unzip  # noqa: E402
import watch  # noqa: E402

CAPTIONS = "1\n00:00:01,000 --> 00:00:04,000\nA queue serves the first item first.\n"


def zipped(files, compression=zipfile.ZIP_STORED):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression) as archive:
        for name, content in files:
            archive.writestr(name, content)
    return data.getvalue()


class Zips(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data, self.folder = Path(temp.name) / "data", Path(temp.name) / "downloads"
        self.data.mkdir()
        self.folder.mkdir()
        for patch in (mock.patch.object(server, "DATA", self.data),
                      mock.patch.object(unzip, "DATA", self.data),
                      mock.patch.object(watch, "DATA", self.data),
                      mock.patch.object(watch, "default_folder", lambda: self.folder),
                      mock.patch.object(search, "DATA", self.data),
                      mock.patch.object(ingest, "DATA", self.data),
                      mock.patch.object(server.switch, "on", False),
                      mock.patch.object(server, "check_words", lambda folder: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def send(self, data, name="course.zip"):
        return server.open_zip(name, io.BytesIO(data), len(data))

    def test_each_readable_file_is_offered_and_the_rest_named(self):
        reply = self.send(zipped([("Week 1/notes.srt", CAPTIONS), ("Week 2/notes.srt", CAPTIONS + "x"),
                                  ("Week 3/notes.srt", CAPTIONS), ("marks.xlsx", "x"),
                                  ("more.zip", "x"), ("__MACOSX/notes.srt", "x"), (".hidden.pdf", "x")]))
        self.assertEqual(reply["files"], ["notes.srt", "notes (2).srt"])
        self.assertEqual([file["name"] for file in reply["left_out"]], ["marks.xlsx", "more.zip"])
        self.assertEqual(list((self.data / "uploads").iterdir()), [])  # the zip is not kept

    def test_a_file_is_added_from_the_zip(self):
        reply = self.send(zipped([("a/lecture.srt", CAPTIONS)]))
        server.add_unzipped(reply["id"], "lecture.srt")
        self.assertEqual([note["name"] for note in server.list_notes()], ["lecture.srt"])
        with self.assertRaises(ValueError):  # it is no longer waiting
            server.add_unzipped(reply["id"], "lecture.srt")

    def test_nothing_is_written_outside_its_folder(self):
        reply = self.send(zipped([("../../../up.srt", CAPTIONS), ("/root.srt", CAPTIONS + "a"),
                                  ("C:\\x\\a:b?.srt", CAPTIONS + "b"), ("CON.srt", CAPTIONS + "c")]))
        self.assertEqual(reply["files"], ["up.srt", "root.srt", "a_b_.srt", "_CON.srt"])
        written = [path for path in self.data.rglob("*") if path.is_file()]
        self.assertTrue(all(path.is_relative_to(self.data / "unzipping") for path in written))
        self.assertFalse((self.data.parent / "up.srt").exists())
        for identity, name in ((reply["id"], "../up.srt"), ("..", "up.srt")):
            with self.assertRaises(ValueError):
                unzip.find(identity, name)

    def test_size_and_number_limits(self):
        with mock.patch.object(unzip, "MAX_DOCUMENT", len(CAPTIONS)), mock.patch.object(unzip, "MAX_FILES", 1):
            reply = self.send(zipped([("big.srt", CAPTIONS + "x"), ("a.srt", CAPTIONS), ("b.srt", CAPTIONS)]))
        self.assertEqual(reply["files"], ["a.srt"])
        self.assertEqual([file["name"] for file in reply["left_out"]], ["big.srt", "b.srt"])

    def test_a_password_and_damage(self):
        data = bytearray(zipped([("secret.srt", CAPTIONS), ("open.srt", CAPTIONS + "x")]))
        data[data.index(b"PK\x01\x02") + 8] |= 1  # the first entry's encrypted flag
        self.assertEqual(self.send(bytes(data))["files"], ["open.srt"])
        broken = zipped([("a.srt", CAPTIONS)]).replace(b"A queue", b"A stack")  # fails its check sum
        unzip.clear()
        for bad in (b"not a zip", broken, zipped([("marks.xlsx", "x")])):
            with self.assertRaises(ValueError):
                self.send(bad)
        self.assertFalse((self.data / "unzipping").exists() and any((self.data / "unzipping").iterdir()))

    def test_the_watched_folder_offers_a_zip_with_documents(self):
        (self.folder / "course.zip").write_bytes(zipped([("a/lecture.srt", CAPTIONS)]))
        (self.folder / "program.zip").write_bytes(zipped([("readme.txt", "x")]))
        (self.folder / "broken.zip").write_bytes(b"PK")
        self.assertEqual([file["name"] for file in server.watched()["files"]], ["course.zip"])
        reply = server.open_zip("course.zip")
        self.assertEqual(reply["files"], ["lecture.srt"])
        self.assertTrue((self.folder / "course.zip").exists())
        with self.assertRaises(ValueError):
            server.open_zip("program.zip")

    def test_a_locked_zip_is_offered_once_it_can_be_read(self):
        (self.folder / "course.zip").write_bytes(zipped([("lecture.srt", CAPTIONS)]))
        with mock.patch.object(unzip.zipfile, "ZipFile", side_effect=PermissionError(13, "in use")):
            self.assertEqual(server.watched()["files"], [])
        self.assertEqual([file["name"] for file in server.watched()["files"]], ["course.zip"])

    def test_one_damaged_file_does_not_block_the_rest(self):
        for compression in (zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2, zipfile.ZIP_DEFLATED):
            data = bytearray(zipped([("bad.srt", CAPTIONS * 20), ("good.srt", CAPTIONS)], compression))
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                first, second = archive.infolist()
            start = 30 + len(first.filename) + 12  # past the header, inside the packed words
            data[start:second.header_offset] = b"\xff" * (second.header_offset - start)
            reply = self.send(bytes(data))
            self.assertEqual(reply["files"], ["good.srt"], compression)
            self.assertEqual(reply["left_out"], [{"name": "bad.srt", "why": "it could not be unpacked"}])

    def test_why_nothing_can_be_added(self):
        with mock.patch.object(unzip, "MAX_DOCUMENT", 1), self.assertRaises(ValueError) as refused:
            self.send(zipped([(f"{n}.srt", CAPTIONS) for n in range(6)]))
        self.assertIn("0.srt (it is too large)", str(refused.exception))
        self.assertIn("and 2 more", str(refused.exception))

    def test_an_exact_copy_of_a_numbered_file_is_added_once(self):
        reply = self.send(zipped([("a/n.srt", CAPTIONS), ("b/n.srt", CAPTIONS + "x"),
                                  ("c/n.srt", CAPTIONS + "x"), ("d/n.srt", CAPTIONS)]))
        self.assertEqual(reply["files"], ["n.srt", "n (2).srt"])

    def test_a_second_zip_leaves_the_first_one_waiting(self):
        first = self.send(zipped([("a.srt", CAPTIONS)]))
        second = self.send(zipped([("b.srt", CAPTIONS + "x")]))
        with self.assertRaises(ValueError):
            self.send(b"not a zip")
        unzip.clear(second["id"])
        unzip.clear("..")
        server.add_unzipped(first["id"], "a.srt")
        with self.assertRaises(ValueError):
            unzip.find(second["id"], "b.srt")


if __name__ == "__main__":
    unittest.main()
