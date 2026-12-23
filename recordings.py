"""Recordings of the computer's sound, made by record.py in a process of its own.

Each is a folder in data/recording/. One that has ended, whether by Stop or because the app
or the computer stopped, is kept there until the student saves it as a file or deletes it.
"""
import contextlib
import json
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

import jobs
import record
from ollama_service import NO_WINDOW

DATA = Path(__file__).parent / "data"
WORKER = Path(__file__).parent / "record.py"
START_SECONDS = 30
lock = threading.RLock()
current = {}  # the one running: id, process, status, thread


def command(*args):
    return [jobs.python(), str(WORKER), *args]


def check():
    """Raise ValueError saying what is missing if recording cannot work here."""
    result = subprocess.run(command("--check"), capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=300,
                            creationflags=NO_WINDOW)
    if result.returncode:
        lines = result.stderr.strip().splitlines()
        raise ValueError(lines[-1] if lines else "The recorder could not be started.")


def _root():
    return DATA / "recording"


def start():
    """Start recording. Returns once sound is being captured, or raises with the reason."""
    check()
    with lock:
        if current:
            raise ValueError("A recording is already running.")
        identity = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        folder = _root() / identity
        folder.mkdir(parents=True)
        with (folder / "log.txt").open("wb") as log:
            process = subprocess.Popen(command(str(folder)), stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=log, text=True,
                                       encoding="utf-8", errors="replace",
                                       creationflags=NO_WINDOW)
        heard = threading.Event()
        thread = threading.Thread(target=_listen, args=(process, folder, heard), daemon=True)
        current.update(id=identity, process=process, status={}, thread=thread)
        thread.start()
    if not heard.wait(START_SECONDS):
        process.kill()
    thread.join(timeout=0 if process.poll() is None else 10)
    with lock:
        if current.get("process") is process and current["status"]:
            return
    thread.join(timeout=10)
    lines = []
    if folder.exists():
        lines = (folder / "log.txt").read_text(encoding="utf-8", errors="replace").strip().splitlines()
    if folder.exists() and not record.length(folder):
        shutil.rmtree(folder, ignore_errors=True)  # nothing was heard: only the log is in it
    raise ValueError(lines[-1][:500] if lines else "The recorder did not start.")


def _listen(process, folder, heard):
    """Keep the latest report of the running recorder until it ends."""
    for line in process.stdout:
        try:
            status = json.loads(line)
        except ValueError:
            continue
        with lock:
            if current.get("process") is process:
                current["status"] = status
        heard.set()
    process.wait()
    process.stdout.close()
    with lock:
        if current.get("process") is process:
            current.clear()
    heard.set()


def stop():
    """Stop the running recording, if any. It is then waiting to be saved."""
    with lock:
        if not current:
            return
        process, thread = current["process"], current["thread"]
    try:
        process.stdin.write("stop\n")
        process.stdin.close()
    except (OSError, ValueError):
        pass  # it has already ended, or another call is stopping it
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()  # what it wrote is kept
    thread.join(timeout=10)


def _kept():
    """{id: folder} for every recording that has ended and holds sound."""
    found = {}
    with lock:
        for folder in sorted(_root().glob("*")):
            if folder.name == current.get("id") or not folder.is_dir():
                continue
            if _done(folder).exists():  # saved or deleted, but some of it could not be removed
                _remove(folder)
            elif record.parts(folder) and not record.in_use(folder):  # another copy's, if in use
                found[folder.name] = folder
    return found


def folder_of(identity):
    """The folder of an ended recording. Only ids the app holds: never a path from a request."""
    folder = _kept().get(identity)
    if not folder:
        raise ValueError("That recording is no longer there.")
    return folder


def _done(folder):
    return folder.with_name(folder.name + ".done")


def _remove(folder):
    shutil.rmtree(folder, ignore_errors=True)
    if not folder.exists():
        with contextlib.suppress(OSError):
            _done(folder).unlink(missing_ok=True)


def discard(identity):
    """Delete an ended recording. It is marked first, so that if a file in it cannot be
    removed just now, what is left is never offered as a shorter recording."""
    with lock:
        folder = folder_of(identity)
        _done(folder).touch()
        _remove(folder)


def state():
    """For the page: what is being recorded now, and what is waiting to be saved."""
    with lock:
        running = dict(current.get("status") or {}) if current else None
        found = _kept()
    kept = []
    for identity, folder in found.items():
        meta = record.read_meta(folder)
        try:
            when = datetime.fromisoformat(meta["started"])
        except (KeyError, TypeError, ValueError):
            when = datetime.fromtimestamp(folder.stat().st_mtime)
        kept.append({"id": identity, "name": f"Lecture {when.day} {when:%b %Y %H.%M}",
                     "seconds": round(record.length(folder), 1),
                     "gaps": meta.get("gaps", []), "ended": meta.get("ended")})
    return {"running": running, "kept": kept}
