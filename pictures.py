"""Read text from page pictures with two local models that can see images.

Plain text extraction mixes up table columns and misses text that is only inside a picture.
A reader can misread a picture, or write plausible text it cannot actually see, so:

- a table row is kept only if all its words are also in the PDF's own text;
- other text from the picture is kept only where a second, different reader wrote the same
  lines (see agreement.py); the page is marked when much of it could not be agreed on;
- lines and arrows in diagrams are never kept: in testing, readers reversed and invented them,
  even when two of them agreed.
"""
import base64
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request

import ollama_service
import switch
import pdfdoc
from agreement import agree, arrows, plain, tokens

URL = "http://127.0.0.1:11434"
MODEL = os.environ.get("STUDY_VISION_MODEL", "qwen3.5:4b")  # "off" skips pictures
SECOND = os.environ.get("STUDY_SECOND_READER", "surya-test")  # "off" keeps only table rows
# Converter flags that mean a page may hold a table or text inside a picture. The last four
# are the converter's PowerPoint flags (pictures, shapes, charts and SmartArt on a slide).
NEEDS_PICTURE = ("table", "vector graphics", "image", "little extractable text",
                 "picture", "drawn shapes", "chart", "SmartArt")
UNREADABLE = 0.3  # share of the first reader's words dropped above which a page is marked
PROMPT = (
    "Transcribe this lecture slide as Markdown. Copy the wording exactly. Write any table as a "
    "Markdown table, keeping each cell in its own row and column. Add nothing that is not on "
    "the slide, and do not describe pictures.")
ARROW_SIGN = re.compile(r"->|<-|=>|→|←")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)  # not an arrow, though it ends like one
PAGE_TIMEOUT = 600  # seconds to wait for one page before taking it that the model has hung
GIVE_UP = 3  # pages failing one after another: the model is not coming back
UNREADABLE_NOTE ="[Part of this page's picture could not be read reliably; check the page.]"


def words(text):
    return set(re.findall(r"\w+", text.casefold()))


def table_rows(transcript, page_text):
    """Table rows written as "Heading: value", so each line makes sense on its own."""
    lines, heading, known = [], None, words(page_text)
    for line in (l.strip() for l in plain(transcript).splitlines()):
        if not line.startswith("|"):
            heading = None
            continue
        cells = [c.strip().strip("*`") for c in line.strip("|").split("|")]
        if heading is None:
            heading = cells
        elif not all(set(c) <= set("-: ") for c in cells) and words(" ".join(heading + cells)) <= known:
            lines.append("; ".join(f"{h}: {c}" if h else c for h, c in zip(heading, cells) if c))
    return "\n".join(lines)


def without_arrows(text):
    """The lines of a picture reading, leaving out its arrows."""
    return [l.strip() for l in arrows(text)[0].splitlines()
            if not ARROW_SIGN.search(l)]  # an arrow written in a way not recognised as one


def new_lines(text, page_text):
    """Lines with at least one word the PDF's own text lacks; arrows are never included."""
    known = words(page_text)
    return [l for l in without_arrows(text) if words(l) - known and not set(l) <= set("|-: ")]


def needs_second(first, page_text):
    """Whether a second reading could change anything.

    Agreement keeps only lines the first reader wrote, and only lines with words the PDF text
    lacks are added. If the first reader wrote no such line, the result is the same without a
    second reading, so it is skipped.
    """
    return bool(new_lines(plain(first), page_text))


def picture_text(first, second, page_text):
    """(lines both readers wrote that add words the PDF text lacks, whether much was dropped)."""
    agreed = agree(first, second)
    new = new_lines(agreed, page_text)
    agreed = arrows(agreed)[0]
    read = len(tokens(arrows(plain(first))[0]))
    dropped = 1 - len(tokens(agreed)) / read if read else 0
    return "\n".join(new), read >= 20 and dropped > UNREADABLE


def lost_arrows(transcript, page_text):
    """Whether the reading of a picture has a line or arrow that the PDF text does not. Arrows
    are never kept, so what such a line says is missing from the page."""
    text = COMMENT.sub("", plain(transcript))
    held, joined = arrows(page_text)[1], "".join(tokens(page_text))
    for start, end, directed in arrows(text)[1] - held:
        # A plain dash between words that the text also has side by side is punctuation.
        if directed or (start + end not in joined and end + start not in joined):
            return True
    # An arrow written in a way not recognised as one, outside tables (their rows are kept).
    squashed = " ".join(page_text.split())
    return any(ARROW_SIGN.search(line) and not line.lstrip().startswith("|")
               and not arrows(line)[1] and " ".join(line.split()) not in squashed
               for line in text.splitlines())


def check_reason(transcripts, page_text):
    """Why the student should check a page read from its picture, or None. Only words or
    arrows in a picture that were left out, or a picture that was not read, are a reason."""
    first, second = transcripts.get(MODEL), transcripts.get(SECOND)
    if first is None or not COMMENT.sub("", plain(first)).strip():
        return "The picture on this page could not be read."
    kept, unreadable = picture_text(first, second or "", page_text)
    if not set(new_lines(plain(first), page_text)) - set(kept.splitlines()):
        if lost_arrows(first, page_text):
            return "A line or arrow in a diagram was left out, as arrows are never kept."
        return None
    if unreadable and second is not None:
        return "Much of this page's picture could not be read reliably."
    return "Some words in a picture were left out, as they could not be confirmed."


