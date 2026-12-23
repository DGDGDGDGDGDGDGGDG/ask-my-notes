"""Adding details to notes saved before they were recorded, on made-up files.
Needs PyMuPDF to build the PDF; no converter and no model."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import backfill  # noqa: E402
import build_fixtures  # noqa: E402
import pictures  # noqa: E402
import search  # noqa: E402

NEW = ("title", "section", "lines", "kinds")


def passage(page, text, source="made.pdf"):
    return {"source": source, "page": page, "needs_check": False, "text": text}


class Backfill(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.folder = self.data / "made-12345678"
        self.folder.mkdir()
        forbidden = AssertionError("backfill must not call a model")
        for patch in (mock.patch.object(backfill, "DATA", self.data),
                      mock.patch.object(pictures, "read_pictures", side_effect=forbidden),
                      mock.patch.object(search, "embed", side_effect=forbidden),
                      mock.patch("urllib.request.urlopen", side_effect=forbidden),
                      mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)

    def save(self, passages, records=None):
        (self.folder / "passages.json").write_text(json.dumps(passages), encoding="utf-8")
        if records:
            (self.folder / "pages.json").write_text(json.dumps(records), encoding="utf-8")

    def load(self):
        return json.loads((self.folder / "passages.json").read_text(encoding="utf-8"))

    def test_old_notes_gain_details_and_keep_their_text(self):
        build_fixtures.bookmarked(self.folder / "source.pdf")
        table = {"header": ["Unit", "Load"], "rows": [["Vor", "40 kg"]]}
        records = [{"page": 1, "text": "Words\nUnit | Load\nVor | 40 kg", "tables": [table], "notes": []}]
        old = [passage(1, "Words\n\n[Table rows]\nUnit: Vor; Load: 40 kg\n\n"
                          "[Text read from the page picture]\nA sticky note."),
               passage(3, "Old words\n\n[Links and notes]\ncomment: check")]
        self.save(old, records)
        before = (self.folder / "passages.json").stat().st_mtime_ns
        backfill.backfill()
        new = self.load()
        self.assertEqual([{k: v for k, v in p.items() if k not in NEW} for p in new], old)
        self.assertEqual(new[0]["lines"], [1, 7])
        self.assertEqual(new[0]["kinds"], [[1, 2, "text"], [3, 5, "table"], [6, 7, "picture"]])
        # No record of page 3: only what its markers tell.
        self.assertEqual(new[1]["kinds"], [[1, 2, "unknown"], [3, 4, "text"]])
        self.assertEqual([p["section"] for p in new], ["caching-1", "queues-3"])
        self.assertTrue(all(p["title"] for p in new))
        self.assertEqual((self.folder / "passages.json").stat().st_mtime_ns, before)
        self.assertFalse(backfill.backfill_folder(self.folder))

    def test_passages_that_cannot_be_placed_are_unknown(self):
        records = [{"page": 1, "text": "Alpha\nBeta\nGamma", "tables": [], "notes": []}]
        self.save([passage(1, "Alpha\nBeta"), passage(1, "Gamma"), passage(1, "Read by the old reader")],
                  records)
        backfill.backfill()
        new = self.load()
        self.assertEqual([p["lines"] for p in new], [[1, 2], [3, 3], None])
        self.assertEqual(new[1]["kinds"], [[3, 3, "text"]])
        self.assertEqual(new[2]["kinds"], [[None, None, "unknown"]])
        # Without source.pdf there is no title or section to recover.
        self.assertEqual({(p["title"], p["section"]) for p in new}, {(None, None)})

    def test_shared_slide_title(self):
        records = [{"page": 1, "text": "Caching\nBullet", "tables": [], "notes": []}]
        self.save([passage(1, "Bullet", "made.pptx")], records)
        (self.folder / "source.pdf").write_bytes(b"x")
        lines = [[("Caching", 28.0, 7), ("Bullet", 14.0, 60)]]
        with mock.patch.object(backfill.pdfdoc, "page_lines", lambda path: lines):
            backfill.backfill()
        self.assertEqual(self.load()[0]["title"], "Caching")

    def test_office_notes_without_the_original_have_unknown_sections(self):
        build_fixtures.bookmarked(self.folder / "source.pdf")
        self.save([passage(1, "Words", "gone.docx")])
        backfill.backfill()
        self.assertEqual(backfill.sections.read(self.folder), {"method": "unknown", "sections": []})

    def test_damaged_sections_are_looked_for_again(self):
        build_fixtures.bookmarked(self.folder / "source.pdf")
        self.save([passage(1, "Words")])
        (self.folder / "sections.json").write_text('{"method": "book', encoding="utf-8")
        backfill.backfill()
        self.assertEqual(backfill.sections.read(self.folder)["method"], "bookmarks")
        self.assertEqual(self.load()[0]["section"], "caching-1")

    def test_what_follows_speaker_notes_is_unknown(self):
        self.save([passage(1, "[Links and notes]\nspeaker notes: say this\nand this\n"
                              "link: https://example.org\ncomment: check")])
        backfill.backfill()
        self.assertEqual(self.load()[0]["kinds"],
                         [[1, 3, "notes"], [4, 5, "unknown"]])

    def test_one_bad_folder_does_not_stop_the_rest(self):
        bad = self.data / "a-bad"
        bad.mkdir()
        (bad / "passages.json").write_text("not json", encoding="utf-8")
        self.save([passage(1, "Words")])
        backfill.backfill()
        self.assertEqual(self.load()[0]["lines"], [1, 1])


if __name__ == "__main__":
    unittest.main()
