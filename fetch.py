"""Downloading the sound of one lecture from a link, with yt-dlp, to be transcribed.

With Ollama's model downloads aside, this is the only part of the app that reaches the
internet, and only when the student asks. yt-dlp itself reads the chosen browser's sign-in
cookies and sends them to the site; the app does not read, keep or log them, or the link,
and no password is asked for. Copy protection (DRM) is not worked around.
"""
import collections
import contextlib
import os
import re
import shutil
import signal
import subprocess
import threading
from pathlib import Path
from urllib.parse import urlparse

import jobs
import transcript
from ollama_service import NO_WINDOW

DATA = Path(__file__).parent / "data"
BROWSERS = {"firefox": "Firefox", "chrome": "Chrome", "edge": "Edge", "brave": "Brave"}
MAX_BYTES = 4 * 1024 * 1024 * 1024
HINT = ("Install the packages in requirements-transcribe.txt into the Python the converter uses "
        "(see README, Transcribing).")
PROGRESS = re.compile(r"^PROGRESS\s+([\d.]+)%")
lock = threading.RLock()
current = {}  # the last download: state, percent, error, note, name, process, thread, stop


def _folder():
    return DATA / "downloading"


def check():
    """Raise ValueError if yt-dlp is not installed."""
    result = subprocess.run([jobs.python(), "-P", "-c", "import yt_dlp"],
                            capture_output=True, timeout=120,
                            creationflags=NO_WINDOW)
    if result.returncode:
        raise ValueError(f"The downloader (yt-dlp) is not installed. {HINT}")


def command(link, browser, folder):
    """The yt-dlp command. It is run without a shell, and the link comes after "--" so that
    it can never be read as an option."""
    cookies = ["--cookies-from-browser", browser] if browser else []
    return [jobs.python(), "-P", "-m", "yt_dlp",
            "--ignore-config", "--no-cache-dir", "--encoding", "utf-8", "--no-color",
            "--newline", "--progress-template", "download:PROGRESS %(progress._percent_str)s",
            "--socket-timeout", "30", "--downloader", "native", "--no-mtime",
            # One lecture only: not a whole list of them, and not a stream that never ends.
            "--no-playlist", "--playlist-items", "1", "--match-filters", "!playlist_index & !is_live",
            "--max-filesize", str(MAX_BYTES), "--windows-filenames",
            "-f", "ba/b", "-P", str(folder), "-o", "%(title).80B.%(ext)s", *cookies, "--", link]


def valid(link, browser):
    """The link to use, or ValueError."""
    link = (link or "").strip()
    try:
        parsed = urlparse(link)
        host = parsed.hostname
    except ValueError:
        parsed = host = None
    if not host or parsed.scheme != "https" or any(c.isspace() for c in link) or len(link) > 4000:
        raise ValueError("Paste a whole link that starts with https.")
    if browser and browser not in BROWSERS:
        raise ValueError("Choose a browser from the list.")
    return link


def explain(output, browser):
    """What to tell the student when yt-dlp got no file, from all it printed."""
    name = BROWSERS.get(browser, "your browser")
    errors = [line for line in output.splitlines() if line.startswith("ERROR")
              or "CookieLoadError" in line]
    # Only its errors are searched for reasons: a lecture's title is printed elsewhere.
    text = "\n".join(errors).casefold()

    def said(*words):
        return any(word in text for word in words)

    def printed(words):
        return words in output.casefold()

    if said("drm"):
        return ("Download not available: this video is copy-protected (DRM), and the app does not "
                "work around that.")
    if said("could not copy", "database is locked"):
        return (f"{name}'s cookies are locked. Close {name} completely (check the system tray) and "
                "try again, or sign in with Firefox and choose it.")
    if said("dpapi", "failed to decrypt"):
        return (f"{name} does not let other programs read its sign-in. Sign in to the lecture site "
                "in Firefox and choose Firefox.")
    if said("cookies database", "failed to load cookies", "cookieloaderror"):
        return (f"Could not read {name}'s cookies. Check that {name} is installed and you have "
                "signed in with it, or choose another browser.")
    if said("registered users", "use --cookies", "login required", "log in", "sign in",
            "http error 401", "http error 403", "private video"):
        if not browser:
            return "Not signed in: the site asks for a login. Choose the browser you are signed in with."
        return (f"Not signed in, or download not available. Sign in to the site in {name}, play the "
                "lecture once there, and try again. If it still fails, downloading may be turned off "
                "for this lecture.")
    if printed("[download] downloading playlist"):
        return "That link is for a list of videos. Paste the link of one lecture."
    if printed("larger than max-filesize"):
        return "Download not available: the file is larger than 4 GB."
    if printed("does not pass filter"):
        return "Download not available: this is a live stream. Try again when the recording is posted."
    if said("unsupported url", "no video formats found"):
        return (f"No video was found at that link. If the page needs a login, sign in with {name} "
                "first, and paste the link of the lecture's own page.")
    if said("http error 404"):
        return "Download not available: the site says there is nothing at that link."
    if said("unable to download webpage", "getaddrinfo", "timed out", "connection"):
        return "Could not reach the site. Check the internet connection and the link."
    detail = re.sub(r"https?://\S+", "(link)", errors[-1][6:].strip())[:300] if errors else ""
    return "Download not available. " + (f"The downloader said: {detail}" if detail else "")


