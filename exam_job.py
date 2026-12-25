"""Run exam_mode.py for the app's Exam mode dialog, and keep what it says for the page.

It runs as a program of its own, so removing from the app is the same code, with the same
list and the same checks, as removing from a command window. It waits for the word typed in
the dialog; if the app closes first, it reads no word and deletes nothing."""
import codecs
import os
import re
import secrets
import subprocess
import sys
import threading

import exam_mode
from ollama_service import NO_WINDOW

ASK = "@@ask"  # the line exam_mode.py --app prints when it waits for a word
KEPT_LINES = 2000
CODES = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")  # ollama pull draws its progress with these

lock = threading.Lock()
current = {"phase": "idle", "action": None, "ok": None, "looking": False}
lines = []
process = None
held = None  # (action, run) while a typed word waits for the models to finish loading


def add(line):
    line = CODES.sub("", line).rstrip()
    if not line:
        return
    words = line.split()
    # A progress line replaces the one before it, such as "pulling abc... 40%".
    if "%" in line and lines and "%" in lines[-1] and lines[-1].split()[:2] == words[:2]:
        lines[-1] = line
    else:
        lines.append(line)
        del lines[:-KEPT_LINES]
    if line.startswith("Exam mode check, "):
        current["checked"] = True


def follow(running, ended):
    """Read what the program says until it ends."""
    decode = codecs.getincrementaldecoder("utf-8")("replace").decode
    text = ""
    while chunk := running.stdout.read1(4096):
        *whole, text = re.split(r"[\r\n]", text + decode(chunk))
        with lock:
            for line in whole:
                if line == ASK:
                    current["phase"] = "ask"
                else:
                    add(line)
    code = running.wait()
    running.stdout.close()
    with lock:
        add(text)
        current.update(phase="done", ok=code == 0)
    ended()


def command(action):
    words = [action] if action == "check" else [action, "--app"]
    return [sys.executable, "-B", "-u", str(exam_mode.APP / "exam_mode.py"), *words]


def start(action, ended=lambda: None):
    """Start "remove", "reinstall" or "check". ended() is called once it has finished.
    Each start is a new run, so that a word typed for one list cannot answer a later one."""
    global process
    with lock:
        if current["phase"] in ("working", "ask"):
            raise ValueError("Exam mode is already doing something.")
        lines.clear()
        process = subprocess.Popen(command(action), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        current.update(phase="working", action=action, ok=None, checked=False, looking=action in ("remove", "check"),
                       run=secrets.token_hex(4))
        threading.Thread(target=follow, args=(process, ended), daemon=True).start()


def asking(run):
    """Whether the run that a word was typed for is still waiting for it."""
    with lock:
        return current["phase"] == "ask" and current.get("run") == run


def answer(word, ended=None, run=None):
    """Give the waiting program the word. ended, if given, is also called when it finishes.
    run, if given, must still be the one waiting."""
    with lock:
        if current["phase"] != "ask" or run not in (None, current.get("run")):
            raise ValueError("Exam mode is not waiting for an answer.")
        current["phase"] = "working"
        current["looking"] = word == "list"
        running = process
    if ended:
        def wait():
            running.wait()
            ended()
        threading.Thread(target=wait, daemon=True).start()
    try:
        running.stdin.write(f"{word}\n".encode("utf-8"))
        running.stdin.flush()
    except OSError:
        pass  # it has ended: follow() says how


def models():
    """Whether the models the app needs are here, and which recorded ones have not come back."""
    there = exam_mode.installed_models(exam_mode.model_dirs())
    installed = bool(exam_mode.find_ollama()) and all(name in there for name in exam_mode.NEEDED)
    missing = [name for name in exam_mode.read_record() if name not in there] if installed else []
    return {"installed": installed, "missing": missing}


def view():
    with lock:
        seen = dict(current, text="\n".join(lines))
        waiting = held
    # "confirm" or "reinstall" while that word waits for the models, unless its window was closed.
    seen["waiting"] = waiting[0] if waiting and (waiting[0] == "reinstall" or (
        seen["phase"] == "ask" and waiting[1] == seen.get("run"))) else None
    # What the full check found: None if this run has not ended with one.
    clear = seen["ok"] if seen["phase"] == "done" and seen.pop("checked", False) else None
    seen.pop("checked", None)
    return dict(seen, clear=clear, available=os.name == "nt", **models())
