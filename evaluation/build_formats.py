"""Build made-up PDF, Word and PowerPoint files whose facts no model can know, each fact in
a known layout, plus a question set per file. Usage: build_formats.py <out folder> <questions folder>"""
import json
import random
import subprocess
import sys
from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

OUT, QDIR = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
SOFFICE = r"C:\Program Files\LibreOffice\program\soffice.exe"
SYL = ["vor", "quil", "tam", "brex", "ol", "zan", "mire", "keth", "ul", "dra", "pon", "sef", "gri", "lav", "nox", "ter"]
CITIES = ["Ostravel", "Pellmoor", "Duskwater", "Varnholt", "Quenby", "Marrowick", "Tisselford", "Brannoch"]
PEOPLE = ["Idris Malloway", "Petra Okonkwo-Lind", "Saul Fennimore", "Ayla Brekke", "Tomas Ravel",
          "Nadia Quist", "Corin Ashdale", "Wren Halloran"]
COLOURS = ["amber", "teal", "violet", "crimson", "ochre", "indigo", "olive", "slate"]


def name(rng):
    return "".join(rng.choice(SYL) for _ in range(3)).capitalize()


# kind -> (sentence, question, cell text, expect words)
KINDS = {
    "load": ("The {e} unit has a maximum load of {v} kg.", "What is the maximum load of the {e} unit?", "{v} kg", lambda v: [str(v)]),
    "person": ("The {e} unit is operated by {v}.", "Who operates the {e} unit?", "{v}", lambda v: [v.split()[-1].lower()]),
    "colour": ("The {e} unit uses the colour code {v}.", "What colour code does the {e} unit use?", "{v}", lambda v: [v]),
    "year": ("The {e} unit was launched in {v}.", "In what year was the {e} unit launched?", "{v}", lambda v: [str(v)]),
    "interval": ("The {e} unit refreshes every {v} minutes.", "How often does the {e} unit refresh?", "every {v} min", lambda v: [str(v)]),
    "city": ("The {e} unit is based in {v}.", "Where is the {e} unit based?", "{v}", lambda v: [v.lower()]),
    "percent": ("The {e} unit has an uptime of {v}%.", "What uptime does the {e} unit have?", "{v}%", lambda v: [str(v)]),
}
HEAD = {"load": "Max load", "person": "Operator", "colour": "Colour code", "year": "Launched",
        "interval": "Refresh", "city": "Based in", "percent": "Uptime"}


class Facts:
    def __init__(self, seed, source):
        self.rng, self.source, self.questions, self.used = random.Random(seed), source, [], set()

    def value(self, kind):
        r = self.rng
        return {"load": lambda: r.randrange(110, 990), "person": lambda: r.choice(PEOPLE),
                "colour": lambda: r.choice(COLOURS), "year": lambda: r.randrange(1961, 2019),
                "interval": lambda: r.randrange(11, 89), "city": lambda: r.choice(CITIES),
                "percent": lambda: round(r.uniform(90, 99.9), 1)}[kind]()

    def entity(self):
        while (e := name(self.rng)) in self.used:
            pass
        self.used.add(e)
        return e

    def fact(self, layout, page, kind=None, e=None):
        """A new fact; returns (entity, kind, value). page None: found later from the passages."""
        kind = kind or self.rng.choice(list(KINDS))
        e = e or self.entity()
        v = self.value(kind)
        sentence, question, _, expect = KINDS[kind]
        self.questions.append({"question": question.format(e=e), "page": page, "expect": expect(v),
                               "source": self.source, "layout": layout, "value": str(v)})
        return e, kind, v, sentence.format(e=e, v=v)

    def absent(self, n=3):
        for _ in range(n):
            kind = self.rng.choice(list(KINDS))
            self.questions.append({"question": KINDS[kind][1].format(e=self.entity()), "page": None,
                                   "expect": [], "source": self.source, "layout": "not in notes"})

    def save(self):
        (QDIR / f"fmt-{Path(self.source).stem}.json").write_text(
            json.dumps(self.questions, indent=1, ensure_ascii=False), encoding="utf-8")


