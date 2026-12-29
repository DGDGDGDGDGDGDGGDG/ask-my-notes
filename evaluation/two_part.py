"""Would a two-part question be answered better if each half were searched and checked on its own?

Usage: python evaluation/two_part.py questions.json

Each entry: {"question": "...", "parts": [{"expect": ["word"]}, {"expect": null}]}
with the parts in the order asked, and "expect": null where the notes do not answer that part.
An optional "source" on the entry limits the search to one file.

Each question is answered whole, and then, where answer.split finds two questions in it, half by
half as the app does, so that each half gets its own passages and its own check.
Every answer is printed: read the ones marked supported, as word matching is rough.
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import answer
from evaluate import says
from ollama_service import ollama
from search import load_index, search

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
        show("whole:", whole)
        graded = [grade(whole, part["expect"]) for part in item["parts"] if part["expect"] is not None]
        unknown = len(graded) < len(item["parts"])
        # One label covers the whole answer, so it vouches for every part of it.
        if unknown and whole["status"] == "supported":
            graded.append("supported though a part is not in the notes")
        now.update(graded)
        lines = answer.split(question)
        if not lines:
            print("  not split: answered whole")
            apart.update(graded)
            continue
        for line, part in zip(lines, item["parts"]):
            reply = reply_to(line, *index)
            show(f"half: {line}\n       ", reply)
            apart[grade(reply, part["expect"])] += 1
    print(f"\nModel: {answer.MODEL}. {len(questions)} questions.")
    for name, got in (("Whole", now), ("Half by half", apart)):
        print(f"{name}: " + ", ".join(f"{k} {v}" for k, v in sorted(got.items())))


if __name__ == "__main__":
    with ollama():
        main()
