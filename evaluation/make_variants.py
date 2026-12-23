"""Make reworded (by the model) and misspelt (by code) copies of the question sets.
Usage: make_variants.py <project folder>; writes data/reworded-*.json and data/typo-*.json."""
import json
import random
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root))
from answer import chat
from ollama_service import ollama

LECTURES = ["questions-new-L6", "questions-new-L11"]
SETS = ["questions", "questions-heldout", "questions-final", *LECTURES,
        *sorted({f.stem for f in (root / "data").glob("questions-new-*.json")} - set(LECTURES)),
        "questions-office"]
REWORD = ("Rewrite the student's question so it asks exactly the same thing in different words, "
          "as another student might type it. Keep any names, numbers and technical terms. "
          "Do not answer it. Reply with the question only.")


def typo(question, rng):
    words = re.findall(r"[A-Za-z]{5,}", question)
    for word in rng.sample(words, min(2, len(words))):
        i = rng.randrange(1, len(word) - 2)
        bad = word[:i] + word[i + 1] + word[i] + word[i + 2:]
        question = question.replace(word, bad, 1)
    return question


rng = random.Random(7)
with ollama():
    for name in SETS:
        source = root / f"data/{name}.json"
        if not source.exists():  # the sets are made from one's own lectures, so not all are there
            print(name, "not found, left out")
            continue
        items = json.loads(source.read_text(encoding="utf-8"))
        items = [q for q in items if not q.get("history")]
        reworded, misspelt = [], []
        for q in items:
            text = chat(REWORD, q["question"]).splitlines()[0].strip().strip('"')
            reworded.append({**q, "question": text, "original": q["question"]})
            misspelt.append({**q, "question": typo(q["question"], rng), "original": q["question"]})
        for kind, rows in (("reworded", reworded), ("typo", misspelt)):
            (root / f"data/{kind}-{name}.json").write_text(
                json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
        print(name, len(items))
