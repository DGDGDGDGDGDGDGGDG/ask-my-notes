"""Step 1: turn a PDF, Word or PowerPoint file into clean, page-numbered passages.

Usage: python ingest.py <file.pdf|file.docx|file.pptx|file.vtt|file.srt|file.txt>

Caption files are read by transcript.py, with no converter.

Every file is read by the converter (see converter_dir). Word and PowerPoint files also need
LibreOffice: the converter reads the file's own text and makes a PDF copy. A Word page is a page of that copy;
a PowerPoint page is a slide, hidden slides included, so page N is slide N.
"""
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import mathtext  # noqa: E402
import pdfdoc  # noqa: E402
import transcript  # noqa: E402
from ollama_service import NO_WINDOW  # noqa: E402
from grounding import PICTURE_MARK  # noqa: E402
import planted  # noqa: E402
import sections  # noqa: E402
from pictures import (NEEDS_PICTURE, WAITING, left_to_read, new_lines, read_pictures,  # noqa: E402
                      without_arrows, write_whole)

DATA = Path(__file__).parent / "data"
MAX_CHARS = 900  # longest passage; try other values and compare the results
OFFICE = (".docx", ".pptx")
KINDS = (".pdf", *OFFICE)


def is_office(path):
    return path.suffix.casefold() in OFFICE


def converter_dir():
    """The PDF-to-Markdown converter, set in PDF_CONVERTER_DIR or converter_path.txt."""
    setting = Path(__file__).parent / "converter_path.txt"
    value = os.environ.get("PDF_CONVERTER_DIR") or (
        setting.read_text(encoding="utf-8-sig").strip() if setting.exists() else "")
    return Path(value) if value else None


def converter_python(converter):
    """The Python that runs the converter. PDF_CONVERTER_PYTHON names another one, for a
    second copy of the converter that has no python folder of its own."""
    return Path(os.environ.get("PDF_CONVERTER_PYTHON") or converter / "python/python.exe")


def folder_for(name, data):
    """Where a file's results are kept: one folder per name and version of the file.
    The name is shortened because Windows refuses folder names over 255 characters."""
    return DATA / f"{Path(name).stem[:100]}-{hashlib.sha256(data).hexdigest()[:8]}"


def convert(pdf):
    """Convert once per version of a file and reuse the result afterwards."""
    out = folder_for(pdf.name, pdf.read_bytes())
    # Convert again if the saved result predates the converter's structured output.
    if (out / "report.json").exists() and structured_pages(out) is not None:
        return out
    converter = converter_dir()
    if not converter:
        sys.exit("Files need the converter to be read: set PDF_CONVERTER_DIR or converter_path.txt.")
    if is_office(pdf):
        convert_office(pdf, out, converter)
    else:
        result = subprocess.run(
            [converter_python(converter), converter / "pdf_pipeline.py", pdf, out],
            stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
        )
        if result.returncode:  # a half-written folder would otherwise be reused as if complete
            shutil.rmtree(out, ignore_errors=True)
            sys.exit(f"Could not read {pdf.name}: the converter failed on it.")
    if structured_pages(out) is None:  # an older converter that does not write pages.json
        shutil.rmtree(out, ignore_errors=True)
        sys.exit(f"Could not read {pdf.name}: the converter wrote no pages.json. Update the converter.")
    return out


def convert_office(path, out, converter):
    """Word or PowerPoint: the converter's office.py writes the same files as for a PDF,
    plus a PDF copy made by LibreOffice (<name>.pdf), used for page pictures."""
    try:
        result = subprocess.run(
            [converter_python(converter), converter / "office.py", path, out],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=NO_WINDOW,
        )
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)
        raise
    if result.returncode:
        # A half-written folder would otherwise be reused as if it were complete.
        shutil.rmtree(out, ignore_errors=True)
        lines = (result.stderr or result.stdout).strip().splitlines()
        sys.exit(f"Could not read {path.name}: {lines[-1] if lines else 'the converter failed'}")


def page_copy(path, out):
    """The PDF to show pages from and read pictures in: the file itself, or its PDF copy."""
    return out / f"{path.stem}.pdf" if is_office(path) else path


