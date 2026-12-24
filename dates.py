"""Important dates: deadlines, quizzes, exams and submissions written in the notes.

No model is used. A date is found by its written form in the text of a page, and is shown
exactly as written, with the line it came from. Nothing is worked out: a date with no year,
a week number, "next Friday" or 12/03 is listed as needing a check, never turned into a day.
"""
import datetime
import re

import find
import transcript
from scope import MARKERS

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
# A month may be written against its day and year, as in "12Mar2026".
_MONTH = (r"(?:\b|(?<=\d))(?:(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)(?![a-z])\.?|"
          + "(?:" + "|".join(MONTHS) + r")(?![a-z]))")
_DAY = r"(?<![\d.:/])(?:3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?(?![\d:/]|\.\d)"
# Four digits that are a clock time, as in "2000hrs" or "1900-2100", are not a year.
# "April the 2nd": "the" is only read before a day with its ending.
# "In May the 1st group presents" counts a group, not a day.
_COUNTED = r"(?:group|lab|team|assignment|tutorial|lecture|quiz|test|class|session|draft|part|cohort|batch)s?"
_THE = rf"(?:the\s+(?=\d\d?(?:st|nd|rd|th)\b(?!\s+{_COUNTED}\b)))?"
_CLOCK = r"(?!\s*(?:h|hrs?|hours?)\b|\s*(?:-|–|—|\bto\b)\s*(?:[01]\d|2[0-3])[0-5]\d(?!\d))"
_YEAR = rf"(?:[,.]?[\s-]*(?P<year>(?:19|20)\d\d(?!\d){_CLOCK}|['’]\d\d(?!\d)))?"
_TO = r"\s*(?:-|–|—|\bto\b|&|\band\b)\s*"
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_SHORT = r"(?:Mon|Tues?|Wed|Thur?s?|Fri)\b\.?"
_WEEKDAY = r"\b(?:" + "|".join(_WEEKDAYS) + "|" + _SHORT + ")"
# Between a day and its month: space or a tight hyphen. In "Quiz 1 - March 12" the 1 is no day.
_GAP = r"(?:-|\s*)(?:of\s+)?"
_MORE = rf"{_DAY}(?!\s*(?:am\b|pm\b|%|marks?\b))"
# A word after which a number is more likely which one it is than a day of the month.
_NUMBERED = re.compile(r"\b(?:quiz|test|exam(?:ination)?|mid[- ]?term|assignment|homework|project|"
                       r"report|proposal|presentation|essay|lab|assessment|week|wk|tutorial|lecture|"
                       r"problem set|CA|part|milestone|chapter)\s*#?\s*$", re.IGNORECASE)


_OR = r"\s*,?\s*(?:\bor\b|/)\s*(?:the\s+)?"
_EITHER_BEFORE = re.compile(rf"{_DAY}{_OR}(?:{_WEEKDAY},?\s*)?$", re.IGNORECASE)
_EITHER_AFTER = re.compile(rf"{_OR}(?:{_WEEKDAY},?\s*)?{_MORE}", re.IGNORECASE)


def _compile(pattern):
    return re.compile(pattern, re.IGNORECASE)


