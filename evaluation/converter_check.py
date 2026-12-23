"""Does a converter (markdown-everything) change make Ask My Notes worse?

Usage: python evaluation/converter_check.py questions.json [more.json ...]
           [--files FOLDER] [--converter FOLDER] [--answers] [--save]

The questions are those evaluate.py reads, each with "source", the file it is about. The
files are converted again, into a temporary folder, and compared with a saved baseline.
The first run saves the baseline; --save replaces it. Exit status 1 means something got worse or a
file could not be read, and 2 that nothing did but some questions, new or edited since the baseline
was saved, were not compared.

Without --answers no model is used: for each question, are the expected words still in the
text of the right page, and is that page among the first five by exact-word search? The app
also searches by meaning and reads pictures, neither of which this sees.
With --answers (needs Ollama) pictures are read and each question is answered, as in the app.

--files      folder holding the documents. Default: the PDFs already added to the app.
--converter  the converter to try. Default: the one the app uses.

Baselines, and the picture readings reused between runs, are saved in data/converter_check/.
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).parent.parent
sys.path.insert(0, str(APP))
import evaluate  # noqa: E402
import ingest  # noqa: E402
import pictures  # noqa: E402
import search  # noqa: E402
import transcript  # noqa: E402
from ollama_service import ollama  # noqa: E402

SAVED = APP / "data/converter_check"
# From best to worst; a move to a later place is worse. "gave up" says nothing, so it is
# better than a wrong answer, even a labelled one.
ANSWERABLE = ["correct", "right but unverified", "gave up", "wrong, labelled", "WRONG"]
UNANSWERABLE = ["refused", "guessed, labelled", "INVENTED"]


def key(item):
    """A question edited since the baseline counts as a new one."""
    parts = [item.get(name) for name in ("source", "question", "history", "page", "expect")]
    return json.dumps(parts, ensure_ascii=False)


def load_questions(paths):
    """The questions that the converter can affect: caption files do not go through it."""
    found = {}
    for path in paths:
        for item in json.loads(Path(path).read_text(encoding="utf-8")):
            source = item.get("source")
            if item.get("page") is not None and not source:
                sys.exit(f'Give "source" (the file) for: {item["question"]}')
            if not (source and transcript.is_captions(source)):
                found[key(item)] = item
    return list(found.values())


def find_files(names, folder):
    """{file name: its path}, from the folder or else from the PDFs added to the app."""
    if folder:
        paths = {name: Path(folder).resolve() / name for name in names}
    else:
        added = search.notes()
        paths = {name: added[name][0] / "source.pdf" for name in names
                 if name in added and name.lower().endswith(".pdf")}
    missing = [name for name in names if name not in paths or not paths[name].is_file()]
    if missing:
        sys.exit(f"Not found: {', '.join(missing)}. Give --files with the folder that holds them "
                 "(Word and PowerPoint files always need it).")
    return paths


def git(folder, *args):
    result = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def version(folder):
    """What to call a copy of the code: its commit, or else a fingerprint of its files."""
    if commit := git(folder, "rev-parse", "--short", "HEAD"):
        return commit + ("+changes" if git(folder, "status", "--porcelain", "--untracked-files=no") else "")
    code = b"".join(p.read_bytes() for p in sorted(Path(folder).glob("*.py")))
    return "files " + hashlib.sha256(code).hexdigest()[:8]


def use_converter(folder):
    current = ingest.converter_dir()
    chosen = Path(folder).resolve() if folder else current
    if not chosen or not (chosen / "pdf_pipeline.py").is_file():
        sys.exit("No converter found: give --converter, or set converter_path.txt.")
    if not (chosen / "python/python.exe").exists() and current:
        os.environ.setdefault("PDF_CONVERTER_PYTHON", str(ingest.converter_python(current)))
    os.environ["PDF_CONVERTER_DIR"] = str(chosen)
    return chosen


def convert(paths, work):
    """Convert every file afresh into the work folder. Returns the names that failed."""
    ingest.DATA = search.DATA = work / "data"
    failed = []
    for name, path in paths.items():
        copy = work / "files" / name
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, copy)
        data = copy.read_bytes()
        out = ingest.folder_for(name, data)
        # A PDF page looks the same whatever converts it, so its picture is read only once.
        # Word and PowerPoint pages are drawn from a copy the converter makes: read again.
        readings = SAVED / "pictures" / hashlib.sha256(data).hexdigest()[:16]
        keep = copy.suffix.lower() == ".pdf"
        if keep and readings.is_dir():
            shutil.copytree(readings, out, dirs_exist_ok=True)
        print(f"Converting {name}", flush=True)
        log = io.StringIO()
        try:
            with contextlib.redirect_stdout(log):
                ingest.ingest(copy)
        except (Exception, SystemExit) as error:
            print(f"  could not be read: {error}")
            failed.append(name)
        if unread := [line for line in log.getvalue().splitlines() if line.startswith("Some pictures were not read")]:
            print(f"  {unread[0]}")
            failed.append(name)
        if name not in failed:
            made = out / "passages.json"
            passages = json.loads(made.read_text(encoding="utf-8")) if made.exists() else []
            if not any(p["text"].strip() for p in passages):
                print("  converted to no text")
                failed.append(name)
        if keep:
            for reading in out.glob("pictures*.json"):
                readings.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(reading, readings / reading.name)
    return failed


def rank(results, item):
    return next((n for n, (_, p) in enumerate(results, 1)
                 if (p["source"], p["page"]) == (item["source"], item["page"])), None)


def measure(questions, failed, answers):
    """{question key: what was found for it}"""
    passages = [p for _, group in search.notes().values() for p in group]
    if answers:
        passages, vectors = search.load_index()
    got = {}
    for item in questions:
        source, page = item.get("source"), item.get("page")
        if source in failed:
            got[key(item)] = {"unread": True}
            continue
        result = {}
        if page is not None:
            here = " ".join(p["text"] for p in passages if (p["source"], p["page"]) == (source, page))
            result["words"] = evaluate.says(here, item["expect"])
        if answers:
            outcome, _, results, _ = evaluate.score(item, passages, vectors)
            result["outcome"] = outcome
        elif page is not None and not item.get("history"):  # a follow-up needs the model to read it
            own = [p for p in passages if p["source"] == source]
            scores = search.keyword_scores(item["question"], own)
            results = search.best([(s, p) for s, p in zip(scores, own) if s > 0], search.TOP_K, search.PER_PAGE)
        else:
            results = None
        if page is not None and results is not None:
            result["rank"] = rank(results, item)
        got[key(item)] = result
    return got


def changes(before, after):
    """(what got worse, what got better) between two results for one question."""
    if after.get("unread"):
        return ([] if before.get("unread") else ["the file could not be read"]), []
    if before.get("unread"):
        return [], ["the file can be read again"]
    worse, better = [], []
    for name, lost, gained in (("words", "expected words are no longer on the page", "expected words are back"),
                               ("rank", "right page is no longer found", "right page is now found")):
        if name in before and name in after and bool(before[name]) != bool(after[name]):
            (worse if before[name] else better).append(lost if before[name] else gained)
    old, new = before.get("outcome"), after.get("outcome")
    if old and new and old != new:
        order = ANSWERABLE if old in ANSWERABLE else UNANSWERABLE
        (worse if order.index(new) > order.index(old) else better).append(f"answer: {old} -> {new}")
    return worse, better


def totals(results):
    read = [r for r in results.values() if not r.get("unread")]
    parts = []
    for name, label in (("words", "expected words on the page"), ("rank", "right page found")):
        values = [r[name] for r in read if name in r]
        if values:
            parts.append(f"{label} {sum(map(bool, values))}/{len(values)}")
    outcomes = [r["outcome"] for r in read if "outcome" in r]
    parts += [f"{name} {outcomes.count(name)}" for name in ANSWERABLE + UNANSWERABLE if name in outcomes]
    if unread := len(results) - len(read):
        parts.append(f"not read {unread}")
    return ", ".join(parts)


def compare(questions, baseline, now):
    """Print the differences; return (questions that got worse, questions not compared)."""
    worse_count, unknown = 0, 0
    for item in questions:
        k = key(item)
        if k not in baseline:
            unknown += 1
            continue
        worse, better = changes(baseline[k], now[k])
        worse_count += bool(worse)
        for label, notes in (("WORSE", worse), ("better", better)):
            if notes:
                where = f"{item.get('source') or 'all files'} p{item.get('page') or '-'}"
                print(f"{label}: {where}: {item['question']} ({'; '.join(notes)})")
    return worse_count, unknown


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--files")
    parser.add_argument("--converter")
    parser.add_argument("--answers", action="store_true")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    questions = load_questions(args.questions)
    names = sorted({q["source"] for q in questions if q.get("source")})
    if not names:
        sys.exit("No questions about a PDF, Word or PowerPoint file.")
    paths = find_files(names, args.files)
    converter = use_converter(args.converter)
    now_version = {"converter": version(converter), "app": version(APP)}
    print(f"Converter {now_version['converter']}, app {now_version['app']}")
    if not args.answers:
        pictures.MODEL = "off"
    saved = SAVED / ("baseline-answers.json" if args.answers else "baseline-search.json")
    baseline = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else None
    data = ingest.DATA, search.DATA
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work, ollama() if args.answers else contextlib.nullcontext():
            failed = convert(paths, Path(work))
            if len(failed) == len(names):
                sys.exit("No file could be read, so there is nothing to compare.")
            results = measure(questions, failed, args.answers)
    finally:
        ingest.DATA, search.DATA = data

    print(f"\nNow: {totals(results)}")
    worse = unknown = 0
    if baseline:
        was = baseline["version"]
        print(f"Baseline (converter {was['converter']}, app {was['app']}): {totals(baseline['results'])}")
        if was["app"] != now_version["app"]:
            print("The app has changed too, so a difference may not be the converter's.")
        worse, unknown = compare(questions, baseline["results"], results)
        if worse:
            print(f"{worse} questions got worse.")
        if unknown:
            print(f"{unknown} questions are new or edited since the baseline, so they were not compared; "
                  "--save adds them.")
        elif not worse:
            print("Nothing got worse.")
    if args.save or not baseline:
        if failed:
            print("Baseline not saved: not every file could be read.")
            return 1
        SAVED.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps({"version": now_version, "results": results}, indent=1,
                                    ensure_ascii=False), encoding="utf-8")
        print(f"Saved as the baseline: {saved}")
    if worse or failed:
        return 1
    return 2 if unknown and not args.save else 0


if __name__ == "__main__":
    sys.exit(main())
