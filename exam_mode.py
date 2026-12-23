"""Exam mode: take local language models off this Windows computer, and put them back.

In Ask My Notes, press "Exam mode". From a command window:
python exam_mode.py [remove | reinstall | check]
With no word, it sees what is there and offers what fits.

remove deletes Ollama, every Ollama model (added by this app or not), any model a browser
downloaded into the app's own window and loose copies of the files surya-test is made from.
It first shows the models, sizes and other things it will delete, and every file if asked. A
file that was not on that list, or that changed since, is left and reported.
reinstall downloads the models again and remakes surya-test. Notes, sources and settings are kept, as are the
speech-to-text and file-reading models, which are not language models. It then says what is
gone, what is left and what it did not look at. It never says the computer is clean.
"""
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import appwindow  # noqa: E402
import ollama_service  # noqa: E402
from ollama_service import NO_WINDOW  # noqa: E402

ADDRESS = "http://127.0.0.1:8400"
NEEDED = ["nomic-embed-text:latest", "qwen3.5:4b"]  # what the app asks for, always put back
RECORD = APP / "data/exam_mode.json"  # which models to download again
REPORT = APP / "data/exam_mode_report.txt"
BUILD = APP / "data/exam_mode_build"  # downloads, only while a model is being made
# Models made on the computer from published files, so reinstall can make them again. The files
# are taken from one fixed revision and must have this size and SHA-256.
REBUILT = {"surya-test:latest": {
    "url": "https://huggingface.co/datalab-to/surya-ocr-2.5-gguf/resolve/"
           "bb8e8dc4ee1dd3609bf31b3f738d70589ffb7ec2/",
    "files": {
        "surya-2.5.gguf":
            (1180178976, "45fa3e587cf5a475f06e949fbe40e67b759dbcee1830e7effbcb172445d4b6bf"),
        "surya-2.5-mmproj.gguf":
            (207345920, "f245dbf784cf73683a273a37fefae0d0d7983b083a5d2fecf9309476f861f659")},
    "modelfile": "FROM ./surya-2.5.gguf\nFROM ./surya-2.5-mmproj.gguf\nPARAMETER temperature 0\n"
                 "PARAMETER num_ctx 12288\n"}}
# Ollama's list of models: newer versions write the first, older ones the second.
LISTS = ("manifests-v2", "manifests")
PARTS = ("blobs", *LISTS)  # its own folders inside a model folder
# The names Ollama gives the files in "blobs", whole, half downloaded or being written.
BLOB = re.compile(r"sha256-(?:[0-9a-f]{64}(?:-partial(?:-\d+)?)?|\d+)", re.I)
PUBLIC_HOSTS = ("registry.ollama.ai", "ollama.com")
# Folders where Chrome and Edge keep the language model they download for web pages.
BROWSER_MODELS = ("OptGuideOnDeviceModel", "EdgeLLMOnDeviceModel")


def home():
    return Path.home()


def env_path(name):
    """A folder named by an environment variable, or one that does not exist."""
    return Path(os.environ.get(name) or home() / f"no-{name}")


def program_dir():
    return env_path("LOCALAPPDATA") / "Programs/Ollama"


