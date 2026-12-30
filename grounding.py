"""Check an answer against the passages it was supposedly taken from."""
import re
from difflib import SequenceMatcher

from events import DATE, TIME, other_event
from formulas import miscopied, unplaced
import traces

# Common words that say nothing about whether a claim came from the notes.
STOP = set("a an and are as at be because been being by can could do does for from has have how "
           "if in into is it its no not of on or should so such than that the their them there "
           "these they this those to use used uses was were what when where which who why will "
           "with would yes you your according passage passages rule page example "
           "haves called name named known term means meaning refers referred "
           "another other also any all some each every".split())
# "three times" and "Retry limit: 3" say the same; "one" is left out, it is mostly not a count.
NUMBERS = {w: str(n) for n, w in enumerate("two three four five six seven eight nine ten eleven "
                                           "twelve".split(), start=2)}
ORDINALS = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh "
            "twelfth").split()
MIN_SUPPORT = 0.75  # share of the answer's new words that one passage must contain
CJK = "\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af"
# A number may be joined to its unit ("30ms"), but not follow a letter ("H2O").
NUMBER = re.compile(r"\b(\d+(?:[.,]\d+)*|(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b)",
                    re.IGNORECASE)
JOINED = re.compile(r"\b(\d+(?:[.,]\d+)*)(?=[^\W\d_])")  # "30" in "30ms"
NEGATION = re.compile(r"\b(no|not|never|none|cannot|without|neither|nor)\b|n['\u2019]t\b", re.IGNORECASE)

# Every spelling of a unit, by the one name it is compared under. Symbols keep their case
# (MB is not Mb); written-out words do not.
SYMBOLS = {name: unit for unit, names in {
    "ns": "ns", "us": "us \u00b5s \u03bcs", "ms": "ms msec", "s": "s sec secs", "min": "min mins",
    "h": "h hr hrs", "week": "wk wks", "year": "yr yrs",
    "B": "B", "kB": "KB kB", "MB": "MB", "GB": "GB", "TB": "TB", "kb": "kb", "mb": "mb", "gb": "gb",
    "kbit": "Kb Kbit kbit", "Mbit": "Mb Mbit", "Gbit": "Gb Gbit",
    "Hz": "Hz", "kHz": "kHz", "MHz": "MHz", "GHz": "GHz",
    "nm": "nm", "mm": "mm", "cm": "cm", "m": "m", "km": "km", "mg": "mg", "g": "g", "kg": "kg",
    "V": "V", "mV": "mV", "A": "A", "mA": "mA", "W": "W", "kW": "kW", "MW": "MW", "px": "px",
    "%": "%", "\u00b0C": "\u00b0C", "\u00b0F": "\u00b0F"}.items() for name in names.split()}
SPELLED = {name: unit for unit, names in {
    "ns": "nanosecond", "us": "microsecond", "ms": "millisecond", "s": "second", "min": "minute",
    "h": "hour", "day": "day", "week": "week", "month": "month", "year": "year", "B": "byte",
    "kB": "kilobyte", "MB": "megabyte", "GB": "gigabyte", "TB": "terabyte", "bit": "bit",
    "kbit": "kilobit", "Mbit": "megabit", "Gbit": "gigabit", "Hz": "hertz", "kHz": "kilohertz",
    "MHz": "megahertz", "GHz": "gigahertz", "mm": "millimetre millimeter",
    "cm": "centimetre centimeter", "m": "metre meter", "km": "kilometre kilometer",
    "mg": "milligram", "g": "gram", "kg": "kilogram", "V": "volt", "W": "watt",
    "%": "percent"}.items() for name in names.split()}
_WORD = "|".join([*(re.escape(n) for n in sorted(SYMBOLS, key=len, reverse=True)),
                  *(f"(?i:{n}s?)" for n in sorted(SPELLED, key=len, reverse=True))])
_UNIT = rf"(?:{_WORD})(?![^\W_])"
_VALUE = rf"(?:\d+(?:[.,]\d+)*|(?i:\b(?:one|{'|'.join(NUMBERS)})\b))"
_GAP = r"[ \t\u00a0]*"
# "10-20 ms" and "10 to 20 ms" give both numbers the unit.
_RANGE = rf"{_GAP}(?:[-\u2013\u2014]|\bto\b|\bor\b){_GAP}"
QUANTITY = re.compile(
    rf"(?<![^\W\d_])(?<!\d[.,])(?P<values>(?:(?i:between) {_VALUE} and )?{_VALUE}(?:{_RANGE}{_VALUE})*)"
    rf"(?:{_GAP}|-)(?P<unit>{_UNIT})(?P<per>(?:/|[ \t]+per[ \t]+)(?:{_UNIT}|[^\W\d_]+))?")


def _number(text):
    """One spelling for a number: "1,000" is "1000", "3.0" is "3" and "eleven" is "11"."""
    text = NUMBERS.get(text.lower(), "1" if text.lower() == "one" else text)
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", text):
        text = text.replace(",", "")
    return re.sub(r"^(\d+)\.0+$", r"\1", text)


def _unit(name):
    if name in SYMBOLS:
        return SYMBOLS[name]
    word = name.lower()
    return SPELLED.get(word) or SPELLED.get(word.removesuffix("s"), word)


def quantities(text):
    """(start, end, (number, unit)) for each number that has a unit."""
    for found in QUANTITY.finditer(text):
        unit, per = _unit(found["unit"]), found["per"]
        if per:
            unit += "/" + _unit(re.sub(r"^(/|\s+per\s+)", "", per))
        for value in re.finditer(_VALUE, found["values"]):
            if unit == "s" and found["unit"] == "s" and re.fullmatch(r"(1[89]|20)\d0", value[0]):
                continue  # "the 1990s"
            yield found.start() + value.start(), found.end(), (_number(value[0]), unit)


def lacking(claim, passage):
    """The claim's numbers with a unit that the passage does not give that unit."""
    wanted = list(quantities(claim))
    if not wanted:
        return []
    held = {q for _, _, q in quantities(passage)}
    # A table may name the unit once, in brackets: "Timeout (ms)" and then "30".
    headed = {_unit(u) for u in re.findall(rf"\(\s*({_WORD})\s*\)", passage)}
    bare = {_number(n) for n in re.findall(r"(?<![\w.,])\d+(?:[.,]\d+)*(?![^\W_])", passage)}
    bare -= {number for number, _ in held}
    return [w for w in wanted if w[2] not in held and not (w[2][1] in headed and w[2][0] in bare)]


def plain(text):
    """The text with numbers spelled one way, "30ms" as two words and "2nd" as "second"."""
    text = re.sub(r"(?<![\w.,])\d{1,3}(?:,\d{3})+(?![\d,])", lambda m: _number(m[0]), text)
    text = re.sub(r"(?<![\d.,])(\d+)\.0+(?!\d|[.,]\d)", r"\1", text)
    text = re.sub(r"\b(1[0-2]|[1-9])(?:st|nd|rd|th)\b", lambda m: ORDINALS[int(m[1]) - 1], text)
    return re.sub(rf"(\d)(?={_UNIT})", r"\1 ", text)


def ordinals(text):
    """The places in an order that a text names: "2nd" and "second" are both "second"."""
    found = {m[0].lower() for m in re.finditer(r"\b\d+(?:st|nd|rd|th)\b", plain(text), re.I)}
    timed = r"(?:\d|\b(?:a|one|per|each|every))[ -]"  # "30 second", "per second": a length of time
    words = re.sub(rf"{timed}second\b", " ", plain(text), flags=re.I)
    return found | {w for w in re.findall(r"[a-z]+", words.lower()) if w in ORDINALS}


def tokens(text):
    """Words in any language. Chinese, Japanese and Korean are written without spaces, so a run
    of their characters gives its overlapping pairs of characters instead."""
    found = []
    for word in re.findall(rf"[{CJK}]+|(?:(?![{CJK}])[^\W_])+", text.casefold()):
        if re.match(rf"[{CJK}]", word):
            found += [word[i:i + 2] for i in range(max(len(word) - 1, 1))]
        else:
            found.append(word)
    return found


def stems(text):
    """Meaningful words, cut to five letters so that "user" and "users" match."""
    # "stories" is "story": five letters alone would keep them apart. "movie" goes along.
    return [NUMBERS.get(w, re.sub(r"(?<=\w\w)ies?$", "y", w))[:5] for w in tokens(plain(text))
            if w not in STOP and (len(w) > 2 or w.isdigit() or re.match(rf"[{CJK}]", w))]


def figures(text):
    """The numbers a text states, with number words as digits."""
    return {_number(n) for n in NUMBER.findall(plain(text)) if n.lower() != "one"}


# "Should" and "could" are ignored words, yet "Should Have" and "Could Have" are different
# priorities. These are the ways a text uses such a word as a name; "it should load" is none.
_MODAL = r"(?i:must|should|could|would|won['\u2019]?t|will[ \t]+not)"
_NAMED = r"(?:Must|Should|Could|Would|Won['\u2019]?t|MUST|SHOULD|COULD|WOULD|WON['\u2019]?T)"
PRIORITY = tuple(re.compile(form) for form in (
    rf"\b({_MODAL})(?:-(?i:haves?)\b|[ \t]+(?i:haves)\b)",  # "should-have", "could haves"
    rf"\b({_NAMED})[ \t]+(?:Have|HAVE)s?\b",  # "Should Have"
    # "Must have:" as a heading or a cell; in a sentence "must have" is only a verb.
    rf"(?m)(?:^|\|)[ \t]*(?:(?:[-*\u2022]|\d+[.)])[ \t]*)?({_NAMED})[ \t]+haves?(?=[ \t]*(?:[:|(\u2013\u2014]|-[ \t]|$))",
    rf"\b(?i:an?)[ \t]+({_MODAL})[ \t]+(?i:have)\b",  # "a could have"
    rf"\b({_MODAL})[ \t]+(?i:items?|requirements?|priority|priorities|category|features|stories)\b",
    rf"[\"'\u201c\u2018]({_MODAL})(?:[ \t]+(?i:haves?))?[\"'\u201d\u2019]",  # in quotes
    rf"(?:[a-z]|[,:;|(])[ \t]+({_NAMED})\b",  # capitalised inside a sentence: "some Should items"
    rf"(?m)(?:^|\|)[ \t]*(?:[-*\u2022][ \t]*)?({_NAMED})(?=[ \t]*(?:[:|\u2013\u2014]|-[ \t]|$))",
))


def _priorities(text):
    """(start, end, name) of each word used as the name of a priority."""
    found = {}
    for form in PRIORITY:
        for match in form.finditer(text):
            word = match[1].casefold()
            found[match.span(1)] = "wont" if word.startswith(("wo", "wi")) else word
    return [(start, end, name) for (start, end), name in sorted(found.items())]


def priorities(text):
    return {name for _, _, name in _priorities(text)}


def unmuddled(text):
    """The text with "Won't", used as the name of a priority, spelled "Wont", so that it is
    not read as a "not". "We won't ship it" is left as it is."""
    for start, end, name in reversed(_priorities(text)):
        if name == "wont" and text[start:end].casefold().startswith("won"):
            text = f"{text[:start]}{text[start]}ont{text[end:]}"
    return text


def _marked(text):
    """The text with each priority's name as a word that stems() does not ignore."""
    for start, end, name in reversed(_priorities(text)):
        text = f"{text[:start]}x{name}{text[end:]}"
    return text


PICTURE_MARK = "[Text read from the page picture]"


def printed(passage):
    """The passage's text without what was read from a picture of its page. A reader can give
    a number that is not printed there, such as the height of an unlabelled bar."""
    if "printed" in passage:  # set where a kind filter trimmed the passage
        return passage["printed"]
    if not (passage.get("kinds") and passage.get("lines")):  # older notes: what follows the mark is picture text
        return passage["text"].split(PICTURE_MARK)[0]
    lines, first = passage["text"].splitlines(), passage["lines"][0]
    return "\n".join(line for a, b, kind in passage["kinds"] if kind != "picture"
                     for line in lines[a - first:b - first + 1])


def picture_text(passage):
    """What was read from a picture of the passage's page."""
    if "printed" in passage:
        return passage.get("picture", "")
    if not (passage.get("kinds") and passage.get("lines")):
        return passage["text"].partition(PICTURE_MARK)[2]
    lines, first = passage["text"].splitlines(), passage["lines"][0]
    return "\n".join(line for a, b, kind in passage["kinds"] if kind == "picture"
                     for line in lines[a - first:b - first + 1])


def pictured(claim, question, passage, results):
    """The claim's numbers that only a picture reader vouches for. One that a picture holds,
    in any passage, must be on a printed line of this passage with a word of the question
    or claim: alone, as on the axis of a chart, it says nothing about what was asked."""
    stated = figures(claim)
    if re.match(r"\s*yes\b", claim, re.I):  # "Yes" states whatever numbers the question does
        stated |= figures(question)
    read = set().union(*(figures(picture_text(p)) for _, p in results))
    about = {w for w in stems(f"{claim} {question}") if not w.isdigit()}
    vouched = set()
    for line in printed(passage).splitlines():
        if about & set(stems(line)):
            vouched |= figures(line)
    return (stated & read) - vouched


# Words that may stand around "it" or "the second one" without saying what is meant.
POINTING = re.compile(rf"\b(?:it|its|that|this|these|those|them|they|one|ones|other|former|latter|"
                      rf"last|next|{'|'.join(ORDINALS)})\b", re.I)
# Whole words, not stems: "workshop" is not "works".
EMPTY = set("one ones other former latter last next about else again then thing things item items "
            "mean please explain explains explained explaining tell tells more exactly work works "
            "worked working important matter matters due happen happens happened happening differ "
            "differs different difference differences differently useful purpose purposes point "
            "points role roles involve involves involved need needs needed needing done start "
            "starts started starting end ends ended ending come comes coming list lists listed "
            "detail details detailed describe describes described give gives given "
            "cover covers covered mention mentions mentioned discuss discusses discussed".split()
            + ORDINALS)
# "in the lecture" or "on the last slide" says where to look, not what is meant.
WHERE = re.compile(r"\b(?:in|on|from|of|according to)\s+(?:(?:the|this|that|these|my|our)\s+)?"
                   r"(?:(?:last|next|previous|first|second|third)\s+)?(?:lecture|note|slide|page|"
                   r"course|module|class|chapter|document|file)s?(?:\s+\d+)?\b", re.I)


# Looser than WHERE, and only for unnamed(): "in the lecture slides", "in the lab", "in week 3".
ELSEWHERE = re.compile(r"\b(?:in|on|from|of|during|according to)\s+(?:(?:the|this|that|these|my|our)\s+)?"
                       r"(?:(?:last|next|previous|first|second|third)\s+)?(?:(?:lecture|note|slide|"
                       r"page|course|module|class|chapter|document|file|tutorial|lab|seminar|week|"
                       r"reading|handout|textbook|session)s?\b\s*)+"
                       rf"(?:(?:\d+|one|{'|'.join(NUMBERS)})\b)?", re.I)


def unnamed(question):
    """True if the question points at something without saying what, so that no passage can
    be known to answer it: "How does the second one work?" """
    question = ELSEWHERE.sub(" ", question)
    question = re.sub(r"\bdue (next|first|last)\b", "due", question, flags=re.I)  # says when
    pointing = [word for word in POINTING.findall(question) if word != "IT"]  # the subject
    named = [w for w in tokens(plain(question)) if w not in STOP | EMPTY
             and (len(w) > 2 or w.isdigit() or re.match(rf"[{CJK}]", w))]
    return bool(pointing) and not named


# Words that only agree or disagree. Without others there is nothing to look for in the notes.
AGREEING = {w[:5] for w in ["true", "false", "correct", "incorrect", "right", "wrong", "indeed",
                            "absolutely", "certainly", "definitely", "sure", "not", "cannot",
                            "doesn", "isn", "aren", "wasn", "weren", "don", "didn", "won"]}


def bare(claim):
    """True for "Yes.", "No, it doesn't." and the like, which agree or disagree with whatever
    was asked, and for an answer too short to have a word the check can look for."""
    return not set(stems(claim)) - AGREEING


AGREES = re.compile(r"^\s*(?:yes|correct|indeed)\b[,.!:]?", re.I)
# Words of a question that a "yes" does not assert.
UNASSERTED = {w[:4] for w in ["true", "false", "correct", "right", "wrong", "student", "need",
                              "needs", "lecture", "notes", "slide", "course", "module", "say",
                              "says", "mention", "mentions"]}


YES_OR_NO = re.compile(r"^\W*(?:is|are|am|was|were|does|do|did|can|could|will|would|should|must|"
                       r"has|have|had|may|might)\b", re.I)
CHOICE = re.compile(r"\bor\b(?!\s+not\b)", re.I)  # "stable or unstable?" is not yes or no


def unconfirmed(claim, question, passage):
    """True for an agreement that adds nothing to the question while the passage lacks a word
    of what was asked: "Yes, the exam room." to "Is the exam room locked?" To a yes-or-no
    question an answer agrees by repeating it, with or without a "yes"."""
    agreed = AGREES.match(claim)
    asking = WHERE.sub(" ", question)
    if not agreed and (not YES_OR_NO.match(asking) or CHOICE.search(asking)):
        return False
    asked = {w[:4] for w in stems(asking)} - UNASSERTED
    rest = claim[agreed.end():] if agreed else claim
    added = {w[:4] for w in stems(rest) if w not in AGREEING}
    return added <= {w[:4] for w in stems(question)} and not asked <= {w[:4] for w in stems(passage)}


def named(claim, question, results):
    """The passage that backs an answer that is only a two-letter name ("AI.", "Yes, OS."),
    which is too short for stems() to see, or None. One sentence must hold the name, written
    the same way, and every word asked about: "ML is a field." does not say which field
    studies plants."""
    names = set(re.findall(r"\b[A-Z]{2}\b", claim)) - {"NO", "OK"}
    if not names or set(stems(claim)) - AGREEING or re.search(NEGATION, claim):
        return None
    asked = {w[:4] for w in stems(question)} - UNASSERTED
    for _, p in results:
        for line in re.split(r"(?<=[.!?])\s+|\n", printed(p)):
            if (asked and asked <= {w[:4] for w in stems(line)} and not NEGATION.search(line)
                    and all(re.search(rf"\b{n}\b", line) for n in names)):
                return p
    return None


