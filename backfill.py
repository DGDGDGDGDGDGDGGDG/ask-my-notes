"""Add page titles, sections, line numbers and kinds to notes saved before they were recorded.

Usage: python backfill.py (the web page also runs it when it starts)

Only what was saved for each file is used: source.pdf, pages.json and the passages. Pictures
are not read again and no model is called. Passage text is left as it is, and a detail that
cannot be recovered is stored as unknown rather than guessed.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import pdfdoc  # noqa: E402
import sections  # noqa: E402
from ingest import (DATA, body_size, clean, folder_for, is_office, kind_runs, line_kinds,  # noqa: E402
                    page_parts, page_text, read_kinds, slide_title, structured_pages, title_of)

FIELDS = ("title", "section", "lines", "kinds")
# The lines that open what pictures.py added after a page's own words.
PICTURE_MARKS = ("[Table rows]", "[Text read from the page picture]", "[Part of this page's picture")


def stripped(text):
    return [line.strip() for line in text.splitlines()]


def marked_kinds(lines):
    """Kinds told by the markers in a passage alone; lines before any marker are unknown."""
    kinds, kind = [], "unknown"
    for i, line in enumerate(lines):
        # Speaker notes may run over several lines, so where they end cannot be told: from a
        # line that may be a link or comment that followed them, the kind is not known.
        if kind == "notes" and line.startswith(("link: ", "comment: ", "underlined: ")):
            kind = "unknown"
        if line.startswith("[Table rows]"):
            kind = "table"
        elif line.startswith(PICTURE_MARKS[1:]):
            kind = "picture"
        elif line.startswith("[Links and notes]"):
            speaker = i + 1 < len(lines) and lines[i + 1].startswith("speaker notes:")
            kind = "notes" if speaker else "text"
        elif kind == "text" and line.startswith("speaker notes:"):
            kind = "notes"
        kinds.append(kind)
    return kinds


def whole_page_kinds(lines, page, known):
    """Kinds of the only passage of a page, which is all of that page's text. page is the
    page's words rebuilt from pages.json and known the kind of each of its lines."""
    rest = lines[len(page):]
    added = next((line for line in rest if line), None)
    if not page or lines[:len(page)] != page or added and not added.startswith(PICTURE_MARKS):
        return marked_kinds(lines)
    if not added:
        return known + known[-1:] * len(rest)
    blank = rest.index(added)
    return known + known[-1:] * blank + read_kinds("\n".join(rest[blank:]))


def place(group, page, known):
    """(lines, kind runs) for each of one page's passages, in order."""
    if len(group) == 1:
        lines = stripped(group[0]["text"])
        return [([1, len(lines)], kind_runs(whole_page_kinds(lines, page, known), 1, len(lines)))]
    placed, after = [], 0
    for passage in group:
        lines = stripped(passage["text"])
        at = [i for i in range(after, len(page) - len(lines) + 1) if page[i:i + len(lines)] == lines]
        if len(at) == 1:  # nowhere, or in two places: which lines these are would be a guess
            first, last = at[0] + 1, at[0] + len(lines)
            placed.append(([first, last], kind_runs(known, first, last)))
            after = last
        else:
            placed.append((None, [[None, None, "unknown"]]))
    return placed


def original_file(name, folder, shown):
    """The file as it was added, or None. Word and PowerPoint sections are read from it."""
    if not is_office(Path(name)):
        return shown
    upload = DATA / "uploads" / name
    if upload.is_file() and folder_for(name, upload.read_bytes()).name == folder.name:
        return upload
    return None  # added from the command line, or replaced since


def backfill_folder(folder):
    """Add the missing details to one file's passages. True if anything was added."""
    path = folder / "passages.json"
    passages = json.loads(path.read_text(encoding="utf-8"))
    if all(field in p for p in passages for field in FIELDS):
        return False
    name, shown = passages[0]["source"], folder / "source.pdf"
    lines = pdfdoc.page_lines(shown) if shown.exists() else []
    records = {r["page"]: r for r in structured_pages(folder) or []}
    found = sections.read(folder) if (folder / sections.FILE).exists() else None
    if not found or found["method"] == "unknown":  # not looked for yet, or the record is damaged
        original = original_file(name, folder, shown)
        found = (sections.find(original, shown, lines) if original and lines
                 else {"method": "unknown", "sections": []})
        sections.write(folder, found)
    pages = dict(clean([(n, page_text(r)) for n, r in records.items()]))
    body, slides = body_size(lines), Path(name).suffix.casefold() == ".pptx"
    groups = {}
    for p in passages:
        groups.setdefault(p["page"], []).append(p)
    for number, group in groups.items():
        record, text = records.get(number), pages.get(number, "")
        known = line_kinds(page_parts(record), text) if record else []
        type_lines = lines[number - 1] if number <= len(lines) else []
        title = None
        if not slides:
            title = title_of(type_lines, body)
        elif record:
            kept = {line for p in group for line in stripped(p["text"])}
            title = slide_title(type_lines, body, page_parts(record)[0][1], kept, number)
        for p, (where, kinds) in zip(group, place(group, stripped(text), known)):
            p.update(title=title, section=sections.section_of(found, number), lines=where, kinds=kinds)
    times = path.stat()
    new = folder / "passages.tmp"
    new.write_text(json.dumps(passages, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(new, path)
    # When a file was added twice, the newest passages.json is the one in use: keep its time.
    os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))
    return True


def backfill():
    """Do every folder that needs it. One that fails is left as it was and stays searchable."""
    for path in sorted(DATA.glob("*/passages.json")):
        try:
            if backfill_folder(path.parent):
                print(f"Added page details to the notes in {path.parent.name}")
        except Exception as error:
            print(f"Could not add page details in {path.parent.name}: {error}")


if __name__ == "__main__":
    backfill()