def check_page_count(pdf, numbers):
    """The page shown for a citation must be the page cited: refuse a copy that does not match."""
    count = pdfdoc.page_count(pdf)
    if not numbers:
        sys.exit("No pages or slides were found in the file.")
    if sorted(numbers) != list(range(1, count + 1)):
        sys.exit(f"The PDF copy has {count} pages but {len(numbers)} pages or slides were read, "
                 "so cited page numbers would not match. The file was not added.")


def structured_pages(out):
    """The converter's per-page records (pages.json), or None if it did not write them."""
    path = out / "pages.json"
    if not path.exists():
        return None
    pages = json.loads(path.read_text(encoding="utf-8"))
    return pages if pages and isinstance(pages[0], dict) else None


# What the converter writes for struck-through words of a Word file, with a sign or unit left
# outside the marks, and the notes it adds where it could not mark them in the text.
STRUCK = re.compile(r"[$£€]?~~(?=\S)(?:(?!~~)[^\n])+?(?<=\S)~~%?")
NOT_PLACED = re.compile(r"^\[(?:Struck out in the Word file, so not current|Deleted in the Word file with "
                        r"tracked changes, so not current, though the text above may still show it): "
                        r"[^\n]*~~[^\n]*\]$", re.MULTILINE)


def without_struck(text):
    """text without its struck-through words, which are no longer current. The converter's notes
    of words it could not mark are kept whole, so that the student sees them."""
    lines = []
    for line in text.split("\n"):
        kept = line if NOT_PLACED.match(line) else STRUCK.sub("", line)
        if kept != line:
            kept = re.sub(r"(?<=\S)  +", " ", kept).rstrip()
            if not re.search(r"\w", kept):
                continue
        lines.append(kept)
    return "\n".join(lines)


def struck_out(record):
    """Words a page still shows as current although its file strikes them out or deletes them:
    the converter could not tell which printed copy it was. An answer that says one of them
    cannot be backed up (see grounding.struck)."""
    return [words.strip() for note in NOT_PLACED.findall(record["text"])
            for words in re.findall(r"~~(.+?)~~", note)]


def current(text):
    """The converter's text as it is kept: equations readable, struck-out words gone."""
    return mathtext.readable(without_struck(text))


# The page copy's own readings of where an equation's parts stood. They repeat, less well, an
# equation the converter has put back as LaTeX.
EQUATION_NOTES = ("Stacked fraction: ", "Whole equation line: ", "Equation line: ",
                  "Sum, product or limit: ", "Brace with rows: ")


def page_notes(record):
    """The page's notes worth keeping. Colour and bold notes repeat the page."""
    notes = [n for n in record["notes"] if not n.startswith(("colour", "bold"))]
    text = record["text"]
    if mathtext.readable(text) == text:  # no LaTeX: a PDF, or a page with no equation
        return notes
    return [n for n in notes if not n.startswith(EQUATION_NOTES)
            and not (n.startswith("Superscript/subscript text: ") and "=" in n)]


def repeats_row(line, rows):
    """Whether a line of a page is one of its table rows. The converter leaves the blanks of a
    merged cell empty there, and repeats the cell's words in the row."""
    cells = [c.strip() for c in line.split("|")]
    return len(cells) > 1 and any(cells) and any(
        len(row) == len(cells) and all(c in ("", r) for c, r in zip(cells, row)) for row in rows)


