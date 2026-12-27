"""Runs the converter's inbox watcher, in the converter's Python, so that a file stopped partway
(to save the battery, or by hand) and converted again goes into the "PDF check" folder begun for
it, not a second one. Nothing is deleted.

A folder counts as begun only if this watcher made it and never finished its file, the file is
unchanged, and it is still that very folder, not a new one under its name."""
import hashlib
import json
import os
import runpy
import stat
import sys
from pathlib import Path


def _identity(folder):
    try:
        found = os.lstat(folder)
    except OSError:
        return None
    return [found.st_dev, found.st_ino] if stat.S_ISDIR(found.st_mode) else None


def remember(convert, inbox, record):
    """record: the file listing the folders begun and not finished."""
    new_folder, finished = convert.new_folder, inbox.record

    def load():
        try:
            held = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return held if isinstance(held, dict) else {}

    def save(held):
        try:  # not being able to remember only means a second folder later
            part = record.with_name(record.name + ".part")
            part.write_text(json.dumps(held), encoding="utf-8")
            os.replace(part, record)
        except OSError:
            pass

    def begin(source):
        key, digest = str(source), hashlib.sha256(source.read_bytes()).hexdigest()
        held = load()
        begun = held.get(key)
        if begun and begun["digest"] == digest:
            folder = source.with_name(begun["folder"])
            if _identity(folder) == begun["identity"]:
                return folder
        folder = new_folder(source)
        held[key] = {"digest": digest, "folder": folder.name, "identity": _identity(folder)}
        save(held)
        return folder

    def finish(folder, name, *result):
        finished(folder, name, *result)
        held = load()
        if held.pop(str(folder / name), None):
            save(held)

    convert.new_folder, inbox.record = begin, finish


def main(inbox_path, folder, record):
    tool = inbox_path.parent
    # The converter's modules, not the app's of the same names. Take out only the app's folder: the
    # converter's bundled Python does not add it, and its first entry is the standard library.
    app = Path(__file__).resolve().parent
    sys.path[:] = [str(tool), *(entry for entry in sys.path if Path(entry).resolve() != app)]
    sys.argv = [str(inbox_path), folder, "--watch"]
    # A converter without these is run as it is.
    if not all(part in (tool / name).read_text(encoding="utf-8", errors="replace")
               for name, part in (("convert.py", "def new_folder("), ("inbox.py", "def record("))):
        runpy.run_path(str(inbox_path), run_name="__main__")
        return
    import convert
    import inbox
    remember(convert, inbox, record)
    inbox.main()


if __name__ == "__main__":  # the converter's worker processes import this file again
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
