"""Revision plan: what to study each day, from the test dates written in the notes, the topics
with missed flashcards and the days the saved flashcards are due.

No model is used and nothing is guessed. Only a date that the Important dates list shows with
nothing to check, on a line naming only a quiz, test or exam and not worded as merely about one,
sets a time to revise by; the rest are listed as unsure. Which topics a test covers is not known, so every weak topic of its subject
is placed before it.
"""
import datetime
import re

import dates
import ics

HORIZON = 14  # days laid out, today included
NO_TEST = 7  # days that topics with no sure test date are spread over
TESTS = {"midterm", "final exam", "quiz", "test", "exam", "assessment", "CA"}
# "Exam registration closes 3 March" is not the day of the exam.
_SIGN_UP = re.compile(r"\b(?:regist(?:er|ers|ration)|sign(?:ing)?[- ]?up|enrol\w*)\b", re.IGNORECASE)
_SHOWN = ("source", "page", "start", "quote", "written", "needs_check", "flags", "conflicts",
          "days", "subject")
# Words of a line that is about a test without giving its day: "Consultation for the final exam".
# A fixed list, so another wording can still slip through.
_ABOUT = re.compile(
    r"\b(?:revision|revise|review(?:s|ed|ing)?|recap|consultations?|office hours?|help session|"
    r"q ?& ?a|briefing|tips|prep(?:are|aring|aration)?|study for|practi[cs]e|mock|sample|"
    r"past[- ](?:years?|papers?)|make[- ]?up|supplementary|re[- ]?sit|solutions?|answers?|results?|"
    r"(?:quiz|test|exam|mid[- ]?term|final)s?(?: \d+)? (?:marks|grades|scores|questions?)|"
    r"(?:marks|grades|scores) (?:will|are|for|released|out|posted|published|returned)|"
    r"questions? (?:about|on|for)|releas(?:e|ed|es)|upload(?:s|ed)?|post(?:s|ed)|publish(?:es|ed)?|"
    r"announc(?:es|ed|ement)|return(?:s|ed)|collect(?:ion)?|timetable|seating|appeals?|clash(?:es)?|"
    r"withdraw(?:al)?|updated|was (?:written|sat|held)|up (?:to|until)|(?:we|you|they|to) test)\b",
    re.IGNORECASE)
_OPEN_BOOK = re.compile(r"\bopen[- ](?:book|note)s?\b", re.IGNORECASE)
_NOT_ALONE = "This line names a test and something else: check which the date is for."
_ONLY_ABOUT = "This line may only be about a test, not give its day: check."


def line_of(item):
    """What the line of a date is to the plan: "test", its day; "mixed", a test and something
    else to hand in; "about", words that only mention one; None, no test."""
    kinds = {kind for kind, _ in dates._events(item["quote"])}
    # A "lab test" or "lab quiz" is a test; a lab on its own is not.
    opens = (item["item"] or "").endswith("(opens)") \
        and dates.OPENING.search(_OPEN_BOOK.sub(" ", item["quote"]))  # an open-book exam is a test
    if not kinds & TESTS or opens or _SIGN_UP.search(item["quote"]):
        return None
    if kinds - TESTS - {"lab"}:
        return "mixed"
    return "about" if _ABOUT.search(item["quote"]) else "test"


def weak_topics(tree):
    """The topics holding missed cards, from the mind map's tree, as {"source", "name", "pages",
    "missed", "transcript"}. Pages with missed cards come first in "pages"."""
    found = []
    for branch in tree:
        missed = branch.get("missed_pages", {})
        covered = set()

        def add(name, pages):
            held = sum(missed.get(page, 0) for page in pages)
            if held:
                covered.update(pages)
                found.append({"source": branch["source"], "name": name, "missed": held,
                              "pages": sorted(pages, key=lambda p: (p not in missed, p)),
                              "transcript": branch["transcript"]})

        for section in branch["sections"]:
            for topic in section["topics"]:
                add(topic["name"], topic["pages"])
            # Pages of the section that are under no topic, such as the one it opens from.
            add(section["name"], [p for p in section.get("pages", ())
                                  if p in missed and p not in covered])
        for topic in branch["topics"]:
            add(topic["name"], topic["pages"])
        word = "Part" if branch["transcript"] else "Page"
        for page in sorted(missed):
            if page not in covered:
                add(f"{word} {page}", [page])
    return found