# In order: a form claims its text, so a later one cannot read part of it again.
FORMS = [(kind, _compile(pattern)) for kind, pattern in (
    # Across two months: "30 March - 2 April", "March 30 - April 2".
    ("date", rf"(?P<day>{_DAY}){_GAP}(?P<month>{_MONTH}){_TO}(?:{_WEEKDAY},?\s*)?"
             rf"(?P<last>{_DAY}){_GAP}(?P<lastmonth>{_MONTH}){_YEAR}"),
    ("date", rf"(?P<month>{_MONTH})[\s-]*(?P<day>{_DAY}){_TO}(?:{_WEEKDAY},?\s*)?"
             rf"(?P<lastmonth>{_MONTH})[\s-]*(?P<last>{_DAY}){_YEAR}"),
    ("several", rf"(?P<day>{_DAY})"
                rf"(?:\s*,\s*{_DAY})+(?:\s*,?\s*(?:and\b|&)\s*{_DAY})?{_GAP}(?P<month>{_MONTH}){_YEAR}"),
    ("several", rf"(?P<month>{_MONTH})[\s-]*{_THE}(?P<day>{_DAY})"
                rf"(?:(?:\s*,\s*{_THE}{_MORE})+(?:\s*,?\s*(?:and\b|&)\s*{_THE}{_MORE})?"
                rf"|\s*,?\s*(?:and\b|&)\s*{_THE}{_MORE}(?!{_GAP}{_MONTH})){_YEAR}"),
    ("date", rf"(?P<day>{_DAY}){_TO}(?:{_WEEKDAY},?\s*)?(?P<last>{_DAY}){_GAP}(?P<month>{_MONTH}){_YEAR}"),
    ("date", rf"(?P<month>{_MONTH})[\s-]*{_THE}(?P<day>{_DAY})\s*[-–—]\s*{_THE}(?P<last>{_DAY}){_YEAR}"),
    ("date", rf"(?P<day>{_DAY}){_GAP}(?P<month>{_MONTH}){_YEAR}"),
    ("date", rf"(?P<month>{_MONTH})[\s-]*{_THE}(?P<day>{_DAY}){_YEAR}"),
    ("date", r"(?<![\d/.-])(?P<year>(?:19|20)\d\d)([-/])(?P<monthn>\d\d?)\2(?P<day>\d\d?)(?![\d/]|-\d)"),
    ("numeric", r"(?<![\d/.-])(?P<a>\d\d?)([/.-])(?P<b>\d\d?)\2(?P<year>(?:19|20)\d\d)(?![\d/]|\.\d)"),
    ("numeric", r"(?<![\d/.-])(?P<a>\d\d?)/(?P<b>\d\d?)/(?P<year>\d\d)(?![\d/])"),
    # Without a year, only after a word that announces a date: "3/4" alone is often a fraction.
    ("numeric", r"\b(?:on|by|due|date|before|until)\b\s*:?\s*(?P<when>(?P<a>\d\d?)/(?P<b>\d\d?))"
                r"(?![\d/]|\.\d|\s*marks?)"),
    # Two-digit year with dots or hyphens, and day/month alone: _plausible says when.
    ("numeric", r"(?<![\d/.-])(?P<a>\d\d?)(?P<sep>[.-])(?P<b>\d\d?)(?P=sep)(?P<year>\d\d)(?![\d/]|[.-]\d)"),
    ("numeric", r"(?<![\d/.-])(?P<a>\d\d?)/(?P<b>\d\d?)(?![\d/]|\.\d|\s*(?:marks?|of|points?|pts|%))"),
    ("month", rf"(?P<month>{_MONTH})[\s,]*(?P<year>(?:19|20)\d\d)(?!\d){_CLOCK}"),
    ("week", r"\b(?:weeks|wks)\.?\s*(?P<week>\d\d?)(?:\s*,\s*\d\d?(?![\d/:]))+"
             r"(?:\s*,?\s*(?:and\b|&)\s*(?P<lastweek>\d\d?))?(?![\d/:])"),
    ("week", r"\b(?:week|wk)s?\.?\s*(?P<week>\d\d?)(?!\d)"
             rf"(?:{_TO}(?:(?:week|wk)\.?\s*)?(?P<lastweek>\d\d?)(?![\d/:]|\s*(?:{_MONTH})))?"),
    ("relative", rf"\b(?:next|this|coming)\s+(?:week|lecture|class|lesson|tutorial|month|{_WEEKDAY})"
                 r"|\b(?:today|tonight|tomorrow)\b"
                 r"|\bin\s+(?:\d+|one|two|three|four)\s+(?:days?|weeks?)(?:['’]\s*time)?\b"
                 r"|\b(?:recess|reading|revision|exam)\s+week\b"
                 r"|\b(?:end|middle|start|beginning)\s+of\s+(?:the\s+)?(?:week|month|semester|term|trimester)\b"),
    ("relative", r"\b(?:" + "|".join(_WEEKDAYS) + r")s?\b"),
    ("relative", rf"\b(?:on|by|due|every|before|until)\s+{_SHORT}"),
)]

