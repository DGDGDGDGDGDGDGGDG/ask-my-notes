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
import contextlib
import http.client
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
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
# In a file's folder while its page pictures have still to be read in the background
# (picture_queue.py): {"name": the file, "pages": the pages with a picture}.
WAITING = "pictures-waiting.json"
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


class Interrupted(BaseException):
    """A page reading given up part way, because something else needs the computer. Not an
    Exception, so that it is never taken for a page that could not be read."""


def call_unless(path, body, timeout, stop):
    """call(), dropped as soon as stop() is true. Ollama stops generating when the connection
    closes, so the model is free again at once."""
    address = urllib.parse.urlsplit(URL)
    if stop():
        raise Interrupted
    connection = http.client.HTTPConnection(address.hostname, address.port, timeout=timeout)
    connection.connect()
    connection.auto_open = 0  # once dropped, a request not yet sent must not connect again
    sock = connection.sock
    result = {}

    def send():
        try:
            connection.request("POST", path, json.dumps(body).encode(),
                               {"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status >= 400:
                raise urllib.error.HTTPError(URL + path, response.status, response.reason,
                                             response.headers, None)
            try:
                result["reply"] = json.load(response)
            except (http.client.IncompleteRead, json.JSONDecodeError) as error:
                raise CutOff("Ollama's reply was cut off part way") from error
        except BaseException as error:
            result["error"] = error

    sender = threading.Thread(target=send, daemon=True)
    try:
        if stop():
            raise Interrupted
        sender.start()
        while sender.is_alive():
            if stop():
                raise Interrupted
            sender.join(0.1)
    finally:
        if sender.is_alive():
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
        connection.close()
    if "error" in result:
        error = result["error"]
        if isinstance(error, http.client.HTTPException) and not isinstance(error, OSError):
            raise CutOff("Ollama's reply was cut off part way") from error
        raise error
    return result["reply"]


def call(path, body, timeout=900):
    request = urllib.request.Request(URL + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        try:
            return json.load(response)
        except (http.client.IncompleteRead, json.JSONDecodeError) as error:
            raise CutOff("Ollama's reply was cut off part way") from error


def read_page(model, png, prompt=PROMPT, stop=None):
    body = {"model": model, "stream": False, "think": False, "keep_alive": "5m",
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 3000},
            "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(png).decode()]}]}
    def send():
        if stop is None:
            return call("/api/chat", body, PAGE_TIMEOUT)
        return call_unless("/api/chat", body, PAGE_TIMEOUT, stop)

    try:
        reply = send()
    except urllib.error.HTTPError as error:
        if error.code != 400:
            raise
        del body["think"]  # models without a thinking switch refuse the field
        reply = send()
    return re.sub(r"<think>.*?</think>", "", reply["message"]["content"], flags=re.S).strip()


def read_with_restart(model, png, tries=3, stop=None):
    """Read a page, starting Ollama again if it went away.

    Programs that follow ollama_service's sign-in convention leave the server running while
    others use it, but a program that does not follow it may still stop it.
    """
    for attempt in range(tries):
        switch.require()
        ollama_service.start()
        try:
            return read_page(model, png) if stop is None else read_page(model, png, stop=stop)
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


def write_whole(path, text):
    """Replace a file in one step, so that closing the app cannot leave half of it."""
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8")
    for attempt in range(20):
        try:
            os.replace(part, path)
            return
        except PermissionError:  # Windows, while another thread has the file open
            if attempt == 19:
                raise
            time.sleep(0.1)


def readers():
    return [m for m in (MODEL, SECOND) if m != "off"] if MODEL != "off" else []


def load_cache(out, model):
    path = out / f"pictures-{re.sub(r'[^\w.-]', '_', model)}.json"
    legacy = out / "pictures.json"  # transcripts saved before there were two readers
    if not path.exists() and model == MODEL and legacy.exists():
        return path, json.loads(legacy.read_text(encoding="utf-8"))
    return path, json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def unread(model, cache, first, texts, pages):
    """The pages this reader has still to read. The second reads only where it could change
    the result, which the first reader's transcripts (first) decide."""
    missing = [n for n in pages if str(n) not in cache]
    if model == MODEL:
        return missing
    return [n for n in missing if str(n) in first and needs_second(first[str(n)], texts[n])]


def left_to_read(out, texts, pages):
    """The pages of these that any reader has still to read."""
    first, left = {}, set()
    for model in readers():
        cache = load_cache(out, model)[1]
        left.update(unread(model, cache, first, texts, pages))
        first = first or cache
    return left


def read_so_far(out):
    """How many page readings are saved, to tell whether a try got any further."""
    return sum(len(load_cache(out, model)[1]) for model in readers())


def read_pictures(pdf, out, texts, pages, progress=lambda step: None, gate=None, read_new=True):
    """Return {page number: text to add}. Each reader's transcripts are saved and reused.

    texts is {page number: the page's own words as the converter read them}. With read_new
    False, only what is saved is used and no model is called. gate(work) is how the background
    reader takes its turn: it runs work(stop) when the computer is free, and again if stop()
    cut it short."""
    caches, found = {}, {}
    for model in readers():
        path, cache = load_cache(out, model)
        first = caches.get(MODEL, {})
        missing = unread(model, cache, first, texts, pages)
        if model != MODEL:
            skipped = [n for n in pages if str(n) not in cache and n not in missing]
            if skipped:
                print(f"{len(skipped)} pages need no second reading: "
                      "their picture adds nothing to the PDF text.")
        if missing and read_new:
            if gate is None and not switch.on:
                # refuse, rather than add the file without what its pictures say
                raise switch.Off("This file has pictures that the model has to read, and the model "
                                 "is switched off. Turn it on, then add the file.")
            print(f"Reading {len(missing)} page pictures with {model}. This takes a few seconds each.")
            try:
                # The background reader is signed in by the app (see picture_queue.py).
                with contextlib.nullcontext() if gate else ollama_service.ollama():
                    def read(n, stop=None):
                        png = pdfdoc.page_png(pdf, n)
                        cache[str(n)] = (read_with_restart(model, png) if stop is None
                                         else read_with_restart(model, png, stop=stop))
                        write_whole(path, json.dumps(cache, indent=2, ensure_ascii=False))

                    step = f"Reading pictures ({len(caches) + 1} of {len(readers())})"
                    read_each(model, missing,
                              (lambda n: gate(lambda stop: read(n, stop))) if gate else read,
                              lambda text: progress(f"{step}: {text}"))
                    if gate:
                        gate(lambda stop: unload(model))
                    else:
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
