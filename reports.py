"""Answers the student reported as wrong, kept in data/reports.json.

They stay on this computer, to be turned into fixes later: nothing searches them, answers from
them or sends them anywhere.
"""
import json
import os
import threading
import time
import uuid

from notebook import MAX_CITES, MAX_TEXT, MAX_TITLE, clean_cite
from search import DATA

LABELS = ("supported", "unverified", "not found")
MAX_NOTE = 2000
_lock = threading.RLock()  # requests run at the same time, and each change rewrites the file


def load():
    """The reports, oldest first."""
    try:
        saved = json.loads((DATA / "reports.json").read_text(encoding="utf-8"))["reports"]
        if not all(isinstance(report, dict) and isinstance(report["id"], str) for report in saved):
            raise TypeError
        return saved
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        # Carrying on would overwrite it with the next change and lose what it holds.
        raise ValueError("The reported answers could not be read: reports.json in the data folder "
                         "is damaged.") from None


def _save(saved):
    DATA.mkdir(parents=True, exist_ok=True)
    part = DATA / "reports.json.part"
    part.write_text(json.dumps({"reports": saved}, ensure_ascii=False), encoding="utf-8")
    os.replace(part, DATA / "reports.json")


def add(question, answer, label, cites, note="", reasons=(), better=None):
    """reasons: why the answer was Not verified, as answer.generate() codes them.
    better: the searched passage the student says is the right one, with its rank."""
    if not (all(isinstance(value, str) for value in (question, answer, note))
            and label in LABELS and isinstance(cites, list) and isinstance(reasons, (list, tuple))
            and all(isinstance(code, str) and len(code) <= 40 for code in reasons)):
        raise TypeError
    if len(note) > MAX_NOTE:
        raise ValueError(f"The note on a report can be up to {MAX_NOTE} characters.")
    # A long answer is cut rather than refused, so that it can still be reported.
    report = {"id": uuid.uuid4().hex[:12], "time": time.strftime("%Y-%m-%d %H:%M"),
              "question": question[:MAX_TITLE], "answer": answer[:MAX_TEXT], "label": label,
              "cites": [clean_cite(cite) for cite in cites[:MAX_CITES]], "note": note.strip()}
    if reasons:
        report["reasons"] = list(reasons[:10])
    if better is not None:
        if not (type(better["rank"]) is int and better["rank"] > 0 and isinstance(better["text"], str)):
            raise TypeError
        report["better"] = dict(clean_cite({**better, "quote": better["text"]}), rank=better["rank"])
    with _lock:
        _save(load() + [report])


def delete(wanted):
    with _lock:
        saved = load()
        kept = [report for report in saved if report["id"] != wanted]
        if len(kept) == len(saved):
            raise ValueError("That report no longer exists.")
        _save(kept)
