"""Caption files and zips waiting in one folder (Downloads unless changed), to be offered to the
student.

Only files ending .vtt, .srt, .txt or .zip directly in that folder are looked at: of a caption
file only its start, for a caption time, and of a zip only the names inside it, for a document
or caption file. Nothing is added from here: server.py adds a file when the
student asks. The folder and the files turned down are kept in data/watch.json.
"""
import json
import os
import threading
from pathlib import Path

import transcript
import unzip
from search import DATA

HEAD_BYTES = 4096  # a caption file has its first time well within this
LONG_BYTES = 1 << 20
MAX_TURNED_DOWN = 1000
_lock = threading.RLock()  # requests run at the same time, and each change rewrites the file
_looked = {}  # (path, size, time changed) -> whether it is one to offer


def default_folder():
    return Path.home() / "Downloads"


def _load():
    try:
        saved = json.loads((DATA / "watch.json").read_text(encoding="utf-8"))
        folder, turned_down = saved["folder"], saved["turned_down"]
        if not (folder is None or isinstance(folder, str)) or not isinstance(turned_down, list):
            raise TypeError
        return saved
    except FileNotFoundError:
        return {"folder": None, "turned_down": []}  # None: the default; "": not watching
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("The watched folder setting could not be read: watch.json in the data "
                         "folder is damaged.") from None


def _save(saved):
    DATA.mkdir(parents=True, exist_ok=True)
    part = DATA / "watch.json.part"
    part.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    os.replace(part, DATA / "watch.json")


def folder():
    """The folder watched, or None if the student turned watching off."""
    chosen = _load()["folder"]
    return default_folder() if chosen is None else Path(chosen) if chosen else None


def set_folder(text):
    """Watch this folder from now on; an empty text stops watching."""
    if not isinstance(text, str):
        raise ValueError("The request could not be read.")
    text = text.strip().strip('"').strip()  # Windows' "Copy as path" adds quotes
    if text:
        path = Path(text).expanduser()
        if not path.is_absolute():
            raise ValueError("Give the folder's full path.")
        if not path.is_dir():
            raise ValueError("There is no folder at that path.")
        text = str(path)
    with _lock:
        _save({**_load(), "folder": text})


def looks_like_captions(head):
    """Whether this holds a caption time with words under it."""
    encoding = "utf-16" if head[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    lines = head.decode(encoding, errors="ignore").splitlines()
    for i, line in enumerate(lines[:-1]):
        after = lines[i + 1].strip()
        # Without blank lines, the number of the next caption sits under a time with no words.
        numbered = after.isdigit() and i + 2 < len(lines) and transcript.TIMING.match(lines[i + 2])
        if transcript.TIMING.match(line) and after and not numbered and not transcript.TIMING.match(after):
            return True
    return False


def _key(path, status):
    return [str(path), status.st_size, status.st_mtime_ns]


def offered(where):
    """(path, status) of each file in the folder that could be added, newest first. OSError if the folder
    cannot be listed; a file that cannot be read is passed over."""
    found = []
    with os.scandir(where) as entries:
        for entry in entries:
            zipped = unzip.is_zip(entry.name)
            if not (zipped or transcript.is_captions(entry.name)):
                continue
            try:
                if not entry.is_file():
                    continue
                path = Path(entry.path)
                status = path.stat()
                key = tuple(_key(path, status))
                if key not in _looked and zipped:
                    _looked[key] = unzip.worth_offering(path)
                elif key not in _looked:
                    with path.open("rb") as file:
                        head = file.read(HEAD_BYTES)
                        found_words = looks_like_captions(head)
                        # Captions with no words at the start may have some further on.
                        if not found_words and len(head) == HEAD_BYTES and b"-" in head:
                            found_words = looks_like_captions(head + file.read(LONG_BYTES))
                        _looked[key] = found_words
            except OSError:
                continue
            if _looked[key]:
                found.append((path, status))
    return sorted(found, key=lambda item: item[1].st_mtime_ns, reverse=True)


def waiting():
    """The files in the watched folder that have not been turned down."""
    where = folder()
    if where is None:
        return []
    turned_down = _load()["turned_down"]
    return [(path, status) for path, status in offered(where)
            if _key(path, status) not in turned_down]


def find(name):
    """The waiting file of this name. Only a file that was offered can be asked for."""
    for path, _ in waiting():
        if path.name == name:
            return path
    raise ValueError(f"{name} is no longer in the watched folder.")


def turn_down(name):
    """Do not offer this file again, unless it changes."""
    with _lock:
        path = find(name)
        saved = _load()
        saved["turned_down"] = (saved["turned_down"] + [_key(path, path.stat())])[-MAX_TURNED_DOWN:]
        _save(saved)
