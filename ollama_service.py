"""Run Ollama only while it is needed, without stopping it under another program.

Several programs (and several copies of this project, and agents working by hand) may use
one Ollama server. Each signs in while it uses Ollama by creating a file named after its
process id in USERS, and removes the file when done. A program that starts the server writes
the server's process id to STARTED. The last program to finish, with no other live process
signed in, stops that server, even if another program started it. A server started some
other way (the Ollama app, a person) has no STARTED file and is never stopped automatically.
Files left by programs that ended without signing out are ignored and cleaned up, and a small
watcher started with the server stops it if the last user ends that way.

Other projects can follow the same convention: same folder, same file names. From outside
Python, run a command signed in with `python with_ollama.py <command> [args]`, and use
    python ollama_service.py stop [--any]   stop Ollama only if nobody is signed in
    python ollama_service.py status         who is signed in, and whether Ollama runs
instead of stopping Ollama by name.
"""
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

# In the user's folder, not %TEMP% or %LOCALAPPDATA%, which can differ between apps.
# Keeps a console program started from the app without one (pythonw) from opening a window.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
USERS = Path.home() / ".ollama" / "users"
STARTED = USERS / "started-server"
LOCK_WAIT = 120  # seconds to wait for another program that is starting or stopping Ollama
WATCH_EVERY = 30  # seconds between the watcher's checks
_depth = 0  # how many sign-ins are open in this process
_depth_lock = threading.Lock()


def is_running():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/version", timeout=2):
            return True
    except OSError:
        return False


# --- processes ---------------------------------------------------------------------------

ANY = "any"  # creation time of a process that exists but cannot be inspected


def created(pid):
    """When process pid was created (a number), ANY if it exists but cannot be inspected,
    or None if it is not running."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        handle = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ANY if ctypes.get_last_error() == 5 else None  # 5: access denied, but exists
        try:
            code = wintypes.DWORD()
            if not k.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:
                return None  # 259: still active
            times = [wintypes.FILETIME() for _ in range(4)]
            if not k.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return ANY
            return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        finally:
            k.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        return ANY
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return ANY


def alive(pid, when=None):
    """Whether process pid runs. Given its creation time (written in its sign-in file), also
    whether it is still that process and not a new one that was given the same id."""
    now = created(pid)
    return now is not None and (when is None or ANY in (now, when) or now == when)


def launch(args):
    """Start a background process that outlives this one, and that this one's Ctrl+C or
    closing its window does not stop."""
    if os.name != "nt":
        return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                stdin=subprocess.DEVNULL, start_new_session=True)
    # A hidden console, which child processes share. With no console at all (DETACHED_PROCESS),
    # each console program Ollama starts, such as the model runner, opens a visible window.
    flags = 0x08000000 | 0x200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    for extra in (0x01000000, 0):  # CREATE_BREAKAWAY_FROM_JOB, where the job allows it
        try:
            return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL, creationflags=flags | extra)
        except OSError:
            if not extra:
                raise


def kill(pid):
    if os.name == "nt":  # /T also stops the model processes Ollama started
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


def kill_any():
    """Stop every Ollama server, however it was started (not the Ollama tray app)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/IM", "ollama.exe"], capture_output=True, creationflags=NO_WINDOW)
    else:
        subprocess.run(["pkill", "-f", "ollama serve"], capture_output=True)


# --- the shared folder ---------------------------------------------------------------------

@contextmanager
def locked():
    """Only one program at a time may sign in or out, or start or stop Ollama. Without this,
    one program could stop Ollama just as another signs in."""
    USERS.mkdir(parents=True, exist_ok=True)
    handle = open(USERS / "lock", "a+b")  # not a digit, so never read as a sign-in
    deadline = time.time() + LOCK_WAIT
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    raise TimeoutError(f"Another program kept {USERS / 'lock'} locked.")
                time.sleep(0.2)
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()


