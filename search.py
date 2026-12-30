"""Step 2: find the passages that best match a question.

Two rankings are combined: closeness in meaning (embeddings), which handles rewording, and
shared exact words (BM25), which catches names and terms like "HTTP" that meaning alone
can miss.

Usage: python search.py ["your question"]
Without a question, it keeps asking until you press Enter on an empty line.
"""
import functools
import hashlib
import json
import math
import os
import re
from collections import Counter
import sys
import traceback
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from grounding import NEGATION, tokens
import switch
import traces
from ollama_service import ollama
from scope import catalog  # noqa: E402

DATA = Path(__file__).parent / "data"
OLLAMA = "http://127.0.0.1:11434/api/embed"
EMBED_MODEL = "nomic-embed-text"
EMBED_BATCH = 100  # texts sent to Ollama in one request
TOP_K = 5  # how many passages to show
PER_PAGE = 2  # most passages taken from one page
FUSION = 60  # standard constant for combining rankings; larger evens out the ranks
KEYWORD_WEIGHT = 0.5  # exact words count for half as much as meaning; see README "Results"
REPEAT = 0.8  # a passage with this share of its words in a better-ranked one adds nothing


def embed(texts):
    """A few at a time: Ollama refuses (Bad Request) a whole long file in one request."""
    return [vector for start in range(0, len(texts), EMBED_BATCH)
            for vector in _embed(texts[start:start + EMBED_BATCH])]