def written(claim, question, results):
    """The passage that backs an answer that is only a formula ("W_q = λ/μ"), whose letters
    are too short for stems() to see, or None. A printed line must be, or end with, the
    whole formula, and the question must name what stands left of its "="."""
    said = "".join(claim.split()).rstrip(".")
    left, sign, right = said.partition("=")
    alnum = lambda text: "".join(re.findall(r"[^\s_^{}?.,;:\"\u201c\u201d]", text))
    if not (sign and right and alnum(left)) or set(stems(claim)) - AGREEING:
        return None
    if alnum(left) not in {alnum(word) for word in question.split()}:
        return None
    for _, p in results:
        for line in printed(p).splitlines():
            line = " ".join(line.split()).rstrip(".")
            # Where the line holds more, the formula must begin a word of it.
            if any("".join(line[at:].split()) == said for at in range(len(line))
                   if not at or line[at - 1] == " " and line[:at].rstrip()[-1:].isalnum()):
                return p
    return None


def _closest(claim, passage):
    """The passage's sentences that share the most words with the claim."""
    wanted = set(stems(claim))
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n\s*\n|\n(?=[A-Z\-\u2022*])", passage) if s.strip()]
    scores = [len(wanted & set(stems(s))) for s in sentences]
    return [s for s, score in zip(sentences, scores) if score == max(scores)]


# "Not" in these says nothing is untrue.
IDIOM = re.compile(r"\b(?:more\s+(?:often\s+)?than\s+not|whether\s+or\s+not)\b", re.I)
# The word set aside: "not a contract", "rather than a contract".
SET_ASIDE = r"\s+(?:(?:a|an|the)\s+)?(\w+)"
INSTEAD = re.compile(r"\b(?:rather\s+than|instead\s+of)\b", re.I)


def _than_side(claim, sentence):
    """True if the claim takes up what the sentence compares against: "in the interior" of
    "more at the boundary than in the interior"."""
    head, _, tail = IDIOM.sub(" ", sentence).partition(" than ")
    return bool(set(stems(claim)) & (set(stems(tail)) - set(stems(head))))


def _as_not(claim, passage):
    """The claim with "rather than X" read as "not X", where the passage says "not X" and
    does not itself say "rather than"."""
    denied = set(re.findall(rf"(?:\bnot\b|n['\u2019]t\b){SET_ASIDE}", passage.casefold()))
    aside = set(re.findall(rf"{INSTEAD.pattern}{SET_ASIDE}", claim.casefold()))
    return INSTEAD.sub("not", claim) if aside and aside <= denied and not INSTEAD.search(passage) else claim


def reverses(claim, passage):
    """True if the sentences closest to the claim say "not" and it does not, or the reverse.

    Shared words cannot tell "requires light" from "does not require light".
    """
    claim = IDIOM.sub(" ", _as_not(re.sub(r"^\s*yes\b[,.]?", "", claim, flags=re.I), passage))
    # The idiom is left as a "not" unless the sentence holds every word of the claim, and the
    # claim does not turn its comparison round.
    closest = [s if IDIOM.search(s) and (set(stems(claim)) - set(stems(s)) or _than_side(claim, s))
               else IDIOM.sub(" ", s) for s in _closest(claim, passage)]
    # "You cannot do X until Y" states that Y is needed, which an answer may say without "not".
    if not NEGATION.search(claim) and any(re.search(r"\b(until|unless)\b", s, re.I) for s in closest):
        return False
    return all(bool(NEGATION.search(s)) != bool(NEGATION.search(claim)) for s in closest)


# "... desirable but not necessary and will only be included ...": one subject, two things said.
SAID_ALSO = re.compile(r"\band\s+(?=(?:will|is|are|can|may|should|must|does|do)\b)", re.I)


DENIED = re.compile(r"(?:\b(?:no|not|never|without|cannot)\b|n['\u2019]t\b)\s+(\w+)", re.I)


def _agrees(part, passage):
    """True if part has words to go by and every sentence closest to it says "not" as it does,
    and of the same word: "not welcome" is not backed by "not necessary"."""
    denied = set(DENIED.findall(part.casefold()))
    return len(set(stems(part))) >= 2 and all(
        bool(NEGATION.search(s)) == bool(NEGATION.search(part))
        and denied <= set(DENIED.findall(s.casefold())) for s in _closest(part, passage))


# "- Basic: 25 watts, no transmitters": an item of its own on a line that opens with a name.
# "No longer", "no more than" and the like change what stands before them, so they are not one.
NAMED_LINE = re.compile(r"(?m)^\W*[^:.!?\n]{1,40}:[^\n]*$")
WITHOUT_ITEM = re.compile(r",\s*no\s+(?!(?:longer|more|less|fewer|later|earlier|sooner|further)\b)[^,;.\n]+", re.I)


def _without_items(claim, question, passage):
    """The passage less the ", no ..." items of list lines that neither the claim nor the
    question says anything about, so that their "no" is not taken for the whole line's."""
    said = set(stems(f"{claim} {question}"))
    def line(found):
        return WITHOUT_ITEM.sub(lambda item: "" if not said & set(stems(item[0])) else item[0], found[0])
    return passage if AGREES.match(claim) else NAMED_LINE.sub(line, passage)


def negated(claim, question, passage):
    """reverses(), except where the claim compared as a whole misleads it and each part of it
    agrees with the passage: a reason given for the question's own "not", or two predicates
    that come from two sentences."""
    if not reverses(claim, passage) or not reverses(claim, _without_items(claim, question, passage)):
        return False
    # "Why is X not a Y?" "It is not a Y because ...": the notes must say the "not" of X.
    start, _, reason = claim.partition(" because ")
    if (reason and re.match(r"\W*why\b", question, re.I) and NEGATION.search(question)
            and NEGATION.search(start) and set(stems(start)) <= set(stems(question))
            and all(NEGATION.search(s) for s in _closest(question, passage))):
        return not _agrees(reason, passage)
    parts = SAID_ALSO.split(claim)
    return len(parts) < 2 or not all(_agrees(part, passage) for part in parts)


# A "no" in these says how much, not that something is untrue.
AMOUNT = re.compile(r"\bno\s+(?:more|less|fewer|longer|later|earlier|sooner|further)\b", re.I)
IF_THEN = re.compile(r"(?<!only )\bif\b(?!\s+and\s+only)\s+(.+?)(?:,\s*then\s+|,\s+|\s+then\s+)(.+)", re.I)
ASKED_IF = re.compile(r"^(?:[^,?]*,\s*)?\W*if\s+(.+?),\s+(?:what|is|are|can|does|do|will|must)\b", re.I)
# "Not necessarily", "we cannot conclude": neither says that the opposite holds.
UNDECIDED = re.compile(r"(?:\bnot\b|n['\u2019]t\b)[^,.;]{0,20}\b(?:necessarily|always|conclude|say|tell|determine|"
                       r"know|imply|mean)\b", re.I)


def _sentences(passage):
    return re.split(r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*[-\u2022*\u25a0])", passage)


def _spoken(text):
    """The words of a sentence in order, with "isn't" and "cannot" opened up."""
    text = re.sub(r"n['\u2019]t\b", " not", re.sub(r"(?i)\bcannot\b", "can not", text))
    return re.findall(r"\w+", text.casefold())


def _not_dropped(claim, passage):
    """True if the answer is a sentence of the passage, or a run of one, except for where
    "not" stands: left out, put in, or moved."""
    said = _spoken(re.sub(r"(?i)^\W*(?:yes|no)\s*[,.:;!]", "", claim))
    def without(words):
        return [w for w in words if w not in ("not", "never", "no")]
    def holds(words, run):
        return f" {' '.join(run)} " in f" {' '.join(words)} "
    if len(without(said)) < 5:
        return False
    sentences = [_spoken(s) for s in _sentences(passage)]
    return (not any(holds(words, said) for words in sentences)
            and any(holds(without(words), without(said)) for words in sentences))


def _share_of(one, other):
    one, other = set(stems(one)), set(stems(other))
    return len(one & other) / min(len(one), len(other)) if one and other else 0


def _turned_condition(claim, question, passage):
    """True if the answer and the passage join the same two things by "if", and the answer's
    "not"s fit neither the passage's sentence nor its contrapositive. The "if" may be the
    question's: "If A, what follows?" answered with B."""
    def denies(text):
        return bool(NEGATION.search(AMOUNT.sub(" ", IDIOM.sub(" ", text))))

    given = next((found for s in _sentences(claim) if (found := IF_THEN.search(s))), None)
    if given:
        first, then = given.groups()
    elif asked := ASKED_IF.match(question):
        first, then = asked[1], claim
    else:
        return False
    if UNDECIDED.search(then):
        return False
    mine = denies(first), denies(then)
    against = False
    for sentence in _sentences(passage):
        found = IF_THEN.search(" ".join(sentence.split()))
        if not found or UNDECIDED.search(found[2]):
            continue
        cause, effect = found.groups()
        straight = min(_share_of(first, cause), _share_of(then, effect))
        turned = min(_share_of(first, effect), _share_of(then, cause))
        if max(straight, turned) < 0.5:
            continue
        fits = ((denies(cause), denies(effect)) if straight >= turned
                else (not denies(effect), not denies(cause)))
        if mine == fits:
            return False
        against = True
    return against


def misplaced_not(claim, question, passage, searched):
    """True if a "not" of the notes was dropped, added or moved in the answer. searched is all
    the text searched: the "if ... then" rule may be on another page than the words copied."""
    # "Must X be Y?" "Yes, X is not necessarily Y."
    if (AGREES.match(claim) and re.search(r"(?i)\bnot\s+(?:necessarily|always)\b", claim)
            and re.search(r"(?i)^\W*must\b|\b(?:necessarily|always)\b", question)
            and not NEGATION.search(question)):
        return True
    return _not_dropped(claim, passage) or _turned_condition(claim, question, searched)


def in_column(number, word, claim, question, passage):
    """True if a table gives the number under a column headed by the word, in the one row
    whose name both the question and the claim hold: "8" under "Seats" in the row "B2".
    A header's other words must be said too, and no other such cell may hold another value."""
    def held(text):
        return set(re.findall(r"\w+", text.casefold()))
    named, said = held(claim) & held(question), set(stems(f"{claim} {question}"))
    values = []
    for block in re.findall(r"(?m)(?:^.*\|.*$\n?)+", passage):
        header, *rows = [[cell.strip() for cell in line.strip().strip("|").split("|")]
                         for line in block.splitlines()]
        columns = [i for i, cell in enumerate(header) if i and word[:5] in stems(cell)]
        for row in rows:
            if row[0] and held(row[0]) <= named and columns:
                if len(columns) != 1 or len(row) != len(header) or not set(stems(header[columns[0]])) <= said:
                    return False
                values.append(row[columns[0]])
    return set(values) == {number}


# "XY1234": letters and four digits. "L2" or "H2O" are too short to be taken for one.
COURSE_CODE = re.compile(r"\b([A-Z]{2,4})\d{4}[A-Z]?\b", re.IGNORECASE)


def without_course_code(claim, question, passage, results):
    """The claim without a course code repeated from the question, whose digits are no amount:
    "40% of the XY1234 grade" does not put 1234 with "grade".

    This is narrow, as the pairing of 1234 with "grade" was all that stopped some wrong
    percentages. The cited page must name no other code with those letters, the passages
    searched from its file must name this one at least twice and more often than any other,
    and the claim's numbers must be percentages: the only ones on the page's lines that hold
    all the question's words the page has.
    """
    asked = {found[0].upper() for found in COURSE_CODE.finditer(question)}
    theirs = "\n".join(p["text"] for _, p in results if p.get("source") == passage.get("source"))
    rest = claim
    for found in list(COURSE_CODE.finditer(claim)):
        code, letters = found[0].upper(), found[1].upper()
        def alike(text):
            return [c[0].upper() for c in COURSE_CODE.finditer(text) if c[1].upper() == letters]
        named = alike(theirs)
        others = max((named.count(c) for c in set(named) - {code}), default=0)
        if code in asked and set(alike(passage["text"])) <= {code} and named.count(code) > max(others, 1):
            rest = rest[:found.start()] + " " * len(found[0]) + rest[found.end():]
    if rest == claim:
        return claim
    def percentages(text):
        return {_number(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)}
    subject = set(stems(question)) & set(stems(passage["text"]))
    lines = [line for line in passage["text"].split("\n") if subject <= set(stems(line)) and percentages(line)]
    given = percentages(rest)
    if subject and lines and given == figures(rest) and all(percentages(line) == given for line in lines):
        return rest
    return claim


def misplaced_number(claim, question, passage):
    """True if the claim puts a number with a word from the question ("15 marks") but the
    passage never does: "Group Work (15 mins)" does not say how many marks it is worth."""
    asked = set(stems(question))
    table, passage = passage, plain(passage)
    for number, word in re.findall(r"(\d[\d,.]*\d|\d)\s+([a-z]+)", plain(claim).lower()):
        if word[:5] in asked and not re.search(
                rf"(?<![\d.,]){re.escape(number)}\s*{re.escape(word[:5])}", passage.lower()) and not in_column(
                number, word, claim, question, table):
            return True
    return False


BULLET = re.compile(r"^\s*(?:[-*\u2022\u2023\u25aa\u25cf\u2013]|\d+[.)])\s+")
# A sentence that opens with one of these carries on from the one before it.
CARRIES_ON = re.compile(r"(?:it|its|this|these|they|their|such|also|for example|for instance)\b", re.I)
TERM = re.compile(r"([^:.!?]{1,40}):\s+\S")
SHORT_LINE = 6  # words: a line this short, with no full stop, is a heading or a list item


def statements(passage):
    """(title, statements): the separate things the passage says, each as (heading, text,
    whether it is a list item). A heading is the short lines above, which say what the lines
    under them are about. A short first line above another short line is the page's title.
    "Term: what it means" has its term for a heading."""
    lines = []
    for raw in passage.split("\n"):
        line = raw.strip()
        if not line or line == PICTURE_MARK:
            continue
        if (lines and line[0].islower() and not BULLET.match(line)
                and not re.search(r"[.!?:;]$", lines[-1][0])):
            lines[-1][0] += " " + line  # one sentence wrapped over two lines
        else:
            lines.append([BULLET.sub("", line), bool(BULLET.match(line))])
    short = [len(line.split()) <= SHORT_LINE and not re.search(r"[.!?;]$", line) and not bullet
             for line, bullet in lines]
    title = lines[0][0] if len(lines) > 1 and short[0] and short[1] else ""
    found, heading, waiting = [], "", []
    for (line, bullet), is_short in list(zip(lines, short))[1 if title else 0:]:
        if is_short:
            waiting.append(line)
            continue
        if waiting:
            heading, waiting = " ".join(waiting), []
        first, named_by = True, ""
        for part in re.split(r"(?<=[.!?;])\s+|,?\s+(?=(?:whereas|while)\b)", line):
            if found and CARRIES_ON.match(part) and not (first and waiting):
                found[-1] = (found[-1][0], f"{found[-1][1]} {part}", found[-1][2])
            else:
                term = TERM.match(part)
                # "Term: first thing? Second thing." says both of the term.
                named_by = term[1] if term else "" if re.match(r"(?:whereas|while)\b", part) else named_by
                found.append((named_by or heading, part, bullet))
            first = False
    if waiting:  # short lines with nothing under them: one list
        found.append(("", " ".join(waiting), False))
    return title, found


# "What comes after X?" is answered by the item next to X in a list, not by X's own.
ORDER = re.compile(r"\b(after|before)\b", re.I)
NEXT = re.compile(r"\bnext\b", re.I)


# "What is meant by an event?", "What is a sprint?", "What does coupling mean?"
MEANING = re.compile(r"^(?:[^,?]*,)?\W*(?:what\s+(?:is|are)\s+(?:meant\s+by\s+)?(?:(?:a|an|the)\s+)?"
                     r"(?P<term>[^,?]+?)|what\s+does\s+(?:(?:a|an|the)\s+)?(?P<other>[^,?]+?)\s+mean)\s*\?*\s*$",
                     re.I)


def defines(claim, question, passage):
    """True if the question asks what a term means and the answer is the passage's sentence
    that opens "Term is ..." or "Term means ...", given whole.

    Only where the passage defines the term once, and no other heading is the one that a
    lead such as "In Scrum," names.
    """
    asked = MEANING.match(question)
    if not asked:
        return False
    term = stems(asked["term"] or asked["other"])
    opening = re.compile(r"\W*(?:(?:a|an|the)\s+)?(?P<term>[^,.:;?!]+?)\s+(?:is|are|means|refers\s+to)\b", re.I)
    found = statements(passage)[1]
    given = [(set(stems(heading)), set(stems(sentence)))
             for heading, text, _ in found for sentence in re.split(r"(?<=[.!?])\s+", text)
             if (start := opening.match(sentence)) and term and stems(start["term"]) == term]
    if len(given) != 1:
        return False
    heading, words = given[0]
    lead = set(stems(question[:max(asked.start("term"), asked.start("other"))].rpartition(",")[0]))
    named = lead & {w for other, _, _ in found for w in stems(other)}
    return named <= heading and words <= set(stems(claim)) <= words | set(stems(question))


def crossed(claim, question, passage):
    """True if the answer comes from a statement set beside the one that was asked about: the
    definition of one term given for another.

    The other statement must match all of the question that the answer's statements match, and
    more, and be laid out like one of them: under a heading of its own as they are, or sharing
    two words with it. Plain prose that goes on without naming its subject again is let through.
    """
    title, found = statements(passage)
    title = set(stems(title))
    headings = [set(stems(heading)) for heading, _, _ in found]
    units = [title | heading | set(stems(text)) for heading, (_, text, _) in zip(headings, found)]
    everywhere = set().union(*units)
    said = set(stems(claim))
    # In "is it wrong that ...?" these words are only asked. Elsewhere they are part of what is
    # asked about, but only an answer taken from one statement is trusted to be judged so.
    one = (not YES_OR_NO.match(question)
           and any(said <= unit | set(stems(question)) for unit in units))
    asked = {w for w in stems(question) if one or w[:4] not in UNASSERTED} & everywhere
    wanted = (said - set(stems(question)) or said) & everywhere
    mark = ORDER.search(question) or NEXT.search(question)
    step = 0 if not mark else -1 if mark[0].lower() == "before" else 1
    # What is asked about ahead of the order word: "the review" in "... the review do after ...".
    ahead = set(stems(question[:mark.start()])) if mark else set()
    used, matched = [], set()
    while wanted and asked:
        best = max(range(len(units)), key=lambda i: (len(wanted & units[i]), len(asked & units[i])))
        used.append(best)
        matched |= asked & units[best]
        wanted -= units[best]
    for u in used:
        anchor = u - step  # the list item an order question names, if this answers from beside it
        if (step and 0 <= anchor < len(units) and found[u][2] and found[anchor][2]
                and asked & units[anchor]
                # That item is what was asked about, not where the order is counted from.
                and not ahead & units[anchor] - units[u] - title):
            continue
        for i, unit in enumerate(units):
            if i in used:
                continue
            own, other = headings[u], headings[i]
            # "Functional requirement" was asked about, "Non-functional requirement" answered.
            if other and other < own and other <= set(stems(question)) and not own - other <= set(stems(question)):
                return True
            parallel = (own and other and own != other or found[u][2] and found[i][2]
                        or len((units[u] & unit) - title) >= 2)
            if parallel and asked & unit > matched:
                return True
    return False


