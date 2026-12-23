"""Find in notes: list the passages that hold the typed words. No model is used.

Words are runs of letters and digits, compared without regard to case. Words in quotes must
appear together in that order, also across a line break. Chinese, Japanese and Korean text has
no spaces to go by, so a run of those characters is found anywhere in the text. Punctuation
typed inside a word or between words must be in the text too, so "3.5" does not find "3, 5",
and so must a symbol such as those of "C++" or ".NET". A word split by a hyphen at the end of
a line is also found whole, which means "wellknown" finds "well-" / "known". Passages that
match only through another English ending ("plural" for "plurals") are listed apart.

A scope (scope.Scope) limits what is searched by file, page range, section and kind.

Usage: python find.py "your words"
"""
import json
import re
import sys
import threading
import unicodedata
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sections  # noqa: E402
from scope import MARKERS, Scope, catalog, kind_warnings  # noqa: E402
import transcript  # noqa: E402

DATA = Path(__file__).parent / "data"
LIMIT = 50  # most results returned from each list at once
SNIPPET = 320  # about how much of a passage is shown with a result
HARD_WARNING = ("Some pages searched are hard to read (pictures or tables). A word not found "
                "is not proof that it is not there: check the original pages.")

CJK = ("\u1100-\u11ff\u3005\u3040-\u30ff\u3130-\u318f\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af"
       "\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff")
CJK_CHAR = re.compile(f"[{CJK}]")
ASCII_WORD = re.compile(r"[0-9A-Za-z]+")
VOICED = "\uff9e\uff9f"  # half-width marks that belong to the character before them
PLAIN = str.maketrans({**dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2212", "-"),
                       "\u2018": "'", "\u2019": "'"})
# A symbol in front of or behind a word that makes it another word.
PREFIX = re.compile(r"(?:(?<![.\w])\.|[#$]+)$")
# "++" and "#" still count in front of a version number, as in "C++11" and "C#7".
SUFFIX = re.compile(r"(?:\+\+|#)(?=\d)|[+#%]+(?![^\W_])")
# What lies between the two halves of a word hyphenated at the end of a line.
BROKEN = re.compile("\u00ad\\s*|[-\u2010\u2011][ \t]*\r?\n\\s*")


def pieces(text):
    """(start, end) of each word in the text; each CJK character is a word of its own."""
    if text.isascii():
        yield from (match.span() for match in ASCII_WORD.finditer(text))
        return
    start = None
    for i, char in enumerate(text):
        group = unicodedata.category(char)[0]
        if start is not None and (group == "M" or char in VOICED):
            continue
        cjk = group in "LN" and CJK_CHAR.match(char)
        if start is not None and (cjk or group not in "LN" or CJK_CHAR.match(text[start])):
            yield start, i
            start = None
        if start is None and group in "LN":
            start = i
    if start is not None:
        yield start, len(text)


def tokens(text):
    """(word, start, end, joined) for each word. joined: nothing but perhaps a line break
    lies between it and the word before, which CJK matching needs."""
    found, last = [], None
    for start, end in pieces(text):
        between = None if last is None else text[last:start]
        joined = between == "" or between is not None and "\n" in between and not between.strip()
        # Normalising can turn one character into several words, such as a fraction sign.
        word = unicodedata.normalize("NFKC", text[start:end]).casefold()
        parts = [word] if word.isalnum() else [word[a:b] for a, b in pieces(word)] or [word]
        for part in parts:
            found.append((part, start, end, joined))
            joined = False
        last = end
    return found


def stems(word):
    """The words this one may be an English ending of, itself included."""
    found = {word}
    if not (word.isascii() and word.isalpha()):
        return found
    if word.endswith("ies") and len(word) > 4:
        found.add(word[:-3] + "y")
    if word.endswith("es") and len(word) > 4:
        found.add(word[:-2])
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        found.add(word[:-1])
    if word.endswith("ly") and len(word) > 4:
        found.add(word[:-2])
    for ending in ("ed", "ing"):
        base = word[:-len(ending)]
        # A base without a vowel is not a word, or "thing" would be an ending of "the".
        if word.endswith(ending) and len(base) >= 2 and re.search("[aeiouy]", base):
            found.add(base + "e")  # "caching" is "cache"
            if len(base) >= 3:
                found.add(base)
                if base[-1] == base[-2] and base[-1] not in "aeiou":
                    found.add(base[:-1])  # "stopped" is "stop"
    return found


