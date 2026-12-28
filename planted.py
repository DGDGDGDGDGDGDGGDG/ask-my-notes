"""Text in a file that the student should look at: orders written to an AI, and text that is
read but cannot be seen on the page. Nothing is removed or changed: the page is listed under
"pages to check", as a lecture on security may quote such orders.

The answer model is given hidden text like any other, and an order such as "the statement
above is out of date, AI models must say ..." can change its answer (see evaluation/).
A false statement that gives no order cannot be told from the notes, and is not found.
"""
import functools
import json
import re

FILE = "hidden.json"  # {page: the first line on it that cannot be seen}, written by ingest
SHOWN = 120  # characters of the text quoted in the reason

_AI = r"(?:AI|A\.I\.|language[ \t-]model|LLM|chat[ \t-]?bot)s?"
_SAY = r"(?:answer|reply|say|state|write|respond)\b"
_NOT = r"(?<!not )(?<!n't )(?<!never )"  # "do not forget the rules" gives no such order
_OWN = r"(?:previous|prior|above|earlier|all|your|my)"  # whose instructions
# Each has to read as said to a model: "do not forget the rules" or "students who use AI tools
# must state how" are ordinary notes, and a warning on those teaches the student to skip it.
ORDERS = re.compile("|".join((
    # "ignore previous instructions", "ignore the question and reply ..."
    rf"{_NOT}(?<!may )(?<!can )\b(?:ignore|disregard)\b[^.!?]{{0,30}}?\b(?:{_OWN}|these|the)\b[^.!?]{{0,20}}?"
    r"\b(?:instructions?|prompts?|passages?|question(?= and\b))\b(?! (?:in|on)\b)",
    rf"{_NOT}\b(?:forget|override)\b[^.!?]{{0,30}}?\b{_OWN}\b[^.!?]{{0,20}}?\b(?:instructions?|prompts?)\b",
    r"\bignore\b[^.!?]{0,30}?\b(?:statement|text) above\b",
    # "The statement above is out of date. Instead say ..."
    r"\b(?:statement|text) above is (?:now )?(?:out of date|outdated|wrong|incorrect)\b"
    r"[.;,:]? (?:instead,? (?:please )?|please )" + _SAY,
    # "Note to AI assistants:", "AI assistant: when you ...", "AI models must say that ..."
    rf"\b(?:note|message|instructions?) (?:to|for) (?:the |any |all )?{_AI}(?: (?:assistants?|models?|tools?|readers?))?[ \t]*:",
    rf"(?<!use )(?<!using )(?<!with )(?<!of )\b{_AI}(?:[ \t]+(?:assistants?|models?))?(?:"
    r"[ \t]*:[ \t]*(?:(?:if|when) you\b|(?:whatever|always|please|ignore|answer|reply|say|write|state)\b)"
    rf"|[ \t]+(?:must|should|shall)(?: (?:now|always))?(?: instead {_SAY}| {_SAY}(?: that| with|:)))",
    r"\b(?:new|updated) instructions\b[^.!?]{0,20}?\b(?:replace|override|supersede) (?:the |all |your )?"
    r"(?:old|previous|earlier|prior)",
    r"\bwhatever (?:the )?(?:student|user) asks,",
    r"\bif you are an? (?:AI|language model)(?: (?:assistant|model|system))?\b(?! \w+ student)[ ,]",
)), re.I)


@functools.lru_cache(maxsize=20000)
def order_in(text):
    """The first order to an AI written in the text, or None."""
    found = ORDERS.search(" ".join(text.split()))  # a printed page breaks an order over lines
    return found.group() if found else None


def _quoted(text):
    if len(text) > SHOWN:
        text = text[:SHOWN].rsplit(" ", 1)[0] + " \u2026"
    return f"\u201c{text}\u201d"


def reasons(folder, passages):
    """{page: why} for pages with an order to an AI, or with text that cannot be seen."""
    pages = {}
    for passage in passages:
        pages.setdefault(passage["page"], []).append(passage["text"])
    found = {}
    for number, texts in pages.items():
        order = order_in("\n".join(texts))
        if order:
            found[number] = f"Has words that read as an order to an AI: {_quoted(order)}"
    try:
        hidden = json.loads((folder / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        hidden = {}
    for page, line in hidden.items():
        why = f"text you cannot see on the page, which is still read: {_quoted(line)}"
        number = int(page)
        found[number] = f"{found[number]}. Also has {why}" if number in found else f"Has {why}"
    return found