# A clause opening with one of these can move to the other end of its sentence.
MOVABLE = re.compile(r"\b(?:when|whenever|if|because|since|once|unless|although|until)\b", re.I)
PASSIVE = re.compile(r"\bby\b|\b(?:is|are|was|were|be|been|being)\s+(?:\w+ly\s+)?"
                     r"(?:\w+(?:ed|en|wn)|made|sent|built|held|kept|found|put|set|done)\b", re.I)


def swapped(claim, passage):
    """True if the answer puts the two sides of a word the other way round from every
    statement that has them: "testing comes before design" for "design comes before testing".

    Only a statement worded like the answer can show this. One that lacks a word of the
    answer, is passive where the answer is not (or the reverse), or has a clause that may be
    moved, says nothing about order.
    """
    def sides(words, at):
        before, after = set(words[:at]), set(words[at + 1:])
        return before - after, after - before

    if re.search(r"\bby\b", claim, re.I) or MOVABLE.search(claim):
        return False
    said = stems(claim)
    turned = agreed = 0  # most claim words held by a statement either way
    for _, text, _ in statements(passage)[1]:
        words = stems(text)
        comparable = (set(said) <= set(words) and not MOVABLE.search(text)
                      and not re.search(r"\bby\b", text, re.I)
                      and bool(PASSIVE.search(text)) == bool(PASSIVE.search(claim)))
        same = reverse = False
        for at, pivot in enumerate(said):
            if said.count(pivot) != 1 or words.count(pivot) != 1:
                continue
            left, right = sides(said, at)
            source_left, source_right = sides(words, words.index(pivot))
            if left & source_left:
                same = True
            elif left & source_right and right & source_left:
                reverse = True
        if reverse and comparable:
            turned = max(turned, len(set(said) & set(words)))
        elif same:
            agreed = max(agreed, len(set(said) & set(words)))
    return turned > agreed  # no statement holding as much has them the way the claim does


_MONTH = (r"(?:january|february|march|april|may|june|july|august|september|october|november|december"
          r"|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b")
# A line that is a date and nothing else: "Thursday, 5 November".
DATE_ALONE = re.compile(rf"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day\b,?\s*)?"
                        rf"(?:\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?)"
                        rf"(?:,?\s+\d{{4}})?\.?", re.IGNORECASE)
ROW_WORDS = 8  # a line this short, holding a number, is taken for a table row or a labelled value
FREQUENCY = re.compile(r"\d[ \t\u00a0]*[kMG]?Hz\b")


def wrong_row(claim, question, passage):
    """True if the answer's number is on a short row that has less of the question than
    another row with a number: the final's 50% given for the project."""
    rows, label = [], False  # label: the last row may still be waiting for its value
    dated = []  # rows that open with a bare date
    for line in re.split(r"\n|,\s+(?=[^,;:\n]{1,30}:\s*\d)", printed({"text": passage})):
        line = BULLET.sub("", line.strip())
        if not line:
            continue
        value = line[0].isdigit()
        if value and label:
            rows[-1] += " " + line  # the value set under its label
        else:
            if rows and DATE_ALONE.fullmatch(line):
                dated.append(len(rows))
            rows.append(line)
        label = not value and not re.search(r"[:%.|]", line)
    # A bare date has no name of its own: the line ending in a colon just above names it.
    given = figures(claim) - figures(question)
    # Only for the date the claim gives: its weekday, day and month together.
    def said(text):
        return " ".join(re.findall(r"\w+", text.casefold()))
    weekday = re.search(r"(?i)\b\w+day\b", claim)
    labels = {}
    for i in dated:
        date = DATE_ALONE.match(rows[i])[0]
        compared = date if weekday else re.sub(r"(?i)^\w+day,?\s*", "", date)
        if (rows[i - 1].endswith(":") and given <= figures(date)
                and f" {said(compared)} " in f" {said(claim)} "):
            labels[rows[i]] = rows[i - 1]
    def words(text):  # "L1" is too short for stems(), and can be all that tells two rows apart
        return {w[:4] for w in stems(text)} | set(re.findall(r"\b[a-z]\d\b", text.casefold()))
    asked = words(question) - UNASSERTED
    holding = [row for row in rows if given & figures(row)]
    if not given or not holding or any(len(row.split()) > ROW_WORDS for row in holding):
        return False
    def score(row):
        return len(asked & words(f"{labels.get(row, '')} {row}"))
    best = max(map(score, holding))
    others = [row for row in rows if score(row) > best and figures(row) and len(row.split()) <= ROW_WORDS]
    # The one exception: "How big is RAM?" is not answered by the speed of the RAM.
    if re.search(r"\bhow (big|large)\b", question, re.I) and not any(map(FREQUENCY.search, holding)):
        others = [row for row in others if not FREQUENCY.search(row)]
    return bool(others)


def misnamed(line, passage):
    """True if a line that opens with one term goes on with what the passage says of another,
    in a statement that does not name the first: a study guide line has no question for
    crossed() to go by."""
    title, found = statements(passage)
    said = stems(line)
    openings = [[stems(heading), stems(text)] for heading, text, _ in found]
    # What each statement itself opens with: "Push" in "Push adds ...", nothing in "The client ...".
    terms = [set(stems(text.split()[0])) for _, text, _ in found]
    def shared(words):
        n = 0
        while n < min(len(words), len(said)) and words[n] == said[n]:
            n += 1
        return n
    size = max((shared(words) for pair in openings for words in pair), default=0)
    name, rest = set(said[:size]), set(said[size:])
    if not size or not rest:
        return False
    own, other = 0, 0
    opens = [any(shared(words) == size for words in pair) for pair in openings]
    mine = {heading for (heading, _, _), own_term in zip(found, opens) if own_term}
    # A statement is also the line's own when the line names what it opens with, under the
    # same heading: "A stack adds an item with push" from "Push adds an item."
    named = [bool(term) and term <= rest and heading in mine
             for (heading, _, _), term in zip(found, terms)]
    # The name only says which statement is meant, so it is not counted as what is said of it:
    # "A stack adds an item with pop" goes on with what "Push" adds.
    told = rest - set().union(*(term for term, is_named in zip(terms, named) if is_named))
    for (heading, _, _), pair, own_term, is_named in zip(found, openings, opens, named):
        unit = set(pair[0]) | set(pair[1])
        if own_term or is_named:
            own = max(own, len(told & unit))
        elif not name <= unit or name < set(pair[0]):
            other = max(other, len(told & unit))
    return other > own and other >= 2


def _rows(passage, said):
    """The priorities of the table rows that name what the claim speaks of, or None. A row is
    short, so statements() runs rows together; here each is read alone. The rows with the
    longest name found in the claim are the ones it is about."""
    best, found = 0, None
    for line in passage.split("\n"):
        line = line.strip()
        if not line.startswith("|") or len(priorities(line)) != 1:
            continue
        names = [set(stems(cell)) for cell in line.strip("|").split("|") if not priorities(cell)]
        size = max((len(name) for name in names if name and name <= said), default=0)
        if size > best:
            best, found = size, priorities(line)
        elif size and size == best:
            found = found | priorities(line)
    return found


def misfiled(claim, passage):
    """True if the claim gives one priority to what the passage lists under another:
    "dark mode is a Should Have" where dark mode stands under "Could Have"."""
    named = priorities(claim)
    rest = claim
    for start, end, _ in reversed(_priorities(claim)):
        rest = rest[:start] + " " + rest[end:]
    if len(named) != 1 or NEGATION.search(rest):
        return False  # several priorities, or "not a Should Have": no one filing to check
    said = set(stems(rest)) - {"have", "haves"}
    rows = _rows(passage, said)
    if rows is not None:
        return not named <= rows
    filed = [(len(said & set(stems(f"{heading} {text}"))), priorities(f"{heading}\n{text}"))
             for heading, text, _ in statements(passage)[1]]
    best = max((score for score, labels in filed if labels), default=0)
    # Words shared with a statement that names no priority say more than a weaker filed one.
    if best < 2 or any(score > best for score, labels in filed if not labels):
        return False
    return not any(named <= labels for score, labels in filed if score == best)


JOINT = re.compile(r",?\s+\b(?:and|but)\s+")
OWN_SUBJECT = re.compile(r"(?:the|a|an)\s", re.I)


def clauses(passage):
    """The passage's statements, cut again where "and" or "but" starts a second thing said,
    each with the words of the headings it stands under. A second thing is one with its own
    "the" or "a", or worded like the first: "arteries carry blood away from the heart and
    veins carry blood back to the heart"."""
    title, found = statements(passage)
    for heading, text, _ in found:
        parts = []
        for part in JOINT.split(text):
            if parts and not (len(set(stems(part))) >= 3 and len(set(stems(parts[-1]))) >= 3
                              and (OWN_SUBJECT.match(part)
                                   or len(set(stems(part)) & set(stems(parts[-1]))) >= 2)):
                parts[-1] += " and " + part
            else:
                parts.append(part)
        for part in parts:
            yield set(stems(f"{title} {heading}")), set(stems(part))


def restated(claim, question, asked, best, passage):
    """True if the answer gives, whole and with its own subject, the sentence that follows one
    holding the most of the question in the same line: a topic is named, then answered.
    "They make proteins" does not say who does, so it is not let through this way.

    Not where the two share a word, as a pair does ("Supervised learning ...", "Unsupervised
    learning ..."), or the second brings its own "the" or "a" ("The railway ..."). A pair
    with no shared word still gets through, but the answer then names what it is about.
    """
    said = set(stems(claim))
    for line in passage.split("\n"):
        sentences = re.split(r"(?<=[.!?])\s+", BULLET.sub("", line.strip()))
        for topic, after in zip(sentences, sentences[1:]):
            words = set(stems(after))
            if (len(words) >= 3 and words <= said <= words | set(stems(question))
                    and re.search(r"[.!?]$", after)
                    and not (OWN_SUBJECT.match(after) or re.match(r"(?i:and|but)\b", after))
                    and not words & set(stems(topic))
                    and len({w[:4] for w in stems(topic)} & asked) == best):
                return True
    return False


def stray(claim, question, passage):
    """True if nothing the answer adds to the question stands in any clause that holds the
    most of the question, though one of them says something: "It forwards packets." to "What
    does a switch do?" is what the passage says of a router.

    Not for questions of order or of why, whose answer stands beside what is asked about, nor
    for an answer drawn from clauses that between them hold as much of the question. Nor for
    Chinese, Japanese or Korean, which may answer an English question.
    """
    if (ORDER.search(question) or NEXT.search(question) or re.match(r"\W*why\b", question, re.I)
            or re.search(rf"[{CJK}]", claim)):
        return False
    asked = {w[:4] for w in stems(question)} - UNASSERTED
    found = [({w[:4] for w in headings | words}, len(words))
             for headings, words in clauses(passage)]
    everywhere = set().union(*(words for words, _ in found))
    new = ({w[:4] for w in stems(claim)} - asked - UNASSERTED) & everywhere
    # A clause of one or two words is a label, not something said.
    held = [words & asked for words, size in found if size >= 3]
    best = max(map(len, held), default=0)
    best_held = [words for words in held if len(words) == best]
    if not best or not new or any(new & words for words, size in found
                                  if size >= 3 and len(words & asked) == best):
        return False
    together, left = set(), set(new)
    while left:
        words, _ = max(found, key=lambda f: (len(left & f[0]), len(asked & f[0])))
        together |= words & asked
        left -= words
    return (not any(words <= together for words in best_held)
            and not restated(claim, question, asked, best, passage))


DOES = re.compile(r"^\W*what\s+(?:do|does)\s+(?:(?:a|an|the)\s+)?(.+?)\s+do\s*\?*\s*$", re.I)
ARTICLE = re.compile(r"^(?:a|an|the)\s+", re.I)
PRONOUN = re.compile(r"\b(?:it|they)\b", re.I)
FOLLOWS = re.compile(r"(?:(?:and|but|so|then|next|finally|afterwards?|after that|later|also)\b,?\s*)+"
                     r"|(?:it|they)\b", re.I)


# Words that may stand between a subject and its verb. Where one does, the verb is not known.
BEFORE_VERB = {"first", "then", "often", "always", "never", "just", "now", "still", "even", "again",
               "sometimes", "too", "both", "either", "instead", "not", "does", "do"}


def other_doer(claim, question, passage):
    """True if "What does X do?" is answered with what the passage says of something else and
    not of X: "It forwards packets." of a switch, where the router does that.

    Only an answer opening "It", "They" or X, then its verb: in "Conversion of code." or "It
    mainly splits" the verb cannot be told. X must be the subject of something the passage
    says, or head it, and never have that verb, and one other statement must hold the whole
    of the answer. Anything less may be a rewording, and says nothing either way.
    """
    asked = DOES.match(question)
    if not asked or re.search(rf"[{CJK}]", claim):
        return False
    name = stems(asked[1])
    words = re.findall(r"[^\W\d_]+", ARTICLE.sub("", claim.strip()))
    if name and stems(" ".join(words))[:len(name)] == name:  # the answer names X again
        words = words[len(asked[1].split()):]
    elif words and words[0].lower() in ("it", "they"):
        words = words[1:]
    else:
        return False
    while words and words[0].lower() in ("also", "can", "will", "may"):
        words = words[1:]
    if not words or words[0].lower() in BEFORE_VERB or words[0].lower().endswith("ly"):
        return False
    verb, predicate = set(stems(words[0])), set(stems(" ".join(words)))
    if not name or not verb:
        return False
    own, others, before_own = set(), [], False
    for heading, text, _ in statements(passage)[1]:
        parts = []
        for part in JOINT.split(text):
            if parts and not OWN_SUBJECT.match(part):
                parts[-1] += " and " + part
            else:
                parts.append(part)
        for part in parts:
            said_here = stems(ARTICLE.sub("", part))
            # X as subject or heading, named ahead of the verb ("When full, the cache
            # evicts"), or carried on from the last clause ("Then it swaps").
            at = next((i for i, w in enumerate(said_here) if w in verb), len(said_here))
            before_own = (stems(heading) == name or set(name) <= set(said_here[:at])
                          or before_own and bool(FOLLOWS.match(part)
                                                 or PRONOUN.search(" ".join(part.split()[:4]))))
            if before_own:
                own.update(said_here)
            else:
                others.append(set(said_here))
    return bool(own) and not verb & own and any(predicate <= held for held in others)


_ORDINAL = (r"(?:\d{1,4}(?:st|nd|rd|th)|penultimate|(?:second|next)[\s-]+(?:to[\s-]+)?last|last|final|"
            + "|".join(ORDINALS) + r")")
_STEP = r"(?:step|stage|phase)"
# "What is the third step?", "Which step comes third?" and "What is step 3?".
PLACE = re.compile(rf"^\W*(?:what(?:['\u2019]s|\s+is|\s+comes)\s+(?:the\s+)?(?P<first>{_ORDINAL})(?:\s+{_STEP})?"
                   rf"|which\s+{_STEP}\s+(?:is|comes)\s+(?P<second>{_ORDINAL})"
                   rf"|what(?:['\u2019]s|\s+is|\s+happens\s+in)\s+{_STEP}\s+(?P<number>\d{{1,4}}))\s*\?*\s*$", re.I)
_ASKING = (r"(?:(?:what|which)(?:['\u2019]s|\s+is|\s+are)|(?:name|state|give|identify|list)(?:\s+me)?)"
           r"\s+the")
# "What is the seventh feature?", "Name the 2nd key rule of tidy code.", "Which item is third?"
ITEM = re.compile(rf"^\W*(?:{_ASKING}\s+(?P<place>{_ORDINAL})(?:\s+and\s+(?P<also>{_ORDINAL}))?"
                  rf"\s+(?P<noun>(?:[\w-]+\s+){{0,2}}?[\w-]+)"
                  rf"(?:\s+(?:of|in|on|for)\s+(?P<rest>(?:[^,?.]|\.(?=\d))+?))?"
                  rf"|which\s+(?P<which>[\w-]+)\s+(?:is|comes)\s+(?:listed\s+)?(?P<after>{_ORDINAL}))"
                  rf"\s*[?.]*\s*$", re.I)
# "What is feature 3?"
NUMBERED = re.compile(r"^\W*(?:what(?:['\u2019]s|\s+is))\s+(?P<noun>feature|item|point|rule|principle|"
                      r"benefit|reason)\s+(?:number\s+)?(?P<number>\d{1,4})\s*\?*\s*$", re.I)
# Words for an entry of any list, which the list itself need not use.
ANY_LIST = "item items point points entry element thing characteristic characteristics list key main"
# Where the question says it is asking about, without narrowing what is asked.
AS_LISTED = re.compile(r"\s+(?:listed|mentioned|(?:according\s+to|in|on)\s+(?:the\s+)?"
                       r"(?:notes|page|slides?|list))(?=\s*[?.]*\s*$)", re.I)
# "The third step is to ..." in an answer only repeats the question.
PLACED = re.compile(rf"^\W*(?:the\s+{_ORDINAL}(?:\s+[\w-]+){{0,3}}?(?:\s+(?:of|in|on|for)\s+[^,.]+?)?"
                    rf"|(?:{_STEP}|feature|item|point|rule)\s+\d+)\s+is\s+(?:that\s+|to\s+)?", re.I)
# Bullets are often in no order. They are counted only where the question asks for one of
# these, under a heading that names it, or for an entry of any list.
ORDERED = "feature step stage phase rule principle benefit reason"
LIST_LINE = re.compile(r"(\s*)(?:(\d+)[.)]|([-*\u2022\u2023\u25aa\u25cf\u2013]))\s+(.+)$")


