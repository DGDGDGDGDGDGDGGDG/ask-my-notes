"""Audio and video files being transcribed.

A file is kept in data/uploads, and its progress in data/transcribing/<key>/. It becomes a
source only when all of it has been transcribed, so that part of a lecture is never taken
for the whole. One is transcribed at a time, by transcribe.py in a process of its own:
on the graphics card first, and if that fails, carrying on with the processor.
"""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import ingest
import transcribe
import transcript
from ollama_service import NO_WINDOW

DATA = Path(__file__).parent / "data"
WORKER = Path(__file__).parent / "transcribe.py"
DEVICES = ("cuda", "cpu")
lock = threading.RLock()
current = {}  # the one running: key, name, process, device, stop


def python():
    """The Python that has the transcriber's packages: the converter's, as requirements say."""
    converter = ingest.converter_dir()
    exe = converter / "python/python.exe" if converter else None
    return str(exe) if exe and exe.exists() else sys.executable


def command(*args):
    return [python(), str(WORKER), *args]


def check():
    """Raise ValueError saying what is missing if transcribing cannot work here."""
    result = subprocess.run(command("--check"), capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=300,
                            creationflags=NO_WINDOW)
    if result.returncode:
        lines = result.stderr.strip().splitlines()
        raise ValueError(lines[-1] if lines else "The transcriber could not be started.")


def _root():
    return DATA / "transcribing"


def _write(folder, job):
    part = folder / (transcribe.JOB + ".part")
    with part.open("w", encoding="utf-8") as file:
        file.write(json.dumps(job, indent=2, ensure_ascii=False))
        file.flush()
        os.fsync(file.fileno())  # a saved recording is listed by this file alone
    os.replace(part, folder / transcribe.JOB)


def held():
    """{file name: (job folder, job)} for every unfinished file."""
    found = {}
    for path in _root().glob(f"*/{transcribe.JOB}"):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            job = json.loads(path.read_text(encoding="utf-8"))
            found[job["name"]] = (path.parent, job)
    return found


def _get(name):
    found = held().get(name)
    if not found:
        raise ValueError("That file is no longer waiting to be transcribed.")
    return found


def add(name, media, digest, subject=None):
    """Record a new job for a file already saved at media. digest is of its contents."""
    with lock:
        folder = _root() / digest
        folder.mkdir(parents=True, exist_ok=True)
        _write(folder, {"name": name, "media": str(media), "digest": digest,
                        "subject": subject, "error": None})


def start(name, finish):
    """Transcribe, or carry on. finish(name, job, segments, duration) makes the source."""
    with lock:
        folder, job = _get(name)
        if current:
            if current["name"] == name:
                return
            raise ValueError(f"{current['name']} is being transcribed. Wait for it, or stop it first.")
        _write(folder, dict(job, error=None))
        stop = threading.Event()
        current.update(name=name, process=None, device=DEVICES[0], stop=stop, finishing=False)
        thread = threading.Thread(target=_work, args=(folder, job, stop, finish), daemon=True)
        current["thread"] = thread
        thread.start()


def _work(folder, job, stop, finish):
    error = None
    try:
        for device in DEVICES:
            if transcribe.read_segments(folder)[2]:  # all done already: only finishing is left
                break
            with lock:
                if stop.is_set():
                    return
                current["device"] = device
                with (folder / "log.txt").open("wb") as log:
                    process = current["process"] = subprocess.Popen(
                        command(str(folder), "--device", device, "--parent", str(os.getpid())),
                        stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                        creationflags=NO_WINDOW)
            code = process.wait()
            if stop.is_set():
                return
            if code == 0 and transcribe.read_segments(folder)[2]:
                error = None
                break
            lines = (folder / "log.txt").read_text(encoding="utf-8", errors="replace").strip().splitlines()
            error = lines[-1][:500] if lines else f"The transcriber stopped (code {code})."
        if not error:
            segments, duration, _ = transcribe.read_segments(folder)
            with lock:
                if stop.is_set():
                    return
                current["finishing"] = True
            finish(job["name"], job, segments, duration)
            shutil.rmtree(folder, ignore_errors=True)
    except BaseException as problem:  # library code exits with a message
        error = str(problem) or type(problem).__name__
    finally:
        with lock:
            if error and folder.exists():
                with contextlib.suppress(OSError):
                    _write(folder, dict(job, error=error))
            current.clear()


def stop(name=None):
    """Stop the one running (only if it is called name, when given). What was done is kept."""
    with lock:
        if not current or (name is not None and current["name"] != name):
            return
        if current["finishing"]:
            raise ValueError("It is nearly done: the source is being made.")
        current["stop"].set()
        process, thread = current["process"], current["thread"]
        if process:
            process.kill()
    thread.join(timeout=30)


def discard(name):
    """Forget an unfinished file and delete what was saved of it."""
    stop(name)
    with lock:
        folder, job = _get(name)
        shutil.rmtree(folder)
        Path(job["media"]).unlink(missing_ok=True)


def listed():
    """Every unfinished file, for the page: how far it is and what it is doing."""
    with lock:
        running = dict(current)
        found = held()
    rows = []
    for name, (folder, job) in sorted(found.items()):
        segments, duration, _ = transcribe.read_segments(folder)
        if running.get("name") == name:
            state = "finishing" if running["finishing"] else "running"
        else:
            state = "failed" if job.get("error") else "stopped"
        rows.append({"name": name, "state": state, "total": duration,
                     "done": segments[-1]["end"] if segments else 0,
                     "device": running.get("device") if state == "running" else None,
                     "error": job.get("error") if state == "failed" else None})
    return rows
