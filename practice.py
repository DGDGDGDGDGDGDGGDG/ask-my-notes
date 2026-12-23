"""Flashcards the student missed, kept in data/weak_cards.json so that they can be practised
again later without the model.

A card stays until it has been got right twice in a row, and is only given back while its page
still has the text it was made from. They stay on this computer.
"""
import hashlib
import json
import os
import threading
from itertools import combinations

from scope import KINDS, Scope
from search import DATA

RIGHT_TO_DROP = 2  # right answers in a row after which a missed card is no longer weak
MAX_CARDS = 500  # the oldest are dropped beyond this
FIELDS = {"question": str, "answer": str, "quote": str, "source": str, "page": int,
          "needs_check": bool, "text": str, "corrected": bool}
TIMES = ("start", "end")  # of a transcript part
_lock = threading.RLock()  # requests run at the same time, and each change rewrites the file


def load():
    """[{"card": card, "right": in a row, "page_text": hash}], oldest first."""
    try:
        saved = json.loads((DATA / "weak_cards.json").read_text(encoding="utf-8"))["cards"]
        if not all(isinstance(entry["card"]["source"], str) and isinstance(entry["right"], int)
                   for entry in saved):
            raise TypeError
        return saved
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        # Carrying on would overwrite it with the next change and lose what it holds.
        raise ValueError("The missed cards could not be read: weak_cards.json in the data folder "
                         "is damaged.") from None


def _save(saved):
    DATA.mkdir(parents=True, exist_ok=True)
    part = DATA / "weak_cards.json.part"
    part.write_text(json.dumps({"cards": saved[-MAX_CARDS:]}, ensure_ascii=False), encoding="utf-8")
    os.replace(part, DATA / "weak_cards.json")


def page_text(passages, source, page):
    """A mark of what a page says now."""
    said = [p["text"] for p in passages if p["source"] == source and p["page"] == page]
    return hashlib.sha256("\n".join(said).encode()).hexdigest()


def _shown_as(passage):
    """The texts a card of this passage may carry: all of it, or what a kind filter leaves."""
    yield passage["text"]
    for size in range(1, len(KINDS)):
        for kinds in combinations(KINDS, size):
            if trimmed := Scope(kinds=kinds)._of_kinds(passage):
                yield trimmed["text"]


def _key(card):
    return card["source"], card["page"], card["question"]


def mark(card, right, passages):
    """Record that a card was got right or missed. Returns how often in a row it has been got
    right since it was missed (0 just after a miss), or None if it is not a weak card.
    passages are those of the card's file."""
    if not (isinstance(card, dict) and type(right) is bool
            and all(type(card.get(name)) is kind for name, kind in FIELDS.items())):
        raise TypeError
    kept = {name: card[name] for name in FIELDS}
    kept.update({name: card[name] for name in TIMES if type(card.get(name)) in (int, float)})
    if not any(card["text"] in _shown_as(p) for p in passages
               if p["source"] == card["source"] and p["page"] == card["page"]):
        raise ValueError("That page's text has changed, so the card was not saved.")
    with _lock:
        saved = load()
        old = next((entry for entry in saved if _key(entry["card"]) == _key(kept)), None)
        if right and not old:
            return None
        streak = old["right"] + 1 if right else 0
        rest = [entry for entry in saved if entry is not old]
        if streak >= RIGHT_TO_DROP:
            _save(rest)
            return None
        _save(rest + [{"card": kept, "right": streak,
                       "page_text": page_text(passages, kept["source"], kept["page"])}])
    return streak


def listed(passages, wanted):
    """The missed cards of the wanted (source, page) pairs whose pages are unchanged."""
    return [dict(entry["card"], weak=entry["right"]) for entry in load()
            if (entry["card"]["source"], entry["card"]["page"]) in wanted
            and entry["page_text"] == page_text(passages, entry["card"]["source"],
                                                entry["card"]["page"])]


def forget(source):
    """Drop the cards of a file that was removed."""
    with _lock:
        saved = load()
        kept = [entry for entry in saved if entry["card"]["source"] != source]
        if len(kept) != len(saved):
            _save(kept)
