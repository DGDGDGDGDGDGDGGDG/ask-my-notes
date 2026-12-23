"""A file's sections: named runs of pages, taken only from the file itself.

Tried in order: PDF bookmarks, Word "Heading 1" paragraphs, PowerPoint sections, divider
pages. A method's result is used only if it passes `reliable`; otherwise the file has no
sections, which is better than wrong ones.
"""
import json
import os
import re
import statistics
import unicodedata
import zipfile
from xml.etree import ElementTree

import pdfdoc

FILE = "sections.json"
DIVIDER_WORDS = 15  # a divider page has fewer words than this
DIVIDER_SCALE = 1.3  # and its largest type is this much bigger than a usual page's largest
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
P14 = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"


class Unlocated(Exception):
    """A Word heading could not be placed on a page."""


def section_id(name, first_page):
    """The same for the same name and first page, so it survives adding the file again."""
    slug = re.sub(r"[\W_]+", "-", unicodedata.normalize("NFKC", name).casefold()).strip("-")
    return f"{slug or 'section'}-{first_page}"


def runs(starts, pages):
    """Sections from (name, first page) pairs: each runs up to the page before the next."""
    starts = sorted(starts, key=lambda s: s[1])
    ends = [first - 1 for _, first in starts[1:]] + [pages]
    return [{"id": section_id(name, first), "name": name, "first_page": first, "last_page": last}
            for (name, first), last in zip(starts, ends)]


def reliable(found, pages):
    """Two or more named sections, each at least two pages long except possibly the last."""
    return (len(found) >= 2 and all(s["name"] and 1 <= s["first_page"] <= pages for s in found)
            and all(s["last_page"] - s["first_page"] >= 1 for s in found[:-1])
            and found[-1]["last_page"] >= found[-1]["first_page"])


def from_bookmarks(path, pages):
    """Candidates, one for each bookmark level, shallowest first. Below the top level a section
    also ends where its parent does, and a higher bookmark with nothing under it is a section
    of its own. A parent's opening pages are left in no section."""
    marks = pdfdoc.bookmarks(path)
    for level in sorted({level for level, _, _ in marks}):
        own, above, stops = [], [], []
        for i, (depth, name, page) in enumerate(marks):
            if depth == level:
                own.append((name, page))
            elif depth < level:
                stops.append(page)
                if i + 1 == len(marks) or marks[i + 1][0] <= depth:
                    above.append((name, page))
        if not all(name and page for name, page in own + above) or not all(stops):
            continue
        found = runs(own + above, pages)
        for section in found:
            later = [page for page in stops if page > section["first_page"]]
            section["last_page"] = min([section["last_page"], *(page - 1 for page in later)])
        # A title or closing page bookmarked above this level is too short to be a section.
        short = {section_id(name, page) for name, page in above}
        yield [s for s in found[:-1] if s["id"] not in short or s["last_page"] > s["first_page"]] + found[-1:]


def xml(archive, name):
    return ElementTree.fromstring(archive.read(name))


def word_headings(path):
    """The text of each "Heading 1" paragraph, in order."""
    with zipfile.ZipFile(path) as archive:
        if "word/styles.xml" not in archive.namelist():
            return []
        styles = {style.get(f"{W}styleId") for style in xml(archive, "word/styles.xml").iter(f"{W}style")
                  if (name := style.find(f"{W}name")) is not None
                  and name.get(f"{W}val", "").casefold() == "heading 1"}
        headings = []
        for paragraph in xml(archive, "word/document.xml").iter(f"{W}p"):
            style = paragraph.find(f"{W}pPr/{W}pStyle")
            if style is not None and style.get(f"{W}val") in styles:
                text = "".join(node.text or "" if node.tag == f"{W}t" else " " for node in paragraph.iter()
                               if node.tag in (f"{W}t", f"{W}tab", f"{W}br"))
                if text.strip():
                    headings.append(" ".join(text.split()))
    return headings


def plain_line(line):
    """A line ready to compare with a heading: numbering such as "2.1" in front is dropped."""
    line = " ".join(unicodedata.normalize("NFKC", line).casefold().split())
    return re.sub(r"^(\d+[.)]?)+ ", "", line)


