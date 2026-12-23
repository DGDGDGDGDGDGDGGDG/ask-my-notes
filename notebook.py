"""Notes the student saved from answers, kept in data/notes.json.

They are only shown back to the student: nothing searches them or answers from them.
"""
import json
import os
import threading
import uuid

from search import DATA

LABELS = ("supported", "unverified")  # an answer that found nothing is not saved
MAX_TITLE = 1000
MAX_TEXT = 20000
MAX_CITES = 20
_lock = threading.RLock()  # requests run at the same time, and each change rewrites the file


class Conflict(ValueError):
    """An edit made from an older copy of a note than the one now saved."""

    def __init__(self, note):
        super().__init__("This note was changed in another tab, so your edit was not saved.")
        self.note = note


def load():
    """The notes, oldest first."""
    try:
        saved = json.loads((DATA / "notes.json").read_text(encoding="utf-8"))["notes"]
        if not all(isinstance(note, dict) and isinstance(note["id"], str) for note in saved):
            raise TypeError
        return saved
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        # Carrying on would overwrite it with the next change and lose what it holds.
        raise ValueError("The saved notes could not be read: notes.json in the data folder "
                         "is damaged.") from None


def _save(saved):
    DATA.mkdir(parents=True, exist_ok=True)
    part = DATA / "notes.json.part"
    part.write_text(json.dumps({"notes": saved}, ensure_ascii=False), encoding="utf-8")
    os.replace(part, DATA / "notes.json")


def _text(value, longest):
    if not isinstance(value, str) or len(value) > longest:
        raise ValueError(f"A note's text can be up to {MAX_TEXT} characters, and its title up "
                         f"to {MAX_TITLE}.")
    return value


def clean_cite(cite):
    source, page, quote = cite["source"], cite["page"], cite.get("quote")
    if not (isinstance(source, str) and type(page) is int and page > 0
            and (quote is None or isinstance(quote, str))):
        raise TypeError
    kept = {"source": source[:500], "page": page, "quote": quote and quote[:MAX_TEXT]}
    if type(cite.get("start")) is int and cite["start"] >= 0:  # a time in a transcript
        kept["start"] = cite["start"]
    if cite.get("corrected") is True:  # the cited page's text was the student's own
        kept["corrected"] = True
    return kept


def add(title, text, label, cites, corrected=None, transcript=None):
    if label not in LABELS or not isinstance(cites, list):
        raise TypeError
    note = {"id": uuid.uuid4().hex[:12], "title": _text(title, MAX_TITLE),
            "text": _text(text, MAX_TEXT), "label": label,
            "cites": [clean_cite(cite) for cite in cites[:MAX_CITES]], "edited": False}
    # The answer rested on a correction of a page it does not cite, or could not cite one.
    if corrected in ("used", "searched"):
        note["corrected"] = corrected
    if transcript in ("cited", "used", "searched", "unsure"):  # it rested on a machine transcript
        note["transcript"] = transcript
    with _lock:
        _save(load() + [note])


def _find(saved, wanted):
    found = next((note for note in saved if note["id"] == wanted), None)
    if not found:
        raise ValueError("That note no longer exists.")
    return found


def edit(wanted, title, text, version, editor, seq):
    """Change a note. A changed note is the student's own, so it loses the answer's label.

    version is that of the copy the edit was made from, so that a tab left open does not
    overwrite what another saved since. One tab (editor) may send its next edit before it has
    heard back about the last; seq puts those in order.
    """
    title, text = _text(title, MAX_TITLE), _text(text, MAX_TEXT)
    if not (type(version) is int and type(seq) is int and isinstance(editor, str)):
        raise TypeError
    with _lock:
        saved = load()
        note = _find(saved, wanted)
        own = note.get("editor") == editor[:64]
        if own and seq <= note["seq"]:  # an older edit that arrived late
            return note
        changed = (title, text) != (note["title"], note["text"])
        if changed:
            if not own and version != note.get("version", 0):
                raise Conflict(note)
            note.pop("corrected", None)  # it was said of the answer, not of the student's text
            note.update(title=title, text=text, label=None, edited=True,
                        version=note.get("version", 0) + 1)
        note.update(editor=editor[:64], seq=seq)
        _save(saved)
        return note


def delete(wanted):
    with _lock:
        saved = load()
        saved.remove(_find(saved, wanted))
        _save(saved)
