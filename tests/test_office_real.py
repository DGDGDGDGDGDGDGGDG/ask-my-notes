"""Word and PowerPoint notes, read with the converter and LibreOffice, no model.
Run: python -m unittest discover tests"""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import ingest
import pictures

LIBREOFFICE = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")
DOCX = {
    "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
    'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType='
    '"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
    "_rels/.rels": '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
    'relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships/officeDocument" Target="word/document.xml"/></Relationships>',
    "word/document.xml": '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
    'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>FIFO removes the oldest item first.</w:t></w:r></w:p>'
    '</w:body></w:document>',
}


@unittest.skipUnless(ingest.converter_dir() and LIBREOFFICE.exists(), "needs PDF_CONVERTER_DIR and LibreOffice")
class OfficeNotes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        for patch in (mock.patch.object(ingest, "DATA", self.tmp / "data"),
                      mock.patch.object(pictures, "MODEL", "off")):
            patch.start()
            self.addCleanup(patch.stop)

    def check(self, source, pages):
        passages = ingest.ingest(source)
        self.assertEqual({p["source"] for p in passages}, {source.name})
        import pymupdf
        copy = next((self.tmp / "data").glob("*/source.pdf"))
        with pymupdf.open(copy) as document:  # the page the web page shows is the page cited
            for p in passages:
                self.assertIn(p["text"].split("\n")[0][:20], document[p["page"] - 1].get_text())
        self.assertEqual(sorted({p["page"] for p in passages}), pages)

    def test_slides_keep_their_numbers(self):
        from pptx import Presentation
        deck = Presentation()
        for title in ("Paging basics", "Page replacement"):
            slide = deck.slides.add_slide(deck.slide_layouts[1])
            slide.shapes.title.text = title
            slide.placeholders[1].text = f"{title} explained on this slide."
        deck.save(self.tmp / "lecture.pptx")
        self.check(self.tmp / "lecture.pptx", [1, 2])

    def test_word_pages_are_those_of_the_pdf_copy(self):
        with zipfile.ZipFile(self.tmp / "notes.docx", "w") as z:
            for name, xml in DOCX.items():
                z.writestr(name, xml)
        self.check(self.tmp / "notes.docx", [1])


if __name__ == "__main__":
    unittest.main()