def saved_variable(name):
    """OLLAMA_MODELS as Windows has it saved, which a window opened earlier may not have."""
    if os.name != "nt":
        return []
    import winreg
    found = []
    for root, key in ((winreg.HKEY_CURRENT_USER, "Environment"),
                      (winreg.HKEY_LOCAL_MACHINE,
                       r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(root, key) as handle:
                found.append(os.path.expandvars(winreg.QueryValueEx(handle, name)[0]))
        except OSError:
            pass
    return found


def app_setting():
    """The model folder chosen in the Ollama app's own settings, if any."""
    database = env_path("LOCALAPPDATA") / "Ollama/db.sqlite"
    if not database.is_file():
        return []
    import sqlite3
    try:
        link = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
        try:
            return [row[0] for row in link.execute("SELECT models FROM settings") if row[0]]
        finally:
            link.close()
    except sqlite3.Error:
        return []


def model_dirs():
    named = [os.environ.get("OLLAMA_MODELS"), *saved_variable("OLLAMA_MODELS"), *app_setting()]
    folders = [default_dir(), *(Path(n) for n in [*named, *read_record("folders")] if n)]
    return list(dict.fromkeys(folders))


def default_dir():
    return home() / ".ollama/models"


def unseen(folder):
    """True if a model folder could not be looked in, so nothing is known about what it holds.
    A missing default folder only means no models; a missing chosen one may be on a drive
    that is not connected."""
    try:
        os.listdir(folder)
        for part in PARTS:
            if (folder / part).exists():
                os.listdir(folder / part)
    except FileNotFoundError:
        return folder != default_dir() or os.path.lexists(folder)
    except OSError:
        return True
    return False


def holds_models(folder, part):
    return (folder / part).is_dir() and any(p.is_file() for p in (folder / part).rglob("*"))


def model_lists(folders):
    """(name, list file) of each model, read from disk so the server need not run."""
    for root in (folder / part for folder in folders for part in LISTS):
        for path in root.rglob("*") if root.is_dir() else []:
            parts = path.relative_to(root).parts
            if not path.is_file() or len(parts) != 4:
                continue
            host, owner, name, tag = parts
            if host in PUBLIC_HOSTS:
                yield f"{name}:{tag}" if owner == "library" else f"{owner}/{name}:{tag}", path
            else:
                yield f"{host.replace('%3A', ':')}/{owner}/{name}:{tag}", path


def installed_models(folders):
    return sorted({name for name, _ in model_lists(folders)})


def model_size(folders, wanted):
    """Bytes of one model, or 0 if its list files do not say."""
    largest = 0
    for name, path in model_lists(folders):
        if name != wanted:
            continue
        try:
            listed = json.loads(path.read_bytes())
            parts = [*listed.get("layers", []), listed.get("config") or {}]
            largest = max(largest, sum(int(part.get("size", 0)) for part in parts))
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return largest


def read_record(key="models"):
    try:
        return list(json.loads(RECORD.read_text(encoding="utf-8"))[key])
    except (OSError, ValueError, KeyError, TypeError):
        return []


def write_record(models, folders=None, replace=False):
    """Add to the models recorded before, so that removing twice forgets nothing; with replace,
    keep only these. folders, if given, replaces the chosen model folders still to be cleared."""
    record = {"models": sorted({*([] if replace else read_record()), *models}),
              "folders": read_record("folders") if folders is None else [str(f) for f in folders]}
    RECORD.parent.mkdir(parents=True, exist_ok=True)
    RECORD.write_text(json.dumps(record, indent=1), encoding="utf-8")


def run(args):
    """Run a command, showing its output; its exit code, or None if it could not be started."""
    try:
        return subprocess.run(args).returncode
    except OSError:
        return None


def stop_ollama():
    if os.name == "nt":  # the tray app first, or it starts the server again
        for image in ("ollama app.exe", "ollama.exe"):
            subprocess.run(["taskkill", "/T", "/F", "/IM", image], capture_output=True,
                           creationflags=NO_WINDOW)
    ollama_service.STARTED.unlink(missing_ok=True)


def uninstall():
    """Run Ollama's own uninstaller, then delete what it left of the program."""
    program = program_dir()
    uninstaller = program / "unins000.exe"
    if uninstaller.is_file():
        print("Uninstalling Ollama...")
        run([str(uninstaller), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        for _ in range(120):  # it can return before it has finished
            if not uninstaller.is_file():
                break
            time.sleep(1)
    stop_ollama()
    shutil.rmtree(program, ignore_errors=True)


def browser_models(root):
    return [p for name in BROWSER_MODELS for p in root.rglob(name) if p.is_dir()] if root.is_dir() else []


def files_in(root):
    return sorted(Path(folder) / name for folder, _, names in os.walk(root) for name in names)


def ollama_file(folder, path):
    """True if a file in a model folder is one that Ollama made. A chosen folder may be shared."""
    part, *rest = path.relative_to(folder).parts
    if part == "blobs":
        return len(rest) == 1 and bool(BLOB.fullmatch(path.name))
    if part == "metadata":  # Ollama's notes on each model file
        return len(rest) == 1 and bool(re.fullmatch(r"sha256-[0-9a-f]+\.json", path.name, re.I))
    if path.name.startswith(".manifest-"):
        return True
    if len(rest) != 4:
        return False
    try:
        if path.is_symlink():
            return bool(BLOB.fullmatch(os.path.basename(os.readlink(path))))
        return path.stat().st_size < 1 << 20 and "schemaVersion" in json.loads(path.read_bytes())
    except (OSError, ValueError, TypeError):
        return False


def seen_as(path):
    info = path.lstat()
    return info.st_size, info.st_mtime_ns


def extra_folders():
    """Folders outside Ollama's that may hold a model: the app window's, and a left download."""
    return [*browser_models(APP / "data/.window-profile"), BUILD]


def to_delete(folders):
    """Each file to delete from these model folders and the extra ones, as it is now."""
    paths = [path for folder in folders for part in (*PARTS, "metadata")
             for path in files_in(folder / part) if ollama_file(folder, path)]
    paths += [path for root in extra_folders() for path in files_in(root)]
    found = {}
    for path in paths:
        try:
            found[path] = seen_as(path)
        except OSError:
            pass  # not listed, so not deleted
    return found


def delete_listed(files, copies, folders):
    """Delete only what was listed and is still the same, then the folders that leaves empty."""
    tops = {*(f / part for f in folders for part in (*PARTS, "metadata")), *extra_folders()}
    print(f"Deleting {len(files) + len(copies)} listed files...")
    gone = []
    for path, before in files.items():
        try:
            if seen_as(path) != before:
                print(f"Left, as it changed after it was listed: {path}")
                continue
            path.unlink()
            gone.append(path)
        except OSError:
            pass  # the check afterwards says what is still there
    for path in copies:
        try:
            if not is_copy(path):  # hashed again: it may have been saved over while we waited
                print(f"Left, as it changed after it was listed: {path}")
                continue
            path.unlink()
        except OSError:
            pass
    for path in gone:
        for parent in path.parents:
            try:
                parent.rmdir()  # only if empty
            except OSError:
                break
            if parent in tops:
                break
    # A chosen folder is left, even if empty: if it went, a later check could not tell it
    # from one on a drive that is not connected.
    if default_dir() in folders:
        try:
            default_dir().rmdir()
        except OSError:
            pass


def own_folders():
    """Where a person's own files are, including the copies OneDrive moves there."""
    roots = [home()]
    if os.environ.get("OneDrive"):
        roots.append(Path(os.environ["OneDrive"]))
    return [root / name for root in roots for name in ("Documents", "Desktop", "Downloads")]


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def rebuilt_files():
    return {name: check for model in REBUILT.values() for name, check in model["files"].items()}


def is_copy(path):
    """True if this is, byte for byte, a file that a rebuilt model is made from."""
    size, digest = rebuilt_files()[path.name.lower()]
    return path.stat().st_size == size and sha256(path) == digest


def loose_copies():
    """(exact copies, unreadable files) of the files a rebuilt model is made from, outside
    Ollama. Only an exact copy (name, size and SHA-256) is ever deleted, as reinstall can
    download it again."""
    wanted = rebuilt_files()
    exact, unreadable = set(), set()
    for top in [APP, converter(), *own_folders()]:
        for folder, _, files in os.walk(top) if top else []:
            for name in files:
                if name.lower() not in wanted:
                    continue
                path = Path(folder) / name
                try:
                    if is_copy(path):
                        exact.add(path)
                except OSError:
                    unreadable.add(path)
    return sorted(exact), sorted(unreadable)


def converter():
    setting = APP / "converter_path.txt"
    value = os.environ.get("PDF_CONVERTER_DIR") or (
        setting.read_text(encoding="utf-8-sig").strip() if setting.is_file() else "")
    return Path(value) if value else None


def ollama_left(folders):
    """What remains of Ollama and its models."""
    left = []
    if (program_dir() / "ollama.exe").exists():
        left.append(f"Ollama is still installed in {program_dir()}")
    elsewhere = shutil.which("ollama")
    if elsewhere and Path(elsewhere).parent != program_dir():
        left.append(f"Another copy of Ollama: {elsewhere}")
    if ollama_service.is_running():
        left.append("An Ollama server is still answering")
    for folder in folders:
        for part in PARTS:
            if holds_models(folder, part):
                left.append(f"Files remain in {folder / part}, which may be model files")
    left += [f"Browser model remains: {p}" for p in browser_models(APP / "data/.window-profile")]
    exact, unreadable = loose_copies()
    left += [f"A copy of a model file remains: {p}" for p in exact]
    left += [f"Could not read this, which may be a copy of a model file: {p}" for p in unreadable]
    if BUILD.exists():
        left.append(f"Downloaded model files may remain in {BUILD}")
    return left


def others():
    """Signs of language models that this tool does not remove."""
    local, roaming = env_path("LOCALAPPDATA"), env_path("APPDATA")
    places = {
        "LM Studio": [home() / ".lmstudio", home() / ".cache/lm-studio", local / "Programs/LM Studio"],
        "Jan": [home() / "jan", roaming / "Jan"],
        "GPT4All": [local / "nomic.ai"],
        "AnythingLLM": [roaming / "anythingllm-desktop", local / "Programs/AnythingLLM"],
    }
    found = [f"{name}: {path}" for name, paths in places.items() for path in paths if path.exists()]
    for browser in (local / "Google/Chrome/User Data", local / "Microsoft/Edge/User Data"):
        found += [f"Model downloaded by your own browser: {p}"
                  for name in BROWSER_MODELS for p in [browser / name] if p.is_dir()]
    searched = [APP, converter(), *own_folders(), home() / ".ollama", home() / ".cache",
                *model_dirs()]
    files = {p for root in searched if root and root.is_dir() for p in root.rglob("*.gguf")}
    found += [f"Model file: {p}" for p in sorted(files)]
    hub = home() / ".cache/huggingface/hub"
    for path in sorted(hub.glob("models--*")) if hub.is_dir() else []:
        if "whisper" not in path.name.lower():
            found.append(f"Downloaded model that may be a language model: {path}")
    return found


def kept():
    """Models left on purpose, because they are not language models."""
    found = []
    hub = home() / ".cache/huggingface/hub"
    found += [f"Speech-to-text model: {p}" for p in hub.glob("models--*") if "whisper" in p.name.lower()]
    folder = converter()
    packages = folder / "python/Lib/site-packages" if folder else None
    for package, what in (("faster_whisper", "Speech-to-text package (with its speech detector)"),
                          ("rapidocr", "Picture text reader (OCR) models"),
                          ("magika", "File type detection model")):
        if packages and (packages / package).is_dir():
            found.append(f"{what}: {packages / package}")
    return found


def report(folders, removed):
    """The check after removing: returns (text, whether all of Ollama is seen to be gone)."""
    missed = [f for f in folders if unseen(f)]
    folders = [f for f in folders if f not in missed]
    left = ollama_left(folders)
    lines = ["Exam mode check, " + time.strftime("%Y-%m-%d %H:%M"), ""]

    def part(title, items, empty):
        lines.extend([title, *(f"  - {item}" for item in items or [empty]), ""])

    if removed is not None:
        part("Ollama models that were here before removing:", removed, "none found")
    if left:
        part("NOT REMOVED. Deal with these before an exam:", left, "")
    else:
        part("Checked and not found:", [f"Ollama in {program_dir()} or on the PATH",
                                       "A running Ollama server",
                                       "Loose copies of the surya-test files",
                                       *(f"Model files in {f}" for f in folders)], "")
    if missed:
        part("COULD NOT LOOK in these model folders, so they are not known to be clear:",
             [f"{f} (missing or unreadable; if it is on another drive, connect it and run this again)"
              for f in missed], "")
    part("Other language models or apps found and NOT touched:", others(),
         "none found in the places looked at")
    part("Kept on purpose (not language models):", kept(), "none found")
    lines += ["This does not prove that the computer has no AI model. Only the places above were",
              "looked at. Not looked at: other drives and folders, other Windows accounts, WSL,",
              "Docker, models built into Windows, and other apps with a model inside them."]
    text = "\n".join(lines) + "\n"
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(text, encoding="utf-8")
    return text, not left and not missed


def uninstaller_removes():
    """What Ollama's own uninstaller deletes besides the program, when run without its window."""
    temp = env_path("TEMP")
    return [env_path("LOCALAPPDATA") / "Ollama", home() / ".ollama/history",
            env_path("APPDATA") / "Microsoft/Windows/Start Menu/Programs/Startup/Ollama.lnk",
            *(sorted(temp.glob("ollama*")) if temp.is_dir() else [])]


def size_of(path):
    """Bytes in a file, or in a folder's files."""
    try:
        if path.is_dir():
            return sum(size_of(file) for file in files_in(path))
        return path.lstat().st_size
    except OSError:
        return 0


def readable(size):
    return f"{size / 1e9:.1f} GB" if size >= 1e8 else f"{size / 1e6:.0f} MB"


def show_plan(models, folders, missed, files, copies, installed):
    """What will be deleted, in short."""
    print("This deletes, from this computer:")
    total = sum(size for size, _ in files.values()) + sum(map(size_of, copies))
    if installed:
        program = size_of(program_dir())
        total += program
        print(f"  - the Ollama program ({readable(program)})")
        if (program_dir() / "unins000.exe").is_file():
            extra = sum(map(size_of, uninstaller_removes()))
            total += extra
            print(f"  - its settings, logs, chat history, startup shortcut and temporary files "
                  f"({readable(extra)})")
    print("  - EVERY Ollama model, including ones you added yourself or other programs use:")
    for name in models or ["(no model names found)"]:
        size = model_size(folders, name)
        print(f"      {name}" + (f" ({readable(size)})" if size else ""))
    for folder in extra_folders():
        if any(folder in path.parents for path in files):
            print(f"  - a model or download in {folder}")
    if copies:
        print("  - these copies of model files. Reinstall does NOT put them back here:")
        for path in copies:
            print(f"      {path} ({readable(size_of(path))})")
    print(f"About {readable(total)} in all.")
    for folder in missed:
        print(f"Cannot look in {folder}, so nothing in it will be deleted.")
    shared = [f for f in folders if any(f in p.parents and not ollama_file(f, p)
                                        for part in PARTS for p in files_in(f / part))]
    for folder in shared:
        print(f"Files in {folder} that are not Ollama's are not listed and will be left.")


def show_files(files, copies, installed):
    """Every file and folder that will be deleted."""
    if installed:
        print(f"Everything in {program_dir()}")
        if (program_dir() / "unins000.exe").is_file():
            print("By Ollama's own uninstaller, which also takes anything in Temp named ollama*:")
            for path in uninstaller_removes():
                if os.path.lexists(path):
                    print(f"  {path}")
    print("These files, and any folder that is then empty:")
    for path in [*files, *copies] or ["(no model files found)"]:
        print(f"  {path}")


def remove(ask=input, from_app=False):
    folders = model_dirs()
    missed = [f for f in folders if unseen(f)]
    seen = [f for f in folders if f not in missed]
    inside = [f for f in folders for root in [program_dir(), *uninstaller_removes()]
              if f == root or root in f.parents]
    if inside:
        print(f"Nothing was deleted. Ollama's model folder {inside[0]} is inside a folder that "
              "uninstalling\nOllama deletes whole. Move it elsewhere, then run this again.")
        return 1
    models = installed_models(seen)
    installed = program_dir().is_dir()
    print("Looking for model files and copies of them...")
    files = to_delete(seen)
    copies = loose_copies()[0]
    show_plan(models, seen, missed, files, copies, installed)
    print("\nPrograms that use Ollama will stop working. Models you built or imported yourself "
          "cannot be downloaded again, except surya-test, which reinstall makes again. Putting "
          "models back needs the internet and several GB. Your notes, sources and settings are "
          "kept.")
    if not from_app and appwindow.running(ADDRESS):
        print("Ask My Notes is open and will be closed.")
    question = "\nType REMOVE and press Enter to go ahead, or LIST to see every file: "
    while (answer := ask(question).strip().upper()) == "LIST":
        show_files(files, copies, installed)
    if answer != "REMOVE":
        print("Nothing was deleted.")
        return 1
    if not from_app and appwindow.running(ADDRESS):
        reason = appwindow.close(ADDRESS)
        if reason:
            print(f"Nothing was deleted. Ask My Notes is still open. {reason}\nThen run this again.")
            return 1
    chosen = [f for f in folders if f != default_dir()]
    write_record(models, chosen)  # before uninstalling, which may take Ollama's settings
    stop_ollama()
    if installed:
        uninstall()
    delete_listed(files, copies, seen)
    write_record([], [f for f in chosen if unseen(f)
                      or any(holds_models(f, part) for part in PARTS)])
    text, gone = report(folders, models)
    print("\n" + text + f"\nThis list is also saved in {REPORT}")
    if from_app and browser_models(APP / "data/.window-profile"):
        # The app's window stays open here, and may be holding its browser's files.
        python = Path(sys.executable).with_name(Path(sys.executable).name.replace("pythonw", "python"))
        print("\nThe app's own window may be holding the browser model open. To delete it, open "
              "Command Prompt\nand run this, which closes Ask My Notes first:\n"
              f'  "{python}" "{APP / "exam_mode.py"}" remove')
    return 0 if gone else 1


def find_ollama():
    program = program_dir() / "ollama.exe"
    return str(program) if program.is_file() else shutil.which("ollama")


def download(url, path, size, digest):
    """Fetch one file, and raise unless it is exactly the expected one."""
    print(f"  {path.name} ({size / 1e9:.1f} GB)")
    got, check, shown = 0, hashlib.sha256(), 0
    with urllib.request.urlopen(url, timeout=60) as reply, open(path, "wb") as file:
        while chunk := reply.read(1 << 20):
            file.write(chunk)
            check.update(chunk)
            got += len(chunk)
            if got * 10 // size > shown:
                shown = got * 10 // size
                print(f"    {shown * 10}%", flush=True)
    if got != size or check.hexdigest() != digest:
        raise ValueError(f"{path.name} is not the expected file (incomplete or changed)")


def rebuild(program, name):
    """Make a model again from its published files; True if Ollama took it. Nothing downloaded
    is kept: Ollama has its own copy, and a second one would be a model left behind."""
    model = REBUILT[name]
    try:
        BUILD.mkdir(parents=True, exist_ok=True)
        for file, (size, digest) in model["files"].items():
            download(model["url"] + file, BUILD / file, size, digest)
        (BUILD / "Modelfile").write_text(model["modelfile"], encoding="utf-8")
        return run([program, "create", name.removesuffix(":latest"), "-f", str(BUILD / "Modelfile")]) == 0
    except (OSError, ValueError, http.client.HTTPException) as error:
        print(f"Could not make {name}: {error}")
        return False
    finally:
        shutil.rmtree(BUILD, ignore_errors=True)


def wait_for_ollama(seconds=30):
    """The installer opens the Ollama app, which starts its own server a few seconds later.
    Starting another one first would leave the app trying, and failing, to start its own."""
    for _ in range(seconds * 2):
        if ollama_service.is_running():
            return
        time.sleep(0.5)


def reinstall():
    if not find_ollama():
        print("Installing Ollama...")
        run(["winget", "install", "--id", "Ollama.Ollama", "-e",
             "--accept-source-agreements", "--accept-package-agreements"])
        if find_ollama():
            wait_for_ollama()
    program = find_ollama()
    if not program:
        print("Ollama could not be installed. Install it from https://ollama.com/download, "
              "then run this again.")
        return 1
    wanted = sorted({*NEEDED, *read_record()})
    failed = []
    with ollama_service.ollama():
        for name in wanted:
            if name in REBUILT:
                if name in installed_models(model_dirs()):
                    continue
                print(f"Downloading the files for {name} and making it...")
                done = rebuild(program, name)
            else:
                print(f"Downloading {name}...")
                done = run([program, "pull", name]) == 0
            if not done:
                failed.append(name)
    present = installed_models(model_dirs())
    failed = sorted({*failed, *(n for n in wanted if n not in present)})
    # Forget what is back, so that a model uninstalled later on purpose is not downloaded again.
    write_record(failed, replace=True)
    print("\nPut back: " + (", ".join(n for n in wanted if n not in failed) or "no models"))
    if failed:
        print("NOT put back: " + ", ".join(failed))
    missing = [n for n in NEEDED if n in failed]
    print("Ask My Notes cannot answer questions until the models it needs are back."
          if missing else "Ask My Notes can answer questions again.")
    return 1 if failed else 0


def choose(ask=input):
    """For a run with no word given: remove if the models are there, else offer to put them
    back. Neither happens without its word being typed. Without Ollama and its model folders
    it runs the full check, as other model files can remain."""
    folders = model_dirs()
    there = installed_models(folders)
    clear = False
    if find_ollama() and all(name in there for name in NEEDED):
        missing = [name for name in read_record() if name not in there]
        if not missing:
            print("The language models are installed.\n")
            return remove(ask)
        print("Not put back yet: " + ", ".join(missing))
    elif find_ollama() or any(holds_models(f, part) for f in folders for part in PARTS):
        print("Only some of Ollama and its models are here.")
    else:
        print("Ollama and its models were not found in their usual folders. Checking the rest...\n")
        text, clear = report(folders, None)
        print(text)
    answer = ask("Type INSTALL to put the models back, or REMOVE to delete what is left: ").strip().upper()
    if answer == "INSTALL":
        return reinstall()
    if answer == "REMOVE":
        return remove(ask)
    print("Nothing was changed.")
    return 0 if clear else 1


def ask_app(question):
    """The app shows its own question: say that a word is awaited, and read it."""
    print("@@ask", flush=True)
    return sys.stdin.readline()


def main(args):
    if args == ["remove", "--app"]:  # run by the app's Exam mode dialog: see exam_job.py
        return remove(ask_app, from_app=True)
    if args == ["reinstall", "--app"]:
        return reinstall()
    if not args:
        return choose()
    if args == ["remove"]:
        return remove()
    if args == ["reinstall"]:
        return reinstall()
    if args == ["check"]:
        text, gone = report(model_dirs(), None)
        print(text)
        return 0 if gone else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