def _embed(texts):
    switch.require()
    body = json.dumps({"model": EMBED_MODEL, "input": texts, **switch.request_options()}).encode()
    request = urllib.request.Request(OLLAMA, body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            return json.load(response)["embeddings"]
    except urllib.error.URLError as error:
        switch.require()
        if isinstance(error, urllib.error.HTTPError):  # it is running, and said no
            sys.exit(f"Ollama refused the request ({switch.reason(error)}).")
        sys.exit(f"Could not reach Ollama ({error.reason}). Is it running?")


def notes():
    """Map each ingested file to its folder and passages."""
    newest = {}  # if a file was ingested twice, keep only its latest version
    for path in sorted(DATA.glob("*/passages.json"), key=lambda p: p.stat().st_mtime):
        passages = json.loads(path.read_text(encoding="utf-8"))
        if passages:
            newest[passages[0]["source"]] = (path.parent, passages)
    return newest


_saved = {}  # embeddings.json as last read: {path: (its date and size, contents)}


def stamp(path):
    try:
        found = path.stat()
    except FileNotFoundError:
        return None
    return found.st_mtime_ns, found.st_size


def saved_vectors(path):
    """The saved embeddings, read again only when the file has changed."""
    now = stamp(path)
    if path not in _saved or _saved[path][0] != now:
        _saved[path] = now, json.loads(path.read_text()) if now else {}
    return _saved[path][1]


@functools.lru_cache(maxsize=20000)
def embedding_key(text):
    return hashlib.sha256((EMBED_MODEL + text).encode()).hexdigest()


def load_index(sources=None, scope=None):
    """Embed the passages of the chosen files (default: all), reusing saved results.
    A scope (scope.Scope) narrows them first; both lists are empty if nothing is in it."""
    added = notes()
    passages = [p for name, (_, group) in added.items() if sources is None or name in sources
                for p in group]
    if not passages:
        sys.exit("No notes yet. Run: python ingest.py <file.pdf>")
    if scope:
        passages = scope.apply(passages, catalog(added))
        if not passages:
            return [], []

    cache_file = DATA / "embeddings.json"
    cache = saved_vectors(cache_file)
    # nomic-embed-text expects a prefix saying whether text is a document or a query.
    keys, missing = [], {}
    for passage in passages:
        text = "search_document: " + passage["text"]
        key = embedding_key(text)
        keys.append(key)
        if key not in cache:
            missing[key] = text
    if missing:
        cache.update(zip(missing, embed(list(missing.values()))))
        part = cache_file.with_name(cache_file.name + ".part")
        part.write_text(json.dumps(cache))
        os.replace(part, cache_file)  # closing the app midway must not damage it
        _saved[cache_file] = stamp(cache_file), cache
    return passages, [cache[k] for k in keys]


def similarity(a, b, norm_a=None):
    """Cosine similarity: 1 means the same direction, 0 means unrelated."""
    if norm_a is None:
        norm_a = math.hypot(*a)
    return sum(x * y for x, y in zip(a, b)) / (norm_a * math.hypot(*b))


# Words that only shape a question. Without this, almost every passage shares a few of them,
# and a passage that is the only one with the term asked about can be outranked.
# "should", "could", "must" and "have" are kept: they name priorities ("Should Have").
FILLER = set("a an and are as at be by can did do does for from how i in is it me my of on or "
             "the this that to was what when where which who why with you your".split())


def words(text):
    """Words cut to five letters, so that "story" and "stories" match."""
    return [w[:5] for w in tokens(text) if w not in FILLER and len(w) > 1]


@functools.lru_cache(maxsize=20000)
def word_counts(text):
    """Kept between questions, so only read the result."""
    return Counter(words(text))


def keyword_scores(question, passages):
    """BM25: rewards passages that share the question's rarer words."""
    docs = [word_counts(p["text"]) for p in passages]
    lengths = [sum(d.values()) for d in docs]
    average = sum(lengths) / len(docs) or 1
    wanted = set(words(question))
    # Long questions can have more distinct terms than the passages themselves.
    if len(wanted) > average:
        containing = Counter(w for d in docs for w in d if w in wanted)
    else:
        containing = {w: sum(w in d for d in docs) for w in wanted}
    rarity = {w: math.log(1 + (len(docs) - n + 0.5) / (n + 0.5)) for w, n in containing.items()}
    scores = []
    for d, length in zip(docs, lengths):
        scores.append(sum(rarity[w] * d[w] * 2.2 / (d[w] + 1.2 * (0.25 + 0.75 * length / average))
                          for w in wanted if w in d))
    return scores


def telling_lines(text):
    """Lines where one changed word or digit changes the meaning: those with a number or "not"."""
    return {" ".join(line.lower().split()) for line in text.splitlines()
            if re.search(r"\d", line) or NEGATION.search(line)}


def repeats(passage, chosen):
    """True if one chosen passage of the same file has most of this passage's words, and every
    one of its lines with a number or "not" exactly."""
    new = word_counts(passage["text"]).keys()
    if not new:
        return False
    telling = None
    for _, p in chosen:
        if p["source"] != passage["source"] or len(new & word_counts(p["text"]).keys()) < REPEAT * len(new):
            continue
        if telling is None:
            telling = telling_lines(passage["text"])
        if not telling or telling <= telling_lines(p["text"]):
            return True
    return False


def best(scored, top_k, per_page):
    """The best (score, passage) pairs, at most `per_page` from any one page.

    A page with a lot of text, such as a picture read into several passages, could otherwise
    fill every place and push out the page that answers the question. The same goes for a
    picture repeated across slides, so a passage that mostly repeats a better one is skipped.
    """
    results, taken = [], Counter()
    for score, p in sorted(scored, key=lambda s: s[0], reverse=True):
        if taken[p["source"], p["page"]] < per_page and not repeats(p, results):
            taken[p["source"], p["page"]] += 1
            results.append((score, p))
            if len(results) == top_k:
                break
    return results


def search(question, passages, vectors, top_k=TOP_K, keywords=True, per_page=PER_PAGE):
    """Return (score, passage) pairs, best first."""
    query = embed(["search_query: " + question])[0]
    norm = math.hypot(*query)
    meaning = [similarity(query, v, norm) for v in vectors]
    if not keywords:
        return best(zip(meaning, passages), top_k, per_page)
    # Reciprocal rank fusion: a passage near the top of either list rises.
    combined = [0.0] * len(passages)
    words_scores = keyword_scores(question, passages)
    for scores, weight in ((meaning, 1), (words_scores, KEYWORD_WEIGHT)):
        order = sorted(range(len(passages)), key=lambda i: scores[i], reverse=True)
        for rank, i in enumerate(order):
            if scores[i] > 0:
                combined[i] += weight / (FUSION + rank)
    results = best(zip(combined, passages), top_k, per_page)
    if traces.active():
        try:
            note_search(question, passages, meaning, combined, results, per_page, words_scores)
        except Exception:  # recording must never break an answer
            traces.log(traceback.format_exc())
    return results


def note_search(question, passages, meaning, combined, results, per_page, words_scores=None):
    """For the trace: the passages found, and the next few that just missed."""
    if words_scores is None:
        words_scores = keyword_scores(question, passages)
    place = {id(p): i for i, p in enumerate(passages)}

    def scored(pairs, **extra):
        return [{"source": p.get("source"), "page": p.get("page"), "score": round(score, 4),
                 "meaning": round(meaning[place[id(p)]], 3),
                 "words": round(words_scores[place[id(p)]], 2), **extra} for score, p in pairs]

    found = scored(results)
    for row, (_, p) in zip(found, results):
        row["text"] = p["text"]
    missed = best(zip(combined, passages), len(results) + 5, per_page)[len(results):]
    traces.note("Searched your notes", f"Searched for: {question}\nPassages looked through: "
                f"{len(passages)}. These were used, then the next best, which the model did not see.",
                found + scored(missed, missed=True))


def show(results):
    for score, p in results:
        note = "  [check the original page]" if p["needs_check"] else ""
        print(f"\n--- {p['source']}, page {p['page']} (score {score:.2f}){note}")
        print(p["text"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    with ollama():
        index = load_index()
        if len(sys.argv) > 1:
            show(search(" ".join(sys.argv[1:]), *index))
        else:
            while question := input("\nQuestion (Enter to quit): ").strip():
                show(search(question, *index))
