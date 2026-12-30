"""Revision plan: what to study each day, from the test dates written in the notes, the topics
with missed flashcards and the days the saved flashcards are due.

No model is used and nothing is guessed. Only a date that the Important dates list shows with
nothing to check, on a line naming only a quiz, test or exam, sets a time to revise by; the rest
are listed as unsure. Which topics a test covers is not known, so every weak topic of its subject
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


def names_a_test(item):
    """Whether the line of a date names a test and nothing else to hand in, such as a report."""
    kinds = {kind for kind, _ in dates._events(item["quote"])}
    # A "lab test" or "lab quiz" is a test; a lab on its own is not.
    return bool(kinds & TESTS) and not kinds - TESTS - {"lab"} \
        and not (item["item"] or "").endswith("(opens)") and not _SIGN_UP.search(item["quote"])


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


def _window(today, test):
    """How many days, from today, there are to revise for a test: those before its day."""
    if not test:
        return NO_TEST
    days = (datetime.date.fromisoformat(test["days"][0]) - today).days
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

    tests, unsure, unsure_other, seen = {}, [], 0, set()
    for item in items:
        if item["other"] or item["when"] == "past":
            continue
        test = names_a_test(item)
        if not item["days"] or item["flags"] or item["conflicts"]:
            if test:
                unsure.append({key: item[key] for key in _SHOWN})
            else:
                unsure_other += 1
            continue
        same = ics._same(item)  # the same line or item written in two places
        if same in seen:
            continue
        seen.add(same)
        offset = max((datetime.date.fromisoformat(item["days"][0]) - today).days, 0)
        shown = {key: item[key] for key in _SHOWN}
        if test:  # items come soonest first
            tests.setdefault(item["subject"], shown)
        if offset < HORIZON:
            day(offset)["tests" if test else "dates"].append(shown)

    by_subject = {}
    for topic in sorted(weak_topics(tree), key=lambda t: (-t["missed"], t["source"].casefold(),
                                                         t["pages"][0])):
        by_subject.setdefault(subject_of.get(topic["source"]), []).append(topic)
    for subject, topics in by_subject.items():
        test = tests.get(subject)
        window = _window(today, test)
        for i, topic in enumerate(topics):  # once each, spread out, the most missed first
            day(i if len(topics) <= window else i % window)["topics"].append(dict(topic, again=False))
        if test and 1 < (datetime.date.fromisoformat(test["days"][0]) - today).days <= HORIZON:
            eve = day(window - 1)  # the day before the test goes over them all
            there = [(t["source"], t["name"], t["pages"]) for t in eve["topics"]]
            eve["topics"] += [dict(t, again=True) for t in topics
                              if (t["source"], t["name"], t["pages"]) not in there]

    # One line for each subject with something to revise or a test to come.
    subjects = [{"name": subject_names.get(subject), "test": tests.get(subject),
                 "topics": len(by_subject.get(subject, ()))}
                for subject in sorted(set(tests) | set(by_subject),
                                      key=lambda s: (s not in tests, tests.get(s, {}).get("days", []),
                                                     subject_names.get(s) or ""))]
    return {"today": today.isoformat(), "days": [days[offset] for offset in sorted(days)],
            "subjects": subjects, "unsure": unsure, "unsure_other": unsure_other,
            "later_days": HORIZON}
