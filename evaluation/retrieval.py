"""Where each question's right page lands when every file is searched. No answer is written.

Usage: python evaluation/retrieval.py questions.json [more.json ...]

Entries are those evaluate.py reads; only ones with "page" and "source" are used (give
"source" so that the right page is known, though every file is searched). Each way of
ranking is compared on the same questions, to choose between them on real notes.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import search
from ollama_service import ollama

DEEP = 12  # how far down to look for the right page
CAPTIONS = (".srt", ".vtt")


def rank(results, item):
    """Position of the right page, from 1; None if it is not within DEEP."""
    return next((n for n, (_, p) in enumerate(results, 1)
                 if (p["source"], p["page"]) == (item["source"], item["page"])), None)


def written_only(results, item):
    """The position when lecture captions do not take up places above a written page."""
    if item["source"].lower().endswith(CAPTIONS):
        return rank(results, item)
    return rank([r for r in results if not r[1]["source"].lower().endswith(CAPTIONS)], item)


def measure(questions, passages, vectors):
    """{way of ranking: [position for each question]}"""
    filler, weight = search.FILLER, search.KEYWORD_WEIGHT
    ways = {"now": (set(), weight), "more filler words": ({"whether", "if", "count", "counts"}, weight),
            "exact words 0.25": (set(), 0.25), "exact words 1.0": (set(), 1.0)}
    ranks = {}
    try:
        for name, (extra, search.KEYWORD_WEIGHT) in ways.items():
            search.FILLER = filler | extra
            found = [search.search(q["question"], passages, vectors, top_k=DEEP) for q in questions]
            ranks[name] = [rank(r, q) for r, q in zip(found, questions)]
            if name == "now":
                ranks["captions take no place"] = [written_only(r, q) for r, q in zip(found, questions)]
    finally:
        search.FILLER, search.KEYWORD_WEIGHT = filler, weight
    return ranks


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    questions = [q for path in sys.argv[1:]
                 for q in json.loads(Path(path).read_text(encoding="utf-8"))
                 if q.get("page") is not None and q.get("source") and not q.get("history")]
    if not questions:
        sys.exit('No questions with both "page" and "source".')
    passages, vectors = search.load_index()
    ranks = measure(questions, passages, vectors)
    print(f"{len(questions)} questions, {len(passages)} passages from "
          f"{len({p['source'] for p in passages})} files")
    print("way of ranking | first | top 5 | top 6 | top 7 | top 8")
    for name, got in ranks.items():
        print(name, *(sum(r is not None and r <= k for r in got) for k in (1, 5, 6, 7, 8)), sep=" | ")
    print("\nNot first five in at least one way (position, - means not in the first 12):")
    for i, q in enumerate(questions):
        if any(got[i] is None or got[i] > 5 for got in ranks.values()):
            where = ", ".join(f"{name} {got[i] or '-'}" for name, got in ranks.items())
            print(f"{q['source']} p{q['page']}: {q['question']}\n  {where}")


if __name__ == "__main__":
    with ollama():
        main()
