"""The few PDF jobs the converter's output does not cover, done with pypdfium2: whether a file
can be opened, how many pages it has, and a picture of a page."""
import ctypes
import html
import io
import re
import threading
import unicodedata

import pypdfium2 as pdfium

SHORT_QUOTE = 5  # a quote of fewer words must be whole lines of the page to be marked

SCALE = 2  # page pictures are twice the PDF's size; cached transcripts were made at this size
_lock = threading.Lock()  # PDFium may not be called from two threads at once


def problem(path):
    """Why a PDF cannot be read, or None."""
    try:
        count = page_count(path)
    except Exception as error:
        if "password" in str(error).lower():
            return "it is password-protected. Save a copy without the password and add that."
        return "it is damaged or not really a PDF."
    return None if count else "it has no pages."


def page_count(path):
    with _lock, pdfium.PdfDocument(path) as document:
        return len(document)


def page_png(path, number):
    """PNG bytes of one page, numbered from 1."""
    with _lock, pdfium.PdfDocument(path) as document:
        if not 1 <= number <= len(document):
            raise ValueError("No such page.")
        image = document[number - 1].render(scale=SCALE).to_pil()
    png = io.BytesIO()
    image.save(png, "PNG")
    return png.getvalue()


def page_text(path, number):
    """The PDF's own text of one page. Notes are read by the converter, not with this."""
    with _lock, pdfium.PdfDocument(path) as document:
        return document[number - 1].get_textpage().get_text_range().replace("\r\n", "\n")


def bookmarks(path):
    """The PDF's bookmarks as (level, title, page number or None), in the file's order."""
    with _lock, pdfium.PdfDocument(path) as document:
        found = []
        for mark in document.get_toc():
            target = mark.get_dest()
            index = None if target is None else target.get_index()
            found.append((mark.level, mark.get_title().strip(), None if index is None else index + 1))
        return found


def page_lines(path):
    """For each page, its lines of text as (text, type size, number of letters)."""
    with _lock, pdfium.PdfDocument(path) as document:
        pages = []
        for page in document:
            text = page.get_textpage()
            lines, chars, sizes = [], [], []
            for index in range(text.count_chars() + 1):
                last = index == text.count_chars()
                char = "\n" if last else chr(pdfium.raw.FPDFText_GetUnicode(text, index))
                if char in "\r\n":
                    if sizes:
                        # PDFium gives UTF-16 units, so join the halves of characters such as emoji.
                        line = "".join(chars).encode("utf-16", "surrogatepass").decode("utf-16", "ignore")
                        lines.append((" ".join(line.split()), round(max(sizes), 1), len(sizes)))
                    chars, sizes = [], []
                    continue
                chars.append(char)
                if not char.isspace() and (char.isprintable() or "\ud800" <= char <= "\udfff"):
                    _, bottom, _, top = text.get_charbox(index, loose=True)
                    sizes.append(top - bottom)
            pages.append(lines)
        return pages


_DASHES = "-\u2010\u2012\u2013\u2212"
_SPELLED = {"\u2264": "<=", "\u2265": ">=", "\u2260": "!=", "\u2192": "->"}


CONTRAST = 24  # grey levels: text differing less than this from what is around it cannot be seen
COLOUR = 96  # unless one colour differs this much: red on green is grey on grey, and is read
TINY = 2  # points: smaller type cannot be read; chart labels a little larger can be, zoomed
HIDDEN_LETTERS = 8  # fewer than this is a stray mark, not text


def hidden_lines(path):
    """{page number: the first line of text on it that cannot be seen}: the same colour as
    what is behind it, not painted, too small to read, or outside the page."""
    found = {}
    with _lock, pdfium.PdfDocument(path) as document:
        for number, page in enumerate(document, 1):
            picture = page.render(scale=1).to_pil().convert("RGB")
            width, height = picture.size
            text = page.get_textpage()
            chars, boxes, sizes = [], [], []
            for index in range(text.count_chars() + 1):
                char = ("\n" if index == text.count_chars()
                        else chr(pdfium.raw.FPDFText_GetUnicode(text, index)))
                if char not in "\r\n":
                    chars.append(char)
                    if not char.isspace() and char.isprintable():
                        left, bottom, right, top = text.get_charbox(index, loose=True)
                        xs, ys = zip(*(_on_picture(page, picture.size, x, y)
                                       for x, y in ((left, bottom), (right, top))))
                        boxes.append((min(xs), min(ys), max(xs), max(ys)))
                        sizes.append(top - bottom if right - left else 0)
                    continue
                if len(boxes) >= HIDDEN_LETTERS:
                    box = (max(0, min(b[0] for b in boxes)), max(0, min(b[1] for b in boxes)),
                           min(width, max(b[2] for b in boxes)), min(height, max(b[3] for b in boxes)))
                    outside = box[0] >= box[2] or box[1] >= box[3]
                    if outside or max(sizes) < TINY or _flat(picture.crop(box)):
                        found[number] = " ".join("".join(chars).split())
                        break
                chars, boxes, sizes = [], [], []
    return found


