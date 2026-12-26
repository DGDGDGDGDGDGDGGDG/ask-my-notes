"""The Converter dialog's work. A stand-in converter is used."""
import json
import os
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
source.with_suffix(".md").write_text("> Nothing was flagged.\\n\\ntext", encoding="utf-8")
'''
INBOX = '''import sys, time
from pathlib import Path
(Path(sys.argv[1]) / "started").write_text(sys.argv[2])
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

    def test_watch_starts_and_stops(self):
        folder = self.data.parent / "inbox"
        converter.start_watch(self.data, str(folder))
        for _ in range(100):
            if (folder / "started").exists():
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