def _lists(passage):
    """The passage's numbered lists and its bulleted ones. An item is (its first line, the
    whole of it), and a bulleted list comes with the line above it."""
    numbered, bulleted, run, last, above = [], [], None, None, ""
    for line in passage.splitlines():
        found = LIST_LINE.match(line)
        if found and found[2]:
            if int(found[2]) == 1:
                numbered.append([])
            run = None
            last = None
            if numbered and int(found[2]) == len(numbered[-1]) + 1:
                numbered[-1].append((found[4], found[4]))
                last = numbered[-1]
        elif found and not (last is not None and (run is None or found[1] > run[0] or found[3] != run[1])):
            if run is None:
                run = (found[1], found[3])
                bulleted.append((above, []))
                last = bulleted[-1][1]
            last.append((found[4], found[4]))
        elif last is not None and line.strip() and (found or line[:1].isspace() or line[:1].islower()):
            last[-1] = (last[-1][0], f"{last[-1][1]} {line.strip()}")  # runs on, or has items of its own
        elif line.strip():
            run, last, above = None, None, line
    return ([items for items in numbered if len(items) > 1],
            [(heading, items) for heading, items in bulleted if len(items) > 1])


def _position(word, length):
    """Where "third", "3rd" or "second to last" falls in a list of this length, from 0."""
    word = re.sub(r"[\s-]+", " ", word.lower())
    if word in ("last", "final"):
        return length - 1
    if word in ("penultimate", "second last", "second to last", "next to last"):
        return length - 2
    if word[0].isdigit():
        return int(re.match(r"\d+", word)[0]) - 1
    return ORDINALS.index(word)


def _asked_places(question, passage):
    """The places in a list that the question asks for, as words or numbers, or none, and
    whether the passage says "second law" somewhere, which a bulleted list may not overrule."""
    question = AS_LISTED.sub("", question)
    asked = PLACE.match(question)
    if asked:
        number = asked["number"]
        return [number + "th" if number else asked["first"] or asked["second"]], "step", False
    asked = NUMBERED.match(question)
    if asked:
        # "Rule 3" written on the page is that rule's own name.
        named_so = re.search(rf"\b{asked['noun']}\s+{asked['number']}\b", passage, re.I)
        if named_so or not set(stems(asked["noun"])) <= set(stems(passage)):
            return [], "", False
        return [asked["number"] + "th"], asked["noun"], False
    asked = ITEM.match(question)
    if not asked:
        return [], "", False
    noun = asked["noun"] or asked["which"]
    if any(not stems(word) for word in noun.split()) or noun.split()[0].lower() in NUMBERS:
        return [], "", False  # "the last thing to do": more than a name for the entries
    named_words = f"{noun} {asked['rest'] or ''}"
    if not set(stems(named_words)) - set(stems(ANY_LIST)) <= set(stems(passage)):
        return [], "", False
    places = [word for word in (asked["place"] or asked["after"], asked["also"]) if word]
    # "Second law" may be the third item's own name, after "Zeroth law" and "First law".
    # But "opens in one second" elsewhere on the page says nothing of the features.
    named_so = rf"{places[0]}\s+{noun.split()[-1][:5]}"
    if re.search(rf"(?im)^\s*(?:\d+[.)]|[-*\u2022])\s+(?:the\s+)?{named_so}|\bthe\s+{named_so}", passage):
        return [], "", False
    return places, noun.split()[-1], bool(re.search(rf"\b{named_so}", passage, re.I))


def wrong_step(claim, question, passage):
    """True if "What is the third step?" is answered with another item of a list.

    Only where the question names nothing else, or ("the seventh feature") nothing that the
    passage lacks, and the answer is one item of one list, or whole items of one.
    """
    claim = " ".join(claim.split())
    places, noun, named = _asked_places(question, passage)
    if not places:
        return False
    said = set(stems(PLACED.sub("", claim)))
    if not said:
        return False
    numbered, bulleted = _lists(passage)
    counted = set(stems(noun))
    of_any = counted <= set(stems(ANY_LIST))
    listed = [] if named else [
        items for heading, items in bulleted
        if (of_any or counted <= set(stems(ORDERED)) and counted <= set(stems(heading)))
        # "Was the last one added" says an item's place itself.
        and not any(re.search(r"(?i)\b(?:first|last|final)\b", text) for _, text in items)]
    # Numbered lists are judged first, and an item's own line before what runs on from it.
    for lists, part in ((numbered, 0), (numbered, 1), (listed, 0), (listed, 1)):
        held = [(items, i) for items in lists for i, item in enumerate(items)
                if said <= set(stems(item[part]))]
        if held:
            return not any(i in [_position(word, len(items)) for word in places]
                           for items, i in held)
    # "Quick to pitch and sheds heavy rain" for the third feature: whole items, one not asked for.
    for items in numbered + listed:
        parts = [set(stems(text)) for text, _ in items]
        whole = [i for i, part in enumerate(parts) if part and part <= said]
        if len(whole) > 1 and said - set(stems(question)) <= set().union(*(parts[i] for i in whole)):
            return not set(whole) <= {_position(word, len(items)) for word in places}
    return False


# "What goes after When?": asks what is written after a word that opens a part of a pattern.
# "What comes after ...?" asks for the next item instead, which is not judged here.
SLOT = re.compile(r"^\W*(?:[^?]*?,\s*|(?:in|on|for|under|using|when|with|within|following|as|according\s+to)\b[^?]*?\s)?"
                  r"(?:(?:so|and|but|also|now|then|ok|okay)\b[\s,]*)*"
                  r"(?:what|which(?:\s+(?:part|clause|line|text|thing|words?))?)\s+"
                  r"(?:(?:(?:should\s+|must\s+)?(?:go(?:es)?|be\s+(?:written|put))|is\s+(?:written|put)"
                  r"|(?:do|should|must)\s+(?:i|you|we)\s+(?:write|put))\s+(?:right\s+|straight\s+|directly\s+)?)"
                  r"after\s+(?:the\s+)?(?:(?:key)?word\s+)?[\"'\u2018\u201c]?(?P<word>[\w-]+"
                  r"(?:\s+(?!(?:line|part|clause|keyword|in|of|on)\b)[\w-]+)?)[\"'\u2019\u201d]?"
                  r"(?:\s+(?:line|part|clause|keyword))?(?:\s+(?:in|of|on)\s+[^?]+)?\s*\?*\s*$", re.I)
SCENARIO = ("given", "when", "then")  # may follow one another on a line with nothing between them


def _parts(word, passage):
    """What the passage writes after this word where it opens a part, and its other parts."""
    breaks = r"[,;.]\s*(?=[A-Z<\[])"
    if word.lower() in SCENARIO:
        breaks += r"|[\s,;|-]+(?=(?:Given|When|Then)\b)"
    own, other, waiting = [], [], False
    for line in passage.splitlines():
        line = re.sub(r"^[\s|*#]+", "", BULLET.sub("", line)).replace("**", "")
        parts = [part for part in re.split(breaks, line) if part.strip()]
        if parts and re.match(r"(?:Given|When|Then)\b", parts[0]):
            waiting = False
        for part in parts:
            found = re.match(rf"{re.escape(word)}\b", part, re.I)
            words = set(stems(part[found.end():] if found else part))
            if found or waiting and words:
                own.append(words)  # a word alone on its line opens the line below
            elif words:
                other.append(words)
            waiting = len(parts) == 1 and not words and (bool(found) or waiting)
    return [words for words in own if words], other


def wrong_slot(claim, question, passage):
    """True if "What goes after When?" is answered with what the passage writes after "Then"."""
    asked = SLOT.match(question)
    if not asked:
        return False
    word = asked["word"]
    if word.lower() not in SCENARIO and any(
            text.lower().startswith(word.lower()) for items in _lists(passage)[0] for _, text in items):
        return False  # an item of a numbered list: the next one may be meant
    own, other = _parts(word, passage)
    said = set(stems(claim)) - set(stems(question))
    if not own or not said:
        return False
    def best(parts):
        return max((len(said & words) / len(said) for words in parts), default=0)
    return best(other) >= MIN_SUPPORT and best(own) < best(other)


COMPARED = re.compile(r"\b(?!(?:other|rather)\b)((?:more|less)\s+\w+|\w{3,}er)\s+than\b", re.I)
OPPOSED = dict(pair.split("/") for pair in (
    "faster/slower bigger/smaller larger/smaller higher/lower longer/shorter older/newer "
    "older/younger stronger/weaker easier/harder greater/smaller").split())


def _opposed(one, other):
    """True for "faster" and "slower", or "more reliable" and "less reliable"."""
    first, second = one.split(), other.split()
    if len(first) == 2 and len(second) == 2:
        return {first[0], second[0]} == {"more", "less"} and first[1] == second[1]
    return OPPOSED.get(one) == other or OPPOSED.get(other) == one


def turned_comparison(claim, passage):
    """True if the answer says "B is faster than A" or "A is slower than B" where the passage
    says A is faster than B and nowhere the answer's way round."""
    said = COMPARED.search(claim)
    if not said or NEGATION.search(claim):
        return False
    first, second = set(stems(claim[:said.start()])), set(stems(claim[said.end():]))
    first, second = first - second, second - first
    if not first or not second:
        return False
    turned = False
    for sentence in re.split(r"(?<=[.!?;])\s+|\n", passage):
        found = COMPARED.search(sentence)
        if not found or NEGATION.search(sentence):
            continue
        before, after = set(stems(sentence[:found.start()])), set(stems(sentence[found.end():]))
        if _opposed(found[1].lower(), said[1].lower()):
            before, after = after, before
        elif found[1].lower() != said[1].lower():
            continue
        if first <= before and second <= after:
            return False
        turned = turned or (first <= after and second <= before)
    return turned


# "Drains slowest" is not said by a page that says which soil "drains fastest".
_EXTREMES = [pair.split("/") for pair in (
    "fastest/slowest quickest/slowest highest/lowest largest/smallest biggest/smallest "
    "longest/shortest best/worst hottest/coldest warmest/coolest oldest/newest oldest/youngest "
    "strongest/weakest easiest/hardest heaviest/lightest earliest/latest widest/narrowest "
    "thickest/thinnest cheapest/costliest most/least most/fewest maximum/minimum quickly/slowly "
    "rapidly/slowly quick/slow driest/wettest finest/coarsest softest/hardest furthest/nearest "
    "farthest/nearest").split()]


def turned_extreme(claim, passage):
    """True if the answer has "slowest", "quickly" and the like where the passage has only the
    opposite, and no statement free of that opposite says the rest of the answer: "Clay soil
    drains slowest" from a page on which only the sandy soil is said to drain. The opposite
    may well be about something else ("maximum 4 hours" from "up to 4 hours" beside "minimum
    1 hour"), so a statement that holds the answer's other words, or its numbers, will do."""
    def words(text):
        return set(tokens(re.sub(r"(?i)\bat\s+(?:least|most)\b", " ", text)))
    said, held = words(claim), words(passage)
    opposites = {other for pair in _EXTREMES for one, other in (pair, pair[::-1])
                 if one in said and one not in held and other in held}
    if not opposites:
        return False
    rest = set(stems(claim)) - set(stems(" ".join(word for pair in _EXTREMES for word in pair)))
    numbers = figures(claim)
    for heading, text, _ in statements(passage)[1]:
        statement = f"{heading}. {text}"
        if words(statement) & opposites:
            continue
        found = set(stems(statement))
        if rest and rest <= found or numbers and numbers <= figures(statement) and (rest - numbers) & found:
            return False
    return True


def mislabelled(claim, question, passage):
    """True if the answer only names terms, and names one that is not the term whose "Term: ..."
    description holds the question's words: "Fast and Cheap" for the line "Fast & Small: ..."
    where "Cheap" heads another line. One description must hold two more of them than the next.
    """
    described = {}
    for heading, text, _ in statements(passage)[1]:
        if heading and len(heading.split()) <= SHORT_LINE and text.startswith(f"{heading}:"):
            described[heading] = set()
    for heading, text, _ in statements(passage)[1]:
        if heading in described:
            described[heading] |= {w[:4] for w in stems(text.removeprefix(f"{heading}:"))}
    if len(described) < 2:
        return False
    asked = {w[:4] for w in stems(question)} - UNASSERTED
    ranked = sorted(described, key=lambda h: len(asked & described[h]), reverse=True)
    if len(asked & described[ranked[0]]) < len(asked & described[ranked[1]]) + 2:
        return False
    names = {h: {w[:4] for w in stems(h)} for h in described}
    said = {w[:4] for w in stems(claim)} - asked
    return (said <= set().union(*names.values())
            and bool(said - names[ranked[0]]))


# "What kind of line ...?" cannot be answered from a page that speaks of no line or arrow.
DRAWN = re.compile(r"\b(?:what|which)\s+(?:kind|type|sort|style)\s+of\s+(?:line|arrow)\b", re.I)


def undrawn(question, passage):
    return bool(DRAWN.search(question)) and not re.search(r"\b(?:lines?|arrows?|solid|dashed|dotted)\b",
                                                          passage, re.I)


# "Definition of Ready", "Bill of Materials": a name, written with capitals.
NAME_OF = re.compile(r"\b(?!(?:Which|What|One|Each|Some|All|Any|Most|Many|Both|Name|List|Part|Type|Kind)\b)"
                     r"([A-Z][a-z]+) of ([A-Z][a-z]+)\b")
# Written small it is a name too: "the definition of done".
DEFINITION_OF = re.compile(r"\b(?i:definition\s+of\s+(ready|done))\b(?![\s-]*(?:made|for|to)\b)")
# "What is the Function of Heart?" asks about the heart. It names nothing called that.
ASKS_ABOUT = set("Advantage Benefit Cause Deadline Effect Function Importance Origin Percentage "
                 "Process Purpose Role".split())


def unheld_name(question, passage):
    """True if the question asks about a name such as "Definition of Ready" and the passage
    lacks one of its words: an answer built from "Is it ready?" is about something else."""
    held = set(stems(passage))
    names = NAME_OF.findall(question) + [("Definition", word.capitalize())
                                         for word in DEFINITION_OF.findall(question)]
    # "Work done is defined as ..." holds no definition of done: "defined" is not the name.
    worded = bool(re.search(r"(?i)\bdefinitions?\b", passage))
    return any(not (set(stems(last if first in ASKS_ABOUT else f"{first} {last}")) <= held and (worded or first != "Definition"))
               and not re.search(rf"\b{first[0]}[oO]{last[0]}\b", passage)  # "BoM", "BOM"
               # "Done means ..." is the Definition of Done without saying so, but "well done
               # means" and "work done is defined as" speak of something else.
               and not (first == "Definition" and re.search(
                   rf"(?im)(?<!well )(?<!well-)(?<!work )\b{last}[\"\u201d'\u2019]?"
                   rf"(?:\s+(?:means|is defined|refers to)\b|\s*=)|^\W*(?:\w+:\s*)?{last}\s*:"
                   rf"|\bdefines?\s+{last}\s+as\b", passage))
               for first, last in names)


# "How much memory?" is not answered by counting what is stored: "5 items".
HOW_BIG = re.compile(r"\bhow\s+(?:much\s+(?:memory|(?:disk\s+|storage\s+)?space|storage|RAM)|many\s+bytes)\b"
                     r"|\bwhat\s+is\s+the\s+memory\s+(?:use|usage|footprint)\b", re.I)
_COUNT = "|".join([r"\d+", "one", *NUMBERS, "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
                   "eighty", "ninety", "hundred", "thousand", "million"])
COUNTED = re.compile(rf"\b(?:{_COUNT})\s+(?:items?|entry|entries|elements?|records?|objects?|keys?)\b",
                     re.I)
SIZE = re.compile(r"\d[\s-]*(?:(?:[KMGTP]i?)?B\b|(?:(?:kilo|mega|giga|tera)?bytes?|bits?)\b)", re.I)


def unsized(claim, question):
    """True if the question asks how much memory and the answer only counts things."""
    claim = re.sub(r"(?i)\b(?:space|room)\s+for\s+\w+", "", claim)  # that is an amount
    return bool(HOW_BIG.search(question) and COUNTED.search(claim) and not SIZE.search(claim))


def mixed(claim, question, passage, beside=True):
    """True if the claim is built from true words of the passage put together wrongly, in
    one of the two ways that can be seen without knowing what the words mean.

    beside=False leaves out crossed() and stray(). They only see that the answer stands beside
    what was asked about, as answers in notes often do, so a model's reading may overrule them
    (answer.generate). The others see something definite and are never overruled."""
    claim = re.sub(r"^\s*yes\b[,.]?", "", claim, flags=re.I)
    return mixed_by(claim, question, passage, beside) is not None


def _first(*checks):
    """The name of the first (name, check) whose check is true, or None. Later ones are not run."""
    return next((name for name, check in checks if check()), None)


def mixed_by(claim, question, passage, beside=True):
    """Which part of mixed() found the claim put together wrongly, or None."""
    claim = re.sub(r"^\s*yes\b[,.]?", "", claim, flags=re.I)
    found = _first(("misfiled", lambda: misfiled(claim, passage)),
                   ("mislabelled", lambda: mislabelled(claim, question, passage)),
                   ("undrawn", lambda: undrawn(question, passage)),
                   ("unheld_name", lambda: unheld_name(question, passage)),
                   ("unsized", lambda: unsized(claim, question)))
    if found:
        return found
    claim = _marked(claim)
    asked = _marked(WHERE.sub(" ", question))
    passage = _marked(passage)
    # A term's own definition is not beside the point, however the question opens.
    defined = defines(claim, question, passage)
    return _first(("crossed", lambda: beside and not defined and crossed(claim, asked, passage)),
                  ("stray", lambda: beside and not defined and stray(claim, asked, passage)),
                  ("swapped", lambda: swapped(claim, passage)),
                  ("wrong_row", lambda: wrong_row(claim, asked, passage)),
                  ("other_doer", lambda: other_doer(claim, asked, passage)),
                  ("wrong_step", lambda: wrong_step(claim, asked, passage)),
                  ("wrong_slot", lambda: wrong_slot(claim, question, passage)),
                  ("turned_comparison", lambda: turned_comparison(claim, passage)))