NOUNS = [(name, _compile(r"\b(?:" + pattern + r")(?![a-z_])(?:\s*#?\s*(?P<number>\d{1,2})(?![\w/]|[.:]\d))?"))
         for name, pattern in (
    ("midterm", r"mid[- ]?terms?(?:\s+(?:test|exam(?:ination)?))?"),
    ("final exam", r"final\s+(?:exam(?:ination)?|test|assessment)s?|finals"),
    ("quiz", r"quiz(?:zes)?"), ("test", r"tests?"), ("exam", r"exam(?:ination)?s?"),
    ("assignment", r"assignments?"), ("homework", r"homework"), ("project", r"projects?"),
    ("report", r"reports?"), ("proposal", r"proposals?"), ("presentation", r"presentations?"),
    ("essay", r"essays?"), ("code review", r"code reviews?"), ("peer review", r"peer reviews?"), ("lab", r"labs?"), ("problem set", r"problem sets?"),
    ("CA", r"continuous assessments?|(?-i:CA)(?=\s*#?\s*\d)"), ("assessment", r"assessments?"))]
CUE = _compile(r"\b(?:due|deadlines?|submit(?:s|ted|ting)?|submissions?|hand(?:ed)?[- ]?in|"
               r"clos(?:es|ing)|cut[- ]?off|regist(?:er|ration))\b")
OPENING = _compile(r"\b(?:releas\w+|opens?|opening|available|issued|brief(?:ing)?|starts?)\b")

NOT_REAL = "There is no such day in the calendar."
NO_YEAR = "No year is written."
ABOVE = "The event is named on the line above: check that they belong together."
BELOW = "The event is named on the line below: check that they belong together."
SEVERAL = "This line holds more than one date: check which is which."
TOGETHER = "Several days are written together: check each one."
NUMBERED = "The number before this date is read as which one it is, not as a first day: check."
CLOCK = "The year could be a clock time: check."
CALLED_OFF = "This line may say it is cancelled or moved: check."
CALLED_OFF_ELSEWHERE = "Another line says this may be cancelled or moved: check."
ZONED = "A time zone is written, so the day or time may differ where you are: check."
NOT_FIXED = "This line says the date is not fixed yet: check."
EITHER = "Another day is written beside this one: check which is meant."
MIDNIGHT = "A time of midnight can mean either end of the day: check."

# "No late submissions" says nothing about whether the deadline stands.
_CALLED_OFF = re.compile(
    r"\b(?:cancel\w*|postpon\w+|re-?schedul\w+|defer(?:red|s)?|moved|brought forward"
    r"|pushed (?:back|to)|(?:extended|changed) from|instead of|no longer(?! than\b)"
    r"|not (?:be )?(?:due|held|happening|on)|called off|scrapped|not going ahead"
    r"|(?:is|are)n['’]t (?:on|due|happening|being held)"
    r"|no (?!late\b)(?:\w+ ){1,3}?(?:(?:is|are|will be) )?due(?! to\b)"
    r"|there (?:is|will be) no|(?:won['’]t|will not) (?:be held|happen|take place|run)"
    r"|no (?!late\b)(?:\w+ )?(?:quiz(?:zes)?|tests?|exam(?:ination)?s?|mid[- ]?terms?|lectures?|class(?:es)?"
    r"|labs?|tutorials?|submissions?|deadlines?|assignments?|presentations?)"
    r"(?!\s+(?:(?:is|are|will be)\s+)?(?:needed|required|necessary)))\b", re.IGNORECASE)
_NOT_FIXED = re.compile(
    r"\b(?:TBC|TBD|TBA|tentative(?:ly)?|provisional(?:ly)?|to be (?:confirmed|announced|decided|advised)"
    r"|not (?:yet )?(?:confirmed|finali[sz]ed))\b", re.IGNORECASE)