def _flat(picture):
    low, high = picture.convert("L").getextrema()
    return high - low < CONTRAST and all(high - low < COLOUR for low, high in picture.getextrema())


def _on_picture(page, size, x, y):
    """Where a point of the page falls on its picture, whatever its rotation and crop."""
    across, down = ctypes.c_int(), ctypes.c_int()
    pdfium.raw.FPDF_PageToDevice(page, 0, 0, size[0], size[1], 0, x, y, across, down)
    return across.value, down.value


def _mathematical(inside):
    """Whether what stands just inside a bracket is a number, a sign or a letter on its own,
    as in [0,1), f(x) and (-inf, 0], and not a word."""
    return bool(inside) and (inside[0].isdigit() or inside[0] in _DASHES + "+\u221e"
                             or inside[0].isalpha() and not inside[1:2].isalpha())


def _sign(text, i):
    """What the character at i adds to the meaning of the words or numbers beside it, or ""."""
    char = text[i]
    before, after = text[:i].rsplit("\n", 1)[-1], text[i + 1:].split("\n", 1)[0]
    near, far = before.rstrip()[-1:], after.lstrip()[:1]  # the closest ones that are not spaces
    if char in _DASHES or char == "+":
        if not before.strip() and after[:1].isspace():
            return ""  # a list bullet
        if char == "+" or after[:1] == ">":
            return "+" if char == "+" else "-"
        sign = (far.isdigit()  # -20, 10-20, rate-5
                or near.isdigit() and far.isalnum() and before[-1:].isspace()  # 5 - x
                or re.search(r"(?<!\w)\w\s*$", before) and re.match(r"\s*\w(?!\w)", after)  # a - b
                or not before[-1:].isalnum() and after[:1].isalnum())  # -x, = -kt
        return "-" if sign else ""
    if char in ".,:/*":
        between = near.isdigit() and far.isdigit()  # 3.5, 1/2
        between = between or char in "/*" and near.isalnum() and far.isalnum()  # a/b
        leading = char == "." and after[:1].isdigit() and not before[-1:].isalnum()  # .5
        return char if between or leading else ""
    if char == "!":  # n!, !x, !=, and also the end of an exclamation
        return char if before[-1:].isalnum() or before[-1:] in (")", "]") or (
            after[:1] == "=" or after[:1].isalnum()) else ""
    if char == "#":  # C#, #5, but not a Markdown heading
        return char if before[-1:].isalnum() or after[:1].isdigit() else ""
    if char in "([":
        return char if _mathematical(after.lstrip()) else ""
    if char in ")]":
        inside = before.rstrip()
        word = re.search(r"\w*$", inside)[0]
        return char if inside[-1:].isdigit() or len(word) == 1 or inside[-1:] in ("\u221e", ")", "]") else ""
    if char in "%\u2030$\u00a3\u20ac\u00a5" or char != "|" and unicodedata.category(char) == "Sm":
        return _SPELLED.get(char, char)
    return ""


def _raised(string):
    """The digits of a run of text, and which characters are raised or lowered: x\u00b2 is not
    x2, though the words read the same."""
    found = []
    for char in string:
        kind = unicodedata.decomposition(char).split(" ")[0]
        if kind in ("<super>", "<sub>"):
            found.append(("^" if kind == "<super>" else "_") + unicodedata.normalize("NFKC", char))
        elif char.isdigit():
            found.append(char)
    return "".join(found)


def _signs(text, start, end):
    return "".join(_sign(text, i) for i in range(start, end))


def _places(text, splits, quote):
    """(start, end) in the page's text of each place the quote stands: the same words in order,
    with the same signs and number marks between and beside them. A word split at the end of a
    line may be read as one word or as two."""
    from find import tokens  # here, as find imports this module in turn
    wanted = tokens(quote)
    words = tokens(text)

    def edges(string, first, last, before, after):
        """The signs just before and just after a run of words, on the same lines."""
        head = max(before, string.rfind("\n", 0, first) + 1)
        tail = string.find("\n", last, after)
        return _signs(string, head, first), _signs(string, last, after if tail < 0 else tail)

    asked = [_signs(quote, a[2], b[1]) for a, b in zip(wanted, wanted[1:])]
    asked_edges = edges(quote, wanted[0][1], wanted[-1][2], 0, len(quote))
    asked_raised = _raised(quote[wanted[0][1]:wanted[-1][2]])
    found = []
    for first in range(len(words)):
        here, between = first, []
        for word, *_ in wanted:
            if here >= len(words):
                break
            if here > first:
                between.append(_signs(text, words[here - 1][2], words[here][1]))
            if words[here][0] == word:
                here += 1
            elif (here + 1 < len(words) and words[here][2] in splits
                  and words[here + 1][1] == words[here][2] + 1
                  and words[here][0] + words[here + 1][0] == word):
                here += 2
            else:
                break
        else:
            start, end = words[first][1], words[here - 1][2]
            before = words[first - 1][2] if first else 0
            after = words[here][1] if here < len(words) else len(text)
            if (between == asked and edges(text, start, end, before, after) == asked_edges
                    and _raised(text[start:end]) == asked_raised):
                found.append((start, end))
    return found


