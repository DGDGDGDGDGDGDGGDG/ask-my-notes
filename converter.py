"""The converter (markdown-everything), run from the app: its graphics card setting, converting a
file to Markdown without adding it as a source, and its watched folder.

No model is used. What is converted here does not become a source and is not searched."""
import contextlib
import hashlib
import json
import os
import shutil
import signal
import subprocess
import threading
from pathlib import Path

import ingest
import pdfdoc
import power
from ollama_service import NO_WINDOW

GPU_VARIABLE = "MARKDOWN_OCR_GPU"  # the converter reads it, so every run it starts follows it
# What the converter reads, as far as it is offered here.
KINDS = (".pdf", ".docx", ".doc", ".odt", ".rtf", ".pptx", ".ppt", ".xlsx", ".xlsm", ".xls",
         ".csv", ".tsv", ".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".bmp", ".webp",
         ".html", ".htm", ".epub")
# Says which card the converter would use, in the converter's own Python.
PROBE = """
import json, sys
sys.path.insert(0, sys.argv[1])
try:
    import ocr_guard
    if not hasattr(ocr_guard, "choose_card"):
        raise ValueError("this converter is too old. Update it.")
    if sys.platform != "win32":
        raise ValueError("it needs Windows.")
    import onnxruntime
    if "DmlExecutionProvider" not in onnxruntime.get_available_providers():
        raise ValueError("the package onnxruntime-directml is not installed for the converter.")
    print(json.dumps({"card": ocr_guard.choose_card()[1]}))
except Exception as error:
    print(json.dumps({"problem": str(error)}))
"""
LIST = "To check.md"  # the list the converter's inbox.py writes, over any file of that name
LIST_STARTS = "# To check when convenient"  # how its own list begins
# Starts the converter's watcher: see there.
SHIM = Path(__file__).resolve().with_name("inbox_watch.py")
# Runs the watcher and ends it, with its helpers, when the app's end of the pipe closes: to stop
# watching, and also when the app was killed and could not. It exits only after the watcher has.
GUARD = """
import os, signal, subprocess, sys, threading
watcher = subprocess.Popen([sys.executable, *sys.argv[1:]], stdin=subprocess.DEVNULL)
if os.name != "nt":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)  # for this one to outlast its own group
ending = threading.Event()
def end_with_the_app():
    while os.read(0, 1024):
        pass
    ending.set()
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(watcher.pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        os.killpg(0, signal.SIGTERM)
end = threading.Thread(target=end_with_the_app, daemon=True)
end.start()
code = watcher.wait()
if ending.is_set():
    end.join()
sys.exit(code)
"""

# "paused": the folder to watch again once the battery saver no longer holds it; "problem": why
# that did not work.
_watch = {"process": None, "folder": None, "gpu": False, "paused": None, "problem": ""}
_watch_lock = threading.Lock()


