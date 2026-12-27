"""Whether a date, time or place belongs to the event that was asked about.

Pages list several events close together: the test and its make-up, the final exam and a
project deadline. An answer built from the neighbour's date has all its words on the page,
so the other checks pass it. Here each date, time, week or room in the answer is traced to
the event named nearest it on the page, and refused if that is clearly another one.

Only clear cases are refused. A value with no event named near it is left to the other checks.
"""
import re

_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MONTH = (r"(?:january|february|march|april|may|june|july|august|september|october|november|december"
          r"|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)(?![a-z])\.?")
_DAY = r"(?<![\d.:/])(?:3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?(?![\d:/a-z])"
DATE = re.compile(rf"(?P<d>{_DAY})[ \t-]*(?:of[ \t]+)?(?P<m>\b{_MONTH})|(?P<m2>\b{_MONTH})[ \t-]*(?P<d2>{_DAY})",
                  re.I)
TIME = re.compile(r"(?<![\d.:])(?:(?P<h>\d\d?)(?:[:.](?P<min>[0-5]\d))?[ \t]*(?P<half>[ap])\.?m\b\.?"
                  r"|(?P<h24>[01]?\d|2[0-3]):(?P<min24>[0-5]\d)(?!\d))", re.I)
WEEK = re.compile(r"\b(?:week|wk)\.?[ \t]*(?P<n>\d\d?)(?!\d)", re.I)
ROOM = re.compile(r"\b(?:(?i:room|hall|theatre|venue|lab|auditorium|block|LT)[ \t]*(?P<room>[A-Z]?\d[\w.-]*|[A-Z]\b)"
                  r"|(?P<code>(?!(?:AY|CA|PE|Q)\d)[A-Z]{2,5}\d{1,2}(?:-\d+)*)\b)")

# What is asked: a time or a place of something.
ASKS = re.compile(r"(?i)^\W*(?:(?:on|at|in|by)\s+)?(?:when|where|(?:what|which)\s+(?:date|day|time|week|venue|room)\b)"
                  r"|\b(?:date|time|venue|deadline)\s+(?:of|for)\b")

# The kind of event a word names. Words of one family can stand for one another.
FAMILIES = {
    "exam": r"exam(?:ination)?s?|finals|mid-?terms?|tests?|quiz(?:zes)?|PE",
    "work": r"assignments?|homework|projects?|reports?|proposals?|essays?|problem[ \t]+sets?",
    "talk": r"presentations?|demo(?:nstration)?s?",
    # Only at the start of a line: "held in the usual lecture slot" names no event.
    "class": r"(?<![^\n])(?:lectures?|tutorials?|class(?:es)?)",
}
# Marks that set an event apart from its neighbours: (the group it is in, how it is written).
MARKS = {
    "final": ("stage", r"finals?"), "mid": ("stage", r"mid-?terms?|mid[- ]semester|mid(?=[ \t-]+(?:exam|test))"),
    "makeup": ("sitting", r"make-?[ \t]?up"), "mock": ("sitting", r"mock|practice|trial"),
    "resit": ("sitting", r"re-?sits?|supplementary|retakes?"),
    "actual": ("sitting", r"actual|real"),
    "quiz": ("form", r"quiz(?:zes)?"), "practical": ("form", r"practical|PE|lab(?=[ \t]+(?:exam|test|quiz))"),
    "written": ("form", r"written|theory"), "oral": ("form", r"oral"),
    "briefing": ("about", r"briefings?"), "revision": ("about", r"revision"),
    "consultation": ("about", r"consultations?|office[ \t]+hours?"),
}
# Not the event itself: an answer's date from one of these is refused unless it was asked for.
NOT_THE_EVENT = {"makeup", "mock", "resit", "briefing", "revision", "consultation"}
_NAMES = "|".join([rf"(?P<{name}>{form})" for name, (_, form) in MARKS.items() if name not in ("quiz", "practical", "final", "mid")])
WORD = re.compile(r"(?<![A-Za-z])(?:" + "|".join(
    [r"(?P<PE>(?-i:PEs?))"]
    + [rf"(?P<f_{name}>{form})" for name, form in (
        ("mid", r"mid-?terms?|mid[- ]semester(?:[ \t]+(?:exam|test)s?)?"),
        ("quiz", r"quiz(?:zes)?"), ("final", r"final(?:s)?"))]
    + [_NAMES, r"(?P<practical>practical|lab(?=[ \t]+(?:exam|test|quiz)))"]
    + [rf"(?P<k_{name}>{form})" for name, form in FAMILIES.items()]) + r")(?![A-Za-z])", re.I)