def page_parts(record):
    """One page's blocks as (kind, text): its words, then table rows, then links and notes, then
    tables the converter's OCR read from a picture, whose numbers nothing vouches for.

    The converter's own picture text is left out: converter_picture_text adds it.
    """
    rows, pictured, printed = [], [], []
    for table in record["tables"]:
        header, *body = [[current(c) for c in row] for row in [table["header"], *table["rows"]]]
        ocr = table.get("source") == "ocr"
        if not ocr:
            printed += [[c.strip() for c in row] for row in [header, *body]]
        (pictured if ocr else rows).extend(
            "; ".join(f"{h}: {c}" if h else c for h, c in zip(header, row) if c) for row in body)
    parts = [("text", "\n".join(line for line in current(record["text"]).splitlines()
                                if not repeats_row(line, printed)))]
    extra = [("notes" if n.startswith("speaker notes:") else "text", current(n))
             for n in page_notes(record)]
    if rows:
        parts.append(("table", "\n\n[Table rows]\n" + "\n".join(rows)))
    if extra:
        parts.append((extra[0][0], "\n\n[Links and notes]\n" + extra[0][1]))
        parts += [(kind, "\n" + note) for kind, note in extra[1:]]
    if pictured:
        parts.append(("picture", f"\n\n{PICTURE_MARK}\n" + "\n".join(pictured)))
    return parts


def page_text(record):
    """One page's words, with table rows labelled and any links or comments added."""
    return "".join(text for _, text in page_parts(record))


def converter_picture_text(record, known):
    """The text the converter's OCR read from each picture on the page that holds a word not
    in known. It is labelled as picture text, so a number only it holds is not vouched for.

    A picture's text is kept whole, repeated and already known lines included: a table comes
    one cell to a line, and leaving a cell out would move the rest into the wrong places.
    Its diagram arrows are left out, as arrows are never kept."""
    kept = ["\n".join(l for l in without_arrows(e["text"]) if l and not l.startswith("```"))
            for e in record.get("picture_text", [])
            if e["kind"] == "ocr" and new_lines(e["text"], known)]
    return "\n".join(dict.fromkeys(kept))


def line_kinds(parts, cleaned):
    """The kind of each line of a page after cleaning, which only removes lines. A blank
    line has the kind of the line before it."""
    lines = "".join(text for _, text in parts)
    of_line, position = [], 0
    ends, total = [], 0
    for kind, text in parts:
        total += len(text)
        ends.append((total, kind))
    for line in lines.splitlines(keepends=True):
        kind = next(k for end, k in ends if position + len(line.rstrip("\r\n")) <= end)
        of_line.append((line.strip(), kind))
        position += len(line)
    kinds, at, last = [], 0, "text"
    for line in (l.strip() for l in cleaned.splitlines()):
        if line:
            found = next((i for i in range(at, len(of_line)) if of_line[i][0] == line), None)
            if found is None:
                last = "unknown"
            else:
                at, last = found + 1, of_line[found][1]
        kinds.append(last)
    return kinds


def read_kinds(text):
    """The kind of each line of what pictures.py read from a page."""
    kinds, kind = [], "picture"
    for line in text.splitlines():
        if line.startswith("["):
            kind = "table" if line == "[Table rows]" else "picture"
        kinds.append(kind)
    return kinds


def kind_runs(kinds, first, last):
    """Lines first to last as [first line, last line, kind] runs."""
    runs = []
    for number in range(first, last + 1):
        if runs and runs[-1][2] == kinds[number - 1]:
            runs[-1][1] = number
        else:
            runs.append([number, number, kinds[number - 1]])
    return runs


def slide_title(lines, body, raw, kept, number):
    """A slide's title: its first line of words. raw is the slide's words before cleaning and
    kept the lines cleaning left. A line that cleaning dropped as repeated on most slides still
    counts if it is set in the slide's large type: slides often share a title."""
    largest = max((size for _, size, _ in lines), default=0)
    large = [t for t, size, _ in lines if size >= largest * 0.95 and size >= body * 1.2]
    for line in (l.strip() for l in raw.splitlines()):
        if not line or line.startswith("[") or line == str(number):
            continue
        # A long title is one line to the converter and two or more in the PDF.
        if line in kept or any(" ".join(line.split()).startswith(t) for t in large):
            return line
    return None


def title_of(lines, body):
    """The title of a PDF or Word page, or None: its largest type, when that is clearly
    larger than the file's usual type."""
    if not lines:
        return None
    largest = max(size for _, size, _ in lines)
    title = " ".join(t for t, size, _ in lines if size >= largest * 0.95)
    return title if largest >= body * 1.2 and len(title.split()) <= 15 else None


