# Regression and performance checks

Install dependencies with `python -m pip install -r requirements-test.txt`.
CI runs the existing pytest suite, including verification, quizzes and import checks.
The probe indexes 960 synthetic passages and compares ranked hits, scores and citations
for four queries. It measures cold indexing, warm retrieval per query and peak Python
allocations (tracemalloc). Deterministic vectors replace live model calls.
The existing Windows workflow and its optional Office requirements still apply.

From the repository root, with a clean sibling path available, run

```sh
git fetch origin main
git worktree add --detach ../benchmark-base origin/main
python benchmarks/test_compare.py
python benchmarks/compare.py ../benchmark-base
git worktree remove ../benchmark-base
```

GitHub Actions compares branch pushes and manual runs with main, pull request merge
results with their base commit, and main pushes with the previous main commit.
Use the same candidate probe and dependencies for both checkouts. Each runs in a
fresh process on the same runner. Results appear in the job summary.

Output differences fail immediately. Inspect intentional behavior changes before
merging. A metric more than 25% higher triggers two extra pairs with alternating
order. The check fails if the median still exceeds that limit. For a different
local tolerance, append `--limit 15` for 15%. Synthetic fixtures measure specific
paths and cannot establish correctness or performance for every input.