def _load(data):
    try:
        saved = json.loads((data / "converter.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _save(data, **changes):
    data.mkdir(parents=True, exist_ok=True)
    part = data / "converter.json.part"
    part.write_text(json.dumps({**_load(data), **changes}), encoding="utf-8")
    os.replace(part, data / "converter.json")


def apply(data):
    """Put the saved graphics card choice into effect. With none saved, what the computer is set
    to already is left alone."""
    gpu = _load(data).get("gpu")
    if isinstance(gpu, bool):
        os.environ[GPU_VARIABLE] = "1" if gpu else "0"


def set_gpu(data, on):
    if type(on) is not bool:
        raise ValueError("The request could not be read.")
    _save(data, gpu=on)
    apply(data)


def _found():
    """The converter's folder, or ValueError saying what is wrong."""
    converter = ingest.converter_dir()
    if not converter:
        raise ValueError("No converter is set: put its folder in converter_path.txt.")
    if not (converter / "convert.py").is_file():
        raise ValueError(f"The converter is not in {converter}. Correct converter_path.txt.")
    if not Path(ingest.converter_python(converter)).is_file():
        raise ValueError(f"The converter in {converter} has no Python to run it with.")
    return converter


def graphics_card():
    """{"card": name} if the converter can use a graphics card, else {"problem": why}."""
    converter = _found()
    try:
        result = subprocess.run(
            [ingest.converter_python(converter), "-c", PROBE, converter],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            creationflags=NO_WINDOW)
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return {"problem": "the converter could not be asked."}


def _gpu_on():
    return os.environ.get(GPU_VARIABLE) == "1"


def _last_words(data):
    """The last line the watcher wrote, which says why if it failed."""
    try:
        with open(data / "converter-watch.log", "rb") as log:
            log.seek(max(0, log.seek(0, os.SEEK_END) - 4000))
            lines = log.read().decode("utf-8", errors="replace").strip().splitlines()
    except OSError:
        return ""
    return lines[-1].strip()[:300] if lines else ""


def view(data):
    """What the page shows. It does not run the converter."""
    try:
        folder, problem = str(_found()), ""
    except ValueError as error:
        folder, problem = "", str(error)
    with _watch_lock:
        process = _watch["process"]
        running = process is not None and process.poll() is None
        stopped = process is not None and not running
        paused = _watch["paused"]
        where = _watch["folder"] if running else paused
        problem_again = _watch["problem"]
        old_gpu = running and _watch["gpu"] != _gpu_on()
    return {"folder": folder, "problem": problem,
            "gpu": _gpu_on(),
            "watching": running or paused is not None, "watch_paused": paused is not None,
            "watch_stopped": stopped or bool(problem_again),
            "watch_said": problem_again or (_last_words(data) if stopped else ""),
            "watch_old_gpu": old_gpu,  # the running watcher still has the other setting
            "watch_folder": where or _load(data).get("watch_folder")
            or str(Path.home() / "Desktop" / "Convert Inbox")}


def convert(data, name, content):
    """Convert one file into data/converted. Returns where the Markdown is and the converter's
    own line about what to check."""
    name = Path(name).name
    if ":" in name or Path(name).suffix.casefold() not in KINDS:
        raise ValueError("The converter cannot read that kind of file.")
    converter = _found()
    identity = hashlib.sha256(name.encode("utf-8") + b"\0" + content).hexdigest()[:12]
    folder = data / "converted" / identity
    shutil.rmtree(folder, ignore_errors=True)  # converting again starts afresh
    folder.mkdir(parents=True)
    try:
        source = folder / name
        source.write_bytes(content)
        if source.suffix.casefold() == ".pdf" and (problem := pdfdoc.problem(source)):
            raise ValueError(f"Could not convert {name}: {problem}")
        # An empty input: the converter must never wait for someone to type a password.
        result = subprocess.run(
            [ingest.converter_python(converter), converter / "convert.py", source],
            input="", capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=NO_WINDOW)
        made = [path for path in folder.glob("*.md") if path.is_file()]
        if result.returncode or not made:
            lines = (result.stdout.strip() or result.stderr.strip()).splitlines()
            said = next((line for line in lines if line.startswith("Could not convert")),
                        lines[-1] if lines else "the converter failed.")
            raise ValueError(said)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    with made[0].open(encoding="utf-8", errors="replace") as text:
        note = text.readline().lstrip("> ").strip()
    card_failed = "Graphics card OCR failed" in result.stderr  # and the processor took over
    return {"id": identity, "name": made[0].name, "note": note, "folder": str(folder),
            "used_card": "Graphics card OCR: using" in result.stderr and not card_failed,
            "card_failed": card_failed}


def converted(data, identity):
    """(file name, bytes) of the Markdown made under this id."""
    if not (identity.isascii() and identity.isalnum()):
        raise ValueError("The request could not be read.")
    made = sorted((data / "converted" / identity).glob("*.md"))
    if not made:
        raise ValueError("That file is no longer there. Convert it again.")
    return made[0].name, made[0].read_bytes()


def start_watch(data, folder):
    """Start the converter's inbox watcher on a folder. It runs until stopped or the app closes."""
    if not isinstance(folder, str) or not folder.strip():
        raise ValueError("Type the folder to watch.")
    where = Path(folder.strip().strip('"')).expanduser()
    if not where.is_absolute():
        raise ValueError("Type the folder's full path.")
    if where.resolve().is_relative_to(data.resolve()):
        raise ValueError("Choose a folder outside the app's own data.")
    _found()
    try:
        where.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise ValueError("That folder cannot be made or read.") from None
    if (where / LIST).exists() and not _is_converters_list(where / LIST):
        raise ValueError(f'That folder has a file of your own called "{LIST}", which the converter '
                         "would replace. Rename it or choose another folder.")
    with _watch_lock:
        _stop()
        _watch.update(paused=None, problem="")
        if power.saving():
            _watch["paused"] = str(where)
        else:
            _launch(data, where)
    _save(data, watch_folder=str(where))


def _launch(data, where):
    """Call while holding _watch_lock."""
    converter = _found()
    data.mkdir(parents=True, exist_ok=True)
    with open(data / "converter-watch.log", "w", encoding="utf-8") as log:
        _watch["process"] = subprocess.Popen(
            [ingest.converter_python(converter), "-c", GUARD, SHIM, converter / "inbox.py", where,
             data.resolve() / "converter-unfinished.json"],
            stdin=subprocess.PIPE, stdout=log, stderr=log, creationflags=NO_WINDOW,
            env={**os.environ, "PYTHONIOENCODING": "utf-8:replace"},
            start_new_session=os.name != "nt")
    _watch["folder"] = str(where)
    _watch["gpu"] = _gpu_on()


def hold(data, on):
    """Pause the watcher while on, and start it again afterwards. A file it was converting is
    converted again then, as the converter records a file only once it is done, into the same
    "PDF check" folder (see inbox_watch.py)."""
    with _watch_lock:
        process = _watch["process"]
        if on and process is not None and process.poll() is None:
            _stop()
            _watch["paused"] = _watch["folder"]
        elif not on and _watch["paused"] is not None:
            where, _watch["paused"] = _watch["paused"], None
            try:
                _launch(data, Path(where))
            except (OSError, ValueError) as error:
                _watch["problem"] = str(error)


def _is_converters_list(path):
    try:
        with path.open(encoding="utf-8-sig", errors="replace") as text:
            return text.readline().startswith(LIST_STARTS)
    except OSError:
        return False


def _stop():
    """Call while holding _watch_lock."""
    process, _watch["process"] = _watch["process"], None
    if process is None:
        return
    process.stdin.close()  # GUARD then ends the watcher and its helpers
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                               capture_output=True, creationflags=NO_WINDOW)
            else:
                os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=10)


def stop_watch():
    with _watch_lock:
        _stop()
        _watch.update(paused=None, problem="")
