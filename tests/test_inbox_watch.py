"""A watched file stopped partway goes into the same "PDF check" folder again."""
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import inbox_watch  # noqa: E402


def new_folder(source):
    for number in range(1, 100):
        folder = source.with_name(f"{source.stem} - PDF check ({number})")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue


class InboxWatch(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.source = self.folder / "a.pdf"
        self.source.write_bytes(b"one")
        self.record = self.folder / "record.json"

    def watcher(self):
        """A watcher just started: the converter's two functions, as this one changes them."""
        convert = types.SimpleNamespace(new_folder=new_folder)
        inbox = types.SimpleNamespace(record=lambda folder, name, *result: None)
        inbox_watch.remember(convert, inbox, self.record)
        return convert, inbox

    def test_a_file_stopped_partway_uses_its_folder_again(self):
        first = self.watcher()[0].new_folder(self.source)
        (first / "page-1.png").write_bytes(b"picture")
        self.assertEqual(self.watcher()[0].new_folder(self.source), first)
        self.assertTrue((first / "page-1.png").exists())  # nothing is deleted

    def test_a_finished_file_gets_a_new_folder(self):
        convert, inbox = self.watcher()
        first = convert.new_folder(self.source)
        inbox.record(self.folder, "a.pdf", "digest", None, first, [])
        self.assertNotEqual(self.watcher()[0].new_folder(self.source), first)

    def test_a_changed_file_gets_a_new_folder(self):
        first = self.watcher()[0].new_folder(self.source)
        self.source.write_bytes(b"two")
        self.assertNotEqual(self.watcher()[0].new_folder(self.source), first)

    def test_a_folder_made_by_someone_else_is_not_taken(self):
        first = self.watcher()[0].new_folder(self.source)
        first.rename(self.folder / "kept")
        first.mkdir()
        self.assertNotEqual(self.watcher()[0].new_folder(self.source), first)


if __name__ == "__main__":
    unittest.main()