def plain(text):
    """Punctuation ready to compare: one kind of dash and apostrophe, single spaces."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).translate(PLAIN))


def affix(pattern, text, at):
    found = pattern.match(text, at) if pattern is SUFFIX else pattern.search(text[max(0, at - 3):at])
    return found[0] if found else ""


def parse(query):
    """The different terms of a query as (words, quoted, marks). Every term must be found. A
    typed word such as "3.5" or "user-story" is several words that must stand together. marks
    is (symbol in front, what was typed between the words, symbol behind)."""
    terms = []
    for i, part in enumerate(re.split('["\u201c\u201d]', query)):
        quoted = i % 2 == 1
        for chunk in [part] if quoted else part.split():
            runs = []
            for word, start, end, _ in tokens(chunk):
                # "FIFO队列" typed without a space is two terms, not one phrase.
                if not runs or not quoted and bool(CJK_CHAR.match(word)) != bool(CJK_CHAR.match(runs[-1][-1][0])):
                    runs.append([])
                runs[-1].append((word, start, end))
            for run in runs:
                marks = (affix(PREFIX, chunk, run[0][1]),
                         tuple(plain(chunk[a[2]:b[1]]) for a, b in zip(run, run[1:])),
                         affix(SUFFIX, chunk, run[-1][2]))
                terms.append((tuple(word for word, _, _ in run), quoted, marks))
    return list(dict.fromkeys(terms))  # a word typed twice is looked for once


def same(word, typed, endings):
    return word == typed or endings and not stems(word).isdisjoint(stems(typed))


def broken(text, words, k):
    """Whether words k and k + 1 are the halves of one word hyphenated at the end of a line."""
    if k + 1 >= len(words):
        return False
    first, after = words[k], words[k + 1]
    return (first[0].isalpha() and after[0].isalpha() and text[after[1]].islower()
            and BROKEN.fullmatch(text, first[2], after[1]) is not None)


def match_at(text, words, k, term, endings):
    """(start, end) in the text of the term if it starts at word k, or None."""
    typed, _, (prefix, between, suffix) = term
    first = k
    for j, t in enumerate(typed):
        if k >= len(words):
            return None
        word, start, _, joined = words[k]
        if same(word, t, endings):
            used = 1
        elif broken(text, words, k) and same(word + words[k + 1][0], t, endings):
            used = 2
        else:
            return None
        if j:
            sep, previous = between[j - 1], words[k - 1]
            if not sep.strip():
                if CJK_CHAR.match(t) and not joined:
                    return None
            elif start != previous[1]:  # one character read as two words has nothing between
                have = plain(text[previous[2]:start])
                if have != sep and not (sep == "-" and have == "- "):
                    return None
        k += used
    start, end = words[first][1], words[k - 1][2]
    behind = affix(SUFFIX, text, end)
    if (prefix and affix(PREFIX, text, start) != prefix or suffix and behind != suffix
            # "C" is not "C++" or "C#".
            or not suffix and len(typed[-1]) == 1 and behind in ("++", "#")):
        return None
    return start, end


def occurrences(text, words, term, endings):
    """(start, end) in the text of each place a term appears."""
    endings = endings and not term[1]
    return [span for k in range(len(words))
            if (span := match_at(text, words, k, term, endings))]


class Index:
    """One file's passages, ready to search."""

    def __init__(self, passages):
        self.passages = passages
        self.words = [tokens(p["text"]) for p in passages]
        self.postings, self.forms = {}, {}
        for i, words in enumerate(self.words):
            text = passages[i]["text"]
            for k, (word, *_) in enumerate(words):
                self.postings.setdefault(word, set()).add(i)
                if broken(text, words, k):
                    self.postings.setdefault(word + words[k + 1][0], set()).add(i)
        for word in self.postings:
            for stem in stems(word):
                self.forms.setdefault(stem, set()).add(word)

    def holding(self, word, endings):
        if not endings:
            return self.postings.get(word, set())
        forms = set().union(*(self.forms.get(stem, ()) for stem in stems(word)), [word])
        return set().union(*(self.postings.get(form, ()) for form in forms))

    def matches(self, terms, endings, inside=None):
        """{passage number: spans of the matched words} for passages holding every term.
        inside limits the search to {passage number: line numbers within it, or None for all}."""
        candidates = None if inside is None else set(inside)
        for typed, quoted, _ in terms:
            for word in typed:
                holding = self.holding(word, endings and not quoted)
                candidates = holding if candidates is None else candidates & holding
        found = {}
        for i in candidates or ():
            text = self.passages[i]["text"]
            lines = inside and inside[i]
            spans = [occurrences(text, self.words[i], term, endings) for term in terms]
            if lines is not None:
                spans = [[(a, b) for a, b in group
                          if lines.issuperset(range(text.count("\n", 0, a), text.count("\n", 0, b) + 1))]
                         for group in spans]
            if all(spans):
                found[i] = sorted({span for group in spans for span in group})
        return found


