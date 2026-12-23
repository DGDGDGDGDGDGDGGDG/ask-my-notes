"""Odd files and other languages: clear refusals instead of crashes or false "Supported" labels.
Run: python -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import ingest  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
from grounding import MIN_SUPPORT, support  # noqa: E402


def share(answer, question, text):
    return support(answer, question, [(1, {"page": 1, "text": text})])[0]


class OtherLanguages(unittest.TestCase):
    NOTES = "先进先出策略会删除最旧的项目。"  # "FIFO removes the oldest item."

    def test_wrong_chinese_answer_is_not_supported(self):
        self.assertLess(share("它删除最新的项目，并且每天重启服务器。", "它删除什么？", self.NOTES), MIN_SUPPORT)

    def test_right_chinese_answer_is_supported(self):
        self.assertGreaterEqual(share("先进先出会删除最旧的项目。", "先进先出删除什么？", self.NOTES), MIN_SUPPORT)

    def test_accented_words_stay_whole(self):
        self.assertEqual(search.words("café naïve"), ["café", "naïve"])


class OddFiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        for target in (ingest, search, server):
            patch = mock.patch.object(target, "DATA", self.tmp / "data")
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(ingest, "converter_dir", lambda: None)
        patch.start()
        self.addCleanup(patch.stop)

    def refused(self, name, data):
        path = self.tmp / name
        path.write_bytes(data)
        with self.assertRaises(SystemExit) as caught:
            ingest.ingest(path)
        return str(caught.exception.code)

    def test_empty_and_damaged_pdfs_are_refused_clearly(self):
        self.assertIn("damaged", self.refused("empty.pdf", b""))
        self.assertIn("damaged", self.refused("junk.pdf", b"%PDF-1.7\nnot really a pdf"))

    def test_password_protected_pdf_is_refused_clearly(self):
        import pymupdf

        document = pymupdf.open()
        document.new_page().insert_text((72, 72), "secret notes")
        data = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
        self.assertIn("password", self.refused("locked.pdf", data))

    def test_very_long_name_gets_a_short_folder(self):
        self.assertLess(len(ingest.folder_for("x" * 250 + ".pdf", b"data").name), 120)

    def test_names_that_differ_only_in_capitals_are_refused(self):
        with mock.patch.object(server, "notes", lambda: {"Notes.pdf": (self.tmp, [])}):
            with self.assertRaisesRegex(ValueError, "already added"):
                server.add_notes("notes.pdf", b"%PDF-1.7 other")

    def test_colon_in_name_is_refused(self):
        with self.assertRaisesRegex(ValueError, "colon"):
            server.add_notes("a:b.pdf", b"%PDF-1.7")


if __name__ == "__main__":
    unittest.main()
