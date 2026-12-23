"""1) Fill unknown pages from the stored passages and report facts whose value never reached
the notes. 2) With "score", tally evaluate outcomes per layout. Usage:
by_layout.py <project folder> pages|score (run evaluate.py on data/fmt-fmt-*.json in between)"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root))
from search import notes

sets = sorted((root / "data").glob("fmt-fmt-*.json"))
if sys.argv[2] == "pages":
    stored = {name: group for name, (_, group) in notes().items()}
    for path in sets:
        items = json.loads(path.read_text(encoding="utf-8"))
        for q in items:
            if q["page"] is None and q["layout"] == "not in notes":
                continue
            group = stored.get(q["source"], [])
            ent = re.search(r"the (\w+) unit", q["question"]).group(1)
            hits = sorted({p["page"] for p in group
                           if q["value"].lower() in p["text"].lower() and ent.lower() in p["text"].lower().replace("-\n", "").replace("- ", "")})
            q["in_notes"] = bool(hits)
            if q["page"] is None:
                q["page"] = hits[0] if hits else -1
        path.write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")
    rows = defaultdict(lambda: [0, 0])
    for path in sets:
        for q in json.loads(path.read_text(encoding="utf-8")):
            if "in_notes" in q:
                key = (q["source"], q["layout"])
                rows[key][0] += q["in_notes"]
                rows[key][1] += 1
    for (src, layout), (got, n) in sorted(rows.items()):
        print(f"{src:22} {layout:32} in notes {got}/{n}")
else:
    rows = defaultdict(lambda: defaultdict(int))
    for path in sets:
        layout = {q["question"]: (q["source"], q["layout"]) for q in json.loads(path.read_text(encoding="utf-8"))}
        sf = root / "data" / f"score-{path.stem}.txt"
        if not sf.exists():
            continue
        text = sf.read_text(encoding="utf-8")
        for outcome, question in re.findall(r"^([A-Za-z ,]+): (.+)$", text, re.M):
            if question in layout:
                rows[layout[question]][outcome] += 1
    for (src, lay), c in sorted(rows.items()):
        print(f"{src:22} {lay:32} " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