def _ahead(today, day):
    return (datetime.date.fromisoformat(day) - today).days


def _window(today, test, now):
    """How many days, from today, there are to revise: those before the next test. With none
    after today, those left of dates running now, such as an exam week."""
    if test:
        days = _ahead(today, test["days"][0])
    elif now:
        days = _ahead(today, now["days"][1])
    else:
        return NO_TEST
    return min(max(days, 1), HORIZON)


def build(today, items, tree, due, later, subject_of, subject_names):
    """items: dates.collect(...)["items"]. tree: mindmap.build(...). due and later:
    practice.listed(...). subject_of: {file: subject id}; subject_names: {id: name}."""
    days = {}

    def day(offset):
        return days.setdefault(offset, {"date": (today + datetime.timedelta(offset)).isoformat(),
                                        "tests": [], "dates": [], "cards": 0, "topics": []})

    day(0)["cards"] = len(due)
    for card in later:
        if card["days"] < HORIZON:
            day(card["days"])["cards"] += 1

    # tests: the next one after today. now: one today, or dates that have begun. maybe: the next
    # day that may be a test, on a line that also names something else.
    tests, now, maybe, unsure, unsure_other, seen = {}, {}, {}, [], 0, set()
    for item in items:
        if item["other"] or item["when"] == "past":
            continue
        line = line_of(item)
        sure = bool(item["days"]) and not item["flags"] and not item["conflicts"]
        if line and not (sure and line == "test"):
            why = {"mixed": [_NOT_ALONE], "about": [_ONLY_ABOUT]}.get(line, [])
            unsure.append(dict({key: item[key] for key in _SHOWN}, flags=item["flags"] + why))
        if not sure:
            if not line:
                unsure_other += 1
            continue
        if line == "about":
            continue
        same = ics._same(item)  # the same line or item written in two places
        if same in seen:
            continue
        seen.add(same)
        ahead = _ahead(today, item["days"][0])
        offset = max(ahead, 0)
        shown = {key: item[key] for key in _SHOWN}
        if line == "test":  # items come soonest first
            (tests if ahead > 0 else now).setdefault(item["subject"], shown)
        elif line == "mixed" and ahead > 0 and not dates.CUE.search(item["quote"]):
            maybe.setdefault(item["subject"], shown)
        if offset < HORIZON:  # a mixed line may hold a deadline, so it stays on its day
            day(offset)["tests" if line == "test" else "dates"].append(shown)

    by_subject = {}
    for topic in sorted(weak_topics(tree), key=lambda t: (-t["missed"], t["source"].casefold(),
                                                         t["pages"][0])):
        by_subject.setdefault(subject_of.get(topic["source"]), []).append(topic)
    for subject, topics in by_subject.items():
        test = tests.get(subject)
        window = _window(today, test, now.get(subject))
        if subject in maybe:  # nothing is placed after a day that may be the test
            window = min(window, _ahead(today, maybe[subject]["days"][0]))
        for i, topic in enumerate(topics):  # once each, spread out, the most missed first
            day(i if len(topics) <= window else i % window)["topics"].append(dict(topic, again=False))
        if test and 1 < _ahead(today, test["days"][0]) <= HORIZON:
            eve = day(window - 1)  # the day before the test goes over them all
            there = [(t["source"], t["name"], t["pages"]) for t in eve["topics"]]
            eve["topics"] += [dict(t, again=True) for t in topics
                              if (t["source"], t["name"], t["pages"]) not in there]

    # One line for each subject with something to revise or a test to come.
    def order(subject):
        first = now.get(subject) or tests.get(subject)
        return (not first, first["days"] if first else [], subject_names.get(subject) or "")

    subjects = []
    for subject in sorted(set(tests) | set(now) | set(by_subject), key=order):
        test, capped = tests.get(subject), maybe.get(subject)
        if capped and test and test["days"][0] <= capped["days"][0]:
            capped = None
        subjects.append({"name": subject_names.get(subject), "test": test, "now": now.get(subject),
                         "maybe": capped, "topics": len(by_subject.get(subject, ()))})
    return {"today": today.isoformat(), "days": [days[offset] for offset in sorted(days)],
            "subjects": subjects, "unsure": unsure, "unsure_other": unsure_other,
            "later_days": HORIZON}
