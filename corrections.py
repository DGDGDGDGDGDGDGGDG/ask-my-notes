"""The student's corrections to pages that were read wrongly.

Each file's folder may hold corrections.json: {page: {"status", "saved_at"}}, where status is
"ok" (the student says the reading is right) or "fixed". A fixed page also keeps "text", the
student's words, and "reading", the app's own passages for that page, which undo puts back.
passages.json holds the corrected passages, marked "corrected", so that Find, questions and
quizzes use them. The original file is never changed.
"""
import json
import os
import threading
import time
from difflib import SequenceMatcher

import misheard
import pictures
import planted
import transcript
from ingest import chunk_lines, kind_runs, structured_pages
from scope import page_total
from sections import read as read_sections, section_of

FILE = "corrections.json"
STATUSES = ("ok", "fixed")
MAX_TEXT = 100_000
# Reentrant, and held while a file's notes are removed, so nothing is written into them then.
lock = threading.RLock()


class Conflict(ValueError):
    """A correction made from an older reading of a page than the one now saved."""


def load(folder):
    """{page number: entry}."""
    try:
        saved = json.loads((folder / FILE).read_text(encoding="utf-8"))["pages"]
        if not all(entry["status"] in STATUSES for entry in saved.values()):
            raise TypeError
        return {int(page): entry for page, entry in saved.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # Carrying on would overwrite it and lose the student's corrections.
        raise ValueError("The corrections could not be read: corrections.json in that file's "
                         "data folder is damaged.") from None


def _write(path, value):
    part = path.with_name(path.name + ".part")  # never leave a half-written file
    part.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(part, path)


def _passages(folder):
    return json.loads((folder / "passages.json").read_text(encoding="utf-8"))


def _text_of(passages):
    return "\n".join(p["text"] for p in passages)


def _clean(text):
    lines = (line.rstrip() for line in text.splitlines() if line.strip() != pictures.UNREADABLE_NOTE)
    return "\n".join(lines).strip()


def _kinds(reading, lines):
    """The kind of each corrected line: that of the line in the reading if it is unchanged,
    else unknown. A blank line has the kind of the line before it."""
    old, known = [], []
    for passage in reading:
        for i, line in enumerate(passage["text"].splitlines()):
            number = (passage.get("lines") or [0])[0] + i
            old.append(line.strip())
            known.append(next((kind for a, b, kind in passage.get("kinds") or ()
                               if a is not None and a <= number <= b), "unknown"))
    kinds = ["unknown"] * len(lines)
    matcher = SequenceMatcher(None, old, [line.strip() for line in lines], autojunk=False)
    for a, b, size in matcher.get_matching_blocks():
        kinds[b:b + size] = known[a:a + size]
    for i, line in enumerate(lines):
        if not line.strip():
            kinds[i] = kinds[i - 1] if i else "text"
    return kinds


def _rebuild(folder, passages, number, reading, text):
    """The corrected passages of one page. passages is the whole file, for a page that had none."""
    if reading:
        base = reading[0]
    else:
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        base = {"source": passages[0]["source"], "page": number, "title": None,
                "needs_check": any(p["page"] == number and p["reasons"] for p in report["pages"]),
                "section": section_of(read_sections(folder), number)}
    # Every line of a transcript is transcript, the student's own words included.
    kinds = ([transcript.KIND] * len(text.splitlines()) if transcript.is_transcript(base["source"])
             else _kinds(reading, text.splitlines()))
    return [dict(base, text=part, lines=[first, last], kinds=kind_runs(kinds, first, last),
                 corrected=True) for part, first, last in chunk_lines(text)]


def _replace(passages, number, new):
    """passages with those of one page replaced, in page order."""
    rest = [p for p in passages if p["page"] != number]
    at = next((i for i, p in enumerate(rest) if p["page"] > number), len(rest))
    return rest[:at] + new + rest[at:]


def apply(folder, passages):
    """A fresh reading of a file with the student's saved corrections put back over it."""
    with lock:
        saved = load(folder)
        for number, entry in saved.items():
            if entry["status"] != "fixed":
                continue
            entry["reading"] = [p for p in passages if p["page"] == number]
            passages = _replace(passages, number,
                                _rebuild(folder, passages, number, entry["reading"], entry["text"]))
        if saved:
            _write(folder / FILE, {"pages": saved})
        return passages


def _state(entry, here):
    """"ok", "fixed" or None for a page with this entry and these passages. A page counts as
    corrected only while the student's words are what is in use: a save or undo that failed
    between the two files leaves the record saying more than passages.json holds."""
    status = entry.get("status")
    if status == "fixed":
        in_use = all(p.get("corrected") for p in here) if here else not entry["text"]
        return "fixed" if in_use else None
    return status


def states(folder):
    """{page: "ok" or "fixed"} for the pages the student has dealt with."""
    saved = load(folder)
    if not saved:
        return {}
    passages = _passages(folder)
    found = {number: _state(entry, [p for p in passages if p["page"] == number])
             for number, entry in saved.items()}
    return {number: state for number, state in found.items() if state}


def heard_wrong(folder, wait=True):
    """{part: suggestions} for words of a transcript that may have been misheard. A part the
    student corrected is judged as first read, so that it stays listed. With wait False, None
    if they have still to be worked out."""
    try:
        readings = [p for entry in load(folder).values() if entry["status"] == "fixed"
                    for p in entry["reading"]]
        return (misheard.find if wait else misheard.ready)(folder, readings)
    except (OSError, ValueError, KeyError, TypeError):
        return {}  # suggestions are an extra: the other reasons must still show


def words_unchecked(folder):
    """Whether a transcript's possibly misheard words have still to be worked out."""
    return (folder / transcript.FILE).exists() and heard_wrong(folder, wait=False) is None


def planted_reasons(folder):
    """planted.reasons() for a file as it was read: a page the student corrected is judged as
    first read, so that it stays listed."""
    try:
        fixed = {n: e["reading"] for n, e in load(folder).items() if e["status"] == "fixed"}
        passages = [p for p in _passages(folder) if p["page"] not in fixed]
        return planted.reasons(folder, passages + [p for group in fixed.values() for p in group])
    except (OSError, ValueError, KeyError, TypeError):
        return {}  # the other reasons must still show


def reasons(folder, wait=True):
    """{page: why} for pages to look at: see read_wrongly() and planted.reasons()."""
    found = read_wrongly(folder, wait)
    for number, why in planted_reasons(folder).items():
        found[number] = f"{found[number]}; {why}" if number in found else why
    return found


def read_wrongly(folder, wait=True):
    """{page: why} for pages where text in a picture was left out or could not be read, and
    for parts of a transcript that may be wrong. Judged from what was saved; no model is called."""
    if (folder / transcript.FILE).exists():
        found = transcript.reasons(folder)
        for part, items in (heard_wrong(folder, wait) or {}).items():
            why = "possibly misheard " + ", ".join(
                f"\u201c{i['word']}\u201d (\u201c{i['term']}\u201d?)" for i in items)
            found[part] = f"{found[part]}; {why}" if part in found else f"Check by listening: {why}"
        return found
    records = structured_pages(folder)
    if not records or pictures.MODEL == "off" or not (folder / "report.json").exists():
        return {}
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    visual = {p["page"] for p in report["pages"]
              if any(word in reason for reason in p["reasons"] for word in pictures.NEEDS_PICTURE)}
    caches = {model: pictures.load_cache(folder, model)[1]
              for model in (pictures.MODEL, pictures.SECOND) if model != "off"}
    # Nothing is known to be wrong with a picture that has not been read yet.
    visual -= unread_yet(folder, records, visual)
    found = {}
    for record in records:
        number = record["page"]
        if number in visual:
            transcripts = {m: c[str(number)] for m, c in caches.items() if str(number) in c}
            why = pictures.check_reason(transcripts, record["text"])
            if why:
                found[number] = why
    return found


def unread_yet(folder, records, pages):
    """The pages of these whose pictures are still waiting to be read."""
    if not (folder / pictures.WAITING).exists():
        return set()
    texts = {r["page"]: r["text"] for r in records}
    return pictures.left_to_read(folder, texts, [n for n in pages if n in texts])


def unread_pictures(folder):
    """How many pages have a picture that the first reader never read, as when the model hung."""
    if (pictures.MODEL == "off" or not (folder / "report.json").exists()
            or (folder / pictures.WAITING).exists()):
        return 0
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    read = pictures.load_cache(folder, pictures.MODEL)[1]
    return sum(str(p["page"]) not in read for p in report["pages"]
               if any(word in reason for reason in p["reasons"] for word in pictures.NEEDS_PICTURE))


def waiting(folder, wait=True):
    """The pages still to check: flagged, and neither passed nor corrected by the student.
    With wait False, without the misheard words if those have still to be worked out."""
    done = states(folder)
    return [page for page in sorted(reasons(folder, wait)) if page not in done]


def fixed(folder):
    return sorted(page for page, state in states(folder).items() if state == "fixed")


def overview(folder):
    """Every flagged page, with what the student has done about it."""
    done = states(folder)
    return [{"page": page, "reason": why, "status": done.get(page)}
            for page, why in sorted(reasons(folder).items())]


def _number(folder, passages, number):
    if type(number) is not int or not 1 <= number <= page_total(folder, passages):
        raise ValueError("That page is not in the file.")


def _picture_unread(folder, number):
    if not (folder / pictures.WAITING).exists():
        return False
    visual = json.loads((folder / pictures.WAITING).read_text(encoding="utf-8"))["pages"]
    return number in unread_yet(folder, structured_pages(folder), visual)


def page(folder, number):
    """One page as it is now read, for checking."""
    with lock:
        passages = _passages(folder)
        _number(folder, passages, number)
        return {"page": number, "reason": reasons(folder).get(number),
                "status": states(folder).get(number),
                "text": _text_of([p for p in passages if p["page"] == number]),
                "picture_unread": _picture_unread(folder, number)}


def save(folder, number, status, text, seen):
    """Mark a page right ("ok") or replace its text ("fixed"). seen is the text the student
    was shown, so that a tab left open does not undo what was saved since."""
    if status not in STATUSES or not isinstance(text, str) or not isinstance(seen, str):
        raise ValueError("The request could not be read.")
    if len(text) > MAX_TEXT:
        raise ValueError(f"A page's text can be up to {MAX_TEXT} characters.")
    with lock:
        passages, saved = _passages(folder), load(folder)
        _number(folder, passages, number)
        here = [p for p in passages if p["page"] == number]
        if seen != _text_of(here):
            raise Conflict("This page's text was changed since you opened it. Your edit was not "
                           "saved: copy it, then open the page again.")
        entry = saved.get(number, {})
        recorded = entry.get("status") == "fixed"  # it then holds the app's own reading
        was_fixed = _state(entry, here) == "fixed"
        entry["saved_at"] = time.strftime("%Y-%m-%d %H:%M")
        text = _clean(text)
        if status == "ok" or text == _clean(_text_of(here)):  # nothing to change
            entry["status"] = "fixed" if was_fixed else "ok"
            if not was_fixed:  # what a failed save left behind is not in use
                entry = {key: entry[key] for key in ("status", "saved_at")}
            saved[number] = entry
            _write(folder / FILE, {"pages": saved})
            return
        reading = entry["reading"] if recorded else here
        if recorded and text == _clean(_text_of(reading)):  # typed back to the app's reading
            return undo(folder, number)
        new = _replace(passages, number, _rebuild(folder, passages, number, reading, text))
        if not new:
            raise ValueError("This would leave the file with no text at all. Remove the source "
                             "instead.")
        saved[number] = dict(entry, status="fixed", text=text, reading=reading)
        _write(folder / FILE, {"pages": saved})  # first, so the app's reading is never lost
        _write(folder / "passages.json", new)


def undo(folder, number):
    """Back to the app's reading, and to unchecked."""
    with lock:
        passages, saved = _passages(folder), load(folder)
        entry = saved.pop(number, None)
        if not entry:
            return
        if entry["status"] == "fixed":
            _write(folder / "passages.json", _replace(passages, number, entry["reading"]))
        _write(folder / FILE, {"pages": saved})
