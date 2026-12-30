"""Flashcards the student has marked, kept in data/weak_cards.json so that they can be practised
again on a later day without the model.

A missed card is due at once and stays so until it has been got right twice in a row. From then on
each right answer on or after its due date puts it further off (GAPS), and a miss starts it again.
A card is only given back while its page still has the text it was made from. They stay on this
computer.
"""
import hashlib
import json
import os
import threading
from datetime import date, timedelta
from itertools import combinations

from quiz import usable
from scope import KINDS, Scope
from search import DATA

RIGHT_TO_SPACE = 2  # right answers in a row after which a missed card is no longer weak
GAPS = (1, 3, 7, 16, 35, 90)  # days until a card is due again, from RIGHT_TO_SPACE in a row on
MAX_CARDS = 2000  # beyond this, cards are dropped: those not weak first, marked longest ago first
FIELDS = {"question": str, "answer": str, "quote": str, "source": str, "page": int,
          "needs_check": bool, "text": str, "corrected": bool}
TIMES = ("start", "end")  # of a transcript part
_lock = threading.RLock()  # requests run at the same time, and each change rewrites the file


def load():
    """[{"card": card, "right": in a row, "due": date, "page_text": hash}], marked longest ago
    first. Cards saved before there were due dates have none, and are due."""
    try:
        saved = json.loads((DATA / "weak_cards.json").read_text(encoding="utf-8"))["cards"]
        if not all(isinstance(entry["card"]["source"], str) and isinstance(entry["right"], int)
                   for entry in saved):
            raise TypeError
        for entry in saved:
            _due(entry)
        return saved
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        # Carrying on would overwrite it with the next change and lose what it holds.
        raise ValueError("The missed cards could not be read: weak_cards.json in the data folder "
                         "is damaged.") from None


def _due(entry):
    return date.fromisoformat(entry["due"]) if "due" in entry else date.min


def _capped(saved):
    """At most MAX_CARDS of them, in the same order. The last is the one just marked, so it stays."""
    excess = len(saved) - MAX_CARDS
    if excess <= 0:
        return saved
    oldest = sorted(range(len(saved) - 1), key=lambda i: saved[i]["right"] < RIGHT_TO_SPACE)
    dropped = set(oldest[:excess])
    return [entry for i, entry in enumerate(saved) if i not in dropped]


def _save(saved):
    DATA.mkdir(parents=True, exist_ok=True)
    part = DATA / "weak_cards.json.part"
    part.write_text(json.dumps({"cards": _capped(saved)}, ensure_ascii=False), encoding="utf-8")
    os.replace(part, DATA / "weak_cards.json")


def page_text(passages, source, page):
    """A mark of what a page says now."""
    said = [p["text"] for p in passages if p["source"] == source and p["page"] == page]
    return hashlib.sha256("\n".join(said).encode()).hexdigest()


def _shown_as(page):
    """The texts a card may carry, given the passages of its page: a whole passage, or a part that
    quiz.usable cuts from the page (it leaves out links and picture text, and joins and splits
    again), each with all kinds of content or only those a filter leaves."""
    for size in range(len(KINDS)):  # none chosen: nothing is filtered
        for kinds in combinations(KINDS, size):
            trimmed = [t for p in page if (t := Scope(kinds=kinds)._of_kinds(p))]
            for p in trimmed + usable(trimmed):
                yield p["text"]


def _key(card):
    return card["source"], card["page"], card["question"]


def mark(card, right, passages, saved_only=False):
    """Record that a card was got right or missed. Returns {"weak": how often in a row it has been
    got right since it was missed (0 just after a miss), or None if it is not weak,
    "days": until it is due again, or None if it is weak}. passages are those of the card's file.
    With saved_only, a card not kept already is left out (a quiz question got right)."""
    if not (isinstance(card, dict) and type(right) is bool
            and all(type(card.get(name)) is kind for name, kind in FIELDS.items())):
        raise TypeError
    kept = {name: card[name] for name in FIELDS}
    kept.update({name: card[name] for name in TIMES if type(card.get(name)) in (int, float)})
    page = [p for p in passages if p["source"] == card["source"] and p["page"] == card["page"]]
    if card["text"] not in _shown_as(page):
        raise ValueError("That page's text has changed, so the card was not saved.")
    said = page_text(passages, kept["source"], kept["page"])
    today = date.today()
    with _lock:
        saved = load()
        old = next((entry for entry in saved if _key(entry["card"]) == _key(kept)), None)
        if saved_only and not old:
            return {"weak": None, "days": None}
        # Right again before it is due: going through a deck twice must not put a card further off.
        if (right and old and old["right"] >= RIGHT_TO_SPACE and old["page_text"] == said
                and _due(old) > today):
            return {"weak": None, "days": (_due(old) - today).days}
        if not right:
            streak = 0
        else:  # a card never missed is known already, so it starts at the second gap
            streak = old["right"] + 1 if old else RIGHT_TO_SPACE + 1
        spaced = streak >= RIGHT_TO_SPACE
        days = GAPS[min(streak - RIGHT_TO_SPACE, len(GAPS) - 1)] if spaced else 0
        _save([entry for entry in saved if entry is not old]
              + [{"card": kept, "right": streak, "due": (today + timedelta(days)).isoformat(),
                  "page_text": said}])
    return {"weak": None, "days": days} if spaced else {"weak": streak, "days": None}


def listed(passages, wanted):
    """The saved cards of the wanted (source, page) pairs whose pages are unchanged, as
    (due, later): missed cards first among those due, and the rest soonest first. A card that
    is not weak has review set, and one that is not yet due also the days until it is."""
    today = date.today()
    due, later = [], []
    for entry in sorted(load(), key=lambda e: (e["right"] >= RIGHT_TO_SPACE, _due(e))):
        source, page = entry["card"]["source"], entry["card"]["page"]
        if (source, page) not in wanted or entry["page_text"] != page_text(passages, source, page):
            continue
        card = dict(entry["card"])
        if entry["right"] < RIGHT_TO_SPACE:
            due.append(dict(card, weak=entry["right"]))
        elif _due(entry) <= today:
            due.append(dict(card, review=True))
        else:
            later.append(dict(card, review=True, days=(_due(entry) - today).days))
    return due, later


def forget(source):
    """Drop the cards of a file that was removed."""
    with _lock:
        saved = load()
        kept = [entry for entry in saved if entry["card"]["source"] != source]
        if len(kept) != len(saved):
            _save(kept)
