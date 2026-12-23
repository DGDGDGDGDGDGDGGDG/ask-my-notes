"""How many planted mishearings misheard.py finds in made-up lectures, and what else it flags.

Usage: python evaluation/misheard.py [-v]
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import misheard  # noqa: E402

MARK = re.compile(r"\{([^|{}]*)\|([^|{}]*)\}")


def main():
    cases = json.loads(Path(__file__).with_name("misheard_cases.json").read_text(encoding="utf-8"))
    for which in ("lectures", "held_out"):
        score(which, cases)


def score(which, cases):
    planted = caught = wrong_term = false = words = 0
    for name, lecture in cases[which].items():
        lines = lecture["transcript"].splitlines()
        said = [MARK.sub(r"\1", line) for line in lines]
        wrong = {(i, a): b for i, line in enumerate(lines) for a, b in MARK.findall(line) if a != b}
        found = {(at, word): term for at, word, term in misheard.suspects(said, lecture["slides"])}
        planted += len(wrong)
        words += sum(len(line.split()) for line in said)
        for key, meant in wrong.items():
            term = found.get(key)
            if term is None:
                status = "missed"
            elif misheard.singular(term) == misheard.singular(meant.casefold()):
                status, caught = "caught", caught + 1
            else:
                status, wrong_term = f"wrong term {term}", wrong_term + 1
            if "-v" in sys.argv:
                print(f"{name}: {key[1]} -> {meant}: {status}")
        for key, term in found.items():
            if key not in wrong:
                false += 1
                if "-v" in sys.argv:
                    print(f"{name}: FALSE {key[1]} -> {term}: {said[key[0]]}")
    print(f"{which}: caught {caught} of {planted}, wrong term {wrong_term}, false flags {false} in {words} words")


if __name__ == "__main__":
    main()