def from_word(path, lines):
    """Heading names placed on the pages of the PDF copy, which has no styles of its own."""
    starts, after = [], 1
    for heading in word_headings(path):
        wanted = plain_line(heading)
        on = [n for n, page in enumerate(lines, 1)
              if n >= after and any(plain_line(text) == wanted for text, _, _ in page)]
        # Found on pages that are not next to each other: which one is the heading is a guess.
        if not on or on != list(range(on[0], on[0] + len(on))):
            raise Unlocated(heading)
        starts.append((heading, on[0]))
        after = on[0]
    return runs(starts, len(lines)) if starts else []


def from_powerpoint(path, pages):
    with zipfile.ZipFile(path) as archive:
        presentation = xml(archive, "ppt/presentation.xml")
    order = {slide.get("id"): number
             for number, slide in enumerate(presentation.iterfind(f"{P}sldIdLst/{P}sldId"), 1)}
    starts = []
    for section in presentation.iter(f"{P14}section"):
        numbers = [order[s.get("id")] for s in section.iter(f"{P14}sldId") if s.get("id") in order]
        if numbers:
            starts.append((section.get("name", "").strip(), min(numbers)))
    return runs(starts, pages) if starts else []


def from_dividers(lines):
    """Pages holding only a few words in very large type. The first and last pages are left
    out: they are title and closing pages."""
    largest = {n: max(size for _, size, _ in page) for n, page in enumerate(lines, 1) if page}
    words = {n: sum(len(text.split()) for text, _, _ in lines[n - 1]) for n in largest}
    usual = [size for n, size in largest.items() if words[n] >= DIVIDER_WORDS]
    if not usual:
        return []
    limit = statistics.median(usual) * DIVIDER_SCALE
    starts = [(" ".join(text for text, size, _ in lines[n - 1] if size >= largest[n] * 0.95), n)
              for n in largest if 1 < n < len(lines) and words[n] < DIVIDER_WORDS and largest[n] >= limit]
    return runs(starts, len(lines)) if starts else []


def candidates(original, shown, lines):
    """(method, sections) for each method that found something, in order of preference."""
    kind = original.suffix.casefold()
    if kind == ".pdf":
        for found in from_bookmarks(shown, len(lines)):
            yield "bookmarks", found
    elif kind == ".docx":
        yield "word-headings", from_word(original, lines)
    elif kind == ".pptx":
        yield "pptx-sections", from_powerpoint(original, len(lines))
    yield "dividers", from_dividers(lines)


def find(original, shown, lines=None):
    """The sections of a file. shown is the PDF whose pages are shown (the file itself, or the
    copy of a Word or PowerPoint file); lines is pdfdoc.page_lines(shown), if already read."""
    try:
        lines = pdfdoc.page_lines(shown) if lines is None else lines
        for method, found in candidates(original, shown, lines):
            if reliable(found, len(lines)):
                return {"method": method, "sections": found}
    except Unlocated as heading:
        print(f"No sections: the heading {heading} could not be placed on one page.")
    except Exception as error:  # sections are extra detail: never stop a file being added
        print(f"No sections: {original.name} could not be checked for them ({error}).")
    return {"method": "none", "sections": []}


def write(out, result):
    """Replace the file in one step, so that a stopped write cannot leave half of it."""
    new = out / "sections.tmp"
    new.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(new, out / FILE)


def read(out):
    """A file's saved sections. A damaged record reads as unknown, so it cannot stop a search."""
    path = out / FILE
    if not path.exists():
        return {"method": "none", "sections": []}
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(result["method"], str) and all(
                isinstance(s["id"], str) and isinstance(s["name"], str)
                and type(s["first_page"]) is int and type(s["last_page"]) is int
                for s in result["sections"]):
            return result
    except (ValueError, KeyError, TypeError, RecursionError):
        pass
    return {"method": "unknown", "sections": []}


def section_of(result, page):
    """The id of the section holding a page, or None."""
    return next((s["id"] for s in result["sections"] if s["first_page"] <= page <= s["last_page"]), None)
