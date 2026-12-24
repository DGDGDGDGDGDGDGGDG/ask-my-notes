"""Measure the second check (answer.confirmed) on saved made-up cases, with the real model.

Cases sent to the model are those the app would send: ones the code's own checks pass, and
ones they reject only for standing beside what was asked about (grounding.mixed), where the
model's yes gives the label. The two are counted apart.

Usage: python evaluation/second_check.py [cases.json ...]
(default: every saved set in tests/fixtures). Each case: {"passage", "question", "answer",
"expected": "right" or "wrong"}; a file may also group lists of them by name.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from answer import MODEL, confirmed
from grounding import MIN_SUPPORT, support
from ollama_service import ollama

SETS = [ROOT / "tests/fixtures" / name for name in (
    "label_cases.json", "heldout_cases.json", "heldout_right_cases.json", "review_cases.json",
    "restated_cases.json")]


def cases(path):
    held = json.loads(Path(path).read_text(encoding="utf-8"))
    return [case for group in held.values() for case in group] if isinstance(held, dict) else held


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    totals = {"right": [0, 0], "wrong": [0, 0]}  # [passed by the code, then passed by the model]
    beside = {"right": [0, 0], "wrong": [0, 0]}  # [left to the model to decide, accepted by it]
    seconds = []
    for path in sys.argv[1:] or SETS:
        for case in cases(path):
            passage = {"page": 1, "text": case["passage"]}
            results = [(1, passage)]
            passed = support(case["answer"], case["question"], results)[0] >= MIN_SUPPORT
            if not passed and support(case["answer"], case["question"], results,
                                      beside=False)[0] < MIN_SUPPORT:
                continue
            started = time.time()
            yes = confirmed(case["question"], case["answer"], passage)
            seconds.append(time.time() - started)
            tally = (totals if passed else beside)[case["expected"]]
            tally[0] += 1
            tally[1] += yes
            if yes == (case["expected"] == "wrong"):
                how = "" if passed else " (beside)"
                print(f"{'WRONG PASSED' if yes else 'right rejected'}{how}: {case['question']} "
                      f"-> {case['answer']}")
    print(f"\nModel: {MODEL}")
    for kind, (before, after) in totals.items():
        print(f"{kind} answers Supported: {before} by the code's checks, {after} after the second check")
    for kind, (asked, accepted) in beside.items():
        print(f"{kind} answers left to the model: {asked}, of which it accepts {accepted}")
    if seconds:
        print(f"Average second check: {sum(seconds) / len(seconds):.1f} s")


if __name__ == "__main__":
    with ollama():
        main()
