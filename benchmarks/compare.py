"""Run the same workload against two source trees in fresh processes."""
import argparse
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PROBE = [sys.executable, str(HERE / "probe.py")]


def measure(root):
    env = dict(os.environ, PYTHONHASHSEED="0", OPENBLAS_NUM_THREADS="1",
               OMP_NUM_THREADS="1", PYTHONUTF8="1")
    raw = subprocess.check_output(PROBE, cwd=root, env=env, timeout=240)
    data = json.loads(raw)
    if not data["outputs"] or not data["metrics"]:
        raise ValueError("Empty benchmark")
    for value in data["metrics"].values():
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"Invalid measurement {value}")
    return data


def report(lines):
    message = "\n".join(lines)
    print(message, flush=True)
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as file:
            print(message, file=file)


def compare(base, candidate, limit):
    samples = [[], []]
    reference = None
    for attempt in range(3):
        # Reverse order on the second pair to reduce startup bias.
        for i in ((1, 0) if attempt == 1 else (0, 1)):
            data = measure((base, candidate)[i])
            if reference is None:
                reference = data
            expected, actual = reference["outputs"], data["outputs"]
            if expected != actual:
                changed = sorted(k for k in expected.keys() | actual.keys()
                                 if k not in expected or k not in actual or expected[k] != actual[k])
                report([f"Output mismatch in {changed[:10]} (pair {attempt + 1}, "
                        f"{'candidate' if i else 'baseline'})."])
                return 1
            if data["metrics"].keys() != reference["metrics"].keys():
                raise ValueError("Metric names changed")
            samples[i].append(data["metrics"])

        lines = [f"### Outputs match • {attempt + 1} pair(s) • slowdown limit {limit:g}%", "",
                 "| Metric (lower is better) | Base | Candidate | Change |",
                 "|---|---:|---:|---:|"]
        slow = []
        for key in reference["metrics"]:
            before, after = [statistics.median(s[key] for s in group) for group in samples]
            delta = 100 * (after - before) / before
            lines.append(f"| {key} | {before:.4g} | {after:.4g} | {delta:+.1f}% |")
            if after > before * (1 + limit / 100):
                slow.append(key)
        if not slow and attempt == 0:
            report(lines)
            return 0
        if attempt == 0:
            print("Rechecking possible slowdown:", slow, flush=True)
    report(lines + (["", "Over limit: " + ", ".join(slow)] if slow else []))
    return int(bool(slow))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--limit", type=float, default=25, help="Allowed increase in percent")
    args = parser.parse_args()
    if not math.isfinite(args.limit) or args.limit < 0:
        parser.error("Choose a finite, nonnegative limit")
    if args.baseline.samefile(HERE.parent):
        parser.error("Use a separate baseline checkout")
    sys.exit(compare(args.baseline.resolve(), HERE.parent, args.limit))
