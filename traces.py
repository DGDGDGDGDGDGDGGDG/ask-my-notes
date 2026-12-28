"""A record of the steps behind each question asked in the app, kept in data/traces.json.

It shows where an answer went wrong: the passages found, what the model wrote, which check
passed or refused it, how long each step took and the full error if something failed. It stays
on this computer: nothing searches it, answers from it or sends it anywhere.

Recording only watches. It never changes an answer, and a trace that cannot be saved is lost
without breaking the question.
"""
import contextlib
import json
import os
import sys
import threading
import time
import traceback
import uuid

MAX_TRACES = 200  # the oldest are dropped beyond this
_lock = threading.Lock()  # each change rewrites the file
_current = threading.local()  # the trace of the question this thread is answering


def _path():
    from search import DATA  # search records its own step, so it cannot be imported at the top
    return DATA / "traces.json"


def load():
    """The saved traces, oldest first. A damaged file is read as empty: nothing in it is precious."""
    try:
        saved = json.loads(_path().read_text(encoding="utf-8"))["traces"]
        return [t for t in saved if isinstance(t, dict) and isinstance(t.get("id"), str)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def log(text):
    """Write an error to the terminal or data/app.log. On a full disk that write fails too, and it
    must not take the answer, or the reply saying what went wrong, with it."""
    with contextlib.suppress(OSError, ValueError):  # ValueError: the stream is closed
        print(text, file=sys.stderr)


def _part(path):
    return path.with_name(path.name + ".part")


def _save(saved):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = _part(path)
    try:
        part.write_text(json.dumps({"traces": saved}), encoding="utf-8")
        os.replace(part, path)
    except BaseException:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)  # it holds bits of the notes
        raise


def get(wanted):
    found = next((t for t in load() if t["id"] == wanted), None)
    if not found:
        raise ValueError("That trace is no longer saved. Only the last "
                         f"{MAX_TRACES} are kept, and clearing removes them.")
    return found


def clear():
    with _lock:
        _path().unlink(missing_ok=True)
        _part(_path()).unlink(missing_ok=True)  # left if the app stopped partway through a save


def active():
    return getattr(_current, "record", None) is not None


def note(title, text="", passages=None):
    """Add a step to the trace being recorded, if there is one. "seconds" is the time since the
    step before, so it is how long this one took."""
    record = getattr(_current, "record", None)
    if record is None:
        return
    try:
        now = time.monotonic()
        step = {"title": title, "text": str(text), "seconds": round(now - record["last"], 2)}
        if passages:
            step["passages"] = passages
        record["last"] = now
        record["steps"].append(step)
    except Exception:  # recording must never break an answer
        log(traceback.format_exc())


@contextlib.contextmanager
def recording(question):
    """Record the steps taken while answering question. Yields a dict whose "id" is set once the
    trace has been saved. An error is recorded, saved and raised again."""
    record = {"steps": [], "last": time.monotonic()}
    started, when, saved = record["last"], time.strftime("%Y-%m-%d %H:%M"), {"id": None}
    _current.record = record
    try:
        yield saved
    except BaseException as error:  # library code exits with a message
        note(f"Error: {error or type(error).__name__}", traceback.format_exc())
        raise
    finally:
        _current.record = None
        try:
            entry = {"id": uuid.uuid4().hex[:12], "time": when, "question": question,
                     "seconds": round(time.monotonic() - started, 1), "steps": record["steps"]}
            with _lock:
                _save((load() + [entry])[-MAX_TRACES:])
            saved["id"] = entry["id"]
        except Exception as error:
            log(f"{when} The trace of a question was not saved: {error}")
