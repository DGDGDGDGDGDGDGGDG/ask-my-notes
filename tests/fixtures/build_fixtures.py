"""Small made-up files for the tests of Find in notes and its filters. Nothing here comes from
real notes. Needs PyMuPDF; the PowerPoint also needs python-pptx (both only for tests).
Usage: build_fixtures.py <out folder>"""
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pymupdf

TOPICS = ("Caching", "Queues", "Testing")


def body(page):
    return f"Page {page} explains idea {page} in plain words.\nFIFO removes the oldest item first on page {page}."


def _pdf(path, titles, bookmarks=()):
    """titles[i] is the large title of page i+1, or None for a page without one."""
    with pymupdf.open() as document:
        for number, title in enumerate(titles, 1):
            page = document.new_page()
            if title:
                page.insert_text((72, 70), title, fontsize=24)
            page.insert_text((72, 130), body(number), fontsize=11)
        if bookmarks:
            document.set_toc([[1, name, page] for name, page in bookmarks])
        document.save(path)
    return path


def bookmarked(path):
    """Six pages, three two-page sections named only by the bookmarks."""
    return _pdf(path, [f"Slide {n}" for n in range(1, 7)], list(zip(TOPICS, (1, 3, 5))))


def dividers(path):
    """A title page, then two divider pages (a few words in very large type), no bookmarks."""
    with pymupdf.open() as document:
        for number, divider in enumerate((None, TOPICS[0], None, None, TOPICS[1], None, None), 1):
            page = document.new_page()
            if divider:
                page.insert_text((72, 400), divider, fontsize=54)
            else:
                page.insert_text((72, 70), "Course overview" if number == 1 else f"Slide {number}", fontsize=24)
                for line, text in enumerate((body(number) + "\n" + body(number)).split("\n")):
                    page.insert_text((72, 130 + 16 * line), text, fontsize=11)
        document.save(path)
    return path


def unsectioned(path):
    """No bookmarks and no divider pages."""
    return _pdf(path, [f"Slide {n}" for n in range(1, 7)])


def mixed_table(path):
    """One page of prose and a table with drawn borders."""
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 70), "Units", fontsize=24)
        page.insert_text((72, 120), "The table below lists the units and their loads.", fontsize=11)
        for r, row in enumerate((("Unit", "Load"), ("Vor", "40 kg"), ("Tam", "55 kg"))):
            for c, cell in enumerate(row):
                box = pymupdf.Rect(72 + c * 150, 160 + r * 30, 222 + c * 150, 190 + r * 30)
                page.draw_rect(box)
                page.insert_text((box.x0 + 6, box.y0 + 20), cell, fontsize=11)
        document.save(path)
    return path


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml"


def headings_docx(path):
    """Two "Heading 1" sections, each two pages long."""
    def paragraph(text, style="", new_page=False):
        properties = (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:pageBreakBefore/>" if new_page else "")
        return f"<w:p><w:pPr>{properties}</w:pPr><w:r><w:t>{escape(text)}</w:t></w:r></w:p>"

    paragraphs = []
    for index, topic in enumerate(TOPICS[:2]):
        first = 2 * index + 1
        paragraphs += [paragraph(topic, "Heading1", new_page=index > 0), paragraph(body(first)),
                       paragraph(body(first + 1), new_page=True)]
    parts = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{WORD_TYPE}.document.main+xml"/>'
        f'<Override PartName="/word/styles.xml" ContentType="{WORD_TYPE}.styles+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{RELS}"><Relationship Id="r1" '
        f'Type="{OFFICE_REL}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f'<Relationships xmlns="{RELS}"><Relationship Id="r1" '
        f'Type="{OFFICE_REL}/styles" Target="styles.xml"/></Relationships>',
        "word/styles.xml": f'<w:styles xmlns:w="{W}"><w:style w:type="paragraph" w:styleId="Heading1">'
        '<w:name w:val="heading 1"/><w:rPr><w:sz w:val="40"/></w:rPr></w:style></w:styles>',
        "word/document.xml": f'<w:document xmlns:w="{W}"><w:body>{"".join(paragraphs)}</w:body></w:document>',
    }
    with zipfile.ZipFile(path, "w") as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return path


def sectioned_pptx(path):
    """Six slides in three PowerPoint sections, with speaker notes and one table."""
    from pptx import Presentation
    from pptx.oxml import parse_xml
    from pptx.util import Inches

    deck = Presentation()
    for number in range(1, 7):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = f"Slide {number}"
        slide.placeholders[1].text = body(number)
        slide.notes_slide.notes_text_frame.text = f"Say this aloud on slide {number}.\nThen pause."
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(5), Inches(6), Inches(1)).table
    for r, row in enumerate((("Unit", "Load"), ("Vor", "40 kg"))):
        for c, cell in enumerate(row):
            table.cell(r, c).text = cell
    ids = [slide.get("id") for slide in deck.slides._sldIdLst]
    sections = "".join(
        f'<p14:section name="{name}" id="{{00000000-0000-0000-0000-00000000000{i}}}"><p14:sldIdLst>'
        + "".join(f'<p14:sldId id="{n}"/>' for n in ids[2 * i:2 * i + 2]) + "</p14:sldIdLst></p14:section>"
        for i, name in enumerate(TOPICS))
    deck.part._element.append(parse_xml(
        '<p:extLst xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        '<p:ext uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}">'
        f'<p14:sectionLst xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main">{sections}'
        '</p14:sectionLst></p:ext></p:extLst>'))
    deck.save(path)
    return path


ALL = {"bookmarked.pdf": bookmarked, "dividers.pdf": dividers, "unsectioned.pdf": unsectioned,
       "mixed-table.pdf": mixed_table, "headings.docx": headings_docx, "sections.pptx": sectioned_pptx}


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for name, build in ALL.items():
        build(folder / name)
        print(folder / name)
