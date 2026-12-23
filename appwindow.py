"""Show the app in a window of its own, and tell when that window has been closed.

The window is Microsoft Edge (or Chrome) in "app mode": no tabs or address bar, and its own
taskbar entry. Nothing has to be installed. The page in it holds one request open
(/api/window); when no page has held one for a few seconds, the window is gone."""

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

NAME = "ask-my-notes"  # what /api/app answers, so that a second start knows the app is there
GRACE = 5  # seconds without a window before quitting; a reload takes less
ARRIVE = 30  # seconds a window just asked for is given to open
FIRST_ARRIVE = 120  # the same at a start, when the browser may be setting up its profile
BEAT = 1  # seconds between the signs of life that show a window has gone
# Edge otherwise signs a new profile in with the Windows account and syncs that account's
# history and passwords into it.
NO_ACCOUNT = ("--disable-features=msImplicitSignin", "--disable-sync")


def find_browser():
    """Edge or Chrome, or None. Edge comes first: Windows 11 has it."""
    for root in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        for exe in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            if os.environ.get(root) and (path := Path(os.environ[root]) / exe).is_file():
                return str(path)
    names = ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser")
    return next((found for name in names if (found := shutil.which(name))), None)


def open_window(address, profile):
    """Open the app in a window of its own. False if there is no browser that can do it.
    The window has its own browser profile, so that it is not merged into a browser already
    open and keeps its settings between starts."""
    browser = find_browser()
    if not browser:
        return False
    try:
        subprocess.Popen([browser, f"--app={address}/?window", f"--user-data-dir={profile}",
                          "--no-first-run", "--no-default-browser-check", *NO_ACCOUNT],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, start_new_session=os.name != "nt")
    except OSError:
        return False
    return True


def running(address):
    """Whether the app already answers at this address."""
    try:
        with urllib.request.urlopen(f"{address}/api/app", timeout=2) as reply:
            return json.load(reply).get("app") == NAME
    except (OSError, ValueError, AttributeError):
        return False


def close(address, seconds=30):
    """Ask the running app to close. None once it has, or else why it has not."""
    request = urllib.request.Request(f"{address}/api/quit", method="POST",
                                     headers={"X-Footnote": "1"})
    try:
        with urllib.request.urlopen(request, timeout=10):
            pass
    except urllib.error.HTTPError as error:
        try:
            return str(json.load(error)["error"])
        except (OSError, ValueError, KeyError, TypeError):
            return "Close its window."
    except OSError:
        pass  # it may have closed while being asked: see below
    until = time.monotonic() + seconds
    while running(address):
        if time.monotonic() >= until:
            return "It did not close. Close its window."
        time.sleep(BEAT)
    return None


class Windows:
    """The open windows. "Closed" is none open and none expected."""

    def __init__(self):
        self.quitting = threading.Event()  # set to tell the open pages to close themselves
        self.lock = threading.Lock()
        self.count = 0
        self.until = 0.0  # not closed before this time

    def expect(self, seconds=ARRIVE):
        with self.lock:
            self.until = max(self.until, time.monotonic() + seconds)

    def hold(self, write):
        """Count one window for as long as write() keeps succeeding."""
        with self.lock:
            self.count += 1
            self.until = 0.0  # the window that was expected has arrived
        try:
            while not self.quitting.is_set():
                write(b": open\n\n")
                self.quitting.wait(BEAT)
            write(b"event: quit\ndata: \n\n")
        except OSError:  # the window was closed or reloaded
            pass
        finally:
            with self.lock:
                self.count -= 1
            self.expect(GRACE)

    def closed(self):
        with self.lock:
            return not self.count and time.monotonic() >= self.until


def quit_when_closed(server, windows, busy):
    """Stop the server once no window is left (or none ever came), but not while busy is held:
    a file being added is finished first. Call windows.expect() before starting this."""
    while True:
        time.sleep(BEAT)
        if windows.closed() and not busy.locked():
            server.shutdown()
            return