def table_rows(f, layout, page, n=4, kinds=("load", "person", "year")):
    rows = []
    for _ in range(n):
        e = f.entity()
        row = [e]
        for k in kinds:
            _, _, v, _ = f.fact(layout, page, k, e)
            row.append(KINDS[k][2].format(v=v))
        rows.append(row)
    return ["Unit", *(HEAD[k] for k in kinds)], rows


# ---------------- PowerPoint ----------------
def build_pptx():
    f = Facts(1, "fmt-deck.pptx")
    p = Presentation()
    blank, title_body = p.slide_layouts[6], p.slide_layouts[1]

    s = p.slides.add_slide(p.slide_layouts[0])  # 1 title
    s.shapes.title.text = "Fleet overview"
    s.placeholders[1].text = f.fact("title slide subtitle", 1)[3]

    s = p.slides.add_slide(title_body)  # 2 bullets
    s.shapes.title.text = "Unit facts"
    tf = s.placeholders[1].text_frame
    tf.text = f.fact("bullet", 2)[3]
    for _ in range(4):
        tf.add_paragraph().text = f.fact("bullet", 2)[3]

    s = p.slides.add_slide(blank)  # 3 table
    head, rows = table_rows(f, "slide table", 3)
    t = s.shapes.add_table(len(rows) + 1, len(head), Inches(0.5), Inches(1), Inches(9), Inches(3)).table
    for c, h in enumerate(head):
        t.cell(0, c).text = h
    for r, row in enumerate(rows, 1):
        for c, val in enumerate(row):
            t.cell(r, c).text = val

    s = p.slides.add_slide(blank)  # 4 two text boxes
    for x in (0.5, 5.2):
        tb = s.shapes.add_textbox(Inches(x), Inches(1), Inches(4.3), Inches(4)).text_frame
        tb.word_wrap = True
        tb.text = f.fact("two text boxes", 4)[3]
        tb.add_paragraph().text = f.fact("two text boxes", 4)[3]

    s = p.slides.add_slide(title_body)  # 5 speaker notes
    s.shapes.title.text = "Notes slide"
    s.placeholders[1].text = "Details are in the speaker notes."
    s.notes_slide.notes_text_frame.text = f.fact("speaker notes", 5)[3] + " " + f.fact("speaker notes", 5)[3]

    s = p.slides.add_slide(title_body)  # 6 hidden slide
    s._element.set("show", "0")
    s.shapes.title.text = "Hidden"
    s.placeholders[1].text = f.fact("hidden slide", 6)[3]

    s = p.slides.add_slide(blank)  # 7 small print
    tb = s.shapes.add_textbox(Inches(0.5), Inches(6.5), Inches(9), Inches(0.6)).text_frame
    tb.word_wrap = True
    tb.text = f.fact("8 pt footnote", 7)[3] + " " + f.fact("8 pt footnote", 7)[3]
    for run in tb.paragraphs[0].runs:
        run.font.size = Pt(8)

    s = p.slides.add_slide(blank)  # 8 text inside shapes
    for i in range(3):
        sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.4 + i * 3.1), Inches(2), Inches(2.9), Inches(2.2))
        sh.text_frame.word_wrap = True
        sh.text_frame.text = f.fact("text in shape", 8)[3]

    s = p.slides.add_slide(blank)  # 9 grouped shapes
    g = s.shapes.add_group_shape()
    for i in range(2):
        tb = g.shapes.add_textbox(Inches(1), Inches(1 + i * 2), Inches(7), Inches(1.5)).text_frame
        tb.word_wrap = True
        tb.text = f.fact("grouped shapes", 9)[3]

    s = p.slides.add_slide(blank)  # 10 chart only
    data = CategoryChartData()
    ents = [f.entity() for _ in range(3)]
    loads = [f.value("load") for _ in ents]
    data.categories = ents
    data.add_series("Max load (kg)", loads)
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(8), Inches(5), data)
    for e, v in zip(ents, loads):
        f.questions.append({"question": KINDS["load"][1].format(e=e), "page": 10, "expect": [str(v)],
                            "source": f.source, "layout": "chart data only", "value": str(v)})

    s = p.slides.add_slide(title_body)  # 11 crowded slide
    s.shapes.title.text = "Everything else"
    tf = s.placeholders[1].text_frame
    tf.text = f.fact("crowded slide (10 bullets)", 11)[3]
    for _ in range(9):
        tf.add_paragraph().text = f.fact("crowded slide (10 bullets)", 11)[3]
    for para in tf.paragraphs:
        for run in para.runs:
            run.font.size = Pt(12)

    f.absent(4)
    p.save(OUT / f.source)
    f.save()


