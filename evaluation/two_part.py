"""Would a two-part question be answered better if each half were searched and checked on its own?

Usage: python evaluation/two_part.py questions.json

Each entry: {"question": "...", "parts": [{"expect": ["word"]}, {"expect": null}]}
with the parts in the order asked, and "expect": null where the notes do not answer that part.
An optional "source" on the entry limits the search to one file.

Nothing in the app changes. Each question is answered as the app does now, and then, where it
can be split safely, half by half, so that each half gets its own passages and its own check.
Every answer is printed: read the ones marked supported, as word matching is rough.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import answer
from evaluate import says
from ollama_service import ollama
from search import load_index, search, words

SPLIT = """You prepare a student's question for searching their notes.
If it asks two separate things, write one question for each, on two lines. Each must make sense
on its own, so replace "it", "they" and "their" with the thing meant.
If it asks one thing, repeat it unchanged on one line.
Use only the student's words. Do not answer. Reply with the question lines only.

Example question: What is a heap and how is it built?
What is a heap?
How is a heap built?"""

# Only shown to the model: "and" followed by the start of a second question, or two question marks.
# A plain "and" often joins two items of one list, which splitting breaks apart.
MAY_BE_TWO = re.compile(r"\band\s+(?:what|how|when|why|which|who|where|is|are|does|do|can|explain|in)\b"
                        r"|\?.*\w.*\?", re.IGNORECASE)
# Halving a comparison would lose the comparison.
COMPARES = re.compile(r"\b(differ\w*|compar\w*|versus|vs|between)\b", re.IGNORECASE)
# A half that still points at something cannot be searched or checked on its own.
POINTS = re.compile(r"\b(it|its|they|them|their)\b", re.IGNORECASE)


def halves(question, reply):
    """The two questions in the model's reply, or None if they cannot be trusted."""
    lines = [line.strip().strip('"').strip() for line in reply.splitlines() if line.strip()]
    if len(lines) != 2 or any(POINTS.search(line) for line in lines):
        return None
    first, second = (set(words(line)) for line in lines)
    # No word of its own, and two different things asked.
    if not (first | second) <= set(words(question)) or first <= second or second <= first:
        return None
    return lines


def split(question, chat=answer.chat):
    if not MAY_BE_TWO.search(question) or COMPARES.search(question):
        return None
    return halves(question, chat(SPLIT, question))


def reply_to(question, passages, vectors):
    return answer.generate(question, search(question, passages, vectors))


def grade(reply, expect):
    supported = reply["status"] == "supported"
    if expect is None:
        return "INVENTED" if supported else "not claimed"
    if says(reply["text"], expect):
        return "right, supported" if supported else "right, not supported"
    return "WRONG, supported" if supported else "wrong or missing"


def show(label, reply):
    print(f"  {label} [{reply['status']}] {reply['text']}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    questions = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    passages, vectors = load_index()
    now, apart = Counter(), Counter()
    for item in questions:
        keep = [i for i, p in enumerate(passages) if item.get("source") in (None, p["source"])]
        index = [passages[i] for i in keep], [vectors[i] for i in keep]
        question = item["question"]
        print(f"\n{question}")
        whole = reply_to(question, *index)
        show("now:", whole)
        graded = [grade(whole, part["expect"]) for part in item["parts"] if part["expect"] is not None]
        unknown = len(graded) < len(item["parts"])
        # One label covers the whole answer, so it vouches for every part of it.
        if unknown and whole["status"] == "supported":
            graded.append("supported though a part is not in the notes")
        now.update(graded)
        lines = split(question)
        if not lines:
            print("  not split: answered as now")
            apart.update(graded)
            continue
        for line, part in zip(lines, item["parts"]):
            reply = reply_to(line, *index)
            show(f"half: {line}\n       ", reply)
            apart[grade(reply, part["expect"])] += 1
    print(f"\nModel: {answer.MODEL}. {len(questions)} questions.")
    for name, got in (("As now", now), ("Half by half", apart)):
        print(f"{name}: " + ", ".join(f"{k} {v}" for k, v in sorted(got.items())))


if __name__ == "__main__":
    with ollama():
        main()