def _kill(process):
    """End yt-dlp and anything it started."""
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                           capture_output=True, timeout=30, creationflags=NO_WINDOW)
        else:
            os.killpg(process.pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        process.kill()


def start(link, browser, finish):
    """Download in the background. finish(path) takes the file and returns what to say."""
    link = valid(link, browser)
    with lock:
        if current.get("state") == "running":
            raise ValueError("A lecture is already being downloaded. Wait for it, or stop it first.")
        clear()
        folder = _folder()
        folder.mkdir(parents=True, exist_ok=True)
        current.clear()
        current.update(state="running", percent=None, error=None, note=None, name=None,
                       process=None, stop=threading.Event())
        thread = current["thread"] = threading.Thread(
            target=_work, args=(link, browser, folder, current["stop"], finish), daemon=True)
        thread.start()


def _work(link, browser, folder, stop, finish):
    update = {"state": "failed"}
    try:
        with lock:
            if stop.is_set():
                return
            process = current["process"] = subprocess.Popen(
                command(link, browser, folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                # yt-dlp copies the browser's cookies to a temporary file. A stopped run
                # cannot remove it, so it goes where the app always clears up.
                env={**os.environ, **{key: str(folder) for key in ("TMPDIR", "TEMP", "TMP")}},
                start_new_session=os.name != "nt", creationflags=NO_WINDOW)
        output = collections.deque(maxlen=200)
        with process.stdout:
            for line in process.stdout:
                if found := PROGRESS.match(line):
                    current["percent"] = float(found[1])
                    # A size the site did not give beforehand is only known as it arrives.
                    if sum(p.stat().st_size for p in folder.iterdir() if p.is_file()) > MAX_BYTES:
                        output.append("File is larger than max-filesize")
                        _kill(process)
                else:
                    output.append(line.rstrip())
        code = process.wait()
        if stop.is_set():
            return
        files = [p for p in folder.iterdir() if p.is_file() and transcript.is_media(p.name)]
        others = [p for p in folder.iterdir() if p.is_file() and not transcript.is_media(p.name)]
        if not code and not files and others:
            update["error"] = (f"Download not available: the site gave a {others[0].suffix} file, "
                               "which the app cannot play or transcribe.")
        elif code or len(files) != 1:
            update["error"] = explain("\n".join(output), browser)
        else:
            name, note = finish(files[0])
            update = {"state": "done", "name": name, "note": note}
    except Exception as error:
        update["error"] = str(error) or type(error).__name__
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        with lock:
            if current.get("stop") is stop and not stop.is_set():
                current.update(update)


def clear():
    """Stop a running download, delete what it saved, and forget how the last one ended."""
    with lock:
        stop, process, thread = (current.get(key) for key in ("stop", "process", "thread"))
        running = current.get("state") == "running"
        if running:
            stop.set()
            if process:
                _kill(process)
    if running:
        thread.join(timeout=30)
    with lock:
        current.clear()
        shutil.rmtree(_folder(), ignore_errors=True)


def status():
    with lock:
        return {key: current.get(key) for key in ("state", "percent", "error", "note", "name")}