# ---------------- Word (HTML -> .docx through LibreOffice) ----------------
def html_doc(f, long=False):
    parts = ["<html><body><h1>Unit handbook</h1>"]
    parts.append("<p>" + " ".join(f.fact("paragraph", None)[3] for _ in range(3)) + "</p>")
    parts.append("<h2>" + f.fact("heading", None)[3] + "</h2><p>Background follows.</p>")
    parts.append("<ul>" + "".join(f"<li>{f.fact('bullet list', None)[3]}</li>" for _ in range(3)) + "</ul>")
    parts.append("<ol>" + "".join(f"<li>{f.fact('numbered list', None)[3]}</li>" for _ in range(3)) + "</ol>")
    head, rows = table_rows(f, "table", None)
    parts.append("<table border='1'><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>"
                 + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>")
    # A table whose facts read across the header, not down: one unit per column.
    ents = [f.entity() for _ in range(3)]
    vals = [[f.fact("wide table (units as columns)", None, k, e)[2] for e in ents] for k in ("colour", "city")]
    parts.append("<table border='1'><tr><th>Property</th>" + "".join(f"<th>{e}</th>" for e in ents) + "</tr>"
                 + f"<tr><td>Colour code</td>" + "".join(f"<td>{v}</td>" for v in vals[0]) + "</tr>"
                 + f"<tr><td>Based in</td>" + "".join(f"<td>{v}</td>" for v in vals[1]) + "</tr></table>")
    parts.append("<p><b>" + f.fact("bold text", None)[3] + "</b> <i>" + f.fact("italic text", None)[3] + "</i></p>")
    parts.append("<blockquote>" + f.fact("indented quote", None)[3] + "</blockquote>")
    if long:
        filler = ("This section repeats general guidance about maintenance windows, inspection "
                  "records and the handover between shifts, and contains no unit facts. ") * 12
        for i in range(25):
            parts.append(f"<h2>Section {i + 3}</h2><p>{filler}</p>")
            if i in (8, 24):
                parts.append("<p>" + f.fact("deep in a long document", None)[3] + "</p>")
    parts.append("</body></html>")
    return "".join(parts)


def soffice(src, fmt, outdir):
    subprocess.run([SOFFICE, "-env:UserInstallation=" + (OUT / "lo-profile").resolve().as_uri(), "--headless", "--infilter=HTML (StarWriter)" if str(src).endswith(".html") else "--norestore", "--convert-to", fmt, "--outdir", str(outdir), str(src)],
                   check=True, capture_output=True, timeout=180)


def build_docx():
    tmp = OUT / "tmp"
    tmp.mkdir(exist_ok=True)
    for stem, seed, long in (("fmt-handbook", 2, False), ("fmt-longbook", 3, True)):
        f = Facts(seed, f"{stem}.docx")
        f.absent(3)
        (tmp / f"{stem}.html").write_text(html_doc(f, long), encoding="utf-8")
        soffice(tmp / f"{stem}.html", 'docx:MS Word 2007 XML', OUT)
        f.save()
    # A PDF exported by LibreOffice from a Word file, as a student might receive one.
    f = Facts(4, "fmt-wordexport.pdf")
    f.absent(3)
    (tmp / "fmt-wordexport.html").write_text(html_doc(f), encoding="utf-8")
    soffice(tmp / "fmt-wordexport.html", 'docx:MS Word 2007 XML', tmp)
    soffice(tmp / "fmt-wordexport.docx", "pdf", OUT)
    f.save()


# ---------------- PDF ----------------
def story_pdf(path, html):
    story = pymupdf.Story(html)
    writer = pymupdf.DocumentWriter(str(path))
    more = True
    while more:
        dev = writer.begin_page(pymupdf.paper_rect("a4"))
        more, _ = story.place(pymupdf.paper_rect("a4") + (50, 50, -50, -50))
        story.draw(dev)
        writer.end_page()
    writer.close()


def build_pdfs():
    # Typeset with tables and lists, page found from the passages.
    f = Facts(5, "fmt-typeset.pdf")
    f.absent(3)
    story_pdf(OUT / f.source, html_doc(f))
    f.save()

    # One PDF, one layout per page.
    f = Facts(6, "fmt-layouts.pdf")
    doc = pymupdf.open()
    page = doc.new_page()  # 1 two columns
    for x in (50, 310):
        page.insert_textbox(pymupdf.Rect(x, 60, x + 240, 780),
                            " ".join(f.fact("two columns", 1)[3] for _ in range(3)), fontsize=11)
    page = doc.new_page()  # 2 tiny print
    page.insert_textbox(pymupdf.Rect(50, 60, 545, 400),
                        " ".join(f.fact("5 pt print", 2)[3] for _ in range(3)), fontsize=5)
    page = doc.new_page(width=842, height=595)  # 3 landscape page with a drawn table
    head, rows = table_rows(f, "drawn table, landscape", 3, 5)
    y = 80
    for row in [head, *rows]:
        for c, cell in enumerate(row):
            r = pymupdf.Rect(60 + c * 180, y, 240 + c * 180, y + 30)
            page.draw_rect(r, color=(0, 0, 0), width=0.7)
            page.insert_textbox(r + (4, 8, -4, 0), cell, fontsize=10)
        y += 30
    page = doc.new_page()  # 4 rotated page
    page.insert_textbox(pymupdf.Rect(50, 60, 545, 400),
                        " ".join(f.fact("rotated page", 4)[3] for _ in range(2)), fontsize=12)
    page.set_rotation(90)
    page = doc.new_page()  # 5 text as a picture only (a scan)
    src = pymupdf.open()
    sp = src.new_page()
    sp.insert_textbox(pymupdf.Rect(50, 60, 545, 500),
                      "\n\n".join(f.fact("scanned page (picture only)", 5)[3] for _ in range(3)), fontsize=14)
    page.insert_image(page.rect, pixmap=sp.get_pixmap(dpi=150))
    page = doc.new_page()  # 6 header and footer lines
    page.insert_text((50, 30), f.fact("page header", 6)[3], fontsize=8)
    page.insert_textbox(pymupdf.Rect(50, 100, 545, 300), "Main text of the page about shift handover.", fontsize=11)
    page.insert_text((50, 820), f.fact("page footer", 6)[3], fontsize=8)
    page = doc.new_page()  # 7 white-on-dark box and coloured text
    page.draw_rect(pymupdf.Rect(40, 80, 555, 300), color=None, fill=(0.1, 0.1, 0.3))
    page.insert_textbox(pymupdf.Rect(50, 100, 545, 290), f.fact("white text on dark box", 7)[3],
                        fontsize=13, color=(1, 1, 1))
    page = doc.new_page()  # 8 text split over a page break
    e = f.entity()
    _, _, v, sentence = f.fact("sentence split across pages", 9, "load", e)
    page.insert_text((50, 800), f"The {e} unit has a maximum", fontsize=11)
    page = doc.new_page()  # 9
    page.insert_text((50, 60), f"load of {v} kg.", fontsize=11)
    page = doc.new_page()  # 10 hyphenated line breaks
    e = f.entity()
    _, _, v, _ = f.fact("word hyphenated over a line", 10, "city", e)
    page.insert_text((50, 100), f"The {e[:4]}-", fontsize=11)
    page.insert_text((50, 114), f"{e[4:]} unit is based in {v}.", fontsize=11)
    f.absent(3)
    doc.save(OUT / f.source)
    f.save()


build_pptx()
build_docx()
build_pdfs()
for q in sorted(QDIR.glob("fmt-*.json")):
    print(q.name, len(json.loads(q.read_text(encoding="utf-8"))))
