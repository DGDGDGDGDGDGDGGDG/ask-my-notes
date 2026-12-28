"""The Converter dialog's work. A stand-in converter is used."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import converter  # noqa: E402
import server  # noqa: E402

CONVERT = '''import sys
from pathlib import Path
source = Path(sys.argv[1])
if source.read_bytes() == b"bad":
    print(f"Working on {source.name} ...")
    print(f"Could not convert {source.name}: it is broken")
    sys.exit(1)
if source.read_bytes() == b"card":
    print("Graphics card OCR: using Some Card.", file=sys.stderr)
    print("Graphics card OCR failed (out of memory). Using the processor.", file=sys.stderr)
source.with_suffix(".md").write_text("> Nothing was flagged.\\n\\ntext", encoding="utf-8")
'''
INBOX = '''import sys, time
from pathlib import Path
(Path(sys.argv[1]) / "started").write_text(sys.argv[2])
for beat in range(600):
    (Path(sys.argv[1]) / "beat").write_text(str(beat))
    time.sleep(0.1)
'''
# An app that starts the watcher and is then killed, with no chance to stop it.
APP = '''import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import converter
converter.start_watch(Path(sys.argv[2]), sys.argv[3])
time.sleep(60)
'''


class Converter(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.data, self.tool = root / "data", root / "tool"
        self.tool.mkdir()
        (self.tool / "convert.py").write_text(CONVERT, encoding="utf-8")
        (self.tool / "inbox.py").write_text(INBOX, encoding="utf-8")
        environment = mock.patch.dict(os.environ, {"PDF_CONVERTER_DIR": str(self.tool),
                                                   "PDF_CONVERTER_PYTHON": sys.executable})
        environment.start()
        self.addCleanup(environment.stop)  # also puts the graphics card variable back
        os.environ.pop(converter.GPU_VARIABLE, None)
        self.addCleanup(converter.stop_watch)

    def test_graphics_card_choice_is_remembered_and_reaches_the_converter(self):
        converter.apply(self.data)
        self.assertNotIn(converter.GPU_VARIABLE, os.environ)
        converter.set_gpu(self.data, True)
        self.assertTrue(converter.view(self.data)["gpu"])
        os.environ.pop(converter.GPU_VARIABLE)
        converter.apply(self.data)
        self.assertEqual(os.environ[converter.GPU_VARIABLE], "1")
        converter.set_gpu(self.data, False)
        self.assertEqual(os.environ[converter.GPU_VARIABLE], "0")
        with self.assertRaises(ValueError):
            converter.set_gpu(self.data, "yes")

    def test_converts_without_adding_a_source(self):
        made = converter.convert(self.data, "a b.docx", b"words")
        self.assertEqual((made["name"], made["note"]), ("a b.md", "Nothing was flagged."))
        self.assertIn(b"text", converter.converted(self.data, made["id"])[1])
        self.assertEqual(converter.convert(self.data, "a b.docx", b"words")["name"], "a b.md")
        self.assertEqual(list(self.data.iterdir()), [self.data / "converted"])

    def test_a_failure_says_why_and_leaves_nothing(self):
        with self.assertRaisesRegex(ValueError, "it is broken"):
            converter.convert(self.data, "x.docx", b"bad")
        self.assertEqual(list((self.data / "converted").iterdir()), [])
        for name in ("x.exe", "x.md", "c:x.pdf"):
            with self.assertRaises(ValueError):
                converter.convert(self.data, name, b"words")
        with self.assertRaises(ValueError):
            converter.converted(self.data, "..")

    def wait_for(self, happened):
        for _ in range(100):
            if happened():
                return
            time.sleep(0.1)
        self.fail("it did not happen")

    def test_a_card_that_failed_is_not_said_to_have_read(self):
        made = converter.convert(self.data, "x.docx", b"card")
        self.assertEqual((made["used_card"], made["card_failed"]), (False, True))

    def test_a_running_watcher_is_said_to_keep_the_old_card_setting(self):
        converter.start_watch(self.data, str(self.data.parent / "inbox"))
        self.assertFalse(converter.view(self.data)["watch_old_gpu"])
        converter.set_gpu(self.data, True)
        self.assertTrue(converter.view(self.data)["watch_old_gpu"])
        converter.start_watch(self.data, str(self.data.parent / "inbox"))
        self.assertFalse(converter.view(self.data)["watch_old_gpu"])

    def test_a_watcher_that_stopped_says_why(self):
        (self.tool / "inbox.py").write_text("raise SystemExit('no room left')", encoding="utf-8")
        converter.start_watch(self.data, str(self.data.parent / "inbox"))
        self.wait_for(lambda: converter.view(self.data)["watch_stopped"])
        self.assertEqual(converter.view(self.data)["watch_said"], "no room left")

    def test_your_own_list_file_is_not_replaced(self):
        folder = self.data.parent / "inbox"
        folder.mkdir()
        (folder / "To check.md").write_text("MY LIST", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "To check.md"):
            converter.start_watch(self.data, str(folder))
        self.assertFalse(converter.view(self.data)["watching"])
        (folder / "To check.md").write_text("# To check when convenient\n", encoding="utf-8")
        converter.start_watch(self.data, str(folder))
        self.assertTrue(converter.view(self.data)["watching"])

    def test_the_watcher_ends_when_the_app_is_killed(self):
        folder = self.data.parent / "inbox"
        root = str(Path(__file__).resolve().parents[1])
        app = subprocess.Popen([sys.executable, "-c", APP, root, str(self.data), str(folder)])
        self.addCleanup(app.wait)
        self.addCleanup(app.kill)
        beat = folder / "beat"
        self.wait_for(beat.exists)
        app.kill()
        app.wait()
        time.sleep(3)
        last = beat.read_text()
        time.sleep(1)
        self.assertEqual(beat.read_text(), last)

    def test_watch_starts_and_stops(self):
        folder = self.data.parent / "inbox"
        converter.start_watch(self.data, str(folder))
        for _ in range(100):
            # The file is there a moment before its words are.
            if (folder / "started").exists() and (folder / "started").read_text():
                break
            time.sleep(0.1)
        self.assertEqual((folder / "started").read_text(), "--watch")
        process = converter._watch["process"]
        self.assertTrue(converter.view(self.data)["watching"])
        converter.stop_watch()
        self.assertIsNotNone(process.poll())
        view = converter.view(self.data)
        self.assertEqual((view["watching"], view["watch_folder"]), (False, str(folder)))
        for wrong in ("", "relative", str(self.data / "uploads")):
            with self.assertRaises(ValueError):
                converter.start_watch(self.data, wrong)

    def test_a_missing_converter_is_said(self):
        os.environ["PDF_CONVERTER_DIR"] = str(self.data)
        self.assertIn("converter_path.txt", converter.view(self.data)["problem"])
        with self.assertRaises(ValueError):
            converter.convert(self.data, "x.docx", b"words")

    def test_routes(self):
        with mock.patch.object(server, "DATA", self.data):
            view = server.change_converter("PUT", ["gpu"], {}, json.dumps({"on": True}).encode())
            self.assertTrue(view["gpu"])
            made = server.change_converter("POST", ["convert"], {"name": "a.docx"}, b"words")
            self.assertEqual(made["name"], "a.md")
            with self.assertRaises(ValueError):
                server.change_converter("PUT", ["other"], {}, b"")


if __name__ == "__main__":
    unittest.main()