# Between two words of one name: "Final Exam", "mock PE 2", "Exam 1".
INSIDE = re.compile(r"[ \t-]*(?:\d{1,2}[ \t-]*)?")
NUMBER_AFTER = re.compile(r"[ \t]*#?[ \t]*(\d{1,2})(?![\d/]|[:.]\d|[ \t]*(?:[ap]\.?m|" + _MONTH + r"|%|marks?|hours?|mins?))",
                          re.I)
CLAUSE = re.compile(r"[;\n]|(?<![A-Z])[.!?](?=\s|$)|,(?=\s)|\band\b(?!\s+(?i:mock|make))|\bbut\b")
# "Final exam on 27 Nov, after revision week": the event after such a word is only a point in time.
ASIDE = re.compile(r"(?i)\b(?:during|after|before|from|until|since|following)[ \t]+(?:(?:the|your|our|a|an)[ \t]+)?"
                   r"(?:\w+[ \t]+)?$")
# "Consultation for the final exam": the first name is the event, the second what it is for.
PURPOSE = re.compile(r"[ \t]+(?:(?!due\b)[a-z]+[ \t]+)?(?:for|of|on)[ \t]+(?:(?:the|your|our)[ \t]+)?", re.I)


def _values(text):
    """(start, end, what) for each date, clock time, week number and room."""
    found = []
    for m in DATE.finditer(text):
        day, month = m["d"] or m["d2"], m["m"] or m["m2"]
        found.append((m.start(), m.end(), ("date", _MONTHS.index(month[:3].lower()) + 1,
                                           int(re.match(r"\d+", day)[0]))))
    for m in TIME.finditer(text):
        if m["h"]:
            hour = int(m["h"]) % 12 + (12 if m["half"].lower() == "p" else 0)
            found.append((m.start(), m.end(), ("time", hour, int(m["min"] or 0))))
        else:
            found.append((m.start(), m.end(), ("time", int(m["h24"]), int(m["min24"]))))
    for m in WEEK.finditer(text):
        found.append((m.start(), m.end(), ("week", int(m["n"]))))
    for m in ROOM.finditer(text):
        found.append((m.start(), m.end(), ("room", (m["room"] or m["code"]).rstrip(".-").upper())))
    return sorted(found)


def _events(text):
    """Each event named in the text: {"at", "end", "kinds", "marks", "number"}."""
    events = []
    for m in WORD.finditer(text):
        group = m.lastgroup
        kinds, marks = set(), set()
        if group == "PE":
            kinds, marks = {"exam"}, {"practical"}
        elif group.startswith("k_"):
            kinds = {group[2:]}
            word = m[0].lower()
            if word.startswith("mid"):
                marks = {"mid"}
            elif word.startswith("quiz"):
                marks = {"quiz"}
            elif word == "finals":
                marks = {"final"}
        elif group.startswith("f_"):
            marks = {group[2:]}
            if group != "f_final":
                kinds = {"exam"}
        else:
            marks = {group}
        number = NUMBER_AFTER.match(text, m.end())
        last = events[-1] if events else None
        if last and INSIDE.fullmatch(text, last["end"], m.start()):
            # "Final report": the head word says what it is, not "final".
            last["kinds"] |= kinds
            last["marks"] |= marks
            last["end"] = m.end()
            last["number"] = number[1] if number else last["number"]
        else:
            events.append({"at": m.start(), "end": m.end(), "kinds": kinds, "marks": marks,
                           "number": number[1] if number else None})
    # A sitting word alone is ordinary English ("the actual time"), unless it labels something.
    return [e for e in events if e["kinds"] or e["marks"] - {"actual", "practical", "written", "oral"}
            or re.match(r"[ \t]*(?::|(?:in|on)[ \t]+(?:week|\d))", text[e["end"]:], re.I)]