def signed_in():
    """Process ids of live programs signed in. Files of ended ones are deleted. A file may be
    empty (written by hand) or hold its process's creation time."""
    live = []
    for entry in USERS.glob("[0-9]*"):
        if not entry.name.isdigit():
            continue
        try:
            text = entry.read_text().strip()
            when = int(text) if text.isdigit() else None
        except OSError:
            when = None
        if alive(int(entry.name), when):
            live.append(int(entry.name))
        else:
            entry.unlink(missing_ok=True)
    return live


def started_server():
    try:
        return int(STARTED.read_text().strip())
    except (OSError, ValueError):
        return None


def stop_if_unused(everything=False):
    """Stop Ollama if no live program is signed in. Call only while locked.
    Returns what happened: "in use", "stopped", "not ours" or "off"."""
    if signed_in():
        return "in use"
    pid = started_server()
    STARTED.unlink(missing_ok=True)
    if pid and alive(pid):
        kill(pid)
        return "stopped"
    if everything and is_running():
        kill_any()
        return "stopped"
    return "not ours" if is_running() else "off"


# --- using Ollama --------------------------------------------------------------------------

def _start_locked():
    if is_running():
        return
    program = shutil.which("ollama") or str(
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe")
    try:
        server = launch([program, "serve"])
    except FileNotFoundError:
        sys.exit("Ollama is not installed.")
    STARTED.write_text(str(server.pid))
    try:  # stops Ollama if the last user ends without signing out
        launch([sys.executable, str(Path(__file__).resolve()), "watch"])
    except OSError:
        pass
    for _ in range(60):
        if is_running():
            return
        time.sleep(0.5)
    kill(server.pid)
    STARTED.unlink(missing_ok=True)
    sys.exit("Ollama did not start.")


def start():
    """Start Ollama if it is off (for example because an older program stopped it)."""
    with locked():
        _start_locked()


def sign_in():
    """Say this process is using Ollama, and start it if it is off."""
    global _depth
    with _depth_lock, locked():
        (USERS / str(os.getpid())).write_text(str(created(os.getpid()) or ""))
        _depth += 1
        try:
            _start_locked()
        except BaseException:
            _depth -= 1
            if not _depth:
                (USERS / str(os.getpid())).unlink(missing_ok=True)
            raise


def sign_out():
    """Say this process is done. The last one out stops a server the convention started."""
    global _depth
    with _depth_lock:
        _depth = max(_depth - 1, 0)
        if _depth:
            return
        with locked():
            (USERS / str(os.getpid())).unlink(missing_ok=True)
            stop_if_unused()


@contextmanager
def ollama():
    """Use Ollama inside this block: start it if needed, and stop it afterwards only if a
    program following this convention started it and no other program is still using it."""
    sign_in()
    try:
        yield
    finally:
        sign_out()


def watch():
    """Run in the background beside a server the convention started; stop it once unused."""
    while True:
        time.sleep(WATCH_EVERY)
        with locked():
            pid = started_server()
            if not pid or not alive(pid):
                return  # stopped by its last user, or by someone else
            if stop_if_unused() != "in use":
                return


def main(args):
    if args[:1] == ["stop"]:
        with locked():
            done = stop_if_unused(everything="--any" in args)
        print({"in use": "Not stopped: another program is signed in (see status).",
               "stopped": "Ollama stopped.",
               "not ours": "Ollama is running but was not started by this convention, so it "
                           "was left running. Use stop --any to stop it anyway.",
               "off": "Ollama is not running."}[done])
        return 0
    if args[:1] == ["status"]:
        with locked():
            users, pid = signed_in(), started_server()
        print(f"Ollama: {'running' if is_running() else 'off'}"
              + (f", started by the convention (process {pid})" if pid else ""))
        print(f"Signed in: {', '.join(map(str, users)) or 'nobody'}  ({USERS})")
        return 0
    if args[:1] == ["watch"]:
        watch()
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