def page_notes(transcripts, page_text):
    """What to add to a page's text from its picture, given {model: transcript}."""
    first, second = transcripts.get(MODEL, ""), transcripts.get(SECOND)
    parts = []
    rows = table_rows(first, page_text)
    if rows:
        parts.append("[Table rows]\n" + rows)
    if second is not None and first:
        text, unreadable = picture_text(first, second, page_text)
        if text:
            parts.append("[Text read from the page picture]\n" + text)
        if unreadable:
            parts.append(UNREADABLE_NOTE)
    return "\n\n".join(parts)


class CutOff(ConnectionError):
    """A reply that ended part way. http.client's own error for this is not an OSError."""


def call(path, body, timeout=900):
    request = urllib.request.Request(URL + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        try:
            return json.load(response)
        except (http.client.IncompleteRead, json.JSONDecodeError) as error:
            raise CutOff("Ollama's reply was cut off part way") from error


def read_page(model, png, prompt=PROMPT):
    body = {"model": model, "stream": False, "think": False, "keep_alive": "5m",
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 3000},
            "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(png).decode()]}]}
    try:
        reply = call("/api/chat", body, PAGE_TIMEOUT)
    except urllib.error.HTTPError as error:
        if error.code != 400:
            raise
        del body["think"]  # models without a thinking switch refuse the field
        reply = call("/api/chat", body, PAGE_TIMEOUT)
    return re.sub(r"<think>.*?</think>", "", reply["message"]["content"], flags=re.S).strip()


def read_with_restart(model, png, tries=3):
    """Read a page, starting Ollama again if it went away.

    Programs that follow ollama_service's sign-in convention leave the server running while
    others use it, but a program that does not follow it may still stop it.
    """
    for attempt in range(tries):
        switch.require()
        ollama_service.start()
        try:
            return read_page(model, png)
        except urllib.error.HTTPError as error:
            if error.code != 500 or attempt == tries - 1:  # 404: model not installed
                raise
        except (ConnectionError, urllib.error.URLError):
            if attempt == tries - 1:
                raise
        time.sleep(2)


def unload(model):
    """Free video memory before the next reader loads."""
    try:
        call("/api/generate", {"model": model, "keep_alive": 0}, 60)
    except OSError:
        pass


def stuck(error):
    """Whether only this request failed: no answer in time or only part of one, or the model
    broke on the page."""
    return isinstance(error, (TimeoutError, CutOff)) or getattr(error, "code", None) == 500


def read_each(model, pages, read, progress):
    """Call read(page) for every page. A page the model hangs or breaks on must not lose the
    others: the model is unloaded, the rest are read, and that page is tried once more."""
    failed, in_a_row = [], 0
    for attempt, queue in enumerate((pages, failed)):
        for i, n in enumerate(queue, 1):
            progress(f"page {i} of {len(queue)}" if not attempt else f"trying page {n} again")
            try:
                read(n)
                in_a_row = 0
            except OSError as error:
                in_a_row += 1
                if not stuck(error) or in_a_row == GIVE_UP:
                    raise
                unload(model)  # so that the next page starts with a fresh one
                if attempt:
                    print(f"The picture on page {n} was not read with {model} ({error}).")
                else:
                    failed.append(n)


def load_cache(out, model):
    path = out / f"pictures-{re.sub(r'[^\w.-]', '_', model)}.json"
    legacy = out / "pictures.json"  # transcripts saved before there were two readers
    if not path.exists() and model == MODEL and legacy.exists():
        return path, json.loads(legacy.read_text(encoding="utf-8"))
    return path, json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def read_pictures(pdf, out, texts, pages, progress=lambda step: None):
    """Return {page number: text to add}. Each reader's transcripts are saved and reused.

    texts is {page number: the page's own words as the converter read them}."""
    readers = [m for m in (MODEL, SECOND) if m != "off"] if MODEL != "off" else []
    caches, found = {}, {}
    for model in readers:
        path, cache = load_cache(out, model)
        missing = [n for n in pages if str(n) not in cache]
        if model != MODEL:  # second reader: only where it could change the result
            first = caches.get(MODEL, {})
            wanted = [n for n in missing if str(n) in first and needs_second(first[str(n)], texts[n])]
            if len(wanted) < len(missing):
                print(f"{len(missing) - len(wanted)} pages need no second reading: "
                      "their picture adds nothing to the PDF text.")
            missing = wanted
        if missing:
            if not switch.on:  # refuse, rather than add the file without what its pictures say
                raise switch.Off("This file has pictures that the model has to read, and the model "
                                 "is switched off. Turn it on, then add the file.")
            print(f"Reading {len(missing)} page pictures with {model}. This takes a few seconds each.")
            try:
                with ollama_service.ollama():
                    def read(n):
                        cache[str(n)] = read_with_restart(model, pdfdoc.page_png(pdf, n))
                        path.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")

                    step = f"Reading pictures ({len(caches) + 1} of {len(readers)})"
                    read_each(model, missing, read, lambda text: progress(f"{step}: {text}"))
                    unload(model)
            except (OSError, SystemExit) as error:
                print(f"Some pictures were not read with {model} ({error}). Run again to read the"
                      " rest; the text is still used.")
        caches[model] = cache
    for n in pages:
        # A reader that failed has no transcript; then only table rows are kept.
        transcripts = {m: c[str(n)] for m, c in caches.items() if str(n) in c}
        text = page_notes(transcripts, texts[n])
        if text:
            found[n] = text
    return found