def _other(asked, label):
    """Whether the label clearly names another event than the one asked about."""
    mine, theirs = asked["marks"], label["marks"]
    if (theirs - mine) & NOT_THE_EVENT or (mine - theirs) & NOT_THE_EVENT:
        return True
    for group in ("stage", "sitting", "form"):
        a = {m for m in mine if MARKS[m][0] == group}
        b = {m for m in theirs if MARKS[m][0] == group}
        if a and b and not a & b:
            # A quiz can be a practical or written one.
            if not (group == "form" and "quiz" in a | b):
                return True
    # The final exam is not the practical one or a quiz, and the other way round.
    for one, two in ((mine, theirs), (theirs, mine)):
        if one & {"final", "mid"} and not two & {"final", "mid"} and two & {"practical", "quiz", "oral"} - one:
            return True
    if asked["kinds"] and label["kinds"] and not asked["kinds"] & label["kinds"]:
        return True
    return bool(asked["number"] and label["number"] and asked["number"] != label["number"])


def _for(event, purpose):
    """The label for an event held for another: the first name, with what tells apart the second's."""
    kinds = event["kinds"]
    if not kinds or event["marks"] & NOT_THE_EVENT:
        kinds = kinds | purpose["kinds"]
    grouped = {MARKS[m][0] for m in event["marks"]}
    return dict(event, kinds=kinds, number=event["number"] or purpose["number"],
                marks=event["marks"] | {m for m in purpose["marks"] if MARKS[m][0] not in grouped})


def _labels(text, events, start, end):
    """The events that the value at start:end may belong to."""
    left = max((m.end() for m in CLAUSE.finditer(text, 0, start)), default=0)
    after = CLAUSE.search(text, end)
    right = after.start() if after else len(text)
    def named(near):  # nearest first
        return [e for e in near if not ASIDE.search(text[:e["at"]])] or near
    before = [e for e in events if e["end"] <= start][::-1]
    near = named([e for e in before if e["at"] >= left])
    if not near:
        near = named([e for e in events if e["at"] >= end and e["end"] <= right])
        if near:
            return near[:1]
        near = named(before)
    if not near:
        return []
    if len(near) > 1 and PURPOSE.fullmatch(text, near[1]["end"], near[0]["at"]):
        near = [_for(near[1], near[0])] + near[2:]
    found = near[:1]
    last = near[0]
    # "Briefing and Mock PE in Week 11": either name will do.
    if len(near) > 1 and re.fullmatch(r"[ \t]*(?:and|&|/)[ \t]*", text[near[1]["end"]:last["at"]], re.I):
        found.append(near[1])
    # "Mock: 3 March" under "Practical Exam": the heading says what it is a mock of.
    if not last["kinds"]:
        heading = next((e for e in near[1:] if e["kinds"]), None)
        if heading:
            grouped = {MARKS[m][0] for m in last["marks"]}
            last = dict(last, kinds=heading["kinds"],
                        marks=last["marks"] | {m for m in heading["marks"] if MARKS[m][0] not in grouped})
            found[0] = last
    return found


def other_event(claim, question, passage):
    """True if a date, time, week or room in the claim is tied on the page only to events
    other than the one the question asks about."""
    if not ASKS.search(question):
        return False
    named = _events(question)
    if not named:
        return False
    # "When is the revision lecture for the final exam?" names two; the first is what is asked.
    asked = dict(named[0])
    for extra in named[1:]:
        asked["kinds"] = asked["kinds"] | extra["kinds"]
        asked["marks"] = asked["marks"] | extra["marks"]
    events, values = _events(passage), _values(passage)
    claimed, own = _events(claim), False
    for start, end, value in _values(claim):
        found = [(s, e) for s, e, other in values if other == value]
        labels = [_labels(passage, events, s, e) for s, e in found]
        if not found or not all(labels):
            own = True
            continue
        tied = [label for near in labels for label in near]
        if any(not _other(asked, label) for label in tied):
            own = True
            continue
        # A further date the claim itself puts under its own name: "... the make-up is 4 May".
        says = _labels(claim, claimed, start, end)
        if not (own and says and _other(asked, says[0])
                and any(not _other(says[0], label) for label in tied)):
            return True
    return False