# A rule about what would happen, not news that something is off.
_RULE = re.compile(
    r"\b(?:if|miss(?:ed|es|ing)?|cannot|can['’]t|make[- ]?ups?"
    r"|(?:will|can|may) not be (?:re-?scheduled|postponed|deferred|moved))\b", re.IGNORECASE)
_CLOCK_TIME = (r"(?:(?<![\d:.])(?:[01]?\d|2[0-3])[:.][0-5]\d(?:\s*(?:[ap]\.?m\b\.?|h(?:rs?|ours)?\b))?"
               r"|(?<![\d:.])(?:1[0-2]|0?[1-9])\s*[ap]\.?m\b\.?"
               r"|(?<!\d)(?:[01]\d|2[0-3])[0-5]\d\s*(?:h|hrs?|hours)\b)")
_ZONE = re.compile(
    r"\b(?:UTC|GMT|SGT|HKT|IST|BST|CET|CEST|EET|EEST|JST|KST|MYT|WIB|AEST|AEDT|ACST|ACDT|AWST"
    r"|NZST|NZDT|AKST|AKDT|HST|[ECMP][SD]T)\b|(?i:\bAoE\b|anywhere on earth|\btime ?zone\b)"
    r"|\b(?:Pacific|Eastern|Central|Mountain)(?: Standard| Daylight)? [Tt]ime\b"
    r"|\(\s*[+-](?:0\d|1[0-4]):?[0-5]\d\s*\)"
    rf"|(?i:{_CLOCK_TIME})\s*\(?\s*(?:\+(?:0\d|1[0-4]):?[0-5]\d|(?:(?:Pacific|Eastern|Central|Mountain)\b"
    r"(?!\s+(?i:hall|library|room|building|block|campus|theat|lab|auditorium|plaza|square|atrium|cent))"
    r"|(?:PT|ET|CT|MT|ICT|AST|ADT|PHT|NPT|BRT|SAST)\b)"
    r"|[A-Z][a-z]+ [Tt]ime\b)")
# Said once for a whole page: "All deadlines are AoE".
_ZONE_FOR_ALL = re.compile(r"(?i:\ball (?:times|deadlines|due dates)\b)[^\n]*")
_MIDNIGHT = re.compile(
    r"(?<![\d:.])(?:0?0:00(?!:?\d)|00\.00|24:00|(?:00|24)00\s*(?:h|hrs?|hours)\b|12(?:[:.]00)?\s*a\.?m\b)|\bmidnight\b",
    re.IGNORECASE)


def _month(text, year=None):
    """The month's number. "may" in lower case is the verb, unless a year follows it."""
    if text == "may" and not (year and year.isdigit()):
        return None
    return next(n for n, name in enumerate(MONTHS, 1) if name[:3].casefold() == text[:3].casefold())


def _day(text):
    return int(re.match(r"\d+", text)[0]) if text else None


def _real(year, month, day):
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return None


def _plausible(line, match):
    """Whether a d/m, or a d.m.yy, is likely a date here and not a score, fraction or version."""
    a, b = int(match["a"]), int(match["b"])
    before = line[:match.start()]
    if re.search(r"\b(?:scor\w+|marks?|grade[sd]?|version|section|chapter)\b\W*$", before, re.IGNORECASE):
        return False
    if (a, b) == (24, 7):
        return False
    announced = re.search(r"\b(?:on|by|due|date[sd]?|before|until|deadline|closes?|submit)\b\s*[:\-–—]?\s*$",
                          before, re.IGNORECASE)
    if announced:
        return True
    dotted = "sep" in match.groupdict()
    if dotted and not (len(match["a"]) == len(match["b"]) == 2):
        return False
    alone = not line[:match.start()].strip(" |-*•:()") and not line[match.end():].strip(" |.()")
    if alone:
        return max(a, b) > 12
    if not event(line)[0]:
        return False
    # Set off like a field ("Quiz 1 | 25/3"), or too large to be a fraction.
    return dotted or max(a, b) > 12 or bool(re.search(r"[|:(–—]\s*$|\s-\s*$", before))