# "How do I check whether a loaf counts as proved?", "What decides if it is considered proved?"
HOW_TELL = re.compile(r"(?:\bhow\s+(?:do|does|can|could|would|should|will)\s+(?:i|you|we|one|they)\s+"
                      r"(?:check|tell|know|decide|test|judge|determine|verify)\b"
                      r"|\b(?:what|which)\b(?:\s+\w+)??\s+"
                      r"(?:(?:(?:is|are|can\s+be|may\s+be|should\s+be)\s+used|"
                      r"(?:do|can|should)\s+(?:i|you|we|one|they)\s+use)\s+to\s+)?(?:determines?|decides?|shows?|tells?(?:\s+(?:us|you|me))?)"
                      r"(?=\s+(?:whether|if)\b))"
                      r".*?\b(?:whether|if|that|when)\b.*?"
                      r"\b(?:(?:is|are)(?:\s+(?:considered|deemed|counted\s+as|regarded\s+as))?|counts?\s+as"
                      r"|qualifies\s+as)\s+(?:(?:a|an|the)\s+)?(?P<property>[^\W\d_]{4,})\W*$",
                      re.I)
CONDITION = re.compile(r"\b(?:if|when|by|because|once)\b", re.I)
# "... If not, it is not proved." closes a real test, so it is not the answer's condition.
FALLBACK = re.compile(r"(?<=[.;,?])\s*(?:(?:and|but)\s+)?(?:otherwise|if\s+not|if\s+(?:it|they)\s+"
                      r"(?:cannot|can\s+not|can't|does\s+not|doesn't|do\s+not|don't|is\s+not|isn't|"
                      r"are\s+not|aren't))\b.*", re.I | re.S)
# What may follow the name alone at the start of an answer: "Proved by feel." names it again,
# "Proved loaves spring back." goes on to say something of it.
NAME_ALONE = re.compile(r"[^\w.!?]*(?:(?:in|on|at|for|as)\b|[.!?]?\W*$)", re.I)
# "A loaf is proved in ..." puts the name after what was asked about, and says it again.
NAMED_AGAIN = re.compile(r"\W*(?P<subject>[^.!?,;:]*?)\b(?:is|are|can\s+be)\s+(?P<name>[^\W\d_]+)", re.I)
# Only "in ..." or nothing after the name is taken for saying it again: "at 38 degrees", "as its
# sides are equal" and "on the second rise" are tests. So is "in ..." that holds a figure or a clause.
EMPTY_REST = re.compile(r"[^\w.!?]*(?:in\b|[.!?]?\W*$)", re.I)
TELLS = re.compile(r"\d|\b(?:where|after|before|until|then|that|which|as\s+(?:long|soon)|the\s+sense|is|are|"
                   r"has|have|can|does|do|equals?|half|twice|double|one|two|three|four|five|six|seven|eight|"
                   r"nine|ten)\b", re.I)


def made_condition(claim, text):
    """Whether the claim is "X if Y" where Y takes words from both sides of one "If A, B"
    sentence of the passage and X shares nothing with B: the sentence gives B for A, so the
    claim has made part of it the condition of something else. A sentence that does say X
    with Y clears it."""
    parts = re.split(r"\b(?:if|when|once)\b", claim, maxsplit=1, flags=re.I)
    if len(parts) < 2 or not parts[0].strip():
        return False
    main, condition = set(stems(parts[0])), set(stems(parts[1]))
    found = False
    for sentence in re.split(r"(?<=[.!?])\s+|\n(?=[A-Z•-])", text):
        rule = re.match(r"\W*(?:if|when|once)\b([^,]+),(.+)", " ".join(sentence.split()), re.I)
        if rule:
            given, then = set(stems(rule[1])), set(stems(rule[2]))
            if (len(condition & (given | then)) >= len(condition) * .6 and then and not main & then
                    and condition & (then - given - main) and condition & (given - main)):
                found = True
        elif len(set(stems(sentence)) & (main | condition)) >= .8 * len(main | condition):
            return False
    return found


def circular(claim, question):
    """True if "How do I check whether X is Y?" is answered with Y again: "it is hardy if
    it shows hardiness". That gives no way to tell, whatever page holds the words."""
    asked = HOW_TELL.search(question)
    if not asked:
        return False
    sought = stems(asked["property"])
    if not sought:
        return False
    claim = FALLBACK.sub("", claim)
    again = NAMED_AGAIN.match(claim)
    if (again and stems(again["name"])[:1] == sought[:1] and EMPTY_REST.match(claim, again.end())
            and set(stems(again["subject"])) <= set(stems(question))
            and not CONDITION.search(claim) and not TELLS.search(claim[again.end():])):
        return True
    first = next((w for w in re.finditer(r"[^\W\d_]+", claim) if stems(w[0])), None)
    if not first:
        return False
    if stems(first[0])[0] == sought[0] and NAME_ALONE.match(claim, first.end()):
        return True
    parts = CONDITION.split(claim)
    if len(parts) < 2:
        return False
    condition = parts[-1]
    # "If it is old, it is stale": a condition that opens a sentence ends at its comma.
    if re.search(r"(?:^|[.!?;])\W*$", CONDITION.split(claim)[-2]):
        condition = condition.split(",")[0]
    return sought[0] in stems(condition)


# "Whose needs", "which three routes": more than one thing is surely asked for. "Which
# roles write code?" and "What are the inputs?" may be answered in full by one.
SEVERAL = re.compile(r"\b(?:whose|(?:which|what)\s+(?:are\s+(?:the\s+)?)?(?:two|three|four|five|six))"
                     r"\s+[^\W\d_]{3,}(?<![siu])s\b", re.I)
ONE_OF_THEM = re.compile(r"\b(?:one|an example|any|first|second|third|last|main|most|best)\b", re.I)
BRACKETED = re.compile(r"\(([^()]*,[^()]*)\)")
# "a runner, a dog owner and a birdwatcher": the items between commas are short.
_ITEM = r"[\w'\u2019-]+(?:[ \t]+[\w'\u2019-]+){0,2}"
SERIES = re.compile(rf"(?:{_ITEM},[ \t]+)+{_ITEM},?[ \t]+(?:and|or)[ \t]+{_ITEM}")


def _series(passage):
    """The passage's lists of three or more short items, each item as its stems."""
    for found in BRACKETED.finditer(passage):
        yield [set(stems(item)) for item in re.split(r",|\band\b|\bor\b|&", found[1])]
    for found in SERIES.finditer(passage):
        items = re.split(r",|\band\b|\bor\b", found[0])
        items = [item.split() for item in items if item.strip()]
        # Only the last word of the first item is surely part of the list.
        items[0] = items[0][-1:]
        yield [set(stems(" ".join(item))) for item in items]


def short_list(claim, question, passage):
    """True if several things are asked for and the answer is only some of a list: "the
    runner" to "whose needs" where the page says "(runner, dog owner, birdwatcher)".

    Only an answer that adds nothing but items of the list: one that says more may be
    answering something else, which is not for this check to judge.
    """
    if not SEVERAL.search(question) or ONE_OF_THEM.search(question):
        return False
    asked = set(stems(question))
    new = set(stems(claim)) - asked
    for items in _series(passage):
        items = [item for item in items if item]
        if (len(items) >= 3 and new and new <= set().union(*items)
                and any(not item & (new | asked) for item in items)):
            return True
    return False


def _blank(found):
    """Spaces in place of a match, so that what follows it stays where it was."""
    return re.sub(r"[^\n]", " ", found[0])


def _claim(answer):
    """The answer with page references and list numbers blanked out."""
    claim = re.sub(r"\(?\bpage \d+\)?", _blank, answer, flags=re.I)
    return re.sub(r"(?m)^\s*\d+[.)]\s", _blank, claim)  # list numbering is not a claim


# "Spring bed = All early seeds + some herbs": a line setting a name equal to a sum. Words
# only, so that a line with any other sign is not read as a sum.
_TERM = r"[A-Za-z]\w*(?:[.'\u2019-]\w+)*(?: \w+(?:[.'\u2019-]\w+)*)*"
FORMULA = re.compile(rf"({_TERM}) = ({_TERM}(?: \+ {_TERM})*)\.?")
IS_MADE_OF = r"(?:includes|equals|is|is\s+made(?:\s+up)?\s+of|consists\s+of)"
# A page with any of these may be showing a sum in order to say it is not so.
DOUBTED = re.compile(r"\b(?:wrong|mistakes?|incorrect|false|myths?|avoid|bad|old|previous|"
                     r"former|outdated|draft)\b", re.I)


def _said(text):
    """The words of a text in order, with "+" read as "plus"."""
    return " ".join(re.findall(r"\w+(?:[.'\u2019-]\w+)*", text.replace("+", " plus ").casefold()))


def _sums(passage):
    """{name: parts} for the formula lines that can be trusted: whole on their line, the
    name set once, on a page that neither denies nor doubts anything."""
    if NEGATION.search(passage) or DOUBTED.search(passage):
        return {}
    lines = [BULLET.sub("", line.strip()) for line in passage.split("\n") if line.strip()]
    found = {}
    for i, line in enumerate(lines):
        if not (sum_ := FORMULA.fullmatch(line)):
            continue
        # What follows must be another such line or a sentence, not the rest of this one.
        after = lines[i + 1] if i + 1 < len(lines) else ""
        if not after or FORMULA.fullmatch(after) or (after[0].isupper() and after[-1] in ".!?"):
            found[_said(sum_[1])] = _said(sum_[2])
    return found


def formula(claim, question, passage):
    """True if the answer is one sum from the passage put into words and nothing else, to a
    question that asks what its name is made of, or which name equals the whole of it. The
    slide's "=" and "+" are then not words that the answer made up. The question may open
    only with "After" another name the page sets: any other opening may ask about something
    else."""
    asked, told = _said(question), _said(claim)
    sums = _sums(passage)
    every = [_said(line.partition("=")[0]) for line in passage.split("\n") if "=" in line]
    for name, parts in sums.items():
        if every.count(name) != 1 or " plus " not in parts:
            continue
        opening = "".join(rf"|after (?:the )?{re.escape(other)} " for other in every if other != name)
        made_of = (rf"(?:{opening[1:] or '(?!)'})?what (?:goes into|is in|is|does) (?:the )?{re.escape(name)}"
                   rf"(?: (?:made (?:up )?of|include|consist of|equal))?")
        which = rf"which \w+ {IS_MADE_OF} {re.escape(parts)}"
        if ((re.fullmatch(made_of, asked) or re.fullmatch(which, asked))
                and re.fullmatch(rf"{re.escape(name)} {IS_MADE_OF} {re.escape(parts)}", told)):
            return True
    return False


# "P(X > 15)", "Pr[2 < X <= 5] =": one event with numbers in it, and nothing else.
EVENT = re.compile(r"(?:(?:the\s+)?(?:probability|chance|answer)(?:\s+(?:that|of)\s+[^.=]*?)?\s+is\s+)?"
                   r"(?P<event>Pr?\s*(?=[(\[][^()\[\]]*(?:[<>=\u2264\u2265]\s*-?\.?\d|\d\s*[<>\u2264\u2265]))"
                   r"(?:\([^()\[\]]*\)|\[[^()\[\]]*\]))(?:\s*=)?", re.I)
ASKS_PROBABILITY = re.compile(r"\b(?:what(?:\s+(?:is|would)|['\u2019]s)|find|calculate|compute|determine|evaluate)\s+"
                              r"(?:(?:the|is)\s+)?(?:(?:exact|actual)\s+)?(?:probability|chance|likelihood)\b"
                              r"|\bhow\s+likely\b", re.I)
# These ask how the probability is put, so the expression itself answers.
ASKS_WORDING = re.compile(r"\b(?:notation|symbols?|writ\w*|express\w*|denot\w*|formula|equivalent|statement|"
                          r"in\s+terms\s+of|shaded|subtracted|used|needed|need\s+to|"
                          r"we\s+(?:need|compute|calculate|find)|how\s+(?:do|would|can|to)|being|asked|called|defin\w*|"
                          r"equal\s+to)\b", re.I)


def _event_text(text):
    """text without maths markup or spaces, with one spelling for each comparison."""
    text = re.sub(r"\$|`|\*|\\[()\[\]]", "", text)
    for written, sign in ((r"\\geq?", "\u2265"), (r"\\leq?", "\u2264"), (">=", "\u2265"), ("<=", "\u2264"),
                          (r"\[", "("), (r"\]", ")")):
        text = re.sub(written, sign, text)
    return re.sub(r"[^\S\n]", "", text).casefold().replace("pr(", "p(")


# ", where X ~ Poisson(9)" after an event: it says what X is, and gives no value.
DISTRIBUTED = re.compile(r",?\s*\b(?:where|with)\s+[A-Z]\s*(?:\u223c|~|\\sim\b|follows\b|has\b)\s*(?:an?\s+)?"
                         r"[A-Za-z]+\s*(?:\([^()]*\))?(?:\s+distribution)?$")


def unvalued(claim, question, page):
    """True if a probability is asked for, the answer only names the event, "P(X > 15)", and
    the cited page gives that event a value. With no value there, the event may be all the
    notes have, or what was asked for."""
    said = re.sub(r"\$|`|\*\*|\\[()\[\]]", "", _claim(claim)).strip().rstrip(".").strip()
    event = EVENT.fullmatch(DISTRIBUTED.sub("", said))
    if not event or not ASKS_PROBABILITY.search(question) or ASKS_WORDING.search(question):
        return False
    # The event, then "= ... = 0.0487" on the same line or the next.
    valued = (re.escape(_event_text(event["event"])) + r"\)?,?(?:\n?(?:=|\u2248|is)[^=\u2248\n;,]*?)*?"
              r"\n?(?:=|\u2248|is)(?:about|approximately)?(\d*\.\d+|\d+(?:/\d+)?)%?(?![\d(\-+*/\u00d7^a-z])")
    asked = figures(question)
    # A question that gives the value is asking which event has it.
    return any(not figures(value) & asked for value in re.findall(valued, _event_text(page)))


TIMES = {"s", "min", "h", "day", "week", "month", "year"}
# "starts after 15 mins", "is in 2 hours": when something happens.
AHEAD = re.compile(r"(?i)\b(?:is|are|be|starts?|starting|begins?|beginning|opens?|resumes?|arrives?|due|comes?|happens?)"
                   r"\s+(?:(?:only|about|around|roughly|approximately|another|the first|a further)\s+)?"
                   r"(?:in|after)\s+(?:(?:only|about|around|roughly|approximately|another|the first|a further)\s+)?$")
# "20 mins late", "30 mins before the quiz".
BEHIND = re.compile(r"(?i)[ \t]*(?:(?P<from>before|after)|late|early|earlier|later|into|ago|from now)\b")
# "for 20 mins after the talk", "spend 5 mins before the quiz": how long, all the same.
LASTING = re.compile(r"(?i)\b(?:for|of|lasts?|takes?|spend|allow|give)\s+(?:(?:about|around|roughly|approximately)\s+)?$")
SLOTS = re.compile(r"(?i)[ \t-]*(?:slot|block|part|segment|session|chunk|interval|increment)s?\b")


def _when(text, start, end):
    """Whether the number with a unit at start:end says when, not how long."""
    before, after = text[:start], text[end:]
    if AHEAD.search(before) and not SLOTS.match(after):
        return True
    behind = BEHIND.match(after)
    return bool(behind) and not (behind["from"] and LASTING.search(before))


def not_a_length(claim, question, passage):
    """Whether "how long" is answered with a length of time that the passage gives only as a
    start time or lateness: "lasts 15 minutes" from "starts after 15 mins"."""
    if (not re.match(r"(?i)\W*how long\b", question)
            or re.search(r"(?i)\b(?:until|till|before|after|wait|left|ago|late|early|have|has)\b", question)):
        return False
    held = {}
    for start, end, quantity in quantities(passage):
        held.setdefault(quantity, []).append(_when(passage, start, end))
    return any(quantity[1] in TIMES and held.get(quantity) and all(held[quantity])
               and not _when(claim, start, end)
               for start, end, quantity in quantities(claim))


# "How long", "how many hours", "the duration of": a length of time is asked for.
ASKS_LENGTH = re.compile(r"(?i)\bhow (?:long|lengthy|much time)\b|\bduration\b|\blength of\b"
                         r"|\bhow many (?:seconds|minutes|mins|hours|hrs|days|weeks|months|years)\b")
# "When is the long-duration test?" asks for a date.
ASKS_WHEN = re.compile(r"(?i)^\W*(?:(?:on|at)\s+)?(?:when|(?:what|which)\s+(?:date|day|time)\b)")
# "How long after the exam", "how many days are there until": a date can answer these.
_COUNTS_TO = re.compile(r"(?i)\bhow (?:long|much time|many \w+)\s+(?:(?:is|are)\s+(?:there|it)\s+)?"
                        r"(?:after|before|until|till)\b")
_WEEKDAY = r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b"
_MONTH_NAME = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)\b"
_POINT = re.compile(
    rf"(?i)(?<![\d.])\d\d?\.\d\d?\.(?:19|20)\d\d(?!\d)|\b\d{{1,2}}\s*o['\u2019]?\s?clock\b|(?:{DATE.pattern})(?:,?\s*(?:19|20)\d\d\b)?|{TIME.pattern}"
    rf"|{_WEEKDAY}|\b(?:noon|midday|midnight)\b"
    r"|(?<!\d)(?:\d{4}-\d\d-\d\d|\d\d?/\d\d?/\d\d(?:\d\d)?)(?!\d)"
    # "at 1400", "in week 13", "in November".
    r"|(?<=\bat )(?:(?:[01]\d|2[0-3])[0-5]\d|(?:[01]?\d|2[0-3])\.[0-5]\d)(?=\s*(?:hrs?\b|[.,;)\]]|$)|\s+on\b)"
    rf"|\b(?:in|on|during)\s+week\s+\d{{1,2}}\b|\bin\s+{_MONTH_NAME}")
# "2 hours", "90-minute", "two weeks", "all semester".
_SOME_TIME = re.compile(r"(?i)(?:\d|\b(?:an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half|few"
                        r"|many|couple of|several|all|whole|entire|full))[\s-]*(?:and a half[\s-]*)?"
                        r"(?:s|secs?|seconds?|mins?|minutes?|h|hrs?|hours?|days?|nights?|weeks?|wks?|months?|years?"
                        r"|semesters?|terms?|fortnight)\b|\b(?:overnight|fortnight)\b"
                        r"|\b(?:the|that) week of\b|\bone (?:lesson|period|session|class)\b")
