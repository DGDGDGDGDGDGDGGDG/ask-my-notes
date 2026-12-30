"""Reads the page pictures of added files after the files are listed, so that questions can be
asked meanwhile. A file waiting has pictures.WAITING in its folder, so that closing the app loses
nothing: each page read is saved, and reading carries on the next time.

It only uses the computer while nothing else does. A page being read is given up as soon as a
question, a file or anything else takes the app's busy lock, and is read again afterwards."""
import json
import threading
import time

import pictures
import switch
from ingest import structured_pages

QUIET = 20  # seconds after a question before reading starts again: a follow-up finds its model loaded
RETRY = 60  # seconds before trying again when nothing can be read, as when Ollama will not start
# Seconds before each further try at pages that failed. After the last, they are left, still marked
# as not read, until the app is opened again: a picture that always fails must not loop.
RETRIES = (60, 300, 900)

# Held while a page is being read. Whatever removes a file or unloads the models takes busy, so
# that reading stops, and then this, to know that it has.
lock = threading.Lock()


class Stop(BaseException):
    """The app is closing."""


class Gone(BaseException):
    """The file is no longer waiting, as when it was removed."""


class NoModel(RuntimeError):
    """Ollama could not be made ready. No page failed, so this does not count as a try."""


class Queue:
    """waiting(): [(name, folder)] of the files waiting. hold(): why reading must wait, in words
    for the student, or "" if only for a moment, or None to go ahead. interrupted(): whether a
    page being read must be given up. sign_in(): make Ollama ready. finish(name): put what was
    read into the file's passages; False to be asked again later."""

    def __init__(self, waiting, hold, interrupted, sign_in, finish):
        self.waiting, self.hold, self.interrupted = waiting, hold, interrupted
        self.sign_in, self.finish = sign_in, finish
        self.closing = threading.Event()
        self.current = None  # (folder, the step reached)
        self.failed = {}  # folder: (not before, tries, why, mark)

    def state(self, folder):
        """What the page says about a waiting file."""
        paused = self.hold()
        if paused:
            return {"step": None, "paused": paused}
        now = self.current
        if now and now[0] == folder:
            return {"step": now[1], "paused": None}
        failed = self.failed.get(folder)
        return {"step": None, "paused": failed[2] if failed else None}

    def gate(self, folder, work):
        """Run work(stop) once the computer is free, again each time stop() cut it short."""
        while True:
            if self.closing.is_set():
                raise Stop
            if self.hold() is not None:
                self.closing.wait(0.2)
                continue
            with lock:
                if self.hold() is not None:  # changed while the lock was being taken
                    continue
                if not (folder / pictures.WAITING).exists():
                    raise Gone
                try:
                    self.sign_in()
                except switch.Off:
                    continue
                except (Exception, SystemExit) as error:
                    # Not a page that failed: nothing can be read, so the file keeps waiting.
                    raise NoModel(str(error)) from error
                try:
                    return work(lambda: self.closing.is_set() or self.interrupted())
                except (pictures.Interrupted, switch.Off):
                    pass

    def read(self, name, folder):
        """Read the rest of one file's pictures, then finish it. False if some were not read."""
        pages = json.loads((folder / pictures.WAITING).read_text(encoding="utf-8"))["pages"]
        texts = {r["page"]: r["text"] for r in structured_pages(folder)}

        def progress(step):
            self.current = folder, step

        pictures.read_pictures(folder / "source.pdf", folder, texts, pages, progress,
                               gate=lambda work: self.gate(folder, work))
        progress("Adding what was read to your notes")
        while not self.finish(name, folder):
            if self.closing.wait(0.2):
                raise Stop
        return not (folder / pictures.WAITING).exists()

    def step(self):
        """Read the next file that can be read. False if there is none, or reading must wait."""
        if self.hold() is not None:
            return False
        for name, folder in self.waiting():
            try:
                mark = (folder / pictures.WAITING).stat().st_mtime_ns
            except OSError:
                continue
            until, tries, _, marked = self.failed.get(folder, (0, 0, None, mark))
            if marked != mark:  # removed and added again
                until, tries = 0, 0
            if time.monotonic() < until:
                continue
            before = pictures.read_so_far(folder)
            try:
                if self.read(name, folder):
                    self.failed.pop(folder, None)
                    return True
                error = "some could not be read"
            except Gone:
                return True
            except NoModel as failure:
                print(f"The pictures in {name} were not read: {failure}")
                self.failed[folder] = (time.monotonic() + RETRY, tries,
                                       f"reading stopped, and is tried again: {failure}", mark)
                return True
            except (Exception, SystemExit) as failure:  # ollama_service and ingest end with sys.exit
                error = str(failure)
            finally:
                self.current = None
            # A try that got further starts the count again.
            tries = 1 if pictures.read_so_far(folder) > before else tries + 1
            print(f"The pictures in {name} were not all read (try {tries}): {error}")
            if tries > len(RETRIES):
                until, why = float("inf"), (f"{error}, after several tries. Close and reopen the app "
                                            "to try again, or remove the file and add it again.")
            else:
                until, why = time.monotonic() + RETRIES[tries - 1], f"{error}. It is tried again later."
            self.failed[folder] = until, tries, why, mark
            return True
        return False

    def run(self):
        while not self.closing.is_set():
            try:
                if not self.step():
                    self.closing.wait(1)
            except Stop:
                return
            except (Exception, SystemExit) as error:  # must not end the loop
                print(f"Could not look for pictures to read: {error}")
                self.closing.wait(RETRY)

    def close(self):
        """Stop, and wait for a page being read to be given up."""
        self.closing.set()
        if lock.acquire(timeout=10):
            lock.release()
