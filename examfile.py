"""All the ticked sources as one file to take into an open-book exam: a PDF or a web page.

No model and no converter: only the pages the app already holds and the text already saved
for them, so it can be made and read after the language models are removed.

The PDF has contents, the original pages, a number on every page and a keyword index. The
web page holds the same, as pictures of the pages with their text, and a search box. It loads
nothing from anywhere. Both number the pages the same way.
"""
import base64
import ctypes
import html
import io
import re
from collections import Counter, defaultdict
from pathlib import Path

import pypdfium2 as pdfium

import pdfdoc
import scope
import sections
import transcript
import mathtext
from ingest import structured_pages

WIDTH, HEIGHT = 595, 842  # A4, for the pages made here
MARGIN = 45
# The first of these found draws the pages made here; without one, only Latin letters show.
FONTS = (r"C:\Windows\Fonts\arialuni.ttf", r"C:\Windows\Fonts\arial.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
FEW_CHARS = 20  # a page with fewer letters of its own is a picture: Ctrl+F finds little on it
EXTRA_NOTES = ("speaker notes: ", "comment: ")  # written in the file, not shown on its pages
TOO_COMMON = 0.2  # a word on more of the pages than this (and more than 8) is not indexed

STOP = set("""a about above after again against all also am an and any are as at be because been before being
below between both but by can cannot could did do does doing down during each either else even ever every few
for from further get gets given gives had has have having he her here hers him his how however if in into is it
its itself just let like made make makes many may me might more most much must my neither never no nor not now
of off often on once one only onto or other our out over own per same shall she should since so some still such
than that the their them then there therefore these they this those though through thus to too two under until
up upon us use used uses using very via was way we well were what when where whether which while who whom whose
why will with within without would yet you your""".split())


class _Font:
    """Where the pages made here get their letters, and how wide text is in them."""

    def __init__(self):
        self.path = next((p for p in FONTS if Path(p).is_file()), None)
        self.measure, self.shown = None, {}
        if self.path:
            from PIL import ImageFont
            self.measure = ImageFont.truetype(self.path, 100)
            self.missing = bytes(self.measure.getmask("\uffff"))

    def has(self, char):
        if char not in self.shown:
            if not self.measure:
                self.shown[char] = char.encode("cp1252", "ignore") != b""
            else:
                mask = self.measure.getmask(char)
                self.shown[char] = char.isspace() or bytes(mask) != self.missing
        return self.shown[char]

    def clean(self, text):
        """The text with every character the font lacks as "?"."""
        return "".join(c if self.has(c) else "?" for c in text.replace("\t", "  "))

    def width(self, text, size):
        if self.measure:
            return self.measure.getlength(self.clean(text)) * size / 100
        return len(text) * size * 0.6

    def wrap(self, text, size, width):
        """The text as lines no wider than width."""
        lines = []
        for paragraph in text.split("\n"):
            line = ""
            for word in paragraph.split(" "):
                joined = f"{line} {word}" if line else word
                if self.width(joined, size) <= width:
                    line = joined
                    continue
                if line:
                    lines.append(line)
                line = word
                while self.width(line, size) > width:  # one word wider than the page
                    cut = max(int(len(line) * width / self.width(line, size)), 1)
                    lines.append(line[:cut])
                    line = line[cut:]
            lines.append(line)
        return lines


def _utf16(text):
    data = (text + "\0").encode("utf-16-le", "replace")
    return (ctypes.c_ushort * (len(data) // 2)).from_buffer_copy(data)


class _Writer:
    """Draws text on the pages of one PDF."""

    def __init__(self, document, font):
        self.document, self.font, self.handle = document, font, None
        self.drawn = set()  # every character put on a page
        if font.path:
            data = Path(font.path).read_bytes()
            self.data = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
            self.handle = pdfium.raw.FPDFText_LoadFont(
                document.raw, self.data, len(data), pdfium.raw.FPDF_FONT_TRUETYPE, True)
        if not self.handle:
            self.handle = pdfium.raw.FPDFText_LoadStandardFont(document.raw, b"Helvetica")

    def text(self, page, x, y, text, size, matrix=(1, 0, 0, 1)):
        if not text.strip():
            return
        item = pdfium.raw.FPDFPageObj_CreateTextObj(self.document.raw, self.handle, size)
        shown = self.font.clean(text)
        self.drawn.update(shown)
        pdfium.raw.FPDFText_SetText(item, _utf16(shown))
        pdfium.raw.FPDFPageObj_Transform(item, *matrix, x, y)
        pdfium.raw.FPDFPage_InsertObject(page.raw, item)

    def number(self, page, number):
        """The page's number in a white box at the bottom right of the page as it is shown,
        whatever way the page is turned or cropped."""
        left, bottom, right, top = page.get_cropbox()
        turn = page.get_rotation() % 360
        width = right - left if turn in (0, 180) else top - bottom
        label = str(number)
        wide = self.font.width(label, 10) + 8

        def place(x, y):  # from the page as shown to the page as stored
            return {0: (left + x, bottom + y), 90: (right - y, bottom + x),
                    180: (right - x, top - y), 270: (left + y, top - x)}[turn]

        corners = place(width - wide - 12, 8), place(width - 12, 23)
        x, y = (min(c[0] for c in corners), min(c[1] for c in corners))
        box = pdfium.raw.FPDFPageObj_CreateNewRect(
            x, y, abs(corners[1][0] - corners[0][0]), abs(corners[1][1] - corners[0][1]))
        pdfium.raw.FPDFPageObj_SetFillColor(box, 255, 255, 255, 235)
        pdfium.raw.FPDFPath_SetDrawMode(box, pdfium.raw.FPDF_FILLMODE_WINDING, False)
        pdfium.raw.FPDFPage_InsertObject(page.raw, box)
        matrix = {0: (1, 0, 0, 1), 90: (0, 1, -1, 0), 180: (-1, 0, 0, -1), 270: (0, -1, 1, 0)}[turn]
        self.text(page, *place(width - wide - 8, 12), label, 10, matrix)


def _text_pages(font, title, blocks):
    """Text laid out on pages: each page a list of (y, size, line, link). A block is text,
    or (text with "{}" for a page number, the offset of that page within its file): one short
    line, linked there, whose number is filled in once the pages are counted."""
    pages, lines, y = [], [], HEIGHT - MARGIN
    for size, block in [(14, title), (10, ""), *((10, block) for block in blocks)]:
        wrapped = ([(block[0], block[1])] if isinstance(block, tuple)
                   else [(line, None) for line in font.wrap(block, size, WIDTH - 2 * MARGIN)])
        for line, link in wrapped:
            if y < MARGIN + 20:
                pages.append(lines)
                # The title again, so that every printed page says what it is.
                lines, y = [(HEIGHT - MARGIN - 14, 9, title, None)], HEIGHT - MARGIN - 24
            y -= size * 1.4
            lines.append((y, size, line, link))
    return [*pages, lines]


AI_MARK = "AI-written"  # on every note, so that it is there on any page printed or copied
QUOTE_MARK = "Copied from the page"  # on a note that is the page's own lines, where none was written


def _note_pages(font, name, notes, own):
    """The pages of AI-written notes that follow one file. notes: {"text", "page" (of the
    file), "needs_check", "quoted" (the page's own lines, not the model's)}; own: {page of the file: its offset}."""
    blocks = ["Written by a language model from the pages of this file, not by your lecturer. Each note "
              "passed a word and number check against the page it names, which does not prove it right: "
              "check it there. Where a page has no such note, its own lines are copied and marked "
              f'"{QUOTE_MARK}": those are not written by the model.']
    for note in notes:
        check = " (a page to check by eye)" if note["needs_check"] else ""
        if transcript.is_transcript(name):
            check += " (from a transcript, which can mishear: check the recording)"
        blocks += ["", f"{QUOTE_MARK if note.get('quoted') else AI_MARK}: {note['text']}"]
        if note["page"] in own:
            blocks.append((f"From page {note['page']} of the file{check}, page {{}} here", own[note["page"]]))
        else:
            blocks.append(f"From page {note['page']} of the file{check}")
    return _text_pages(font, f"{AI_MARK} notes - {name}", blocks)


def _headings(folder, passages, first_page_of):
    """(title, final page) for the parts of one file: its sections, or its page titles."""
    found = sections.read(folder)["sections"]
    if found:
        return [(s["name"], first_page_of[s["first_page"]]) for s in found if s["first_page"] in first_page_of]
    titles, last = [], None
    for passage in passages:
        title = passage.get("title")
        if title and title != last and passage["page"] in first_page_of:
            titles.append((title, first_page_of[passage["page"]]))
            last = title
    return titles


def _source(name, folder, passages, font, ai=()):
    """One file as {"pages", "document" (its open PDF or None), "warnings"}. Each page is a
    dict: "page" (the file's own number), "text", and either "original" (an index into the
    document) or "laid" (lines to draw) with a "heading"."""
    texts = defaultdict(list)
    for passage in passages:
        texts[passage["page"]].append("\n".join(
            line for line in passage["text"].split("\n") if line.strip() not in scope.MARKERS))
    texts = {number: "\n".join(parts).strip() for number, parts in texts.items()}
    warnings, pages, document = [], [], None
    heard = transcript.is_transcript(name)
    shown = folder / "source.pdf"
    if not heard and shown.exists():
        try:
            document = pdfium.PdfDocument(shown)
            if document.get_formtype():  # filled-in forms are drawn into the page, or they are lost
                document.init_forms()
                for index in range(len(document)):
                    page = document[index]  # held: unheld, it is freed before it is flattened
                    pdfium.raw.FPDFPage_Flatten(page.raw, pdfium.raw.FLAT_PRINT)
            pictures = []
            for index in range(len(document)):
                own = document[index].get_textpage().get_text_range()
                if len("".join(own.split())) < FEW_CHARS:
                    pictures.append(index + 1)
                pages.append({"page": index + 1, "original": index, "text": texts.get(index + 1, "")})
            if pictures:
                unread = [n for n in pictures if not texts.get(n)]
                warnings.append(
                    f"{name}: {len(pictures)} of its pages have little or no text of their own (pictures, "
                    "scans or title slides), so the PDF's own search (Ctrl+F) may find nothing on them. "
                    "The index and the web page's search use the text the app read from them"
                    + (f", and nothing was read from page {', '.join(map(str, unread))}." if unread else "."))
        except Exception:
            document, pages = None, []
    if not pages:
        times = transcript.times(folder) if heard else {}
        unit = "Part" if heard else "Page"
        if heard:
            warnings.append(f"{name}: included as its transcript text. The sound or video is not in the file, "
                            "and a transcript can mishear names, numbers and terms.")
        else:
            warnings.append(f"{name}: its original pages could not be used, so only the text the app saved "
                            "is included. Layout, pictures and diagrams are missing.")
        for number in sorted({*texts, *times}):
            heading = f"{name} - {unit} {number}"
            if number in times:
                heading += f" ({transcript.clock(times[number][0])} to {transcript.clock(times[number][1])})"
            text = texts.get(number) or "(No text was read from this part.)"
            for laid in _text_pages(font, heading, text.split("\n")):
                pages.append({"page": number, "heading": heading, "laid": laid, "text": text})
                text = ""  # a part that runs on is indexed and shown once
    notes = []
    for record in structured_pages(folder) or []:
        found = [mathtext.readable(n) for n in record.get("notes", []) if n.startswith(EXTRA_NOTES)]
        if found:
            notes.append((record["page"], found))
    if notes and document:
        heading = f"{name} - speaker notes and comments"
        blocks = [f"Page {number}: {note}" for number, found in notes for note in found]
        for laid in _text_pages(font, heading, blocks):
            text = "\n".join(line for _, size, line, _ in laid if size == 10)
            pages.append({"page": None, "heading": heading, "laid": laid, "text": text})
    if ai:
        own = {}
        for offset, page in enumerate(pages):
            own.setdefault(page["page"], offset)
        for laid in _note_pages(font, name, ai, own):
            pages.append({"page": None, "heading": f"{AI_MARK} notes - {name}", "laid": laid, "text": "",
                          "ai": True})
    return {"name": name, "pages": pages, "document": document, "warnings": warnings}


def keywords(texts, titles):
    """[(word or two-word phrase, [pages])] in alphabetical order, from {page: text}. No
    model: every word that is not a common English one and not on too many of the pages,
    and each pair of such words found side by side on two pages or more."""
    words, phrases, spelled = defaultdict(set), defaultdict(set), defaultdict(Counter)
    for page, text in texts.items():
        for stretch in re.split(r"[^\w'\u2019 \-]+", re.sub(r"(?:https?://|www\.)\S+", " ", text)):
            before = None
            for word in stretch.split():
                word = re.sub(r"['\u2019]s$", "", word.strip("-'\u2019_"))
                key = word.casefold()
                usable = (key not in STOP and any(c.isalpha() for c in word)
                          and (len(word) > 2 or (len(word) == 2 and word.isupper())))
                if not usable:
                    before = None
                    continue
                words[key].add(page)
                spelled[key][word] += 1
                if before:
                    phrases[f"{before} {key}"].add(page)
                before = key
    for key in [k for k in words if k.endswith("s") and k[:-1] in words]:  # plurals with the singular
        words[key[:-1]] |= words.pop(key)

    def shown(key):
        # The commonest spelling; small letters where the word is also written so.
        return " ".join(min(spelled[k], key=lambda w: (not w.islower(), -spelled[k][w], w)) for k in key.split())

    most = max(8, int(len(texts) * TOO_COMMON))
    titled = {w.casefold() for title in titles for w in re.findall(r"\w+", title)}
    entries = [(shown(k), sorted(p)) for k, p in words.items() if len(p) <= most or k in titled]
    entries += [(shown(k), sorted(p)) for k, p in phrases.items() if 2 <= len(p) <= most]
    return sorted(entries, key=lambda entry: (entry[0].casefold(), entry[0]))


def _ranges(pages):
    """[(first, last)] runs of consecutive pages."""
    runs = []
    for page in pages:
        if runs and page == runs[-1][1] + 1:
            runs[-1][1] = page
        else:
            runs.append([page, page])
    return runs


def page_list(pages):
    """"1, 3-5" for {1, 3, 4, 5}."""
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in _ranges(sorted(pages)))


def _index_pages(font, entries):
    """The index in three columns: each page a list of (x, y, size, text, page linked to)."""
    columns, gap, size = 3, 14, 8
    width = (WIDTH - 2 * MARGIN - gap * (columns - 1)) / columns
    pages, items = [], []
    column, y = 0, 0

    def new_page():
        nonlocal items, column, y
        items = []
        pages.append(items)
        column, y = 0, HEIGHT - MARGIN - 40
        items.append((MARGIN, HEIGHT - MARGIN - 14, 14, "Index", None))
        items.append((MARGIN, HEIGHT - MARGIN - 27, 8,
                      "Words found on very many pages are left out: use the PDF's search for those.", None))

    def down():
        nonlocal column, y
        y -= size * 1.35
        if y < MARGIN:
            column, y = column + 1, HEIGHT - MARGIN - 40 - size * 1.35
            if column == columns:
                new_page()
                y -= size * 1.35

    new_page()
    for term, where in entries:
        down()
        left = lambda: MARGIN + column * (width + gap)
        lines = font.wrap(term, size, width)
        for line in lines[:-1]:
            items.append((left(), y, size, line, None))
            down()
        items.append((left(), y, size, lines[-1], None))
        x = font.width(lines[-1], size) + 6
        runs = _ranges(where)
        for position, (first, last) in enumerate(runs):
            label = str(first) if first == last else f"{first}-{last}"
            label += "," if position < len(runs) - 1 else ""
            wide = font.width(label, size)
            if x + wide > width:
                down()
                x = 10
            items.append((left() + x, y, size, label, first))
            x += wide + 3
    return pages


def _contents_pages(font, rows, warnings):
    """rows: (indent, title, key). Each page a list of (x, y, size, text, key or None)."""
    pages, items, y = [], [], 0

    def line(size, indent, text, key=None, number=None):
        nonlocal items, y
        if not pages or y < MARGIN + 25:
            items = []
            pages.append(items)
            y = HEIGHT - MARGIN
        y -= size * 1.45
        items.append((MARGIN + indent, y, size, text, key))
        if number is not None:
            items.append((WIDTH - MARGIN - 30, y, size, number, key))

    line(16, 0, "Contents")
    for indent, title, key in rows:
        wrapped = font.wrap(title, 10, WIDTH - 2 * MARGIN - indent - 40)
        for text in wrapped[:-1]:
            line(10, indent, text, key)
        line(10, indent, wrapped[-1], key, key)
    if warnings:
        line(10, 0, "")
        line(12, 0, "Not included, or included only in part")
        for warning in warnings:
            for text in font.wrap(warning, 9, WIDTH - 2 * MARGIN - 10):
                line(9, 10, text)
    return pages


def _see_also(index, laid, y, cited):
    """Links between topics, found by the code and not the model: other pages that share a
    rare indexed word with the note above the line at y."""
    above = []
    for other, _, line, _ in reversed([item for item in laid if item[0] > y]):
        above.insert(0, line)
        if line.startswith((f"{AI_MARK}: ", f"{QUOTE_MARK}: ")):
            break
    said = " ".join(above).casefold()
    pages = []
    for term, where in sorted(index, key=lambda entry: (len(entry[1]), -len(entry[0]))):
        if 2 <= len(where) <= 4 and re.search(rf"\b{re.escape(term.casefold())}\b", said):
            pages += [p for p in where if p != cited and p not in pages]
    return f"; same words on {', '.join(map(str, sorted(pages[:3])))}" if pages else ""


def _plan(notes, names, left_out, font, ai):
    """Everything both kinds of file share. notes: search.notes(); names: the ticked files;
    left_out: (name, why) for files that are not among the notes."""
    warnings = [f"{name}: {why}" for name, why in left_out]
    sources = []
    for name in sorted(set(names)):
        if name not in notes:
            warnings.append(f"{name}: not included. These notes are no longer added.")
            continue
        folder, passages = notes[name]
        try:
            source = _source(name, folder, passages, font, ai.get(name, ()))
        except (OSError, ValueError, KeyError, TypeError, pdfium.PdfiumError) as error:
            warnings.append(f"{name}: not included. Its saved files could not be read ({error}).")
            continue
        warnings += source["warnings"]
        sources.append(dict(source, folder=folder, passages=passages))
    if not sources:
        raise ValueError("There is nothing to put in the file. Tick at least one set of notes.")
    lost = {c for s in sources for p in s["pages"] for c in p["text"]
            + "".join(note[2] for note in p.get("laid", ())) if not c.isspace() and not font.has(c)}
    if lost:
        kinds = "1 kind of character" if len(lost) == 1 else f"{len(lost)} kinds of character"
        warnings.append(f"{kinds} cannot be drawn on the pages made for this file "
                        f"and {'shows' if len(lost) == 1 else 'show'} there as \"?\". Original pages are not affected.")
    # The contents' length does not depend on the numbers in it, so it is laid out twice.
    rows = []
    for number, source in enumerate(sources):
        rows.append((0, source["name"], (number, None)))
        own = {}
        for offset, page in enumerate(source["pages"]):
            if page["page"] is not None:
                own.setdefault(page["page"], offset)
        source["headings"] = _headings(source["folder"], source["passages"], own)
        rows += [(16, title, (number, offset)) for title, offset in source["headings"]]
        for wanted, label in ((False, "Speaker notes and comments"), (True, f"{AI_MARK} notes")):
            offset = next((i for i, page in enumerate(source["pages"])
                           if page["page"] is None and bool(page.get("ai")) == wanted), None)
            if offset is not None:
                rows.append((16, label, (number, offset)))
    front = len(_contents_pages(font, rows, warnings))
    starts, next_page = [], front + 1
    for source in sources:
        starts.append(next_page)
        next_page += len(source["pages"])
    final = lambda key: starts[key[0]] + (key[1] or 0)
    contents = [[(x, y, size, str(final(text)) if isinstance(text, tuple) else text,
                  None if key is None else final(key)) for x, y, size, text, key in page]
                for page in _contents_pages(font, rows, warnings)]
    texts = {starts[n] + i: page["text"] for n, source in enumerate(sources)
             for i, page in enumerate(source["pages"])}
    titles = [p["title"] for s in sources for p in s["passages"] if p.get("title")]
    index = keywords(texts, titles)
    for number, source in enumerate(sources):  # now that the pages are counted
        for page in source["pages"]:
            if "laid" not in page:
                continue
            laid = []
            for y, size, line, link in page["laid"]:
                target = None if link is None else starts[number] + link
                if target:
                    line = line.format(target) + _see_also(index, page["laid"], y, target)
                laid.append((y, size, line, target))
            page["laid"] = laid
    return {"sources": sources, "starts": starts, "front": front, "contents": contents,
            "rows": [(indent, title, final(key)) for indent, title, key in rows],
            "index": index, "warnings": warnings}


def _unicode_map(cmap):
    """{glyph code: text} from a ToUnicode map as PDFium writes it."""
    found = {}
    text = lambda h: bytes.fromhex(h.decode()).decode("utf-16-be", "replace")
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", cmap, re.S):
        for code, value in re.findall(rb"<(\w+)>\s*<(\w+)>", block):
            found[int(code, 16)] = text(value)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", cmap, re.S):
        for first, last, value in re.findall(rb"<(\w+)>\s*<(\w+)>\s*(<\w+>|\[.*?\])", block, re.S):
            codes = range(int(first, 16), int(last, 16) + 1)
            if value.startswith(b"["):
                values = [text(v) for v in re.findall(rb"<(\w+)>", value)]
            else:
                start = text(value[1:-1])
                values = [start[:-1] + chr(ord(start[-1]) + n) for n in range(len(codes))]
            found.update(zip(codes, values))
    return found


def _fix_search(writer, pages, font, drawn):
    """Make the text of the pages made here searchable as typed. Where two characters share a
    shape in a font (in Arial: space and no-break space, hyphen and soft hyphen), PDFium records
    the one that was not written, and Ctrl+F then misses the words. Each such entry is put back
    to the character drawn on these pages that looks the same."""
    if not font.measure:
        return
    from PIL import ImageFont
    # Basic layout draws the glyph the font has for one character, with no shaping rules.
    plain = ImageFont.truetype(font.path, 100, layout_engine=ImageFont.Layout.BASIC)
    shape = lambda c: (plain.getlength(c), bytes(plain.getmask(c)))
    written = {shape(c): c for c in sorted(drawn, reverse=True)}
    done = set()
    for number in pages:
        for reference in writer.pages[number]["/Resources"]["/Font"].values():
            entry = reference.get_object()
            if "/ToUnicode" not in entry or entry.indirect_reference.idnum in done:
                continue
            done.add(entry.indirect_reference.idnum)
            stream = entry["/ToUnicode"].get_object()
            found = _unicode_map(stream.get_data())
            wrong = {code: written[shape(value)] for code, value in found.items()
                     if len(value) == 1 and value not in drawn and shape(value) in written}
            if not wrong:
                continue
            found.update(wrong)
            lines = [f"<{code:04X}> <{value.encode('utf-16-be').hex().upper()}>"
                     for code, value in sorted(found.items())]
            blocks = [lines[i:i + 100] for i in range(0, len(lines), 100)]
            cmap = ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
                    "/CMapName /Adobe-Identity-H def\n/CMapType 2 def\n"
                    "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
                    + "".join(f"{len(b)} beginbfchar\n" + "\n".join(b) + "\nendbfchar\n" for b in blocks)
                    + "endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n")
            stream.set_data(cmap.encode("ascii"))


def _pdf(plan, font):
    try:  # imported here so that the app still starts, and makes web pages, without it
        from pypdf import PdfReader, PdfWriter
        from pypdf.annotations import Link
    except ImportError:
        raise ValueError("The PDF needs one more package. In the converter's Python, run: "
                         "pip install -r requirements.txt. The web page works without it.") from None
    index = _index_pages(font, plan["index"])
    links = []  # (page, rectangle, page linked to), numbered from 0, 0 and 1
    ours = []  # the pages made here, numbered from 0
    with pdfium.PdfDocument.new() as out:
        writer = _Writer(out, font)

        def made(items):
            page = out.new_page(WIDTH, HEIGHT)
            ours.append(len(out) - 1)
            for x, y, size, text, target in items:
                writer.text(page, x, y, text, size)
                if target is not None:
                    links.append((len(out) - 1, (x - 1, y - 2, x + font.width(text, size) + 1, y + size), target))
            writer.number(page, len(out))
            page.gen_content()

        for items in plan["contents"]:
            made(items)
        for source in plan["sources"]:
            for entry in source["pages"]:
                if "original" in entry:
                    out.import_pages(source["document"], [entry["original"]])
                    page = out[len(out) - 1]
                    writer.number(page, len(out))
                    page.gen_content()
                else:
                    made([(MARGIN, y, size, line, link) for y, size, line, link in entry["laid"]])
        first_index = len(out) + 1
        for items in index:
            made(items)
        total = len(out)
        drawn = io.BytesIO()
        out.save(drawn)

    # PDFium cannot write bookmarks or links, so they are added afterwards.
    result = PdfWriter(clone_from=PdfReader(drawn))
    result.add_outline_item(title="Contents", page_number=0)
    for source, start in zip(plan["sources"], plan["starts"]):
        parent = result.add_outline_item(title=source["name"], page_number=start - 1)
        for title, offset in source["headings"]:
            result.add_outline_item(title=title, page_number=start - 1 + offset, parent=parent)
    result.add_outline_item(title="Index", page_number=first_index - 1)
    for page, rectangle, target in links:
        result.add_annotation(page, Link(rect=rectangle, target_page_index=target - 1))
    _fix_search(result, ours, font, writer.drawn)
    whole = io.BytesIO()
    result.write(whole)
    return whole.getvalue(), total


_STYLE = """body{font:16px/1.45 system-ui,sans-serif;max-width:60rem;margin:0 auto;padding:0 1rem 4rem}
header{position:sticky;top:0;background:#fff;padding:.6rem 0;border-bottom:1px solid #ccc}
input{font:inherit;width:100%;box-sizing:border-box;padding:.5rem}
#results{max-height:45vh;overflow:auto;margin:.4rem 0 0;padding-left:1.2rem}
section{border-top:2px solid #ddd;padding-top:.5rem;margin-top:1.5rem;scroll-margin-top:6rem}
img{max-width:100%;border:1px solid #ccc}pre{white-space:pre-wrap;font:inherit}
.sub{margin-left:1.5rem}#index{columns:3 15rem}#index p{margin:0;break-inside:avoid}mark{background:#fd6}
.ai{border-left:.4rem solid #7a4fbf;padding-left:1rem;background:#f5f0fc}"""

_SCRIPT = """const pages=[...document.querySelectorAll("section[data-page]")].map(s=>(
{id:s.id,name:s.querySelector("h2").textContent,box:s.querySelector("pre"),text:s.querySelector("pre").textContent}));
const box=document.getElementById("q"),list=document.getElementById("results"),count=document.getElementById("count");
const fold=t=>t.toLowerCase();
function mark(page,words){page.box.textContent="";let rest=page.text;const low=fold(rest);let at=0;
for(;;){let best=-1,length=0;for(const w of words){const i=low.indexOf(w,at);if(i>=0&&(best<0||i<best)){best=i;length=w.length}}
if(best<0)break;page.box.append(rest.slice(at,best));const m=document.createElement("mark");
m.textContent=rest.slice(best,best+length);page.box.append(m);at=best+length}page.box.append(rest.slice(at))}
function search(){const words=fold(box.value).split(/\\s+/).filter(Boolean);list.textContent="";let found=0;
for(const page of pages){const low=fold(page.text+" "+page.name);
const hit=words.length&&words.every(w=>low.includes(w));mark(page,hit?words:[]);
const d=page.box.closest("details");if(d)d.open=Boolean(hit);if(!hit)continue;found++;
const item=document.createElement("li"),link=document.createElement("a");link.href="#"+page.id;link.textContent=page.name;
const i=Math.max(low.indexOf(words[0])-60,0);item.append(link," \\u2026"+page.text.slice(i,i+140).replace(/\\s+/g," "));
list.append(item)}count.textContent=words.length?found+(found===1?" page":" pages")+" with all these words":""}
box.addEventListener("input",search);"""


def _web(plan):
    e = html.escape
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">'
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; '
             'style-src \'unsafe-inline\'; script-src \'unsafe-inline\'">'
             '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Exam file</title>'
             f'<style>{_STYLE}</style></head><body>'
             '<header><input id="q" type="search" placeholder="Search all pages" aria-label="Search all pages">'
             '<div id="count"></div><ol id="results"></ol></header>'
             '<p><a href="#contents">Contents</a> | <a href="#keywords">Index</a></p>'
             '<h1 id="contents">Contents</h1>']
    parts += [f'<div{" class=sub" if indent else ""}><a href="#p{page}">{e(title)}</a> &middot; {page}</div>'
              for indent, title, page in plan["rows"]]
    if plan["warnings"]:
        parts.append("<h2>Not included, or included only in part</h2><ul>"
                     + "".join(f"<li>{e(w)}</li>" for w in plan["warnings"]) + "</ul>")
    for source, start in zip(plan["sources"], plan["starts"]):
        for offset, entry in enumerate(source["pages"]):
            number = start + offset
            title = entry.get("heading") or f"{source['name']} - page {entry['page']}"
            kind = ' class="ai"' if entry.get("ai") else ""
            parts.append(f'<section id="p{number}"{kind} data-page="{number}"><h2>{number}. {e(title)}</h2>')
            if "original" in entry:
                picture = io.BytesIO()
                image = source["document"][entry["original"]].render(scale=1.5, may_draw_forms=False).to_pil()
                image.convert("RGB").save(picture, "JPEG", quality=75)
                data = base64.b64encode(picture.getvalue()).decode()
                parts.append(f'<img loading="lazy" alt="Page {number}" src="data:image/jpeg;base64,{data}">'
                             f'<details><summary>Text of this page</summary><pre>{e(entry["text"])}</pre></details>')
            else:
                text = entry["text"] or "\n".join(line for _, size, line, _ in entry["laid"] if size == 10)
                parts.append(f"<pre>{e(text)}</pre>")
            parts.append("</section>")
    parts.append('<h1 id="keywords">Index</h1><div id="index">')
    for term, where in plan["index"]:
        links = ", ".join(f'<a href="#p{a}">{a if a == b else f"{a}-{b}"}</a>' for a, b in _ranges(where))
        parts.append(f"<p>{e(term)} {links}</p>")
    parts.append(f"</div><script>{_SCRIPT}</script></body></html>")
    return "".join(parts).encode("utf-8", "replace"), plan["starts"][-1] + len(plan["sources"][-1]["pages"]) - 1


def build(kind, notes, names, left_out=(), ai=None):
    """(the file's bytes, number of numbered pages, what was left out or changed). kind:
    "pdf" or "html"; notes: search.notes(); names: the ticked files; ai: {file: notes written
    earlier by the model} to put after each file. No model is used here."""
    font = _Font()
    with pdfdoc._lock:  # PDFium may not be called from two threads at once
        plan = _plan(notes, names, left_out, font, ai or {})
        try:
            data, pages = _pdf(plan, font) if kind == "pdf" else _web(plan)
        finally:
            for source in plan["sources"]:
                if source["document"]:
                    source["document"].close()
    return data, pages, plan["warnings"]