# "from 9 to 11am", "12-14 Nov", "until 27 Nov": both ends, or the end of a span from now.
_SPAN = re.compile(
    r"(?i)(?:\u00a7|\d)\s*(?:-|\u2013|\u2014|\bto\b|\bthrough\b)\s*"
    r"(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s*|\u00a7,?\s*)?\u00a7"
    r"|\bbetween\s+(?:\u00a7|\d+)\s+and\s+\u00a7"
    r"|\b(?:until|till|up to|through|since|no later than)\s+(?:the\s+)?\u00a7|\u00a7\s+onwards?\b"
    # "on 27 Nov, by 9am" is one moment, not a span.
    r"|(?<!\u00a7 )(?<!\u00a7, )\b(?:by|before)\s+(?:the\s+)?\u00a7"
    r"|\b(?:book\w*\b[^\u00a7]{0,12}\bto|expires?(?: at| on)?|valid (?:to|for))\s+\u00a7"
    r"|\u00a7[^\u00a7]*\b(?:ends?|finish(?:es)?|closes)\b[^\u00a7]{0,12}\u00a7"
    r"|\bweeks?\s+\d+\s*(?:-|\u2013|\bto\b)\s*(?:weeks?\s+)?\d")
# "01:45:00", "1:45 long", "stays up for 1:30": a length written like a clock time.
_CLOCK_LENGTH = re.compile(r"(?i)(?<![\d:])\d{1,2}:\d\d(?::\d\d\b|\s+long\b)"
                           r"|\b(?:lasts?|takes?|runs? for|up for)\s+\d{1,2}:\d\d\b(?!\s*[ap]\.?m)")
# "Room 3", "day 2", "[1]": numbers that name something.
_LABEL = re.compile(r"(?i)\[\d+\]|\b(?:week|day|room|session|lecture|tutorial|part|chapter|unit|level|block|lab"
                    r"|group|exam|test|quiz|assignment)\s+\d+\b")
# A number that is not a date may be a length: "1500 words", "2h30", "each group gets 15".
_FIGURE = re.compile(r"(?i)\d(?!\d*(?:st|nd|rd|th)\b)|\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven"
                     r"|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand)\b")


def no_length(claim, question):
    """Whether a length of time is asked for and the answer gives only a date or a clock
    time: "How long is the final exam?" answered "on 27 Nov"."""
    if not ASKS_LENGTH.search(question) or ASKS_WHEN.search(question) or _COUNTS_TO.search(question):
        return False
    marked, points = _POINT.subn("\u00a7", claim)
    if not points or _CLOCK_LENGTH.search(claim) or _SOME_TIME.search(marked) or _SPAN.search(marked):
        return False
    # "How long do we have?" is answered by when it is due.
    if (re.search(r"(?i)\b(?:have|left)\b", question)
            and re.search(r"(?i)\b(?:due|deadline|clos\w+|submi\w+|hand(?:ed)? in)\b[^\u00a7]{0,12}\u00a7", marked)):
        return False
    rest = _LABEL.sub(" ", marked)
    for number in re.findall(r"\d+", question):
        rest = re.sub(rf"(?<!\d){number}(?!\d)", " ", rest)
    return not _FIGURE.search(rest)


# "Above 70": a limit, with the side of it that is meant.
_ABOVE = (r"above|over|beyond|past|more than|greater than|higher than|hotter than|longer than|"
          r"exceed(?:s|ed|ing)?|at least|no less than|not less than|not under|>=|>|\u2265")
_BELOW = (r"below|under|less than|lower than|fewer than|colder than|shorter than|up to|at most|"
          r"no more than|not more than|within|<=|<|\u2264")
_AMOUNT = r"(?<![\w.,])-?\d+(?:[.,]\d+)*"
_AFTER_NUMBER = r"(?:\s*(?P<unit>\u00b0\s?[CF]|%|[A-Za-z]+))?"
LIMIT_BEFORE = re.compile(rf"(?<![A-Za-z])(?:(?P<below>{_BELOW})|{_ABOVE}|(?P<when>after|(?P<early>before)))"
                          rf"\s*(?P<number>{_AMOUNT}){_AFTER_NUMBER}", re.IGNORECASE)
# "70 degrees or more".
LIMIT_AFTER = re.compile(rf"(?P<number>{_AMOUNT}){_AFTER_NUMBER}\s+(?:or|and)\s+"
                         r"(?:more|higher|above|over|greater|(?P<below>less|lower|below|under|fewer))\b",
                         re.IGNORECASE)