def _read(kind, match):
    """What a matched form says, or None if it is not a date after all."""
    groups = match.groupdict()
    found = {"kind": kind, "start": None, "end": None, "parts": None, "flags": [], "order": (13, 0)}
    if kind == "relative":
        found["flags"] = ["Relative: the calendar date is not written here."]
    elif kind == "several":
        month = _month(groups["month"])
        if not month:
            return None
        found.update(kind="date", order=(month, _day(groups["day"])))
        found["flags"] = [TOGETHER]
    elif kind == "week":
        first, last = int(groups["week"]), int(groups.get("lastweek") or groups["week"])
        found.update(parts=("week", (first, last)), order=(14, first))
        found["flags"] = ["A week number: the calendar date is not written here."]
    elif kind == "month":
        month = _month(groups["month"])
        if not month:
            return None
        found.update(order=(month, 32))
        found["flags"] = ["No day is written."]
    elif kind == "numeric":
        a, b, year = int(groups["a"]), int(groups["b"]), groups.get("year")
        if not (1 <= a <= 31 and 1 <= b <= 31 and min(a, b) <= 12):
            return None
        day, month = (a, b) if a > 12 else (b, a) if b > 12 else (None, None)
        if a == b:
            day = month = a
        if not month:
            found["flags"].append("It is not clear which number is the day and which the month.")
        if not year:
            found["flags"].append(NO_YEAR)
        elif len(year) == 2:
            found["flags"].append("The year has only two digits.")
        if month:
            found["order"] = (month, day)
        if month and year and len(year) == 4:
            _complete(found, int(year), month, day, day)
    else:
        month = int(groups["monthn"]) if groups.get("monthn") else _month(groups["month"], groups.get("year"))
        lastmonth = _month(groups["lastmonth"]) if groups.get("lastmonth") else month
        if not month or not lastmonth:
            return None
        day, year = _day(groups["day"]), groups.get("year")
        last = _day(groups.get("last")) or day
        found["order"] = (month, day)
        # "10 and 17 March" is two days, not the week between them.
        if "last" in groups and re.search(r"&|\band\b", match.string[match.end("day"):match.start("last")],
                                          re.IGNORECASE):
            found["flags"] = [TOGETHER]
        elif year and year in ("1900", "1915", "1930", "1945", "2000", "2059", "2100"):
            found["flags"] = [CLOCK]
        elif not year or not year.isdigit():
            found["flags"] = [NO_YEAR if not year else "The year has only two digits."]
            found["parts"] = ("date", (None, month, day, last))
            if not (_real(2000, month, day) and _real(2000, lastmonth, last)):  # 2000: a leap year
                found["flags"].append(NOT_REAL)
        else:
            _complete(found, int(year), month, day, last, lastmonth)
    return found


def _complete(found, year, month, day, last, lastmonth=None):
    """A date written in full: the only kind that can be said to be past or to come."""
    lastmonth = lastmonth or month
    # "28 December - 3 January 2027" writes the year of its end.
    start = _real(year - (lastmonth < month), month, day)
    end = _real(year, lastmonth, last)
    if lastmonth == month:
        found["parts"] = ("date", (year, month, day, last))
    else:
        found["parts"] = ("range", (year, month, day, lastmonth, last))
    if start and end and start <= end:
        found.update(start=start, end=end)
    else:
        found["flags"].append(NOT_REAL)


