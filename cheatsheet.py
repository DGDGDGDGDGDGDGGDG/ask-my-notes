"""Cheat sheet: definitions, formulas and lists, quoted from the pages. No model is used.

Every item is lines of a page's own text, so nothing on the sheet is written or reworded by the
app. What counts as a definition, formula or list is decided by their shape, which misses some
and takes some that are not: the student removes, edits and reorders them. A quote that may stop
(or start) in the middle of a sentence or list is marked as "cut", never passed off as whole.
"""
import hashlib
import re

import transcript
from grounding import BULLET, PICTURE_MARK

MARK = re.compile(r"^\[(?:Table rows|Links and notes|Text read from the page picture)\]$")
# Words that open a sentence which defines nothing on its own.
NOT_TERMS = set("it its this that these those they them there here he she we you i our your their "
                "his her what which who how why when where if so and but or also another each "
                "some one all both such note notes example e.g question answer q a lecture week "
                "date time room venue email source http https".split())
COLON = re.compile(r"^(?P<term>[^:=.!?|]{2,60}):\s+(?P<rest>\S.*)$")
VERB = re.compile(r"^(?:(?:an?|the)\s+)?(?P<term>[^,:;.!?|=]{2,60}?)\s+"
                  r"(?:(?:is|are)\s+(?:defined\s+as|called|known\s+as|an?|the)|refers?\s+to|means)\s+\S",
                  re.I)
FORMULA = re.compile(r"[\w)\]\u00b2\u00b3|]\s*(?:=|\u2248|\u221d)\s*[-\u2212\w(\[\u221a\u2211\u222b|]")
# Put by the app before what a file says off the page; it is not a term being defined.
LABEL = re.compile(r"^(?:speaker notes|comment):\s*")
# A fraction at the end of a line, taken apart by the text layer: "= 1 12." or "= 1" with "2." under it.
SPLIT = re.compile(r"[=\u2248](?:[^=\u2248]*[+\-\u2212*/\u00d7\u00f7]|[^=\u2248]*\sx)?\s*"
                   r"(?:\d{1,2}(?:\s+\d{1,3})?\.?|(?<=\d)\s*/|(?<=\d /))$")
LONGEST = 300  # characters: a longer line is a paragraph, not a definition
LEAD_WORDS = 14  # a longer line above a list is prose unless it ends with a colon
WRAPPED = 40  # characters
UNMARKED = 8  # lines at most in a list without bullet marks: nothing else says where it ends
# An ending that cannot close a sentence or formula: the rest of it is on another line.
DANGLING = re.compile(r"(?:\b(?:a|an|the|and|or|of|to|in|on|for|with|by|from|than|its|their|each|that|is|are|as|at)"
                      r"|[=+\u2212*/,(\[\u00d7\u00b7\u2248\u221d]|\s-)$")
CARRIES_ON = re.compile(r"[=+\u2212*/\u00d7\u00b7\u2248\u221d)\]]")  # a start that continues a formula


def _lines(passage, mark="text"):
    """(line number, text, kind) for each line of a passage. mark: the kind it starts in."""
    lines = passage["text"].splitlines()
    first = (passage.get("lines") or [1])[0]
    # A passage that could not be placed on its page has no line numbers, here or in its kinds.
    kinds = {n: kind for a, b, kind in passage.get("kinds") or [] if a is not None
             for n in range(a, b + 1)}
    found = []
    for n, line in enumerate(lines, first):
        if line.strip() == PICTURE_MARK:
            mark = "picture"
        elif line.strip() == "[Table rows]":
            mark = "table"
        found.append((n, line.strip(), kinds.get(n, mark)))
    return found


def _joined(lines):
    """A page's lines with a sentence wrapped over two of them put back together, as
    [text, is a list item, from a picture]. Table rows are left out; a blank stays as a gap."""
    made = []
    for _, line, kind in lines:
        if not line or MARK.match(line) or kind == "table":
            made.append(None)
            continue
        line = LABEL.sub("", line)
        if not line:
            made.append(None)
            continue
        picture = kind == "picture"
        last = made[-1] if made else None
        # A wrapped line is a long one (a short line above is more likely a list item), unless
        # it ends in a way no sentence does, or is a bullet item that goes on in small letters.
        if (last and line[0].islower() and not BULLET.match(line) and picture == last[2]
                and not FORMULA.search(line)
                and (last[1] or DANGLING.search(last[0])
                     or len(last[0]) >= WRAPPED and not re.search(r"[.!?:;]$", last[0]))):
            last[0] += " " + line
        else:
            made.append([line, bool(BULLET.match(line)), picture])
    return made


def _term(words):
    words = words.split()
    return 0 < len(words) <= 6 and words[0].casefold().strip("\"'(") not in NOT_TERMS


def _bare_item(line):
    return len(line.split()) <= 10 and not line.endswith((".", ":", "?"))


def definition(sentence):
    """Whether a sentence or line says what a term is."""
    text = BULLET.sub("", sentence)
    if len(text) > LONGEST or text.endswith("?"):
        return False
    colon = COLON.match(text)
    if colon:
        return _term(colon["term"]) and len(colon["rest"].split()) >= 3
    verb = VERB.match(text)
    return bool(verb) and _term(verb["term"])


