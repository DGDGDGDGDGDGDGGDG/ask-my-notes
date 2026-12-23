"""Page counts, page pictures and the converter requirement. Needs PyMuPDF to build files."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import build_fixtures  # noqa: E402
import ingest  # noqa: E402
import pdfdoc  # noqa: E402


class PdfJobs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.pdf = build_fixtures.bookmarked(self.tmp / "six.pdf")

    def test_count_and_picture_at_twice_the_size(self):
        self.assertIsNone(pdfdoc.problem(self.pdf))
        self.assertEqual(pdfdoc.page_count(self.pdf), 6)
        png = pdfdoc.page_png(self.pdf, 2)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertEqual((int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")), (1190, 1684))
        for number in (0, 7):
            with self.assertRaisesRegex(ValueError, "No such page"):
                pdfdoc.page_png(self.pdf, number)

    def test_adding_a_pdf_without_the_converter_says_so_and_leaves_nothing(self):
        with mock.patch.object(ingest, "DATA", self.tmp / "data"), \
                mock.patch.object(ingest, "converter_dir", lambda: None), \
                self.assertRaises(SystemExit) as raised:
            ingest.ingest(self.pdf)
        self.assertIn("need the converter", str(raised.exception))
        self.assertFalse((self.tmp / "data").exists())


class Fixtures(unittest.TestCase):
    def test_every_fixture_builds(self):
        try:
            import pptx  # noqa: F401
        except ImportError:
            self.skipTest("python-pptx is not installed")
        with tempfile.TemporaryDirectory() as folder:
            for name, build in build_fixtures.ALL.items():
                self.assertGreater(build(Path(folder) / name).stat().st_size, 0, name)


if __name__ == "__main__":
    unittest.main()