def dates_in(line):
    """The dates written in one line, in the order they stand, as {"written", "span", "kind",
    "start", "end", "parts", "order", "flags"}. start and end are set only for a full date."""
    found = []
    for kind, pattern in FORMS:
        position = 0
        while match := pattern.search(line, position):
            position = match.end()
            span = match.span("when") if "when" in match.groupdict() else match.span()
            if any(span[0] < b and a < span[1] for a, b in (d["span"] for d in found)):
                continue
            groups = match.groupdict()
            # "Quiz 2 – 12 March", "Quiz 1 March 12": read again from after that number.
            # "Exam 10, 11 and 12 March" is three days: only "Quiz 1, 12 March" starts with a number.
            numbers = (re.findall(r"\d+", line[span[0]:match.start("month")])
                       if kind == "several" and groups.get("day") else [])
            if (kind in ("date", "several") and groups.get("day") and match.start("day") == span[0]
                    and _NUMBERED.search(line[:span[0]]) and len(numbers) < 3
                    and (groups.get("last") or kind == "several"
                         or re.match(rf"\s*{_DAY}", line[match.end("month"):]))):
                position = match.end("day")
                continue
            if "a" in groups and ("sep" in groups or "year" not in groups and "when" not in groups) \
                    and not _plausible(line, match):
                continue
            read = _read(kind, match)
            # "Exam 10, 11 March" could be exam 10, or two days.
            before = re.search(r"(?<!\d)(\d\d?)\s*,\s*$", line[:span[0]])
            if read and before and _NUMBERED.search(line[:before.start()]):
                first = re.match(r"\d+", line[span[0]:])
                if first and int(first[0]) == int(before[1]) + 1:
                    read["flags"].append(NUMBERED)
            if read:
                found.append(dict(read, span=span, written=line[span[0]:span[1]].strip(" .,")))
    found.sort(key=lambda d: d["span"])
    for date in found:  # "Quiz 2 – 12 March" could also be read as 2 to 12 March
        before = line[:date["span"][0]]
        joined = re.search(r"\s*\d\d?\s*(?:[-–—&]|\band)\s*$", before)
        if joined and date["written"][:1].isdigit() and _NUMBERED.search(before[:joined.start()]):
            date["flags"].append(NUMBERED)
    for i, date in enumerate(found):  # a weekday written with a date belongs to it
        if date["kind"] not in ("date", "numeric"):
            continue
        a, b = date["span"]
        before = re.search(rf"({_WEEKDAY}),?\s*\(?(?:the\s+)?$", line[:a], re.IGNORECASE)
        after = re.match(rf"\s*[,(]\s*({_WEEKDAY})", line[b:], re.IGNORECASE)
        named = before or after
        if not named:
            continue
        span = (before.start(), b) if before else (a, b + after.end())
        date.update(span=span, written=line[span[0]:span[1]].strip(" .,("))
        if date["written"].count("(") > date["written"].count(")"):
            date["written"] += ")"
        start = date["start"]
        if start and start == date["end"] and _WEEKDAYS[start.weekday()][:3].casefold() != named[1][:3].casefold():
            date["flags"].append(f"The weekday does not fit: that date is a {_WEEKDAYS[start.weekday()]}.")
    for date in found:  # "10 or 17 March", "March 10 / 17": only one of the two was read
        a, b = date["span"]
        if date["kind"] == "date" and (_EITHER_BEFORE.search(line[:a]) or _EITHER_AFTER.match(line[b:])):
            date["flags"].append(EITHER)
    spans = [d["span"] for d in found if d["kind"] != "relative"]
    return [d for d in found  # "Friday, 12 March" is one date, not two
            if d["kind"] != "relative" or not any(d["span"][0] < b and a < d["span"][1] for a, b in spans)]


def _blanked(line, dates):
    """The line without its dates, so that "Quiz 12 March" is not read as quiz number 12."""
    for date in dates:
        a, b = date["span"]
        line = line[:a] + " " * (b - a) + line[b:]
    return line


def event(text):
    """(whether the text speaks of something to do or sit, its name or None). The name, such
    as "quiz 2", is what dates written in different places are compared under."""
    nouns = {}
    for name, pattern in NOUNS:
        for match in pattern.finditer(text):
            nouns.setdefault(name, set()).add(match["number"])
            text = text[:match.start()] + " " * len(match[0]) + text[match.end():]
    cue = bool(CUE.search(text))
    if not nouns:
        return cue, None
    numbered = [(name, n) for name, numbers in nouns.items() for n in numbers if n]
    if len(numbered) > 1:
        return True, None  # two things in one line: which date is whose is not known
    if numbered:
        name = f"{numbered[0][0]} {int(numbered[0][1])}"
    else:
        name = " ".join(n for n in nouns if n != "assessment" or len(nouns) == 1)
    return True, f"{name} (opens)" if OPENING.search(text) else name


