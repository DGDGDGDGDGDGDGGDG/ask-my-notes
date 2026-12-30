"""Offline indexing and retrieval probe. Run from the checkout being measured."""
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import sys
import tempfile
from time import perf_counter
import tracemalloc

sys.path.insert(0, str(Path.cwd()))
import search

TOPICS = ("network latency", "cache eviction", "packet loss", "disk throughput")
QUESTIONS = (
    "What affects cache eviction?",
    "network latency trial 37",
    "packet loss",
    "disk throughput trial 76 measured during a simulated workload with varying "
    "cpu utilization and different operating systems under high memory pressure",
)


def offline_vectors(texts):
    # Stable vectors exercise cosine scoring and rank fusion without a model.
    return [[byte - 128 for byte in hashlib.sha512(text.encode()).digest()] for text in texts]


def make_notes(root):
    for i, topic in enumerate(TOPICS):
        folder = root / str(i)
        folder.mkdir()
        rows = [{"source": f"lecture-{i}.pdf", "page": trial, "lines": [line, line],
                 "text": f"Trial {trial}: {topic} {condition} measured {trial * line} units."}
                for trial in range(1, 81)
                for line, condition in enumerate(("at rest", "under load", "after restart"), 1)]
        path = folder / "passages.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        # notes() orders files by modification time.
        stamp = 1700000000 + 10 * i
        os.utime(path, (stamp, stamp))


def sample(root):
    search.DATA = root
    make_notes(root)
    search.embedding_key.cache_clear()
    search.word_counts.cache_clear()
    start = perf_counter()
    passages, vectors = search.load_index()
    index_ms = (perf_counter() - start) * 1000
    if len(passages) != 960 or len(vectors) != len(passages):
        raise RuntimeError("Incomplete index")

    search.search(QUESTIONS[0], passages, vectors)  # Warm keyword cache.
    start = perf_counter()
    ranked = {q: search.search(q, passages, vectors) for q in QUESTIONS}
    search_ms = (perf_counter() - start) * 1000 / len(QUESTIONS)
    if not all(ranked.values()):
        raise RuntimeError("Missing search results")
    return index_ms, search_ms, ranked


def run():
    # Clear the path-keyed cache between independent cold builds.
    search._saved.clear()
    with tempfile.TemporaryDirectory() as work:
        return sample(Path(work))


def main():
    search._embed = offline_vectors
    _, _, outputs = run()
    samples = [run() for _ in range(5)]
    if any(ranked != outputs for _, _, ranked in samples):
        raise RuntimeError("Inconsistent ranked citations")
    # Measure Python allocations separately to avoid distorting timings.
    tracemalloc.start()
    run()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    metrics = {"index_ms": median(s[0] for s in samples),
               "search_ms": median(s[1] for s in samples),
               "peak_mib": peak / 2**20}
    print(json.dumps({"outputs": outputs, "metrics": metrics}, allow_nan=False))


if __name__ == "__main__":
    main()
