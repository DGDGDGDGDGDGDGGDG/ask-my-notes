"""Compare local picture-reading models on hard pages whose correct text you have typed out.

Usage:
    python compare_readers.py MODEL [MODEL ...] [--folder data/ocr_test] [--zoom 2]
    python compare_readers.py --add notes.pdf 8 table-l5p8   (adds a page to the test)
    python compare_readers.py --scan table-l5p8              (adds a poor-scan copy of it)
    python compare_readers.py --rescore                      (scores saved outputs again)

The folder holds pairs: name.png (the page) and name.md (exactly what the page says, tables
as Markdown tables). --add renders the page and drafts name.md from the PDF's own text; fix
the draft by hand, because its reading order and tables are often wrong. Start the name with
the kind of page (table-, diagram-, chart-, image-, scan-) to get results per kind.

For a diagram, also list each line in name.md as `Chef -> Cook` (the arrowhead touches
Cook) or `Guest -- Door` (no arrowhead). Arrows are counted as right, reversed or
made up; plain `A -> B` lines and Mermaid diagrams in a model's output are both understood.

Each model's output is saved under results/ so you can read it, not only the scores.
Lower is better for word errors and invented words; a model that invents numbers should not
be trusted for study notes, whatever its other scores.
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import pdfdoc  # noqa: E402
from agreement import agree, arrows, plain, tokens  # noqa: E402,F401 (tests import them here)
from ollama_service import ollama  # noqa: E402
from pictures import URL, read_page, unload  # noqa: E402

PROMPT = (
    "Transcribe this page as Markdown. Copy the wording, numbers and symbols exactly. Write any "
    "table as a Markdown table, keeping each cell in its own row and column. Write formulas in "
    "LaTeX. If there is a diagram, copy its labels, then list every line that joins two labelled "
    "things, one per line, using the real labels: `Student -> Course` if the arrowhead touches "
    "Course, or `Student -- Course` if the line has no arrowhead. List only lines you can see. "
    "Add nothing that is not on the page, and do not describe pictures.")


# ---------- scoring (no model needed) ----------


def edit_distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def table_rows(text):
    """Every Markdown table row as a tuple of its cells' words, separator rows left out."""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|") and not set(line) <= set("|-: "):
            rows.append(tuple(" ".join(tokens(c)) for c in line.strip("|").split("|")))
    return rows


def arrow_score(want, got):
    """(right, reversed, invented, total). A line with no arrowhead matches either way round."""
    got_pairs = {frozenset(a[:2]) for a in got}
    right = sum(a in got or (not a[2] and (a[1], a[0], False) in got) for a in want)
    reversed_ = sum(a[2] and (a[1], a[0], True) in got for a in want)
    invented = len(got_pairs - {frozenset(a[:2]) for a in want})
    return right, reversed_, invented, len(want)


def score(truth, output):
    truth, want_arrows = arrows(truth)
    output, got_arrows = arrows(plain(output))
    want, got = tokens(truth), tokens(output)
    missed, invented = Counter(want) - Counter(got), Counter(got) - Counter(want)
    numbers = lambda c: sorted(w for w in c.elements() if any(ch.isdigit() for ch in w))
    truth_rows, output_rows = table_rows(truth), Counter(table_rows(output))
    rows_right = sum(min(n, output_rows[r]) for r, n in Counter(truth_rows).items())
    return {
        "word_error": edit_distance(want, got) / max(len(want), 1),
        "missed": sum(missed.values()) / max(len(want), 1),
        "invented": sum(invented.values()) / max(len(got), 1),
        "missed_numbers": numbers(missed),
        "invented_numbers": numbers(invented),
        "table_rows": (rows_right, len(truth_rows)),
        "arrows": arrow_score(want_arrows, got_arrows) if want_arrows else None,
    }


# ---------- running models ----------

def on_gpu(model):
    """Share of the loaded model held in video memory. Below 100% means it spilled into RAM."""
    with urllib.request.urlopen(URL + "/api/ps", timeout=10) as response:
        for loaded in json.load(response).get("models", []):
            if model in (loaded["name"], loaded["model"]) or f"{model}:latest" == loaded["name"]:
                return loaded.get("size_vram", 0) / max(loaded.get("size", 1), 1)
    return None