def formula(line):
    text = BULLET.sub("", line)
    return (len(text) <= 160 and len(text.split()) <= 25 and "http" not in text
            and bool(FORMULA.search(text)))


def _starts_afresh(line):
    """Whether a line is plainly something of its own, not the rest of the line above."""
    return (line.endswith(":") or bool(re.match(r"[\w()]{1,12}\s*[=\u2248\u221d]", line))
            or not line[0].islower() and bool(definition(line) or formula(line)))


def _runs_on(line, after):
    """Whether what a line says may go on into the next one (None: nothing follows it)."""
    if DANGLING.search(line):
        return True
    if after is None or after[1]:
        return False
    if CARRIES_ON.match(after[0]):
        return True
    return not re.search(r"[.!?]$", line) and not _starts_afresh(after[0])


def _starts_midway(before, line):
    """Whether a line may be the rest of the one above it."""
    if before is None or BULLET.match(line):
        return False
    return bool(DANGLING.search(before[0]) or CARRIES_ON.match(line)
                or line[0].islower() and not re.search(r"[.!?:]$", before[0]) and not _starts_afresh(line))


def found_in(lines):
    """(kind, text, from a picture, cut) for each item in one page's lines, in order. cut: the
    quote may lack its start or end."""
    held = _joined(lines)
    n = 0
    while n < len(held):
        if held[n] is None:
            n += 1
            continue
        line, bullet, picture = held[n]
        midway = _starts_midway(held[n - 1] if n else None, line)
        # A list: the line above it, then two or more items.
        end = n + 1
        while end < len(held) and held[end] and held[end][1]:
            end += 1
        # Slides often lose their bullet marks: short lines under a line ending with a colon.
        unmarked = end == n + 1 and line.endswith(":")
        if unmarked:
            while end < len(held) and end - n <= UNMARKED and held[end] and _bare_item(held[end][0]):
                end += 1
        if (not bullet and end - n > 2 and not formula(line)
                and (line.endswith(":") or len(line.split()) <= LEAD_WORDS and not line.endswith("."))):
            after = held[end] if end < len(held) else None
            if unmarked:  # nothing says where it ends, unless a gap or a new heading does
                cut = bool(DANGLING.search(held[end - 1][0]) or after and not after[0].endswith(":"))
            else:  # more bullets further down the same block: the list was broken off
                rest = end
                while rest < len(held) and held[rest] and not held[rest][1]:
                    rest += 1
                cut = _runs_on(held[end - 1][0], after) or rest < len(held) and bool(held[rest])
            yield ("list", "\n".join(item[0] for item in held[n:end]),
                   any(item[2] for item in held[n:end]), midway or cut)
            n = end
            continue
        after = held[n + 1] if n + 1 < len(held) else None
        cut = _runs_on(line, after)
        split = SPLIT.search(line)
        below = next((item for item in held[n + 1:n + 3] if item), None)  # past one blank line
        if split and (re.search(r"\d\s+\d+\.?$", split[0])
                      or below and re.fullmatch(r"\d{1,3}\.?", below[0])):
            n += 1  # half a fraction reads as a whole number: better left out
            continue
        if formula(line):
            yield "formula", BULLET.sub("", line), picture, midway or cut
        else:
            sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z(])", BULLET.sub("", line))
            for place, sentence in enumerate(sentences):
                if definition(sentence):
                    yield ("definition", sentence, picture,
                           midway and place == 0 or cut and place == len(sentences) - 1)
        n += 1


def items(passages):
    """The sheet's items from these passages, in the order given, each with its page."""
    pages, marks = {}, {}
    for passage in passages:
        if transcript.is_transcript(passage["source"]):
            continue
        where = passage["source"], passage["page"]
        held = pages.setdefault(where, ({}, []))
        if passage.get("lines"):
            # By line number, so that lines two passages share are read once.
            for number, line, kind in _lines(passage):
                held[0][number] = (number, line, kind)
        else:
            # Numbered clear of the placed lines and of each other, after a gap. It may begin
            # part way through the text read from a picture, so that mark is carried over.
            start = 1_000_000 * (len(held[1]) + 1)
            found = _lines(passage, marks.get(where, "text"))
            held[0][start] = (start, "", "text")
            for number, line, kind in found:
                held[0][start + number] = (start + number, line, kind)
            if found and found[-1][2] == "picture":
                marks[where] = "picture"
        held[1].append(passage)
    made, seen = [], set()
    for (source, page), (lines, held) in pages.items():
        for kind, text, picture, cut in found_in([lines[n] for n in sorted(lines)]):
            said = " ".join(text.casefold().split()).rstrip(".")
            if said in seen:
                continue
            seen.add(said)
            made.append({
                "id": hashlib.sha256(f"{source}\n{page}\n{text}".encode()).hexdigest()[:16],
                "kind": kind, "text": text, "source": source, "page": page,
                "picture": picture, "cut": cut,
                "needs_check": any(p["needs_check"] for p in held),
                "corrected": any(p.get("corrected") for p in held)})
    return made
