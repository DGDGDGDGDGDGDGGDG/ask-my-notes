"""Words in a transcript that may have been heard wrongly, with the word that may have been said.

No model is called and nothing is changed: a suggestion is shown with its part, and the student
corrects the text after listening. A word is suggested only if all of these hold:
- it is not an everyday word, the documents never use it, and the lecture says it only once;
- a term that the documents use, often in them and the lecture, is one letter from it or sounds
  the same;
- a word around it is written with that term in one clause of the documents.
Few suggestions are better than many wrong ones, so many mishearings are left alone.
"""
import hashlib
import json
import os
import re
import threading
from collections import Counter
from pathlib import Path

import subjects
import transcript
from grounding import STOP

MIN_LETTERS = 4
RARE = 1  # a word the lecture says more often than this is taken as meant
OFTEN = 3  # a term is in the documents, and used at least this often in them and the lecture
SHARED = 1  # words around the suspect that must also be in one clause with the term

CLAUSE = re.compile(r"[^.,;:!?()\[\]|\u2022\u2013\u2014\n]+")
WORD = re.compile(r"(?<![\w'\u2019])[A-Za-z]+(?![\w'\u2019])")
# Everyday words of speech. One of these is never suspected, nor offered as a term.
COMMON = frozenset("""
able about above across actually after again against ago ahead allow almost alone along already
also although always among another answer anyone anything around away back based basically became
become before begin behind being below best better between bring build built call came cannot cause
certain change check clear close come common consider could course cover create current date deal
decide depend describe detail different does doing done down during each early easy either else
empty end enough even ever every exactly example expect explain fact fail fall far fast feel few
fill final find fine first follow form found four free friday from front full further gave general
get give given goes going gone good got great grow half hand happen hard have having head hear help
here hide high hold home hope hour how however idea important include indeed inside instead into
just keep kind knew know known large last late later lead learn least leave left less let lie life
light like likely little live load long look lose lost lot low made main make many mark match
matter may maybe mean meet might mind miss moment monday month more most move much must name near
need never new next nice nine note nothing now number occur off often old once one only onto open
order other our out over own pass past pay people perhaps pick place plan play please possible
present pretty probably problem produce provide pull push put question quick quickly quite rather
reach read ready real really reason receive record remain remember rest return right rise road role
room round run safe said same save saw say second see seem seen send sense several shall share
short should show side simple simply since single sit six size slide slow small some someone
something sometimes soon sort speak spend stand start stay step still stop store such suppose sure
take talk task tell ten term than thank that the their them then there these they thing think third
this those though thought three through thursday thus time today together told tomorrow too took
top topic total toward tree tried true try tuesday turn two under understand unit until upon use
used useful user using usual usually very wait walk want was watch way wednesday week weekend well
went were what whatever when where whether which while white who whole whose why wide will with
within without wonder word work world would write wrong year yes yesterday yet you young your
""".split())
_cache = {}  # passages.json path -> (its state, source, lines)
_found = {}  # transcript folder -> (what it was judged on, suggestions)
_judging = threading.Lock()  # so that two callers do not judge the same lecture at once
saving = threading.Lock()  # held while a result is written, or its folder removed
SAVED = "misheard.json"  # the suggestions, kept in the transcript's folder between starts


# Words whose final "s" is not a plural.
NOT_PLURAL = frozenset("alias atlas bias canvas lens series species".split())


def singular(word):
    if word in NOT_PLURAL:
        return word
    if len(word) > 4 and word.endswith("ies") and word not in ("cookies", "movies"):
        return word[:-3] + "y"
    # "caches" is a "cache" with an "s", not a "cach".
    if (len(word) > 4 and word.endswith(("sses", "xes", "ches", "shes"))
            and not word.endswith(("caches", "headaches", "niches"))):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def plural(word):
    if word in NOT_PLURAL:
        return word
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ies"
    return word + ("es" if re.search(r"(s|x|z|ch|sh)$", word) and not word.endswith("cach") else "s")


def _as_heard(term, heard):
    """The term, plural if the word it would replace is."""
    heard = heard.casefold()
    return plural(term) if singular(heard) != heard else term