def _kinds(text):
    """The sorts of event a line names, whatever their numbers."""
    return {name for name, pattern in NOUNS if pattern.search(text)}


def _differ(one, other):
    """Whether two dates of the same form cannot both be right. A year left out matches any."""
    if not one or not other or one[0] != other[0]:
        return False
    return any(a is not None and b is not None and a != b for a, b in zip(one[1], other[1]))


def _below(lines, date_line):
    """(a line just below that names what the weekday of this date line is for, its name), or
    (None, None): "Tuesday, 3 March midnight." then "Hand in the report on Tuesday." The
    weekday must be said again, or any event that followed would be taken."""
    days = [day for day in _WEEKDAYS if re.search(rf"\b{day}\b", date_line, re.I)]
    for line in lines:
        if len(re.findall(r"[^\W\d_]+", line)) < 3:
            continue  # blank, or "Okay."
        about, name = event(line)
        if (about and name and not line.startswith(MARKERS)
                and not any(d["kind"] in ("date", "numeric") for d in dates_in(line))
                and any(re.search(rf"\b{day}\b", line, re.I) for day in days)):
            return line.rstrip(), name
        break  # only the next line that says something
    return None, None


def from_passage(passage):
    """The dates in one passage: with an event, or else (full day and month only) as "other"."""
    above = None  # the line naming an event, with no date, that the lines below may fall under
    used = False  # whether a date has been listed under it already
    zoned = None  # whether the page gives a time zone for all its times
    lines = passage["text"].split("\n")
    for offset, line in enumerate(lines):
        line = line.rstrip()
        if not line.strip():
            continue
        if line.startswith(MARKERS):
            above = None
            continue
        dates = dates_in(line)
        if dates and zoned is None:
            zoned = any(_ZONE.search(m[0]) for m in _ZONE_FOR_ALL.finditer(passage["text"]))
        blank = _blanked(line, dates)
        about, name = event(blank)
        borrowed = later = False
        if dates and not about and above:
            about, name = event(above)
            borrowed, later = not used, used
            used = True
        below = None
        if len(dates) == 1 and not name:
            below, found = _below(lines[offset + 1:], line)
            if below:
                about, name = True, found
        for date in dates:
            # A week number or "Friday" with nothing to do then is only the course's calendar.
            if not about and date["kind"] not in ("date", "numeric"):
                continue
            flags = list(date["flags"])
            if borrowed:
                flags.append(ABOVE)
            if later:
                flags.append(f"Listed under \u201c{above.strip()}\u201d: check that it belongs there.")
            if len(dates) > 1:
                flags.append(SEVERAL)
            quote = f"{above}\n{line}" if borrowed else line
            if below:
                flags.append(BELOW)
                quote = f"{quote}\n{below}"
            if _CALLED_OFF.search(quote):
                flags.append(CALLED_OFF)
            if _NOT_FIXED.search(quote):
                flags.append(NOT_FIXED)
            if zoned or _ZONE.search(quote):
                flags.append(ZONED)
            if _MIDNIGHT.search(quote):
                flags.append(MIDNIGHT)
            yield dict(date, quote=quote, flags=flags,
                       kind_of_line=find.kind_at(passage, _offset(passage, offset)),
                       item=name if len(dates) == 1 and not later else None, other=not about)
        if not (dates and (borrowed or later)):
            above, used = line if about and not dates else None, False


def _offset(passage, number):
    return sum(len(line) + 1 for line in passage["text"].split("\n")[:number])


# Software testing, as a lecture talks of it, is not a test anyone sits.
_SOFTWARE = re.compile(r"\b(?:(?:unit|integration|regression|django)\s+tests?(?!\s*#?\s*\d)"
                       r"|tests?\s+(?:cases?|suites?|features?|orders?|results?|runner))\b", re.IGNORECASE)


