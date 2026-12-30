"""Mind map: each ticked file, its sections and its page titles, as the file itself names them.

No model is used and nothing is reworded, so the map cannot name a topic the notes lack. A page
with no title of its own is listed by number. Captions have no headings.
"""
import re

import transcript
from sections import section_of

# What a slide adds to a title it carries over: "Scrum (cont'd)", "Scrum (2/3)", "Scrum - continued".
# A number alone, "Exercise (2)", is kept: it may be a different thing, not more of the same.
CARRIED = re.compile(r"\s*(?:\(\s*cont(?:['\u2019]?d|inued|\.)?\s*\)"
                     r"|(?<=\s)\(\s*\d{1,2}\s*(?:/|of)\s*\d{1,2}\s*\)"
                     r"|[-\u2013\u2014:,]?\s*\b(?:cont['\u2019]d|contd|cont\.)"
                     r"|\s*[-\u2013\u2014:,]\s*continued)\s*$", re.I)


def topic(title):
    """A page title as a topic of the map, or None where it names nothing."""
    words = " ".join((title or "").split())
    name = CARRIED.sub("", words).strip() or words
    return name if any(c.isalpha() for c in name) else None


def _key(name):
    return name.casefold().rstrip(" .:")


def _topics(pages, titles, heading=None):
    """(the topics of these pages in order, one for each title; the pages with no topic). The
    first page, where it is titled as its section is, is left to the section's own node, which
    opens it. heading: the section's name."""
    found, untitled = {}, []
    for page in pages:
        name = topic(titles[page])
        if name is None:
            untitled.append(page)
        elif heading is None or page != pages[0] or _key(name) != _key(heading):
            found.setdefault(_key(name), {"name": name, "pages": []})["pages"].append(page)
    return list(found.values()), untitled


def build(passages, files):
    """One branch for each file of the passages. files is scope.catalog()."""
    titles = {}  # {file: {page: title}}
    for passage in passages:
        pages = titles.setdefault(passage["source"], {})
        pages[passage["page"]] = pages.get(passage["page"]) or passage.get("title")
    made = []
    for source, held in titles.items():
        branch = {"source": source, "transcript": transcript.is_transcript(source),
                  "sections": [], "topics": [], "untitled": []}
        made.append(branch)
        if branch["transcript"]:
            continue
        found = files[source]["sections"]
        placed = {}  # pages by section id, in page order; None: in no section
        for page in sorted(held):
            placed.setdefault(section_of(found, page), []).append(page)
        for section in found["sections"]:
            pages = placed.get(section["id"])
            if not pages:
                continue
            topics, untitled = _topics(pages, held, section["name"])
            branch["sections"].append({"name": section["name"], "page": pages[0],
                                       "topics": topics, "untitled": untitled})
        branch["topics"], branch["untitled"] = _topics(placed.get(None, []), held)
    return made