def body_size(pages):
    """The type size of most of a file's letters."""
    sizes = [size for page in pages for _, size, letters in page for _ in range(letters)]
    return statistics.median(sizes) if sizes else 0


MODEL_ROWS = re.compile(r"\[Table rows\]\n.*?(?=\n\n\[|\Z)", re.DOTALL)


# Extra notes a converter may add about colour and layout. They repeat the page's own text.
LAYOUT_NOTES = re.compile(r"\[(Styled text|Positions) on (this|the) page;.*?(?=\n\n\[PDF annotations|\Z)", re.DOTALL)


def edge_lines(lines):
    """Positions of the lines where headers and footers sit, ignoring notes added after the text."""
    end = next((i for i, l in enumerate(lines) if l.startswith("[")), len(lines))
    filled = [i for i in range(end) if lines[i].strip()]
    return set(filled[:3] + filled[-6:])


def clean(pages):
    """Drop layout notes, page numbers, and headers and footers repeated on most pages."""
    pages = [(number, LAYOUT_NOTES.sub("", text).splitlines()) for number, text in pages]
    seen = Counter(line for _, lines in pages for line in {lines[i].strip() for i in edge_lines(lines)})
    repeated = {line for line, n in seen.items() if len(pages) >= 4 and n > len(pages) / 2
                and not line.startswith("|")}
    cleaned = []
    for number, lines in pages:
        edges = edge_lines(lines)
        kept = [l.rstrip() for i, l in enumerate(lines)
                if not (i in edges and l.strip() in repeated) and l.strip() != str(number)]
        cleaned.append((number, re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()))
    return cleaned


def chunk_lines(text, limit=MAX_CHARS):
    """Group whole lines into passages no longer than the limit, each given as
    (passage, first line, last line), with lines counted from 1."""
    passages, current, numbers = [], "", []

    def add(passage, lines):
        if passage:
            passages.append((passage, lines[0], lines[-1]))

    for number, line in enumerate(text.splitlines(), 1):
        while len(line) > limit:  # a single very long line is cut at a space
            cut = line.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            add(current.strip(), numbers)
            add(line[:cut].strip(), [number])
            current, numbers, line = "", [], line[cut:].strip()
        if len(current) + len(line) + 1 > limit:
            add(current.strip(), numbers)
            current, numbers = "", []
        current += line + "\n"
        if line.strip():
            numbers.append(number)
    add(current.strip(), numbers)
    return passages


def chunk(text, limit=MAX_CHARS):
    """Group whole lines into passages no longer than the limit."""
    return [passage for passage, _, _ in chunk_lines(text, limit)]


