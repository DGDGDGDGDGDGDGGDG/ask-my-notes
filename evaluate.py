"""Step 4: score search and answers against questions with known results.

Usage: python evaluate.py [questions.json]   (default: data/questions.json)

Each entry: {"question": "...", "page": 4, "expect": ["word", "word"]}
Use "page": null for a question your notes do not answer. An optional "source" names the
PDF to search. An optional "history" makes it a follow-up:
[{"question": "...", "answer": "..."}], the earlier exchanges it may refer to.
"""
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from answer import MODEL, generate, standalone
from grounding import NUMBERS
from ollama_service import ollama
from search import load_index, search


def says(text, expected):
    """True if every expected word starts a word of the text, number words counting as digits.
    A number must end where the expected one does: "412" is not in "4129", nor "5" in "50" or "2.5"."""
    text = re.sub(r"[a-z]+", lambda m: f"{m[0]} {NUMBERS[m[0]]}" if m[0] in NUMBERS else m[0], text.lower())
    def pattern(word):
        before = r"(?<!\d[.,])" if word[:1].isdigit() else ""
        after = r"(?![.,]?\d)" if word[-1:].isdigit() else ""
        return rf"\b{before}{re.escape(word)}{after}"

    return all(re.search(pattern(w.lower()), text) for w in expected)


def score(item, passages, vectors):
    """Answer one question: (outcome, reply, search results, question as read)."""
    # "source" limits the search to one file, so adding notes does not change old scores.
    keep = [i for i, p in enumerate(passages) if item.get("source") in (None, p["source"])]
    question = standalone(item["question"], item.get("history"))
    results = search(question, [passages[i] for i in keep], [vectors[i] for i in keep])
    reply = generate(question, results, item["question"])
    status = reply["status"]
    if item["page"] is None:
        outcome = {"supported": "INVENTED", "unverified": "guessed, labelled", "not found": "refused"}[status]
    else:
        right = says(reply["text"], item["expect"])  # the quoted lines must not make a wrong answer pass
        outcome = {("supported", True): "correct", ("supported", False): "WRONG",
                   ("unverified", True): "right but unverified",
                   ("unverified", False): "wrong, labelled"}.get((status, right), "gave up")
    return outcome, reply, results, question


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    path = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "data/questions.json")
    questions = json.loads(path.read_text(encoding="utf-8"))
    passages, vectors = load_index()
    totals = Counter()
    started = time.time()

    for item in questions:
        outcome, reply, results, question = score(item, passages, vectors)
        if item["page"] is not None:
            totals["found"] += item["page"] in [p["page"] for _, p in results]
        totals[outcome] += 1
        print(f"\n{outcome}: {item['question']}")
        if question != item["question"]:
            print(f"  read as: {question}")
        print(f"  {reply['text']}")
        if reply["status"] == "unverified":  # "second" is the model's second check, the rest are the code's
            print(f"  not verified because: {', '.join(reply['unbacked']['reasons'])}")
        if reply["quote"]:
            print(f"  from page {reply['page']}: {reply['quote']!r}")

    answerable = sum(q["page"] is not None for q in questions)
    print(f"\nModel: {MODEL}")
    print(f"Questions the notes answer ({answerable}):")
    for name in ("found", "correct", "WRONG", "right but unverified", "wrong, labelled", "gave up"):
        print(f"  {'right page retrieved' if name == 'found' else name}: {totals[name]}")
    print(f"Questions the notes do not answer ({len(questions) - answerable}):")
    for name in ("refused", "guessed, labelled", "INVENTED"):
        print(f"  {name}: {totals[name]}")
    print(f"Average time: {(time.time() - started) / len(questions):.1f} s per question")
    print("Word matching is a rough check, so read the answers too.")


if __name__ == "__main__":
    with ollama():
        main()