def _events(line):
    """(kind, number or None) for each event a line names. A list of numbers is no one number."""
    line = _SOFTWARE.sub(" ", line)
    listed = re.search(r"\d\s*(?:,|&|\band\b|\bor\b)\s*\d", line)
    return {(name, None if listed or not m["number"] else int(m["number"]))
            for name, pattern in NOUNS for m in pattern.finditer(line)}


def _undated_news(passage):
    """The events that a line with no date of its own says are cancelled or moved."""
    found = set()
    for line in passage["text"].split("\n"):
        if _CALLED_OFF.search(line) and not _RULE.search(line) \
                and not any(d["kind"] in ("date", "numeric") for d in dates_in(line)):
            found |= _events(line)
    return found


def _named_in(item, news):
    """Whether the line of a listed date names an event that one of these may be."""
    wider = {"final exam": {"exam", "test"}, "midterm": {"exam", "test"}}
    return any((kind == other or other in wider.get(kind, ())) and (number is None or n is None or number == n)
               for kind, number in _events(item["quote"]) for other, n in news)


def collect(added, subject_of, today=None):
    """The reply to GET /api/dates. added: search.notes(), or the part of it in one subject.
    subject_of: {file name: subject id}; files with none are compared with one another."""
    today = today or datetime.date.today()
    items, seen, hard, news = [], set(), [], {}
    for name in sorted(added, key=str.casefold):
        folder, passages = added[name]
        flagged = find.hard_pages(folder, passages)
        heard = transcript.is_transcript(name)
        if flagged and not heard:
            hard.append({"source": name, "pages": sorted(flagged)})
        for passage in passages:
            news.setdefault(subject_of.get(name), set()).update(_undated_news(passage))
            for date in from_passage(passage):
                key = (name, passage["page"], date["quote"], date["span"])
                if key in seen:
                    continue
                seen.add(key)
                flags = date["flags"]
                if heard:
                    flags.append("From a machine transcript, which can mishear numbers: listen to check.")
                elif date["kind_of_line"] in ("picture", "table"):
                    flags.append("Read from a picture or table: check on the page that the date "
                                 "belongs to this line.")
                elif passage["page"] in flagged:
                    flags.append("Hard-to-read page: check the original.")
                when = "check" if not date["start"] else "past" if date["end"] < today else "upcoming"
                items.append({
                    "source": name, "page": passage["page"], "needs_check": passage["needs_check"],
                    "start": passage.get("start"), "quote": date["quote"], "written": date["written"],
                    "when": when, "flags": flags,
                    "days": date["start"] and [date["start"].isoformat(), date["end"].isoformat()], "item": date["item"], "other": date["other"],
                    "parts": date["parts"], "subject": subject_of.get(name), "conflicts": [],
                    "sort": date["start"].toordinal() if date["start"] else None,
                    "order": date["order"]})
    # "No quiz on 12 March" also puts in doubt the quiz listed for that day elsewhere.
    called_off = [i for i in items if CALLED_OFF in i["flags"]]
    for item in items:
        if CALLED_OFF not in item["flags"] and (_named_in(item, news.get(item["subject"], ())) or any(
                i["subject"] == item["subject"] and i["order"] == item["order"]
                and _kinds(i["quote"]) & _kinds(item["quote"]) for i in called_off)):
            item["flags"].append(CALLED_OFF_ELSEWHERE)
    named = {}
    for item in items:
        if item["item"]:
            named.setdefault((item["subject"], item["item"]), []).append(item)
    for group in named.values():
        for item in group:
            listed = set()
            for other in group:
                if _differ(item["parts"], other["parts"]) and other["written"] not in listed:
                    listed.add(other["written"])
                    item["conflicts"].append({k: other[k] for k in ("written", "source", "page")})
    # To come: soonest first. Past: latest first. The rest: by month and day as written.
    rank = {"upcoming": 0, "check": 1, "past": 2}
    items.sort(key=lambda i: (i["other"], rank[i["when"]], -i["sort"] if i["when"] == "past"
                              else i["sort"] or 0, i["order"], i["source"].casefold(), i["page"]))
    for item in items:
        del item["parts"], item["sort"], item["order"]
    return {"items": items, "files": len(added), "hard": hard}