def ingest(pdf, progress=lambda step: None, reading="now"):
    """pdf may also be a Word or PowerPoint file.
    progress is called with a short description of each step, for the web page.
    reading says when page pictures are read by the models: "now"; "later", which keeps what
    is saved and leaves WAITING in the folder for the rest; or "saved", the end of "later",
    which uses what has been read. WAITING stays while any page is still to be read."""
    if transcript.is_media(pdf.name):
        sys.exit("Add audio and video files in the app, which transcribes them.")
    if transcript.is_captions(pdf.name):
        try:
            return transcript.ingest(pdf)
        except ValueError as error:
            sys.exit(str(error))
    if pdf.suffix.casefold() not in KINDS:
        sys.exit("Only PDF, Word (.docx), PowerPoint (.pptx) and caption (.vtt, .srt, .txt) files can be added.")
    if not is_office(pdf) and (problem := pdfdoc.problem(pdf)):
        sys.exit(f"Could not read {pdf.name}: {problem}")
    progress("Reading the text")
    out = convert(pdf)
    copy = page_copy(pdf, out)
    shown = out / "source.pdf"  # kept so the web page can show cited pages
    # A second reading of the same file ("saved") leaves the copy the app may be showing.
    if copy != shown and not (reading == "saved" and shown.exists()
                              and shown.stat().st_size == copy.stat().st_size):
        shutil.copyfile(copy, shown)
    markdown = (out / "extracted.md").read_text(encoding="utf-8")
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    if is_office(pdf):
        check_page_count(shown, [p["page"] for p in report["pages"]])
    flagged = {p["page"] for p in report["pages"] if p["reasons"]}
    visual = [p["page"] for p in report["pages"]
              if any(word in reason for reason in p["reasons"] for word in NEEDS_PICTURE)]
    records = structured_pages(out)
    texts = {r["page"]: r["text"] for r in records}
    if reading == "now":
        read = read_pictures(shown, out, texts, visual, progress)
    else:
        read = read_pictures(shown, out, texts, visual, progress, read_new=False)
    parts = {r["page"]: page_parts(r) for r in records}
    pages = [(r["page"], page_text(r)) for r in records]
    own = dict(pages)
    # Rows read straight from the PDF replace the ones a model read from the picture.
    for number in (r["page"] for r in records if any(t.get("source") != "ocr" for t in r["tables"])):
        if number in read:
            read[number] = MODEL_ROWS.sub("", read[number]).strip()
    # What the converter's OCR found beyond the page's own words and what the models read.
    for record in records:
        number = record["page"]
        # The words as converted count as known too, or a struck-out line would come back.
        extra = converter_picture_text(record, f"{own[number]}\n{record.get('text', '')}\n{read.get(number, '')}")
        if extra:
            read[number] = f"{read.get(number, '')}\n\n{PICTURE_MARK}\n{extra}".strip()
    lines = pdfdoc.page_lines(shown)
    found, body = sections.find(pdf, shown, lines), body_size(lines)
    sections.write(out, found)
    progress("Looking for hidden text")
    try:
        hidden = pdfdoc.hidden_lines(shown)
    except Exception as error:  # a warning that cannot be worked out must not stop a file being added
        hidden = {}
        print(f"Could not look for hidden text: {error}")
    write_whole(out / planted.FILE, json.dumps(hidden, ensure_ascii=False))
    passages = []
    for number, text in clean(pages):
        kinds = line_kinds(parts[number], text)
        page_lines = lines[number - 1] if number <= len(lines) else []
        if pdf.suffix.casefold() == ".pptx":  # parts[number][0] is the slide's own words
            title = slide_title(page_lines, body, parts[number][0][1],
                                {line.strip() for line in text.splitlines()}, number)
        else:
            title = title_of(page_lines, body)
        if read.get(number):
            text += "\n\n" + read[number]
            added = read_kinds(read[number])
            between = len(text.splitlines()) - len(kinds) - len(added)  # the blank line
            kinds += (kinds[-1:] or ["picture"]) * between + added
        passages += [{"source": pdf.name, "page": number, "needs_check": number in flagged, "text": passage,
                      "title": title, "section": sections.section_of(found, number),
                      "lines": [first, last], "kinds": kind_runs(kinds, first, last)}
                     for passage, first, last in chunk_lines(text)]
    struck = {r["page"]: struck_out(r) for r in records}
    for passage in passages:
        if struck.get(passage["page"]):
            passage["struck"] = struck[passage["page"]]
    import corrections  # here, as corrections imports this module in turn
    # Before the passages: a listed file whose pictures wait must never look fully read.
    left = left_to_read(out, texts, visual)
    if left and reading != "saved":  # "now": pages the models failed on are tried again
        write_whole(out / WAITING, json.dumps({"name": pdf.name, "pages": visual}))
    with corrections.lock:  # a correction saved between these two would be lost
        passages = corrections.apply(out, passages)
        write_whole(out / "passages.json", json.dumps(passages, indent=2, ensure_ascii=False))
    if not left:
        (out / WAITING).unlink(missing_ok=True)
    after = sum(len(p["text"]) for p in passages)
    print(f"{len(passages)} passages from {pdf.name}")
    print(f"Text size: {len(markdown):,} -> {after:,} characters after cleaning")
    print(f"Pages to check by eye (tables, diagrams, images): {sorted(flagged) or 'none'}")
    print(f"Saved to {out / 'passages.json'}")
    return passages


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    ingest(Path(sys.argv[1]).resolve())