def add_page(pdf, page, name, folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.png").write_bytes(pdfdoc.page_png(pdf, page))
    draft = folder / f"{name}.md"
    if not draft.exists():
        draft.write_text(pdfdoc.page_text(pdf, page), encoding="utf-8")
    print(f"Added {name}.png. Now correct {draft} by hand so it says exactly what the page says.")


def resized(png, zoom):
    import io
    from PIL import Image

    picture = Image.open(io.BytesIO(png))
    out = io.BytesIO()
    picture.resize((int(picture.width * zoom), int(picture.height * zoom)), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()


def make_scan(name, folder):
    """Copy a test page as a poor scan: tilted, grey, blurred, noisy, low resolution, JPEG-damaged."""
    import io
    import random
    from PIL import Image, ImageFilter

    page = Image.open(folder / f"{name}.png").convert("L")
    page = page.resize((page.width * 2 // 5, page.height * 2 // 5), Image.LANCZOS)  # about 80 dpi
    page = page.rotate(1.5, resample=Image.BICUBIC, expand=True, fillcolor=235)
    page = page.filter(ImageFilter.GaussianBlur(0.8))
    noise = random.Random(0)
    pixels = page.load()
    for y in range(page.height):
        for x in range(page.width):
            pixels[x, y] = max(0, min(255, int(pixels[x, y] * 0.9 + 12 + noise.gauss(0, 12))))
    damaged = io.BytesIO()
    page.save(damaged, "JPEG", quality=30)
    Image.open(damaged).save(folder / f"scan-{name}.png")
    (folder / f"scan-{name}.md").write_text((folder / f"{name}.md").read_text(encoding="utf-8"),
                                            encoding="utf-8")
    print(f"Added scan-{name}.png with a copy of the answer key.")


def print_page(result):
    right, total = result["table_rows"]
    line = (f"  {result['page']}: {result['word_error']:.0%} word errors, "
            f"{result['missed']:.0%} missed, {result['invented']:.0%} invented")
    if total:
        line += f", table rows {right}/{total}"
    if result["arrows"]:
        good, backwards, made_up, count = result["arrows"]
        line += f", arrows {good}/{count} ({backwards} reversed, {made_up} made up)"
    if result.get("seconds") is not None:
        line += f", {result['seconds']:.0f} s"
    print(line)
    for label in ("missed_numbers", "invented_numbers"):
        if result[label]:
            print(f"    {label.replace('_', ' ')}: {' '.join(result[label])}")


def print_summary(summary):
    print("\n=== Summary ===")
    print("Lower is better for errors; higher for tables and arrows. Word errors also count words"
          " in a different order, so on diagram pages trust 'missed' and 'invented' more.")
    print(f"{'model':24} {'word err':>8} {'missed':>7} {'invent':>7} {'num miss':>8} {'num inv':>7} "
          f"{'tables':>7} {'arrows':>7} {'reversd':>7} {'made up':>7} {'s/page':>6} {'on GPU':>6}")
    for model, data in summary.items():
        rows = data["pages"]
        if not rows:
            continue
        mean = lambda key: sum(r[key] for r in rows) / len(rows)
        table = [sum(r["table_rows"][i] for r in rows) for i in (0, 1)]
        arrow = [sum(r["arrows"][i] for r in rows if r["arrows"]) for i in range(4)]
        gpu = f"{data['on_gpu']:.0%}" if data.get("on_gpu") is not None else "?"
        seconds = [r["seconds"] for r in rows if r.get("seconds") is not None]
        print(f"{model:24} {mean('word_error'):8.0%} {mean('missed'):7.0%} {mean('invented'):7.0%} "
              f"{sum(len(r['missed_numbers']) for r in rows):8} "
              f"{sum(len(r['invented_numbers']) for r in rows):7} "
              f"{f'{table[0]}/{table[1]}' if table[1] else '-':>7} "
              f"{f'{arrow[0]}/{arrow[3]}' if arrow[3] else '-':>7} {arrow[1]:7} {arrow[2]:7} "
              f"{f'{sum(seconds) / len(seconds):.0f}' if seconds else '-':>6} {gpu:>6}")
        kinds = defaultdict(list)
        for r in rows:
            kinds[r["kind"]].append(r["missed"])
        if len(kinds) > 1:
            print("    missed words by kind: " + ", ".join(
                f"{k} {sum(v) / len(v):.0%}" for k, v in sorted(kinds.items())))


def agree_folders(folder, first, second):
    """Save the agreed text of two readers' saved outputs as results/agree_<first>+<second>."""
    names = [re.sub(r"[^\w.-]", "_", m) for m in (first, second)]
    a, b = (folder / "results" / n for n in names)
    out = folder / "results" / f"agree_{names[0]}+{names[1]}"
    out.mkdir(parents=True, exist_ok=True)
    for saved in sorted(a.glob("*.md")):
        if (b / saved.name).exists():
            (out / saved.name).write_text(agree(saved.read_text(encoding="utf-8"),
                                                (b / saved.name).read_text(encoding="utf-8")),
                                          encoding="utf-8")
    print(f"Saved agreed text in {out}. Run --rescore to compare it with the single readers.")


def rescore(folder):
    """Score saved outputs again, for example after correcting an answer key."""
    summary = {}
    for out in sorted(p for p in (folder / "results").iterdir() if p.is_dir()):
        print(f"\n=== {out.name} ===")
        rows = []
        for saved in sorted(out.glob("*.md")):
            truth = folder / saved.name
            if truth.exists():
                result = score(truth.read_text(encoding="utf-8"), saved.read_text(encoding="utf-8"))
                result.update(page=saved.stem, kind=saved.stem.split("-")[0], seconds=None)
                print_page(result)
                rows.append(result)
        summary[out.name] = {"pages": rows}
    print_summary(summary)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("models", nargs="*")
    parser.add_argument("--folder", type=Path, default=HERE / "data/ocr_test")
    parser.add_argument("--zoom", type=float, default=1.0,
                        help="scale the saved pictures before sending (pictures are saved at 2x)")
    parser.add_argument("--prompt", type=Path, help="file holding a different instruction")
    parser.add_argument("--add", nargs=3, metavar=("PDF", "PAGE", "NAME"))
    parser.add_argument("--rescore", action="store_true", help="score saved outputs, run no model")
    parser.add_argument("--scan", metavar="NAME", help="add a poor-scan copy of a test page")
    parser.add_argument("--pages", default="*", help="run only pages matching this, e.g. 'table-*'")
    parser.add_argument("--agree", nargs=2, metavar=("MODEL", "MODEL"),
                        help="keep only what two models' saved outputs agree on")
    args = parser.parse_args()

    if args.agree:
        return agree_folders(args.folder, *args.agree)
    if args.scan:
        return make_scan(args.scan, args.folder)
    if args.rescore:
        return rescore(args.folder)
    if args.add:
        return add_page(args.add[0], int(args.add[1]), args.add[2], args.folder)
    pages = sorted(args.folder.glob(f"{args.pages}.png"))
    if not args.models or not pages:
        sys.exit(f"Give at least one model, and put page pictures in {args.folder} "
                 "(try --folder ocr_samples for the included example).")
    prompt = args.prompt.read_text(encoding="utf-8") if args.prompt else PROMPT

    summary = {}
    with ollama():
        for model in args.models:
            print(f"\n=== {model} ===")
            out = args.folder / "results" / re.sub(r"[^\w.-]", "_", model)
            out.mkdir(parents=True, exist_ok=True)
            rows, gpu = [], None
            for page in pages:
                png = page.read_bytes()
                if args.zoom != 1.0:
                    png = resized(png, args.zoom)
                started = time.time()
                try:
                    text = read_page(model, png, prompt)
                except OSError as error:  # includes timeouts and a dropped connection
                    print(f"  {page.stem}: failed ({error})")
                    continue
                seconds = time.time() - started
                gpu = gpu if gpu is not None else on_gpu(model)
                (out / f"{page.stem}.md").write_text(text, encoding="utf-8")
                truth = page.with_suffix(".md")
                if not truth.exists():
                    print(f"  {page.stem}: {seconds:.0f} s, no answer key, output saved")
                    continue
                result = score(truth.read_text(encoding="utf-8"), text)
                result.update(page=page.stem, kind=page.stem.split("-")[0], seconds=seconds)
                rows.append(result)
                print_page(result)
            unload(model)
            summary[model] = {"pages": rows, "on_gpu": gpu}
    print_summary(summary)
    (args.folder / "results" / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8")
    print("Read the saved outputs too: scores cannot tell a harmless spacing change from a wrong word.")


if __name__ == "__main__":
    main()