_TEENS = ("thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_ONES = "one two three four five six seven eight nine".split()
_SPOKEN = {**NUMBERS, "one": "1", **{w: str(13 + n) for n, w in enumerate(_TEENS)}}
NUMBER_WORDS = re.compile(rf"\b(?:(?P<tens>{'|'.join(_TENS)})(?:[\s-](?P<ones>{'|'.join(_ONES)}))?"
                          rf"|(?P<small>{'|'.join(_SPOKEN)}))\b(?P<hundred>\s+hundred\b)?", re.IGNORECASE)


def _in_digits(text):
    """Number words up to the hundreds as digits, as captions often spell them."""
    def digits(found):
        if found["tens"]:
            value = 20 + 10 * _TENS.index(found["tens"].lower())
            value += _ONES.index(found["ones"].lower()) + 1 if found["ones"] else 0
        else:
            value = int(_SPOKEN[found["small"].lower()])
        return str(value * (100 if found["hundred"] else 1))
    return NUMBER_WORDS.sub(digits, text)


def _measure(word):
    """The unit a word after a number names, if it is one that is known."""
    if not word:
        return None
    if word.startswith("\u00b0") or word.lower() in ("degree", "degrees"):
        return "degree"
    unit = _unit(word)
    return unit if unit in SYMBOLS.values() or unit in SPELLED.values() else None


def limits(text):
    """(side, number, unit) for each limit a text gives: side 1 is above it, -1 below."""
    text = _in_digits(plain(text))
    found = []
    for pattern in (LIMIT_BEFORE, LIMIT_AFTER):
        for limit in pattern.finditer(text):
            unit = _measure(limit["unit"])
            when = limit.groupdict().get("when")
            if when and unit not in TIMES:
                continue  # "after 3 retries" is a count of things, not a limit
            below = limit["below"] or limit.groupdict().get("early")
            found.append((-1 if below else 1, float(_number(limit["number"].replace(",", ""))), unit))
    return found


def _same_measure(unit, other):
    return unit is None or other is None or unit == other


# "At least 5 must sign up or the class is cancelled" also says what happens to fewer.
ELSE = re.compile(r"(?i)\b(?:otherwise|after\s+which|or\s+(?:else|the|you|your|it|they))\b")
# A number that only says where something is.
REFERENCE = re.compile(r"(?i)\b(?:page|slide|chapter|section|step|week|lecture)\s*$")


def _between(passage, unit):
    """The passage's numbers that could be another limit on the scale counted in unit."""
    text = _in_digits(plain(passage))
    found = []
    for number in re.finditer(rf"(?P<number>{_AMOUNT}){_AFTER_NUMBER}", text):
        if not REFERENCE.search(text[:number.start()]) and _same_measure(unit, _measure(number["unit"])):
            found.append(float(_number(number["number"].replace(",", ""))))
    return found


def _next_whole(sentence, side, number):
    """Whether "more than 4" meets the sentence's "5 or more" or "at least 5"."""
    if number != int(number):
        return False
    after = int(number) + side
    words = r"more|higher|above|over|greater" if side > 0 else r"less|fewer|lower|below|under"
    lead = r"at least" if side > 0 else r"at most|up to|no more than"
    return re.search(rf"(?i)(?<![\d.,]){after}(?![\d.,]\d)(?:\s+[a-z]+)?\s+or\s+(?:{words})\b"
                     rf"|\b(?:{lead})\s+{after}(?![\d.,]\d)", _in_digits(plain(sentence))) is not None


def _sources(claim, passage):
    """The statements, each under its heading, that share the most words with the claim."""
    said = set(stems(claim))
    sentences = [f"{heading}. {text}" for heading, text, _ in statements(passage)[1]]
    held = [len(said & set(stems(sentence))) for sentence in sentences]
    return [s for s, shared in zip(sentences, held) if shared and shared == max(held)]


# Units that are easily taken for each other, each written its usual ways.
_RIVALS = ((r"(?:kg|kilos?|kilograms?)", r"(?:lbs?)"),
           (r"(?:km|kilomet(?:er|re)s?)", r"(?:miles?)"),
           (r"(?:m|met(?:er|re)s?)", r"(?:feet|foot|ft)"),
           (r"(?:cm|centimet(?:er|re)s?)", r"(?:inch(?:es)?)"),
           (r"(?:\u00b0\s?C|degrees\s+(?:C|Celsius))", r"(?:\u00b0\s?F|degrees\s+(?:F|Fahrenheit))"))


def _measured(number, unit, text):
    return re.search(rf"(?i)(?<![\d.,]){re.escape(number)}[\s-]*{unit}(?![a-z])", text) is not None


def swapped_order(claim, question):
    """Whether "yes" answers "before the last frost?" with "after the last frost", or the
    other way round. Not where the answer gives the order asked too: "before the talk and
    again after the talk"."""
    if not YES_OR_NO.match(question) or not AGREES.match(claim):
        return False
    then = r"(?i)\b(before|after)\s+((?:\w+\s+){0,2}\w+)"
    asked, said = ({(w.lower(), _said(what)) for w, what in re.findall(then, text)} for text in (question, claim))
    # "the talk and" is still "the talk": the words after it are the next part of the sentence.
    gives = lambda order, what: any(w == order and (s == what or f"{s} ".startswith((f"{what} and ", f"{what} but ")))
                                    for w, s in said)
    return any(gives("after" if word == "before" else "before", what) and not gives(word, what)
               for word, what in asked)


def _excepted(n, rule, sentence, said, condition):
    """For a sentence that reads "X unless more than m ..., Y": whether what is said is what
    holds at n. None for any other sentence. The answer must use only the words of X or of Y,
    and X holds up to m, Y beyond it; with the "not" the other way round, the reverse. An
    answer in other words is not judged to hold. A comma between "unless" and the limit
    starts another clause, so that "unless" is about something else."""
    found = re.search(rf"(?i)\bunless\b[^.;,:]*?{rule}(?P<rest>[^.]*)", sentence)
    if not found:
        return None
    before, after = re.split(r"[.;:]", sentence[:found.start()])[-1], found["rest"]
    if not before.strip():  # "Unless more than m, X."
        before, after = after, ""
    words = lambda text: set(stems(NEGATION.sub(" ", text)))
    answer = re.sub(r"(?i)^\W*(?:yes|no)\b(?=\s*(?:[,.;:!]|$))", "", said)
    denied = bool(NEGATION.search(answer) or not words(answer) and re.match(r"(?i)\W*no\b", said))
    claimed = words(answer) - set(stems(condition))
    over = n > int(found["m"])
    first, tail = words(before), words(after)
    return any(clause.strip() and (claimed <= words(clause) or beyond and claimed & (tail - first) and claimed <= first | tail)
               and (over == beyond) == (denied == bool(NEGATION.search(clause)))
               for clause, beyond in ((before, False), (after, True)))


def other_point(claim, question, passage):
    """Whether the answer takes a rule for something the question does not ask about: 5 kg
    answered from a rule for 5 lb; "after week 4" from what happens after week 9; "5 minutes
    late" from what happens when more than, or over, 10 minutes late, though not from what
    happens unless that late (see _excepted for "unless").
    "Before week 9" is not before week 4, but "before week 2" is. An answer that states the page's
    own figure is left alone, as the student sees it, unless a yes or no rests on it."""
    asked, page, said = (_in_digits(plain(text)) for text in (question, passage, claim))
    verdict = re.match(r"(?i)\W*(yes|no)\b", said)
    # "No, you cannot" to "Can I, 5 minutes late?" is wrong however well the rule is quoted.
    refused = verdict and verdict[1].lower() == "no" and re.match(r"(?i)\W*(?:can|could|may)\b", asked)
    for pair in _RIVALS:
        for unit, rival in (pair, pair[::-1]):
            for found in re.finditer(rf"(?i)(?<![\d.,])(\d+(?:\.\d+)?)[\s-]*{unit}(?![a-z])", asked):
                n = found[1]
                if _measured(n, rival, page) and not _measured(n, unit, page) and (verdict or not _measured(n, rival, said)):
                    return True
    # (what is asked, the same as the page's rule would put it, the side of the number it is
    # on, the words that only say what is asked)
    points = [(int(f["n"]), rf"\b{f['side']}\s+{f['what']}\s+(?P<m>\d+)",
               rf"\b{f['side']}\s+{f['what']}\s+{f['n']}(?!\d)", f[0])
              for f in re.finditer(r"(?i)\b(?P<side>after|before)\s+(?P<what>week|day|chapter|lecture|step)\s+(?P<n>\d+)\b",
                                   asked)]
    points += [(int(f["n"]) + bool(f["over"]), rf"(?<!\bnot )(?<!\bno )\b(?:more than|over)\s+(?P<m>\d+)\s+{f['unit']}s?\s+{f['how']}\b",
                rf"(?<![\d.,])(?<!more than )(?<!over ){f['n']}[\s-]+{f['unit']}", f[0])
               for f in re.finditer(r"(?i)(?P<over>(?<!not )(?<!no )\b(?:more than|over)\s+)?\b(?P<n>\d+)\s+(?P<unit>minute|hour|day|week)s?\s+(?P<how>late|overdue|early)\b", asked)]
    if not points:
        return False
    best = _sources(claim, passage)
    for n, rule, own, condition in points:
        # "More than n" leaves n itself out; "after week n" does not reach the rule for week n.
        over = "more than" in rule
        # The page says something of the number asked, or says what happens otherwise.
        if not best or re.search(rf"(?i){own}", page):
            continue
        for sentence in best:
            sentence = _in_digits(plain(sentence))
            # "Let in unless more than 10 minutes late" is the rule for 5 minutes, too.
            holds = _excepted(n, rule, sentence, said, condition) if over else None
            found = re.search(rf"(?i){rule}", sentence)
            # An "unless" rule that was read and does not hold stays so, whatever follows it.
            if not found or holds or holds is None and ELSE.search(sentence):
                break
            stated = not refused and re.search(rf"(?<![\d.,]){found['m']}(?!\d)", said)
            if stated or holds is None and int(found["m"]) - n < (0 if over else 1):
                break
        else:
            return True
    return False


def other_limit(claim, question, passage):
    """Whether the question asks about one limit and the sentence the answer comes from gives
    another: "What happens above 60 degrees?" answered from "Above 70 degrees it scalds". These
    will do: an answer that itself states the sentence's limit, so the student sees it; a limit
    inside the one the page gives ("above 80" from "Above 70") with no number of that scale in
    between; the other side of the same number where the sentence says what happens otherwise;
    and "more than 4" for "5 or more"."""
    asked = limits(question)
    if not asked:
        return False
    best = _sources(claim, passage)
    stated = set(limits(claim))

    def given(sentence, side, number, unit):
        found = [limit for limit in limits(sentence) if _same_measure(unit, limit[2])]
        if not found or stated & set(found):
            return True
        numbers = _between(passage, unit or found[0][2])
        return (_next_whole(sentence, side, number)
                or any(other == number if s == side and other == number else
                       s == side and side * (number - other) > 0
                       and not any(0 < side * (n - other) <= side * (number - other) for n in numbers)
                       or s != side and other == number and ELSE.search(sentence) is not None
                       for s, other, _ in found))

    return bool(best) and not any(all(given(sentence, *limit) for limit in asked) for sentence in best)


# "Above 10", which leaves 10 itself out.
STRICTLY = (r"(?:above|over|beyond|past|more than|greater than|higher than|longer than|exceed(?:s|ed|ing)?|"
            r"below|under|less than|lower than|fewer than|shorter than)")


def at_the_edge(claim, question, passage):
    """Whether "yes" is said of the very number that the page's limit leaves out: "Is it blocked
    at 10 dollars?" where it is blocked once fines exceed 10 dollars. Not so where another
    statement gives the number itself, with all that is asked and answered."""
    if not YES_OR_NO.match(question) or not AGREES.match(claim):
        return False
    asked, page = _in_digits(plain(question)), _in_digits(plain(passage))
    for found in re.finditer(rf"(?i)\b(?:at|for|with|on)\s+(?:exactly\s+)?[$\u00a3\u20ac]?(?P<n>{_AMOUNT})(?![\d])", asked):
        n = re.escape(found["n"])
        end = r"(?![\d]|[.,]\d)"
        if (re.search(rf"(?i)\b{STRICTLY}\s+[$\u00a3\u20ac]?{n}{end}", page)
                and not re.search(rf"(?i)\b(?:at least|at most|up to|from|no (?:more|less|fewer) than)\s+{n}{end}"
                                  rf"|(?<![\d.,]){n}{end}(?:\s+[a-z]+)?\s+(?:or|and)\s+(?:more|less|above|over|below|under|higher|lower|fewer)\b"
                                  rf"|\bnot\s+{STRICTLY}\s+{n}{end}", page)
                and not _stated_at(n + end, set(stems(question)) | set(stems(AGREES.sub("", claim))), passage)):
            return True
    return False


def _stated_at(number, words, passage):
    """Whether one statement gives the number, not as a limit that leaves it out, and holds
    all the words: "Parking is free for 2 hours." beside "Stays over 2 hours cost 3 dollars." """
    for heading, text, _ in statements(passage)[1]:
        line = _in_digits(plain(f"{heading}. {text}"))
        if (re.search(rf"(?<![\d.,]){number}", line)
                and not re.search(rf"(?i)\b{STRICTLY}\s+[$\u00a3\u20ac]?{number}", line)
                and not re.search(r"(?i)\b(?:not|no|never)\b|n't\b", line)
                and words <= set(stems(line))):
            return True
    return False


def _turned(claim, passage):
    """Where "but rather" stands in "S is not X but rather Y", if the passage says of S, in
    two sentences running, "It is not X. It is Y." Otherwise None."""
    said = re.fullmatch(r"\W*(?P<s>.+?) is not (?P<x>.+?) (?P<turn>but (?:rather|instead)) "
                        r"(?P<y>.+?)\W*", claim, re.I)
    if not said:
        return None
    s, x, y = (_said(said[name]) for name in "sxy")
    sentences = re.split(r"(?<=[.!?])\s+", passage)
    for before, denial, told in zip(sentences, sentences[1:], sentences[2:]):
        # "It" is S only when the sentence before the denial is about S.
        about = any(_said(line).startswith(f"{s} is ") for line in before.split("\n"))
        if about and _said(denial) == f"it is not {x}" and _said(told) == f"it is {y}":
            return said.span("turn")
    return None


# "E(aX + b) equals aE(X) + b": one equation, its "=" said as a word.
SAID_EQUAL = re.compile(r"\W*(?P<left>.*?[^\s=])\s+(?P<word>equals|is equal to)\s+(?P<right>[^=]+?)[\s.]*")
# Words that may stand before an equation on its line without changing what it says.
LEADS_IN = r"(?:^|[.:]|\bthen\b|\bhence\b|\bthus\b|\bso\b|\bwe have\b)[ \t,]*"


def _quoted_equation(claim, question, passage):
    """Where "equals" stands in an answer that only reads out one equation of the passage, about
    what the question names, or None. The line that holds it must give it outright: not as part
    of a longer sum or chain, and with no "not", "if" or the like."""
    said = SAID_EQUAL.fullmatch(claim)
    if not said:
        return None
    exact = lambda text: r"[ \t]*".join(map(re.escape, re.sub(r"\s", "", text)))
    if not re.search(rf"(?<![\w]){exact(said['left'])}(?![\w(])", question):
        return None
    equation = rf"(?i:{LEADS_IN})(?P<sum>{exact(said['left'])}[ \t]*=[ \t]*{exact(said['right'])})[ \t]*(?=$|[.;,](?:\s|$))"
    for line in passage.split("\n"):
        found = re.search(equation, line.strip())
        if (found and not NEGATION.search(line) and not DOUBTED.search(line)
                and not re.search(r"(?i)\b(?:if|when|only|unless|provided|suppose)\b", line)):
            return said.span("word")
    return None


def _reworded(claim, question, passage):
    """The claim with blanks for wording that says nothing more than the passage does:
    "equals" for a "=" (see _quoted_equation), "but rather" (see _turned), and "people" in "6-7 people" where how big the groups are
    is asked and the page's one word on it is the line "Form groups of 6-7."; "lasts" and "takes"
    before a number where "how long" is asked; "The lecture says" in front of an answer to a question
    about the lecture; and
    "minutes" where the passage writes the same number with "mins". Numbers are still checked."""
    if re.search(r"(?i)\b(?:lecture|notes|slides?)\b", question):
        claim = re.sub(r"(?i)\A\W*(?:the|this) (?:lecture|notes|slides?) (?:says?|states?)(?: that)?\b", _blank, claim)
    if re.match(r"(?i)\W*how long\b", question):
        claim = re.sub(r"(?i)\b(?:lasts|takes)\b(?= +\d)", _blank, claim)
    for number in set(re.findall(r"(?<![\d.,])(\d+) +minutes\b", claim)):
        if re.search(rf"(?<![\d.,]){number} *mins\b", passage):
            claim = re.sub(rf"(?<![\d.,])({number} +)minutes\b", r"\1mins   ", claim)
    if word := _quoted_equation(claim, question, passage):
        claim = claim[:word[0]] + " " * (word[1] - word[0]) + claim[word[1]:]
    if turn := _turned(claim, passage):
        claim = claim[:turn[0]] + " " * (turn[1] - turn[0]) + claim[turn[1]:]
    formed = re.findall(r"(?im)^\W*(?:form|get into|work in) groups of (\d+(?:\s*[-\u2013]\s*\d+)?)\s*\.?$",
                        passage)
    numbered = [line for line in passage.split("\n") if re.search(r"(?i)\bgroups?\b", line) and re.search(r"\d", line)
                and not re.match(r"(?i)\W*activity \d+\b", line)]
    if (len(formed) == 1 and len(numbered) == 1
            and re.match(r"(?i)\W*how (?:big|large) (?:should|must|are) (?:the )?groups\b", question)):
        said = re.fullmatch(rf"(?i)(\W*(?:the )?groups (?:should be|must be|are) (?:of )?{re.escape(formed[0])} )"
                            r"(people)(\W*)", claim)
        if said:
            claim = said[1] + " " * len(said[2]) + said[3]
    return claim


def _page(passage, results):
    """All that was found of the page a passage is on."""
    return "\n".join(p["text"] for _, p in results
                     if (p.get("source"), p.get("page")) == (passage.get("source"), passage.get("page")))


# This many words in a row are taken from one place, not met by chance.
COPIED = 6


def _copied(claim, text):
    """How many words in a row the answer shares with the text, or 0 for too few to tell where
    it came from. An equals sign said as a word does not break the run."""
    said = re.sub(r"(?i)^\W*(?:yes|no)\b[,.]?|\b(?:equals|is equal to)\b", " ", claim)
    said, held = tokens(plain(said)), tokens(plain(text))
    run = SequenceMatcher(None, said, held, autojunk=False).find_longest_match(0, len(said), 0, len(held))
    return run.size if run.size >= COPIED else 0


def _compare(answer, question, results, typed, only=None):
    """What support() and unbacked() both look at: the claim, with page references and list
    numbers blanked out, its new words, the words a rewrite brought in that it must keep,
    whether it has a number found nowhere, the passage it is checked against, and the numbers
    for which only a picture reader vouches.

    only: check against this passage, one of the results, instead of the one that fits best."""
    claim = _claim(answer)
    said = set(stems(question))
    added = said - set(stems(typed)) if typed is not None else set()
    new = set(stems(claim)) - said  # repeating the student's words proves nothing
    needed = added & set(stems(claim))
    everything = set(stems(" ".join(p["text"] for _, p in results)))
    # "30ms" is one word to stems(), so numbers are also compared without their units.
    stated = figures(" ".join([question, *(p["text"] for _, p in results)]))
    made_up = {word for word in new if word.isdigit() and word not in everything | stated}
    # The numbers the answer states. "Yes" states whatever numbers the question does.
    counted = figures(claim)
    if AGREES.match(claim):
        counted |= figures(WHERE.sub(" ", _claim(question)))
    made_up |= {_number(n) for n in JOINED.findall(plain(claim))} - stated
    places = ordinals(" ".join([question, *(p["text"] for _, p in results)]))
    for found in re.finditer(r"\b(\d+)(?:st|nd|rd|th)\b", claim, re.I):
        n = int(found[1])
        if (ORDINALS[n - 1] if 0 < n <= len(ORDINALS) else found[0].lower()) not in places:
            made_up.add(found[0])
    if not new:  # only repeats the question, so all of it must be in the notes
        new = set(stems(claim))
    # On a tie, the passage that also holds the question's words is the one the answer came from.
    # Four letters, so "retried" in a question finds "Retry" in a table row.
    asked = {w[:4] for w in stems(question)}
    def score(passage):
        words = set(stems(passage["text"]))
        return (needed <= words, not lacking(claim, passage["text"]),
                priorities(claim) <= priorities(passage["text"]),
                counted <= figures(passage["text"]),
                not pictured(claim, question, passage, results),
                _copied(claim, passage["text"]),
                len(new & words) / len(new),
                len(asked & {w[:4] for w in words}))

    passage = only or max((p for _, p in results), key=score)
    equation = _quoted_equation(claim, question, passage["text"])
    claim = _reworded(claim, question, passage["text"])
    # A read-out equation may have no word left to look for once "equals" is blanked.
    new = new & set(stems(claim)) if equation else (new & set(stems(claim))) or new
    # A number with a unit must have that unit in this passage: the question or another
    # passage saying "30 ms" or "30 min" proves nothing about it.
    made_up |= {number for _, _, (number, _unit_name) in lacking(claim, passage["text"])}
    # The cited page itself must hold them: a number copied from the question proves nothing.
    page = _page(passage, results)
    made_up |= counted - figures(page)
    # "Could-Haves" is not backed by a page that names only "Should-Haves".
    renamed = priorities(claim) - priorities(page)
    return claim, new, needed, made_up, passage, pictured(claim, question, passage, results), renamed


def _all(results):
    return "\n\n".join(p["text"] for _, p in results)


# Headings are read whole: "Common mistakes" heads a list of mistakes, but "Learning from past
# mistakes" and "Strategies to avoid deadlock" do not. Words before the noun:
_OFTEN = r"(?:common|popular|typical|frequent|usual|classic)"
_LEAD = (rf"(?:(?:the|some|a few|top|key|main|big|biggest|\d+|{_OFTEN}|(?:frequently|commonly|often)[\s-]+made)\s+)*"
         r"(?:(?!(?:reducing|avoiding|preventing|fixing|correcting|handling|finding|spotting|detecting|"
         r"learning|reporting|making|standard|no)\b)[\w'\u2019-]+\s+)?")
# And after it: "students make when ...", or, after "Common", "... in sampling".
_MADE = r"(?:\s+(?:that\s+)?(?:\w+\s+){1,2}?makes?\b.*|\s+to\s+avoid\b.*)?"
# Lists of what is not so.
_UNTRUE = (r"(?:myths?|misconceptions?|misunderstandings?)",
           r"(?:wrong|incorrect|false|mistaken)\s+(?:ideas?|answers?|beliefs?|assumptions?|statements?|claims?|views?)")
# Lists of what is not to be done. What the page says comes of doing it is so.
_NOT_TO_DO = (r"(?:mistakes|pitfalls)", r"(?:bad|poor)\s+(?:practices?|examples?|habits?)")


def _heads(nouns):
    """A whole heading that names one of these lists."""
    listed = "|".join(nouns)
    return (rf"{_LEAD}(?:{listed}){_MADE}|(?:the\s+|some\s+)?{_OFTEN}\s+(?:[\w-]+\s+)?(?:{listed})"
            r"(?:\s+(?:about|in|with|when|of)\b.*)?")


UNTRUE = re.compile(
    rf"(?:{_heads(_UNTRUE)}|(?:{'|'.join(_UNTRUE)})\s+about\b.*|what\s+(?:\w+\s+){{0,2}}?gets?\s+wrong\b.*"
    r"|not true|wrong|incorrect|false)", re.I)
NOT_TO_DO = re.compile(
    rf"(?:{_heads(_NOT_TO_DO)}|(?:the\s+|some\s+)?{_OFTEN}\s+(?:[\w-]+\s+)?errors"
    r"(?:\s+(?:about|in|with|when|of)\b.*)?"
    r"|(?:(?:what|things|habits|practices)\s+)?to\s+avoid(?:\s+(?:when|while)\b.*)?"
    r"|(?:(?:what|things)\s+)?not\s+to\s+do\b.*|what\s+not\s+to\b.*|(?:the\s+)?don['\u2019]?ts?"
    r"|do\s+not(?:\s+do\s+(?:this|these))?|never\s+do\s+(?:this|these)|avoid)", re.I)
# "Common errors" may also list errors by name, each with what it is (see _names_error). Not
# where the heading says the errors are students' or about something: those list beliefs.
ERRORS = re.compile(
    rf"(?:the\s+|some\s+)?{_OFTEN}\s+(?:(?!students?\b|exams?\b|answer)[\w-]+\s+)?errors"
    r"(?:\s+(?:in|with|when|of)\b(?!.*\b(?:students?|exams?|answers?)\b).*)?", re.I)
# A standard error or a margin of error is a quantity, not one of the errors.
STATISTIC = re.compile(r"(?i)\b(?:standard|margin|squared?|absolute|relative|mean)\b")
# A question for what one named error is, or how it comes about.
ASKS_ERROR = re.compile(
    r"\W*(?:(?:what\s+(?:is|are|causes|raises)|define)\s+(?:(?:a|an|the)\s+)?(?P<term>{0})|"
    r"(?:what\s+does\s+(?:(?:a|an|the)\s+)?(?P<meant>{0})\s+mean)|"
    r"(?:when\s+does\s+(?:(?:a|an|the)\s+)?(?P<met>{0})\s+(?:occur|happen)))\W*".format(
        r"(?:[\w-]+\s+){0,4}?[\w-]*(?:error|fault|exception)s?"), re.I)
# "Week 3:" before a heading, or "(Week 3)" after it, says nothing of what it heads.
PART_OF = re.compile(r"^\W*(?:(?:unit|week|lecture|chapter|part|topic|section)\s*\d+|\d+(?:\.\d+)+)\W+"
                     r"|\s*\((?:unit|week|lecture|chapter|part|topic|section)\s*\d+\)(?=[\s#*_:.!]*$)", re.I)
# "How to avoid mistakes" asks for advice, not for the mistakes.
ADVICE = re.compile(r"\b(?:how\s+(?:to|do|can|should)\b[^?]*?\b(?:avoid|prevent|fix|spot)|"
                    r"avoiding|preventing|fixing|correcting|handling)\b", re.I)
# What a question about a mistake's outcome asks; the page's line gives that truly.
OUTCOME = re.compile(r"\bwhat\s+happens\b|\bwhat\s+(?:does|do|can|will)\b.+\b(?:do|cause|lead\s+to|result\s+in)\b"
                     r"|\b(?:result|effect|consequence)s?\s+of\b", re.I)
# "Magic number: an unexplained constant" defines its term, under any such heading.
DEFINED = re.compile(r"(?P<term>[^:]{1,40}?)(?::|\s+[-\u2013\u2014]\s)")
# A heading that goes back to what is so: "Facts", "What to do instead".
AFFIRMING = re.compile(r"\b(?:facts?|truths?|reality|corrections?|correct|instead|what to do|do this|remember|"
                       r"right\s+(?:way|ideas?|answers?)|(?:good|best)\s+(?:practices?|examples?|habits?))\b"
                       r"|^\W*(?:right|do|dos|true)\W*$", re.I)
# "Myth: ..." denies its own line.
DENIED_LINE = re.compile(r"^\W*(?:myth|mistake|misconception|wrong|false|incorrect|avoid|don['\u2019]?t)"
                         r"(?:\s*\d+)?\s*:\s*\S", re.I)
ASKS_FOR_DENIED = re.compile(
    r"\b(?:mistakes?|mistaken|myths?|misconceptions?|pitfalls?|fallac(?:y|ies)|wrong|incorrect|false|bad|"
    r"anti-?patterns?|don['\u2019]ts?|not true|not to)\b|\b(?:what|which)\b.*\bavoid(?:ed)?\b"
    r"|\b(?:should|must)(?:\s+\w+)??\s+(?:not|never|avoid)\b|\bshouldn['\u2019]t\b", re.I)


def _denies(heading):
    """"untrue", "not to do" or "errors" if the heading says so of the lines under it, else None."""
    heading = PART_OF.sub("", heading).strip(" #*_:.!")
    if UNTRUE.fullmatch(heading):
        return "untrue"
    if ERRORS.fullmatch(heading):
        return "errors"
    return "not to do" if NOT_TO_DO.fullmatch(heading) else None


def _marked_lines(passage, results):
    """The lines of a passage's page, each as (line, what a heading says of it: see _denies).
    A page title or section that says so covers the whole page."""
    group = [p for _, p in results
             if (p.get("source"), p.get("page")) == (passage.get("source"), passage.get("page"))]
    group.sort(key=lambda p: (p.get("lines") or [0])[0])
    under = next((kind for p in group for key in ("title", "section")
                  if (kind := _denies(p.get(key) or ""))), None)
    lines = []
    for raw in "\n".join(p["text"] for p in group).split("\n"):
        line = raw.strip()
        if not line or line == PICTURE_MARK:
            continue
        if lines and line[0].islower() and not re.search(r"[.!?:;]$", lines[-1]):
            lines[-1] += " " + line  # one sentence wrapped over two lines
        else:
            lines.append(line)
    # bulleted: whether every line under the heading is a list item. stopped: whether the first
    # of them ends as a sentence does.
    found, bulleted, stopped = [], None, None
    for line in lines:
        bullet = bool(BULLET.match(line))
        bare_line = BULLET.sub("", line).lstrip("# ")
        words = len(bare_line.split())
        ends = bool(re.search(r"[.!?;]$", bare_line))
        heading = bare_line.endswith(":") and words <= 14 or not bullet and words <= 8 and not ends
        kind = _denies(bare_line) if words <= 14 and not ends else None
        if kind:
            under, bulleted, stopped = kind, None, None
            continue
        # A list's items end where a line that is not one begins. In a list without bullets or
        # full stops, a full sentence is what follows the list.
        if (heading and (AFFIRMING.search(bare_line) or line.startswith("#") or bulleted and not bullet)
                or ends and not bullet and bulleted is False and stopped is False):
            under = None
        if under:
            bulleted = bullet if bulleted is None else bulleted and bullet
            stopped = ends if stopped is None else stopped
        marked = "untrue" if DENIED_LINE.match(bare_line) else None if AFFIRMING.match(bare_line) else under
        found.append((bare_line, marked))
    return found


def _defines(question, line):
    """True if the question asks what a term is and the line is that term's definition."""
    found = DEFINED.match(line)
    return bool(found) and bool(re.match(
        rf"(?i)\W*what\s+(?:(?:is|are)\s+(?:(?:a|an|the)\s+)?{re.escape(found['term'])}"
        rf"|does\s+{re.escape(found['term'])}\s+mean)\W*$", question))


def _names_error(question, line):
    """True if the question asks about a named error and the line begins with that name."""
    found = ASKS_ERROR.fullmatch(question)
    name = found and (found["term"] or found["meant"] or found["met"])
    if not name or STATISTIC.search(name):
        return False
    term = r"\s+".join(map(re.escape, name.split()))
    return bool(re.match(rf"(?i)(?:(?:a|an|the)\s+)?{term}(?![\w'\u2019-])", line))


def denied(claim, question, passage, results):
    """True if what the answer says is found above all on a line that the page gives as a
    mistake, a myth or a thing to avoid, and neither the question nor the answer says so.
    Questions that ask for the mistakes, what comes of one or what a term is are left to the
    other checks."""
    if (ASKS_FOR_DENIED.search(question) and not ADVICE.search(question)) or ASKS_FOR_DENIED.search(claim) \
            or re.search(r"(?i)\bavoid", claim):
        return False
    said, asked = set(stems(claim)), set(stems(question))
    new = said - asked
    best = {True: (0, 0, 0), False: (0, 0, 0)}
    for line, kind in _marked_lines(passage, results):
        words = set(stems(line))
        marked = bool(kind) and not (
            kind in ("not to do", "errors") and (OUTCOME.search(question) or _defines(question, line))
            or kind == "errors" and _names_error(question, line))
        best[marked] = max(best[marked], (len(new & words), len(asked & words), len(said & words)))
    # A plain "yes" adds no word, so there the question's words tell which line it rests on.
    return best[True] > best[False] and bool(best[True][0] or not new and best[True][1])


ASKS_SIZE = re.compile(
    r"\bhow\s+(?:big|large|small|many\s+(?:people|students|members|of\s+us|\w+\s+(?:per\b|should\s+work\s+together)))"
    r"|\bsize\b", re.I)
GROUPED = re.compile(r"\b(?:groups?|teams?|pairs?)\b|\bwork\s+together\b", re.I)
# What the group is for: "for the project", "on the report", "to cook the banquet".
GROUPS_FOR = re.compile(r"\b(?:for|during|in(?=\s+(?:the|this|our)\b)|on(?=\s+(?:the|this|our)\b)|"
                        r"to\s+\w+(?=\s+(?:the|this|our)\b))\s+(?P<what>[^?.,;]+?)"
                        r"(?=$|[?.,;]|\s+(?:for|in|during|on|to)\b)", re.I)
# Or "project groups". Only words for an activity: "ideal team" names none.
GROUP_KIND = re.compile(
    r"\b(?P<what>project|assignment|coursework|presentation|tutorial|lab|laboratory|debate|seminar|workshop|"
    r"discussion|exam|quiz|essay|report|poster|exercise|activity|fieldwork|walk|trip|contest|competition)"
    r"\s+(?:groups?|teams?)\b", re.I)
# Words that do not say which activity is meant (as stems() cuts them).
ANY_GROUP = set(stems("group team pair size big large small many much people student member maximum minimum "
                      "allowed formed work working each every per single one lecture notes slide module course "
                      "class need should must number general total average best results practice ideal"))


def other_group(claim, question, passage, results):
    """True if the size of a group is asked for one activity, and no line that holds the
    answer's number says it of that activity, itself or in the lines and title above it."""
    if not (ASKS_SIZE.search(question) and GROUPED.search(question)):
        return False
    # "in the project groups" names its activity to GROUP_KIND; "in a good team" names none.
    named_for = [found["what"] for found in GROUPS_FOR.finditer(question) if not GROUPED.search(found["what"])]
    wanted = {w[:4] for what in (*named_for, *(found["what"] for found in GROUP_KIND.finditer(question)))
              for w in stems(what) if w not in ANY_GROUP}
    numbers = figures(claim)
    if not wanted or not numbers:
        return False
    title = " ".join(f"{p.get('title') or ''} {p.get('section') or ''}" for _, p in results
                     if (p.get("source"), p.get("page")) == (passage.get("source"), passage.get("page")))
    lines = [line for line, _ in _marked_lines(passage, results)]
    heading = lines[0] if lines and len(lines[0].split()) <= SHORT_LINE else ""
    for i, line in enumerate(lines):
        if not numbers & figures(line):
            continue
        near = [line]
        for above in reversed(lines[max(i - 3, 0):i]):
            if GROUPED.search(above) and figures(above):
                break  # another activity's group size
            near.append(above)
        else:
            near.append(heading)
        if wanted <= {w[:4] for w in stems(" ".join([title, *near]))}:
            return False
    return True


def _share(new, needed, passage):
    """(whether the passage holds every word it must, share of the new words it holds)."""
    words = set(stems(passage["text"]))
    return needed <= words, len(new & words) / len(new) if new else 1.0


# What a trace says about each check that can refuse an answer.
REFUSALS = {
    "denied": "The words come from a line that the page gives as a mistake, a myth or a thing to avoid.",
    "other_group": "The group size is for a different activity from the one asked about.",
    "struck": "The answer says words that the file strikes out or deletes.",
    "bare": "A yes or no, or an answer this short, with nothing found that it can be checked against.",
    "passed_over": "The page of the picked passage lacks a word of the question that another "
                   "passage searched has.",
    "made_up": "A number in the answer is not in the passages or the question, or not in the cited page.",
    "pictured": "A number was only read from a picture.",
    "unvalued": "A probability was asked for and the answer only names it, though the page gives its value.",
    "formula": "A formula in the answer is not written that way on the cited page.",
    "unplaced": "The converter could not place a power or subscript of this formula on the page.",
    "carried": "A word brought in from an earlier answer is not in the passage.",
    "renamed": "The answer names a priority that the page does not.",
    "negated": "The answer and the closest lines do not agree on \"not\".",
    "misplaced_not": "A \"not\" has been dropped or moved.",
    "misplaced_number": "A number is put with a word that the passage does not put it with.",
    "not_a_length": "A number is given as a length of time when the passage means something else by it.",
    "no_length": "A length of time was asked for and the answer gives only a date or a time.",
    "other_event": "A date, time or room belongs to another event than the one asked about.",
    "other_limit": "The rule used is about a different limit from the one asked about.",
    "at_the_edge": "The question is exactly at a limit, and the passage does not say which side that falls.",
    "other_point": "The passage is about a different point from the one asked about.",
    "swapped_order": "The answer turns the question's order round.",
    "turned_extreme": "A word such as most or least is turned round.",
    "unconfirmed": "It only agrees with the question, and the passage lacks part of what was asked.",
    "made_condition": "It makes part of one rule in the passage the condition of something else.",
    "circular": "It answers how to check for something with that thing's own name.",
    "short_list": "Several things were asked for and only part of a list was given.",
    "misfiled": "The words are put under a different heading or row from the passage's.",
    "mislabelled": "The words are given a label that the passage gives to something else.",
    "undrawn": "The question asks about a drawing or arrow that the text does not hold.",
    "unheld_name": "The question names something that the passage does not.",
    "unsized": "A size was asked for and the answer does not give one.",
    "crossed": "The answer comes from a statement beside the one asked about.",
    "stray": "The answer stands beside what was asked about.",
    "swapped": "Two parts of a statement have changed places.",
    "wrong_row": "It comes from a different row from the one asked about.",
    "other_doer": "The action belongs to someone or something else.",
    "wrong_step": "It is a different step from the one asked about.",
    "wrong_slot": "It fills a different place in the statement from the one asked about.",
    "turned_comparison": "A comparison is turned round.",
}


def _refuse(check, passage, detail=""):
    """support()'s reply for an answer a check refused, noted in the trace."""
    traces.note(f"Check refused it: {check}",
                REFUSALS.get(check, "") + (f" ({detail})" if detail else "") + _checked(passage))
    return 0.0, passage


def _checked(passage):
    return f"\nChecked against {passage.get('source')}, page {passage.get('page')}." if passage else ""


# Words that shape a question without saying what it is about: "How much ...?" and "the
# difference between ...". A picked page need not hold them. "Happens" looks like one, but
# leaving it out let wrong picked answers through.
SHAPING = {"much", "betw"}  # cut to four letters, as passed_over() compares


def passed_over(question, only, results):
    """True if the page of a passage the student picked lacks a word of the question that was
    found elsewhere in what was searched. An answer from it may then be to another question:
    the 5% for late reports, when late quizzes were asked about."""
    words = lambda text: {w[:4] for w in stems(text)}
    asked = words(WHERE.sub(" ", question)) - UNASSERTED - SHAPING
    return bool(asked & words(_all(results)) - words(_page(only, results)))


def struck(claim, question, passage):
    """Whether the claim says words that the passage's page shows but its file strikes out or
    deletes (ingest.struck_out). "Yes" says the question's words too."""
    said = f"{claim} {question}" if AGREES.match(claim) or bare(claim) else claim
    words = lambda text: " ".join(re.findall(r"[^\W_]+", plain(text).casefold()))
    held = f" {words(said)} "
    if any(words(item) and f" {words(item)} " in held for item in passage.get("struck", ())):
        return True
    # The same thing said in other words: all that the answer adds to the question is struck out.
    new = set(stems(claim)) - set(stems(question))
    return bool(new) and any(new <= set(stems(item)) for item in passage.get("struck", ()))


def support(answer, question, results, typed=None, beside=True, only=None):
    """Return (share of new words found together in one passage, that passage).

    typed is what the student wrote, where question is a rewrite of it using earlier answers.
    beside: see mixed().
    only: the passage the student picked. No other may back the answer, but what was searched
    with it still counts against it, and see passed_over().

    Words the rewrite brought in may come from outside what was searched, so the passage
    must also hold every one the answer uses. That is a check of its own: they are left out
    of the share, or finding them would hide other words that the passage lacks.
    """
    if only and passed_over(question, only, results):
        return _refuse("passed_over", only)
    if bare(_claim(answer)):
        among = [(0, only)] if only else results
        source = named(_claim(answer), question, among) or written(_claim(answer), question, among)
        if source and struck(_claim(answer), question, source):
            return _refuse("struck", source)
        if source and unplaced(_claim(answer), _page(source, results)):
            return _refuse("unplaced", source)
        if source and denied(_claim(answer), question, source, results):
            return _refuse("denied", source)
        if source and other_group(_claim(answer), question, source, results):
            return _refuse("other_group", source)
        return (1.0, source) if source else _refuse("bare", None)
    claim, new, needed, made_up, passage, seen, renamed = _compare(answer, question, results, typed, only)
    if struck(claim, question, passage):
        return _refuse("struck", passage)
    if made_up:
        # a number that appears nowhere was made up
        return _refuse("made_up", None, ", ".join(sorted(made_up)))
    if seen:
        return _refuse("pictured", None)  # a number only a picture reader saw may be its guess
    if unvalued(answer, question, _page(passage, results)):
        return _refuse("unvalued", passage)
    if formula_ := unplaced(_claim(answer), _page(passage, results)):
        return _refuse("unplaced", passage, formula_)
    if formula_ := miscopied(_claim(answer), question, _page(passage, results)):
        return _refuse("formula", passage, formula_)
    complete, share = _share(new, needed, passage)
    if not complete:
        return _refuse("carried", passage)
    if renamed:
        return _refuse("renamed", passage, ", ".join(sorted(map(str, renamed))))
    # A sum put into words excuses the words and numbers the signs stand for, and no more.
    summed = formula(claim, question, printed(passage))
    # Each check by name, so that a trace can say which one refused. They are run in this
    # order, and none after the first that refuses.
    text = passage["text"]
    refused = _first(
        ("denied", lambda: denied(_claim(answer), question, passage, results)),
        ("other_group", lambda: other_group(_claim(answer), question, passage, results)),
        ("negated", lambda: negated(claim, question, text)),
        ("misplaced_not", lambda: misplaced_not(claim, question, text, _all(results))),
        ("misplaced_number", lambda: not summed and misplaced_number(
            without_course_code(claim, question, passage, results), question, text)),
        ("not_a_length", lambda: not_a_length(_claim(answer), question, text)),
        ("no_length", lambda: no_length(_claim(answer), question)),
        ("other_event", lambda: other_event(_claim(answer), question, text)),
        ("other_limit", lambda: other_limit(claim, question, text)),
        ("at_the_edge", lambda: at_the_edge(claim, question, text)),
        ("other_point", lambda: other_point(claim, question, text)),
        ("swapped_order", lambda: swapped_order(claim, question)),
        ("turned_extreme", lambda: turned_extreme(claim, text)),
        ("unconfirmed", lambda: unconfirmed(claim, question, text)),
        ("circular", lambda: circular(claim, question)),
        ("made_condition", lambda: made_condition(claim, text)),
        ("short_list", lambda: short_list(claim, question, text)))
    refused = refused or mixed_by(claim, question, text, beside)
    if refused:
        return _refuse(refused, passage)
    share = 1.0 if summed else share
    traces.note("Checks passed" if share >= MIN_SUPPORT else "Check refused it: too few words",
                f"{share:.0%} of the answer's new words are in one passage. "
                f"{MIN_SUPPORT:.0%} are needed." + _checked(passage))
    return share, passage


def correction_used(reply, question, results, marked=lambda p: p.get("corrected")):
    """What to say when an answer rests on the student's own correction of a page: "cited"
    (the cited page is corrected), "used" (the answer has a word or number that the cited
    page lacks and a corrected page searched holds), "searched" (no one page is cited).
    marked picks out the passages to tell of, such as those of a machine transcript."""
    corrected = [p for _, p in results if marked(p)]
    if not corrected or reply.get("status") == "not found":
        return None
    if reply.get("status") == "unverified":
        return "searched"
    cited = (reply["source"], reply["page"])
    if any((p["source"], p["page"]) == cited for p in corrected):
        return "cited"
    held = {w for _, p in results if (p["source"], p["page"]) == cited for w in stems(p["text"])}
    said = set(stems(question))
    # "Yes" says nothing new: then it is the question's own words that the notes must hold.
    claimed = set(stems(reply["text"])) - said or said
    # A word an uncorrected page also holds is not known to come from a correction.
    theirs = ({w for p in corrected for w in stems(p["text"])}
              - {w for _, p in results if not marked(p) for w in stems(p["text"])})
    return "used" if (claimed - held) & theirs else None


def _words(text):
    """(start, end, stems) for each word; for Chinese, Japanese and Korean, each pair."""
    for found in re.finditer(rf"[{CJK}]+|\d{{1,3}}(?:,\d{{3}})+|\d+\.0+(?![\d.])(?:(?![{CJK}])[^\W_])*"
                             rf"|(?:(?![{CJK}])[^\W_])+", text):
        start, end = found.span()
        if re.match(rf"[{CJK}]", found[0]):
            for i in range(start, max(end - 1, start + 1)):
                yield i, min(i + 2, end), stems(text[i:min(i + 2, end)])
        else:
            yield start, end, stems(found[0])


def unbacked(answer, question, results, typed=None, only=None):
    """Why support() did not back an answer: {"spans": [[start, end]], "reasons": [code]}.

    The spans are the answer's words that the passage checked does not hold, and numbers found
    in none of the passages. An unmarked word is not proven. Reasons: "words", "number",
    "picture" (a number that only text read from a picture vouches for), "priority" (a priority such as "Could Have" that the page does not name), "bare" (a yes or no, or too short to check), "novalue" (a probability was asked for and only the event is named, though the page gives its value), "carried" (a word brought in from an earlier answer is missing), and, when the words are
    there, "not" (one says "not" and the other does not) or "pairing" (a number is put with
    a word that the notes do not put it with), or "premise" (an agreement that adds nothing, to a
    question with a word that the passage lacks), or "circular" (how to check for something is answered with its own name), or "partial" (several things are asked for and the answer gives some of a list), or "mixed" (the words are put together from
    different statements, or the other way round).
    "formula" (a formula is not written that way on the page), "unplaced" (see formulas.unplaced), "no_length" (see no_length()), "denied" (see denied()), "other_group" (see other_group()), "struck" (see struck()), or "passed_over" (only for a picked passage: see passed_over()).
    """
    passed = ["passed_over"] if only and passed_over(question, only, results) else []
    if bare(_claim(answer)):
        among = [(0, only)] if only else results
        source = named(_claim(answer), question, among) or written(_claim(answer), question, among)
        why = [code for code, check in (("denied", denied), ("other_group", other_group))
               if source and check(_claim(answer), question, source, results)]
        if source and unplaced(_claim(answer), _page(source, results)):
            why = ["unplaced"]
        return {"spans": [], "reasons": [*(why or ["bare"]), *passed]}
    claim, new, needed, made_up, passage, seen, renamed = _compare(answer, question, results, typed, only)
    if struck(claim, question, passage):
        return {"spans": [], "reasons": ["struck", *passed]}
    if unvalued(answer, question, _page(passage, results)):
        return {"spans": [], "reasons": ["novalue", *passed]}
    if unplaced(_claim(answer), _page(passage, results)):
        return {"spans": [], "reasons": ["unplaced", *passed]}
    if miscopied(_claim(answer), question, _page(passage, results)):
        return {"spans": [], "reasons": ["formula", *passed]}
    held = set(stems(passage["text"]))
    wrong = lacking(claim, passage["text"])
    spans = []
    for start, end, found in _words(claim):
        if (not set(found) - held and not figures(claim[start:end]) & seen
                and not any(s < end and start < e for s, e, _ in wrong)):
            continue
        if spans and (start <= spans[-1][1] or not claim[spans[-1][1]:start].strip()):
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    # The priority's name is not one of the words above, so it is marked here.
    spans = sorted(spans + [[start, end] for start, end, name in _priorities(claim)
                            if name in renamed and not any(s < end and start < e for s, e in spans)])
    complete, share = _share(new, needed, passage)
    # A marked picture number is not a missing word.
    missing = any(set(stems(claim[start:end])) - held for start, end in spans) or bool(wrong)
    reasons = ["words"] if spans and (missing or not seen and not renamed) else []
    if renamed:
        reasons.append("priority")
    if seen:
        reasons.append("picture")
    if made_up:
        reasons.append("number")
    if not complete:
        reasons.append("carried")
    if complete and not made_up and not seen and not renamed and share >= MIN_SUPPORT:
        if (negated(claim, question, passage["text"]) or misplaced_not(claim, question, passage["text"], _all(results))
                or turned_extreme(claim, passage["text"])):
            reasons.append("not")
        if (misplaced_number(without_course_code(claim, question, passage, results), question, passage["text"])
                or not_a_length(_claim(answer), question, passage["text"])
                or other_event(_claim(answer), question, passage["text"])
                or other_limit(claim, question, passage["text"])
                or at_the_edge(claim, question, passage["text"])
                or other_point(claim, question, passage["text"])
                or swapped_order(claim, question)):
            reasons.append("pairing")
        if no_length(_claim(answer), question):
            reasons.append("no_length")
        if denied(_claim(answer), question, passage, results):
            reasons.append("denied")
        if other_group(_claim(answer), question, passage, results):
            reasons.append("other_group")
        if unconfirmed(claim, question, passage["text"]):
            reasons.append("premise")
        if circular(claim, question):
            reasons.append("circular")
        if short_list(claim, question, passage["text"]):
            reasons.append("partial")
        if mixed(claim, question, passage["text"]):
            reasons.append("mixed")
    return {"spans": spans, "reasons": reasons + passed}


def best_lines(answer, passage, question="", size=3):
    """The few neighbouring lines of a passage that share the most words with the answer
    (on a tie, with the question: "3" alone fits "three priorities" and "Retry limit: 3")."""
    lines = [line.strip() for line in passage["text"].splitlines() if line.strip()]
    wanted, asked = set(stems(answer)), {w[:4] for w in stems(question)}
    windows = [lines[i:i + n] for n in range(1, size + 1) for i in range(len(lines) - n + 1)]
    return "\n".join(max(windows, key=lambda w: (len(wanted & set(stems(" ".join(w)))), -len(w),
                                                  len(asked & {s[:4] for s in stems(" ".join(w))}))))