def _find_quote(text, splits, quote):
    """(start, end) of the only place on the page where the quote stands, or None. Other
    punctuation and line breaks do not count."""
    from find import tokens
    quote = re.sub(r"(?i)<br\s*/?>", " ", html.unescape(quote))
    quote = re.sub(r"\*\*|__|~~|`|\\(?=[<>=+\-*_#|~])", "", quote)  # Markdown, not the page's
    quote = re.sub(r"(?m)^>[ \t]+(?=[^\d\s])", "", quote)
    # A word the quote splits too may also be one word or two.
    joined = re.sub(r"(?<=[^\W\d_])-\n(?=[a-z])", "", quote)
    shortest = len(tokens(joined))
    if shortest < 2:  # one word could be anywhere
        return None
    found = {place for reading in {quote, joined} for place in _places(text, splits, reading)}
    if len(found) != 1:
        return None
    (start, end), = found
    # A few words are easily found in another sentence than the one quoted, as when the quoted
    # line was read from a picture, so they are marked only where they are lines of their own.
    if shortest < SHORT_QUOTE:
        before = text[:start].rsplit("\n", 1)[-1]
        after = text[end:].split("\n", 1)[0]
        if any(char.isalnum() for char in before + after):
            return None
    return start, end


def quote_boxes(path, number, quote):
    """Where a quoted line stands on a page, as [x, y, width, height] fractions of the page
    picture, one box for each line. Empty if the page's own text does not hold it exactly
    once, with the same signs and numbers: a highlight is never a guess."""
    with _lock, pdfium.PdfDocument(path) as document:
        page = document[number - 1]
        textpage = page.get_textpage()
        # One character here for each of PDFium's, so that places in the two agree.
        chars = [chr(pdfium.raw.FPDFText_GetUnicode(textpage, i)) for i in range(textpage.count_chars())]
        # PDFium puts \x02 where a line ended in a hyphen. Before a small letter the two halves
        # may be one word, so their place is noted. Before a digit the hyphen is put back.
        kept, places, splits = [], [], set()
        split = False
        for index, char in enumerate(chars):
            if char in "\x02\xad\ufffe":
                split = True
                continue
            if split and char in "\r\n":
                continue
            if split:
                if char.islower():
                    splits.add(len(kept))
                kept.append("-" if char.isdigit() else " ")
                places.append(index)
                split = False
            kept.append(char)
            places.append(index)
        text = "".join(kept).replace("\r", " ")
        span = _find_quote(text, splits, quote)
        if not span:
            return []
        lines = []  # [left, bottom, right, top] in the page's own coordinates
        for index in places[span[0]:span[1]]:
            if chars[index].isspace():
                continue
            left, bottom, right, top = textpage.get_charbox(index, loose=True)
            line = lines[-1] if lines else None
            height = top - bottom
            if (line and line[1] < (bottom + top) / 2 < line[3]
                    and -height < left - line[2] < 2 * height):
                line[:] = (min(line[0], left), min(line[1], bottom),
                           max(line[2], right), max(line[3], top))
            else:
                lines.append([left, bottom, right, top])
        boxes = []
        size = 100_000  # fine enough that rounding to whole units does not show
        for left, bottom, right, top in lines:
            corners = []
            for x, y in ((left, bottom), (right, top)):
                across, down = ctypes.c_int(), ctypes.c_int()
                # Accounts for rotated and cropped pages, as the picture of the page does.
                pdfium.raw.FPDF_PageToDevice(page, 0, 0, size, size, 0, x, y,
                                             ctypes.byref(across), ctypes.byref(down))
                corners.append((across.value / size, down.value / size))
            (x1, y1), (x2, y2) = corners
            box = [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]
            if box[0] < -0.01 or box[1] < -0.01 or box[2] > 1.01 or box[3] > 1.01:
                return []  # text outside what the picture shows
            boxes.append([round(box[0], 5), round(box[1], 5),
                          round(box[2] - box[0], 5), round(box[3] - box[1], 5)])
        return boxes