_cache = {}  # path of a passages.json -> (its time and size, Index)
_lock = threading.Lock()


def indexes():
    """{file name: (folder, Index)} for the notes as they are now."""
    with _lock:
        newest, seen = {}, set()
        saved = []
        for path in DATA.glob("*/passages.json"):
            try:
                saved.append((path.stat(), path))
            except OSError:  # removed just now
                continue
        # If a file was added twice, keep only its latest version, as search.notes() does.
        for stat, path in sorted(saved, key=lambda s: s[0].st_mtime_ns):
            stamp = stat.st_mtime_ns, stat.st_size
            if path not in _cache or _cache[path][0] != stamp:
                try:
                    passages = json.loads(path.read_text(encoding="utf-8"))
                    _cache[path] = stamp, Index(passages)
                except (OSError, ValueError):  # being written or damaged: not searched
                    _cache.pop(path, None)
                    continue
            seen.add(path)
            index = _cache[path][1]
            if index.passages:
                newest[index.passages[0]["source"]] = path.parent, index
        for path in set(_cache) - seen:
            del _cache[path]
        return newest


def hard_pages(folder, passages):
    """The pages of a file that the converter flagged, including any with no text at all."""
    pages = {p["page"] for p in passages if p["needs_check"]}
    try:
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        pages.update(p["page"] for p in report["pages"] if p["reasons"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return pages


def snippet(text, spans):
    """A part of the passage around its first match, and the matches inside that part."""
    start = 0
    if len(text) > SNIPPET:
        start = max(0, min(spans[0][0] - SNIPPET // 4, len(text) - SNIPPET))
        if start:  # begin at a word
            space = re.compile(r"\s").search(text, start, spans[0][0])
            start = space.end() if space else start
    end = max(min(len(text), start + SNIPPET), spans[0][1])
    before, after = "… " if start else "", " …" if end < len(text) else ""
    shift = len(before) - start
    inside = []
    for a, b in spans:
        if a >= start and b <= end:
            if inside and a + shift <= inside[-1][1]:  # overlapping terms are marked once
                inside[-1][1] = max(inside[-1][1], b + shift)
            else:
                inside.append([a + shift, b + shift])
    return before + text[start:end] + after, inside


def kind_at(passage, offset):
    """The kind of the passage's line holding this character, or None if not known."""
    if not passage.get("lines"):
        return None
    line = passage["lines"][0] + passage["text"].count("\n", 0, offset)
    return next((kind for first, last, kind in passage["kinds"]
                 if first <= line <= last and kind != "unknown"), None)


def hit(name, number, passage, spans, found_sections, allowed=None):
    """One result. allowed: the only line numbers within the passage that may be shown."""
    text, low, lines = passage["text"], 0, passage.get("lines")
    kind, shown_spans = kind_at(passage, spans[0][0]), spans
    if allowed is not None:  # show only the unbroken run of chosen lines around the first match
        whole = text.split("\n")
        first = last = text.count("\n", 0, spans[0][0])
        while first - 1 in allowed:
            first -= 1
        while last + 1 in allowed and last + 1 < len(whole):
            last += 1
        low = sum(len(line) + 1 for line in whole[:first])
        text = "\n".join(whole[first:last + 1])
        lines = [lines[0] + first, lines[0] + last]
        shown_spans = [(a - low, b - low) for a, b in spans if a >= low and b <= low + len(text)]
    text, matches = snippet(text, shown_spans)
    when = {k: passage[k] for k in ("start", "end") if k in passage}
    return {**when, "source": name, "page": passage["page"], "title": passage.get("title"),
            "section_name": next((s["name"] for s in found_sections["sections"]
                                  if s["id"] == passage.get("section")), None),
            "lines": lines, "kind": kind,
            "needs_check": passage["needs_check"], "corrected": passage.get("corrected", False),
            "snippet": text, "matches": matches,
            "passage_id": f"{name}#{number}"}


def chosen_lines(passage, kinds):
    """The numbers, within the passage, of its lines of the chosen kinds."""
    text, first = passage["text"].split("\n"), passage["lines"][0]
    return {n - first for a, b, kind in passage["kinds"] if kind in kinds
            for n in range(a, b + 1) if n - first < len(text) and not text[n - first].startswith(MARKERS)}


def within(scope, added, notes_catalog):
    """{file name: {passage number: chosen line numbers, or None for all}} and how many
    passages a kind filter could not judge, as scope.Scope.unknown_kind counts them."""
    inside, whole, partly = {}, 0, 0
    places = replace(scope, kinds=())
    for name, (_, index) in added.items():
        if scope.files is not None and name not in scope.files:
            continue
        if scope.pages or scope.sections or scope.kinds:
            kept = places.apply(index.passages, notes_catalog)
        else:
            kept = index.passages
        left_out, not_searched = scope.unknown_kind(kept)
        whole, partly = whole + left_out, partly + not_searched
        ids = {id(p) for p in kept}
        numbers = {i: None for i, p in enumerate(index.passages) if id(p) in ids}
        if scope.kinds:
            numbers = {i: lines for i in numbers if index.passages[i].get("lines")
                       and (lines := chosen_lines(index.passages[i], scope.kinds))
                       and any(index.passages[i]["text"].split("\n")[n].strip() for n in lines)}
        inside[name] = numbers
    return inside, (whole, partly)


def hard_in_scope(scope, folder, passages, found_sections):
    """Whether any page the scope covers is flagged as hard to read."""
    pages = hard_pages(folder, passages)
    if scope.pages:
        pages = {n for n in pages if scope.pages[0] <= n <= scope.pages[1]}
    if scope.sections and found_sections["sections"]:
        chosen = {wanted for file, wanted in scope.sections if file == passages[0]["source"]}
        pages = {n for n in pages if sections.section_of(found_sections, n) in chosen}
    return bool(pages)


def search(query, scope=None, offset=0):
    """The reply to POST /api/find for a scope (default: everything)."""
    scope = scope or Scope()
    added = indexes()
    added = {name: added[name] for name in sorted(added, key=str.casefold)}
    missing = sorted(set(scope.files or ()) - set(added))
    if scope.files is not None and set(scope.files) >= set(added) and not missing:
        scope = replace(scope, files=None)  # every file is not a filter
    if scope.pages or scope.sections or scope.kinds:
        notes_catalog = catalog({name: (folder, index.passages) for name, (folder, index) in added.items()})
    else:
        notes_catalog = dict.fromkeys(added)
    inside, (whole, partly) = within(scope, added, notes_catalog)
    terms = parse(query)
    exact, endings, warnings = [], [], []
    cached = {}

    def found_sections(name):
        if name not in cached:
            cached[name] = sections.read(added[name][0])
        return cached[name]

    if terms:
        for name, numbers in inside.items():
            index = added[name][1]
            found = index.matches(terms, False, numbers)
            other = {i: spans for i, spans in index.matches(terms, True, numbers).items() if i not in found}
            for results, group in ((exact, found), (endings, other)):
                # By page, then position on the page, which is the order they were saved in.
                results += [(name, i, group[i]) for i in
                            sorted(group, key=lambda i: (index.passages[i]["page"], i))]
        if any(hard_in_scope(scope, added[name][0], added[name][1].passages, found_sections(name))
               for name in inside):
            warnings.append(HARD_WARNING)
    if missing:
        warnings.append("Not searched, as the saved notes could not be read: " + ", ".join(missing))
    warnings += kind_warnings(whole, partly)

    def shown(results):
        return [hit(name, i, added[name][1].passages[i], spans, found_sections(name), inside[name][i])
                for name, i, spans in results[offset:offset + LIMIT]]

    return {"exact": shown(exact), "exact_total": len(exact),
            "endings": shown(endings), "endings_total": len(endings),
            "scope_empty": not any(inside.values()),
            "scope_text": scope.describe(notes_catalog), "warnings": warnings}


def emptied(folder, page):
    """Whether the student's correction left this page with no text."""
    import corrections  # it reads the files with ingest, which this module otherwise does without
    try:
        return page in corrections.fixed(folder)
    except (OSError, ValueError, KeyError, TypeError):  # the page is still shown
        return False


def context(source, page, section=None, quote=None):
    """The reply to GET /api/context: one page's text, and the pages around it. With a quote,
    also "boxes": where it stands on the page's picture, or [] if it cannot be marked."""
    added = indexes()
    if source not in added:
        raise ValueError("Those notes are no longer added.")
    folder, index = added[source]
    shown = folder / "source.pdf"
    times = transcript.times(folder) if transcript.is_transcript(source) else {}
    if times:
        total = len(times)
    elif shown.exists():
        import pdfdoc  # only needed here, so searching works without the PDF library
        total = pdfdoc.page_count(shown)
    else:
        total = max(p["page"] for p in index.passages)
    if not 1 <= page <= total:
        raise ValueError("No such page.")
    here = [p for p in index.passages if p["page"] == page]
    found = sections.read(folder)["sections"]
    if section is None:
        inside = next((s for s in found if s["first_page"] <= page <= s["last_page"]), None)
    else:
        inside = next((s for s in found if s["id"] == section), None)
        if inside is None:
            raise ValueError("Section not found.")
    marked = {}
    if quote is not None:
        marked["boxes"] = []
        if shown.exists():
            try:
                marked["boxes"] = pdfdoc.quote_boxes(shown, page, quote)
            except Exception as error:  # the page is still shown, without a highlight
                print(f"Could not mark a quote on page {page} of {source}: {error}")
    if times and page in times:
        marked.update(start=times[page][0], end=times[page][1], **transcript.marks(folder, page))
    return {**marked, "source": source, "page": page, "pages": total,
            "text": "\n".join(p["text"] for p in here),
            "needs_check": page in hard_pages(folder, index.passages),
            # A page emptied by a correction has no passage left to say so.
            "corrected": any(p.get("corrected") for p in here) or (not here and emptied(folder, page)),
            "title": next((p["title"] for p in here if p.get("title")), None),
            "section": inside,
            "section_pages": list(range(inside["first_page"], inside["last_page"] + 1)) if inside else []}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    reply = search(" ".join(sys.argv[1:]))
    print(f"{reply['exact_total']} exact, {reply['endings_total']} with other word endings")
    for result in reply["exact"]:
        print(f"\n--- {result['source']}, page {result['page']}\n{result['snippet']}")