def _words(line):
    return [singular(w.casefold()) for w in WORD.findall(line)]


def _everyday(word):
    return word in STOP or word in COMMON or singular(word) in COMMON


def _bare(word):
    """The word without an ending that only changes its grammar, and without a doubled letter."""
    for ending in ("ing", "ed", "er", "ly", "es", "s", "d", "r", "e"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[:-len(ending)]
            break
    return re.sub(r"(.)\1$", r"\1", word)


def _opposites(a, b):
    """"inner" and "outer", or "lock" and "unlock": likely both meant."""
    short, long = sorted((a, b), key=len)
    if any(long == prefix + short for prefix in ("un", "in", "im", "de", "dis", "non", "re")):
        return True
    return any({a[:2], b[:2]} == set(pair) and a[2:] == b[2:]
               for pair in (("en", "de"), ("in", "ex"), ("in", "ou"), ("up", "lo")))


def _sound(word):
    """A rough key: words with the same one can sound alike."""
    word = re.sub(r"^kn|^gn", "n", word).replace("ph", "f").replace("ck", "k").replace("qu", "kw")
    word = re.sub(r"c(?=[eiy])", "s", word).replace("c", "k").replace("z", "s").replace("x", "ks")
    first = "a" if word[0] in "aeiou" else word[0]
    rest = re.sub(r"[aeiouyhw]", "", word[1:])
    return re.sub(r"(.)\1+", r"\1", first + rest)


def _distance(a, b):
    """Letters to add, drop, change or swap to make a into b."""
    rows = [list(range(len(b) + 1))]
    for i in range(1, len(a) + 1):
        row = [i]
        for j in range(1, len(b) + 1):
            cost = min(rows[-1][j] + 1, row[-1] + 1, rows[-1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cost = min(cost, rows[-2][j - 2] + 1)
            row.append(cost)
        rows.append(row)
    return rows[-1][-1]


def alike(heard, term):
    """How far apart two words are if one could be heard for the other, else None: one letter,
    or the same sound."""
    if abs(len(heard) - len(term)) > 3:
        return None
    short, long = sorted((_bare(heard), _bare(term)), key=len)
    # "processor" and "process" are forms of one word, not one heard for the other.
    if long.startswith(short) or _opposites(heard, term):
        return None
    apart = _distance(heard, term)
    if apart == 1:
        return apart
    key = _sound(heard)
    return apart if apart <= 3 and len(key) >= 3 and key == _sound(term) else None


def _around(line, *without):
    return {w for w in _words(line) if len(w) > 2 and w not in STOP and w not in COMMON} - set(without)


def suspects(lines, documents):
    """[(position in lines, word as written, term)] for the lines of one lecture.
    documents: stretches of text from the slides and other files about the same thing."""
    heard = Counter(w for line in lines for w in _words(line))
    written = Counter(w for text in documents for w in _words(text))
    terms = [t for t in heard.keys() | written.keys()
             if len(t) >= MIN_LETTERS and not _everyday(t)
             and written[t] and written[t] + heard[t] >= OFTEN]
    clauses = [set(_words(clause)) for text in documents for clause in CLAUSE.findall(text)]

    def shares(near, term):
        near = near - {term}
        return any(term in clause and len(near & clause) >= SHARED for clause in clauses)

    # "fire wall" where the documents only ever write "firewall".
    pairs = {a + b for text in documents for a, b in zip(_words(text), _words(text)[1:])}
    found, closest = [], {}
    for at, line in enumerate(lines):
        for pair in re.finditer(r"(?=\b([A-Za-z]{3,}) ([A-Za-z]{3,})\b)", line):
            joined = singular((pair[1] + pair[2]).casefold())
            if written[joined] >= 2 and not _everyday(joined) and joined not in pairs and not heard[joined]:
                found.append((at, f"{pair[1]} {pair[2]}", _as_heard(joined, pair[2])))
        for written_as in WORD.findall(line):
            word = singular(written_as.casefold())
            if (len(word) < MIN_LETTERS or _everyday(written_as.casefold()) or written[word]
                    or heard[word] > RARE or written_as.isupper()):
                continue
            if word not in closest:
                closest[word] = [(apart, -(written[t] + heard[t]), t) for t in terms
                                 if (apart := alike(word, t)) is not None]
            near = _around(line, word)
            fits = [(apart, count, t) for apart, count, t in closest[word]
                    if shares(near, t)]
            if fits:
                found.append((at, written_as, _as_heard(min(fits)[2], written_as)))
    return found


def _numbered(passages):
    lines = {(p["page"], n): line for p in passages
             for n, line in enumerate(p["text"].splitlines(), (p.get("lines") or [1])[0])}
    return [(page, n, line) for (page, n), line in sorted(lines.items())]


def _lines(path):
    """(source name, [(part number, line number, line)]) of one file's passages.json, each
    line once."""
    state = path.stat()
    state = (state.st_mtime_ns, state.st_size)
    held = _cache.get(path)
    if not held or held[0] != state:
        passages = json.loads(path.read_text(encoding="utf-8"))
        held = _cache[path] = (state, passages[0]["source"] if passages else None,
                               _numbered(passages))
    return held[1], held[2]


def _documents(data, source):
    """The text, by page, of the files a lecture is compared with: the documents of its subject,
    or every document if its subject has none."""
    found = {}
    for path in sorted(data.glob("*/passages.json"), key=lambda p: p.stat().st_mtime):
        try:
            name, lines = _lines(path)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if name and not transcript.is_transcript(name):
            pages = found[name] = {}  # the newest version of a file wins
            for page, _, line in lines:
                pages[page] = f"{pages.get(page, '')}\n{line}"
    try:
        mine = next((s["files"] for s in subjects.load() if source in s["files"]), [])
    except ValueError:
        mine = []
    wanted = [name for name in mine if name in found] or found
    return [text for name in wanted for text in found[name].values()]


def _judged_on(folder, readings):
    source, lines = _lines(folder / "passages.json")
    replaced = {p["page"] for p in readings}
    if replaced:
        lines = sorted([x for x in lines if x[0] not in replaced] + _numbered(readings))
    return lines, _documents(folder.parent, source)


def _mark(seen):
    """Changes when the lecture, the files it is compared with or these rules change."""
    rules = Path(__file__).read_bytes() + " ".join(sorted(STOP)).encode()
    return hashlib.sha256(rules + json.dumps(seen).encode()).hexdigest()


def _kept(folder, seen):
    """The suggestions already worked out for exactly this, or None."""
    held = _found.get(folder)
    if held and held[0] == seen:
        return held[1]
    try:
        saved = json.loads((folder / SAVED).read_text(encoding="utf-8"))
        if saved["mark"] != _mark(seen):
            return None
        found = {int(part): items for part, items in saved["parts"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    _found[folder] = (seen, found)
    return found


def _keep(folder, seen, found):
    part = folder / (SAVED + ".part")
    text = json.dumps({"mark": _mark(seen), "parts": found})
    try:
        with saving:
            part.write_text(text, encoding="utf-8")
            os.replace(part, folder / SAVED)
    except OSError:  # worked out again at the next start
        pass


def ready(folder, readings=()):
    """What find would return if it need not be worked out first, or else None."""
    return _kept(folder, _judged_on(folder, readings))


def find(folder, readings=()):
    """{part number: [{"word", "term", "line", "number"}]} for a transcript's folder, number
    being the line's place in its part. readings: passages to use in place of a part's saved
    ones, so that a corrected part is judged as it was first read."""
    # Judging an hour of speech takes seconds, so the suggestions are kept, also on disk.
    with _judging:
        seen = lines, _ = _judged_on(folder, readings)
        found = _kept(folder, seen)
        if found is None:
            found = {}
            try:
                for at, word, term in suspects([line for _, _, line in lines], seen[1]):
                    part, number, line = lines[at]
                    item = {"word": word, "term": term, "line": line, "number": number}
                    items = found.setdefault(part, [])
                    if item not in items:
                        items.append(item)
            except (ValueError, KeyError, TypeError):
                _found[folder] = (seen, {})  # so that it is not waited for again and again
                raise
            _found[folder] = (seen, found)
            _keep(folder, seen, found)
    return found
