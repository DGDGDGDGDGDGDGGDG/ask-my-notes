"""Exam mode against a made-up computer: nothing outside the temporary folder is touched."""
import contextlib
import hashlib
import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import answer  # noqa: E402
import exam_mode  # noqa: E402
import ollama_service  # noqa: E402
import search  # noqa: E402


def put(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def model(folder, *parts):
    put(folder / "manifests" / Path(*parts), '{"schemaVersion": 2}')
    put(folder / "blobs/sha256-1")


@pytest.fixture
def computer(tmp_path, monkeypatch):
    home, local, app = tmp_path / "home", tmp_path / "local", tmp_path / "app"
    monkeypatch.setattr(exam_mode, "home", lambda: home)
    monkeypatch.setattr(exam_mode, "APP", app)
    monkeypatch.setattr(exam_mode, "RECORD", app / "data/exam_mode.json")
    monkeypatch.setattr(exam_mode, "REPORT", app / "data/exam_mode_report.txt")
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    monkeypatch.delenv("PDF_CONVERTER_DIR", raising=False)
    monkeypatch.delenv("OneDrive", raising=False)
    monkeypatch.setenv("TEMP", str(tmp_path / "temp"))
    # Windows' saved settings are the real computer's: a test must never see its model folder.
    monkeypatch.setattr(exam_mode, "saved_variable", lambda name: [])
    monkeypatch.setattr(exam_mode, "BUILD", app / "data/exam_mode_build")
    monkeypatch.setattr(exam_mode.shutil, "which", lambda name: None)
    monkeypatch.setattr(exam_mode.appwindow, "running", lambda address: False)
    monkeypatch.setattr(ollama_service, "is_running", lambda: False)
    monkeypatch.setattr(ollama_service, "STARTED", home / ".ollama/users/started-server")
    monkeypatch.setattr(exam_mode, "stop_ollama", lambda: None)
    monkeypatch.setattr(exam_mode, "run", lambda args: pytest.fail(f"ran {args}"))

    put(local / "Programs/Ollama/ollama.exe")
    models = home / ".ollama/models"
    model(models, "registry.ollama.ai", "library", "qwen3.5", "4b")
    model(models, "registry.ollama.ai", "library", "surya-test", "latest")
    model(models, "hf.co", "someone", "tiny", "q4")
    put(app / "data/uploads/notes.pdf")
    put(app / "data/history.json")
    put(app / "data/.window-profile/OptGuideOnDeviceModel/1/weights.bin")
    put(app / "data/.window-profile/Default/Local Storage/settings")
    put(home / ".cache/huggingface/hub/models--a--faster-whisper-small/model.bin")
    return tmp_path


def lock(monkeypatch, folder):
    """Make files under a folder impossible to delete, as open files are on Windows."""
    unlink = Path.unlink

    def locked(path, missing_ok=False):
        if folder in path.parents:
            raise PermissionError(path)
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", locked)


def test_asks_first(computer, capsys):
    assert exam_mode.remove(ask=lambda q: "y") == 1
    assert (computer / "local/Programs/Ollama/ollama.exe").exists()
    assert (computer / "home/.ollama/models/blobs").exists()
    out = capsys.readouterr().out
    assert "surya-test:latest" in out and "added yourself" in out


def test_an_app_that_will_not_close_stops_removal(computer, monkeypatch, capsys):
    monkeypatch.setattr(exam_mode.appwindow, "running", lambda address: True)
    monkeypatch.setattr(exam_mode.appwindow, "close", lambda address: "A recording is running.")
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 1
    assert "A recording is running." in capsys.readouterr().out
    assert (computer / "home/.ollama/models/blobs").exists()
    assert (computer / "local/Programs/Ollama").exists()


def test_the_app_is_closed_only_once_removal_is_confirmed(computer, monkeypatch):
    closed = []
    monkeypatch.setattr(exam_mode.appwindow, "running", lambda address: not closed)
    monkeypatch.setattr(exam_mode.appwindow, "close", closed.append)
    assert exam_mode.remove(ask=lambda q: "no") == 1
    assert not closed
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 0
    assert closed == [exam_mode.ADDRESS]


def test_one_file_offers_what_fits(computer, monkeypatch, capsys):
    done = []
    monkeypatch.setattr(exam_mode, "remove", lambda ask: done.append("remove") or 0)
    monkeypatch.setattr(exam_mode, "reinstall", lambda: done.append("reinstall") or 0)
    monkeypatch.setattr(exam_mode, "NEEDED", ["qwen3.5:4b"])
    assert exam_mode.choose(ask=lambda q: pytest.fail("asked")) == 0 and done == ["remove"]
    exam_mode.shutil.rmtree(computer / "home/.ollama/models")
    exam_mode.shutil.rmtree(computer / "local/Programs/Ollama")
    assert exam_mode.choose(ask=lambda q: "") == 1 and done == ["remove"]  # Enter does nothing
    assert "Browser model remains" in capsys.readouterr().out
    exam_mode.shutil.rmtree(computer / "app/data/.window-profile")
    assert exam_mode.choose(ask=lambda q: "") == 0  # checked and clear
    assert "Checked and not found" in capsys.readouterr().out
    assert exam_mode.choose(ask=lambda q: "install") == 0 and done == ["remove", "reinstall"]


@pytest.mark.parametrize("left", ["copy", "server", "drive"])
def test_no_ollama_still_runs_the_full_check(computer, monkeypatch, capsys, left):
    for folder in ("home/.ollama", "local/Programs/Ollama", "app/data/.window-profile"):
        exam_mode.shutil.rmtree(computer / folder)
    if left == "copy":
        fake_files(monkeypatch, FILES)
        put(computer / "home/Documents/surya-2.5.gguf", FILES["surya-2.5.gguf"].decode())
    elif left == "server":
        monkeypatch.setattr(ollama_service, "is_running", lambda: True)
    else:
        monkeypatch.setenv("OLLAMA_MODELS", str(computer / "unconnected"))
    assert exam_mode.choose(ask=lambda q: "") == 1
    expected = {"copy": "A copy of a model file remains", "server": "still answering",
                "drive": "COULD NOT LOOK"}[left]
    assert expected in capsys.readouterr().out


def test_offers_to_finish_putting_back(computer, monkeypatch, capsys):
    done = []
    monkeypatch.setattr(exam_mode, "remove", lambda ask: done.append("remove") or 0)
    monkeypatch.setattr(exam_mode, "reinstall", lambda: done.append("reinstall") or 0)
    monkeypatch.setattr(exam_mode, "NEEDED", ["qwen3.5:4b"])
    exam_mode.write_record(["qwen3.5:4b", "me/gone:v1"])
    assert exam_mode.choose(ask=lambda q: "install") == 0 and done == ["reinstall"]
    assert "Not put back yet: me/gone:v1" in capsys.readouterr().out
    assert exam_mode.choose(ask=lambda q: "remove") == 0 and done == ["reinstall", "remove"]


def test_removes_models_and_keeps_the_rest(computer, capsys):
    assert exam_mode.remove(ask=lambda q: "remove") == 0
    assert not (computer / "local/Programs/Ollama").exists()
    assert not (computer / "home/.ollama/models").exists()
    data = computer / "app/data"
    assert not (data / ".window-profile/OptGuideOnDeviceModel").exists()
    for kept in ("uploads/notes.pdf", "history.json", ".window-profile/Default/Local Storage/settings"):
        assert (data / kept).exists()
    assert (computer / "home/.cache/huggingface/hub/models--a--faster-whisper-small").exists()
    names = ["hf.co/someone/tiny:q4", "qwen3.5:4b", "surya-test:latest"]
    assert json.loads((data / "exam_mode.json").read_text())["models"] == names
    out = capsys.readouterr().out
    assert "Speech-to-text model" in out and "does not prove" in out and "NOT REMOVED" not in out
    # A second run must not forget what the first one recorded.
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 0
    assert json.loads((data / "exam_mode.json").read_text())["models"] == names


def test_chosen_model_folder_keeps_other_files(computer, monkeypatch):
    chosen = computer / "drive/stuff"
    model(chosen, "registry.ollama.ai", "me", "mine", "v1")
    put(chosen / "essay.docx")
    monkeypatch.setenv("OLLAMA_MODELS", str(chosen))
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 0
    assert [p.name for p in chosen.iterdir()] == ["essay.docx"]
    assert "me/mine:v1" in exam_mode.read_record()


def app_settings(computer, folder):
    import sqlite3
    database = computer / "local/Ollama/db.sqlite"
    database.parent.mkdir(parents=True)
    link = sqlite3.connect(database)
    link.execute("CREATE TABLE settings (models TEXT)")
    link.execute("INSERT INTO settings VALUES (?)", (str(folder),))
    link.commit()
    link.close()
    return database


def test_a_model_folder_that_is_not_there_is_not_reported_clear(computer, monkeypatch, capsys):
    drive = computer / "unconnected/models"
    database = app_settings(computer, drive)
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 1
    out = capsys.readouterr().out
    assert "COULD NOT LOOK" in out and str(drive) in out
    assert f"Model files in {drive}" not in out
    # The settings may go with Ollama: the folder is still remembered.
    database.unlink()
    assert exam_mode.main(["check"]) == 1
    assert "COULD NOT LOOK" in capsys.readouterr().out
    model(drive, "registry.ollama.ai", "me", "mine", "v1")  # connected again
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 0
    assert "me/mine:v1" in exam_mode.read_record()
    assert not (drive / "blobs").exists() and exam_mode.read_record("folders") == []


def test_a_chosen_folder_is_remembered_after_a_partial_removal(computer, monkeypatch, capsys):
    chosen = computer / "drive/models"
    model(chosen, "registry.ollama.ai", "me", "mine", "v1")
    database = app_settings(computer, chosen)
    with monkeypatch.context() as locked:
        lock(locked, chosen)
        assert exam_mode.remove(ask=lambda q: "REMOVE") == 1
    database.unlink()
    capsys.readouterr()
    assert exam_mode.main(["check"]) == 1
    assert f"Files remain in {chosen / 'blobs'}" in capsys.readouterr().out
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 0
    assert not (chosen / "blobs").exists()


def test_reads_the_folder_chosen_in_the_ollama_app(computer):
    app_settings(computer, computer / "chosen")
    assert computer / "chosen" in exam_mode.model_dirs()


def test_what_cannot_be_removed_is_reported(computer, monkeypatch, capsys):
    monkeypatch.setattr(exam_mode.shutil, "rmtree", lambda *a, **k: None)  # as if locked
    lock(monkeypatch, computer)
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 1
    out = capsys.readouterr().out
    assert "NOT REMOVED" in out and "still installed" in out and "Files remain in" in out


def test_other_models_are_listed_not_touched(computer):
    gguf = put(computer / "home/Downloads/other.gguf")
    put(computer / "home/.lmstudio/x")
    put(computer / "local/Google/Chrome/User Data/OptGuideOnDeviceModel/w.bin")
    text, _ = exam_mode.report(exam_mode.model_dirs(), None)
    assert str(gguf) in text and "LM Studio" in text and "your own browser" in text
    assert gguf.exists()


def test_reinstall(computer, monkeypatch, capsys):
    exam_mode.write_record(["me/mine:v1"])
    pulled = []

    def run(args):
        name = args[-1]
        pulled.append(name)
        if name == "me/mine:v1":  # built on this computer: cannot be downloaded
            return 1
        models = computer / "home/.ollama/models"
        owner, _, rest = name.rpartition("/")
        model(models, "registry.ollama.ai", owner or "library", *rest.split(":"))
        return 0

    monkeypatch.setattr(exam_mode, "run", run)
    monkeypatch.setattr(ollama_service, "ollama", contextlib.nullcontext)
    exam_mode.shutil.rmtree(computer / "home/.ollama/models/manifests/registry.ollama.ai/library/qwen3.5")
    assert exam_mode.reinstall() == 1
    assert pulled == ["me/mine:v1", "nomic-embed-text:latest", "qwen3.5:4b"]
    out = capsys.readouterr().out
    assert "NOT put back: me/mine:v1" in out and "can answer questions again" in out
    assert exam_mode.read_record() == ["me/mine:v1"]


def test_a_new_install_waits_for_the_apps_server(computer, monkeypatch):
    ran = reinstalling(computer, monkeypatch)
    pull = exam_mode.run
    steps = []
    installed = []
    monkeypatch.setattr(exam_mode, "find_ollama", lambda: "ollama" if installed else None)
    monkeypatch.setattr(exam_mode, "run", lambda args: (
        installed.append(1) or 0 if args[0] == "winget" else pull(args)))
    answers = iter([False, False, True])  # the app's server comes up after a moment
    monkeypatch.setattr(ollama_service, "is_running", lambda: steps.append("asked") or next(answers))
    monkeypatch.setattr(exam_mode.time, "sleep", lambda s: None)
    monkeypatch.setattr(ollama_service, "ollama",
                        lambda: steps.append("sign in") or contextlib.nullcontext())
    assert exam_mode.reinstall() == 0 and ran
    assert steps == ["asked"] * 3 + ["sign in"]


def test_a_model_uninstalled_after_reinstall_is_not_downloaded_again(computer, monkeypatch):
    exam_mode.write_record(["llama3.2:3b"])
    ran = reinstalling(computer, monkeypatch)
    assert exam_mode.reinstall() == 0 and ["pull", "llama3.2:3b"] in ran
    assert exam_mode.read_record() == []
    exam_mode.shutil.rmtree(computer / "home/.ollama/models/manifests-v2/ollama.com/library/llama3.2")
    ran.clear()
    assert exam_mode.reinstall() == 0
    assert [args[-1] for args in ran] == exam_mode.NEEDED


def fake_files(monkeypatch, files):
    """Stand-ins for the large published files, with their own sizes and hashes."""
    checks = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in files.items()}
    entry = dict(exam_mode.REBUILT["surya-test:latest"], files=checks)
    monkeypatch.setattr(exam_mode, "REBUILT", {"surya-test:latest": entry})
    asked = []

    def urlopen(url, timeout):
        assert url.startswith(entry["url"])
        asked.append(url.rsplit("/", 1)[1])
        return io.BytesIO(files[asked[-1]])

    monkeypatch.setattr(exam_mode.urllib.request, "urlopen", urlopen)
    return asked


FILES = {"surya-2.5.gguf": b"model" * 100, "surya-2.5-mmproj.gguf": b"sight" * 100}


def reinstalling(computer, monkeypatch, create_code=0):
    """A computer with its models gone, where pull and create make list files as Ollama does."""
    exam_mode.shutil.rmtree(computer / "home/.ollama/models")
    ran = []

    def run(args):
        ran.append(args[1:])
        if args[1] == "create":
            made = Path(args[-1])
            assert made.read_text() == exam_mode.REBUILT["surya-test:latest"]["modelfile"]
            assert {p.name for p in made.parent.iterdir()} == {"Modelfile", *FILES}
            if create_code:
                return create_code
            name = f"{args[2]}:latest"
        else:
            name = args[-1]
        owner, _, rest = name.rpartition("/")
        host = "ollama.com"  # where newer versions of Ollama write
        put(computer / "home/.ollama/models/manifests-v2" / host / (owner or "library") / Path(*rest.split(":")))
        return 0

    monkeypatch.setattr(exam_mode, "run", run)
    monkeypatch.setattr(ollama_service, "ollama", contextlib.nullcontext)
    return ran


def test_reads_and_removes_the_list_newer_ollama_writes(computer, capsys):
    models = computer / "home/.ollama/models"
    exam_mode.shutil.rmtree(models / "manifests")
    put(models / "manifests-v2/ollama.com/library/surya-test/latest", '{"schemaVersion": 2}')
    put(models / "manifests-v2/example.com%3A5000/me/mine/v1", '{"schemaVersion": 2}')
    put(models / "metadata/sha256-1.json")
    assert exam_mode.installed_models([models]) == ["example.com:5000/me/mine:v1", "surya-test:latest"]
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 0
    assert not models.exists()
    assert "surya-test:latest" in exam_mode.read_record()


def test_reinstall_makes_surya_test_again_and_keeps_no_download(computer, monkeypatch, capsys):
    asked = fake_files(monkeypatch, FILES)
    exam_mode.write_record(["surya-test:latest"])
    ran = reinstalling(computer, monkeypatch)
    assert exam_mode.reinstall() == 0
    assert asked == list(FILES)
    assert [args[:2] for args in ran if args[0] == "create"] == [["create", "surya-test"]]
    assert ["pull", "surya-test:latest"] not in ran
    assert not exam_mode.BUILD.exists()
    ran.clear()
    asked.clear()
    assert exam_mode.reinstall() == 0  # already there: nothing to download again
    assert asked == [] and not [args for args in ran if args[0] == "create"]


@pytest.mark.parametrize("wrong", [b"changed" * 100, b"short"])
def test_a_file_that_is_not_the_expected_one_is_not_used(computer, monkeypatch, capsys, wrong):
    fake_files(monkeypatch, FILES)
    monkeypatch.setattr(exam_mode.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(wrong))
    exam_mode.write_record(["surya-test:latest"])
    ran = reinstalling(computer, monkeypatch)
    assert exam_mode.reinstall() == 1
    assert not [args for args in ran if args[0] == "create"]
    assert not exam_mode.BUILD.exists()
    assert "NOT put back: surya-test:latest" in capsys.readouterr().out


def test_a_failed_create_or_download_keeps_nothing(computer, monkeypatch, capsys):
    fake_files(monkeypatch, FILES)
    exam_mode.write_record(["surya-test:latest"])
    reinstalling(computer, monkeypatch, create_code=1)
    assert exam_mode.reinstall() == 1 and not exam_mode.BUILD.exists()

    def offline(url, timeout):
        raise OSError("offline")

    monkeypatch.setattr(exam_mode.urllib.request, "urlopen", offline)
    assert exam_mode.reinstall() == 1 and not exam_mode.BUILD.exists()
    assert "can answer questions again" in capsys.readouterr().out


def test_exact_loose_copies_are_listed_before_asking_and_deleted(computer, monkeypatch, capsys):
    fake_files(monkeypatch, FILES)
    folder = computer / "home/Documents/some/where"
    copies = [put(folder / name, data.decode()) for name, data in FILES.items()]
    other = put(computer / "home/Documents/other/surya-2.5.gguf", "x" * len(FILES["surya-2.5.gguf"]))

    def no(question):
        out = capsys.readouterr().out
        assert all(str(p) in out for p in copies) and str(other) not in out
        return "no"

    assert exam_mode.remove(ask=no) == 1
    assert all(p.exists() for p in copies)
    assert exam_mode.main(["check"]) == 1
    assert f"A copy of a model file remains: {copies[0]}" in capsys.readouterr().out
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 0
    assert not any(p.exists() for p in copies)
    assert other.exists()  # not the same file, so not ours to delete
    assert str(other) in capsys.readouterr().out


def test_a_download_left_by_an_interrupted_reinstall_is_removed(computer, capsys):
    put(exam_mode.BUILD / "surya-2.5.gguf")
    assert exam_mode.main(["check"]) == 1
    assert exam_mode.remove(ask=lambda q: "REMOVE") == 0
    assert not exam_mode.BUILD.exists()


def test_puts_back_what_the_app_uses():
    assert exam_mode.NEEDED == [f"{search.EMBED_MODEL}:latest", answer.MODEL]


def test_every_file_is_named_and_other_files_are_left(computer, monkeypatch, capsys):
    chosen = computer / "drive/stuff"
    model(chosen, "registry.ollama.ai", "me", "mine", "v1")
    others = [put(chosen / p) for p in ("blobs/thesis.docx", "blobs/sub/sha256-2", "manifests/plan.txt",
                                        "manifests/a/b/c/d", "metadata/notes.json")]
    monkeypatch.setenv("OLLAMA_MODELS", str(chosen))
    ours = [chosen / "blobs/sha256-1", chosen / "manifests/registry.ollama.ai/me/mine/v1",
            computer / "app/data/.window-profile/OptGuideOnDeviceModel/1/weights.bin"]

    asked = []

    def yes(question):
        out = capsys.readouterr().out
        asked.append(out)
        if len(asked) == 1:  # the short summary, which names no model file
            assert "not Ollama's" in out and str(ours[0]) not in out and "me/mine:v1" in out
            return "list"
        assert all(str(p) in out for p in ours) and not any(str(p) in out for p in others)
        return "REMOVE"

    assert exam_mode.remove(ask=yes) == 1  # the other files are reported, not passed over
    assert all(p.exists() for p in others) and not any(p.exists() for p in ours)
    assert f"Files remain in {chosen / 'blobs'}" in capsys.readouterr().out


def test_a_drive_connected_after_the_list_is_not_touched(computer, monkeypatch, capsys):
    drive = computer / "later/models"
    monkeypatch.setenv("OLLAMA_MODELS", str(drive))

    def plug_in(question):
        assert f"Cannot look in {drive}" in capsys.readouterr().out
        model(drive, "registry.ollama.ai", "me", "mine", "v1")
        return "REMOVE"

    assert exam_mode.remove(ask=plug_in) == 1
    assert (drive / "blobs/sha256-1").exists()
    assert exam_mode.read_record("folders") == [str(drive)]


def test_files_added_or_changed_after_the_list_are_left(computer, monkeypatch, capsys):
    fake_files(monkeypatch, FILES)
    copy = put(computer / "home/Documents/surya-2.5.gguf", FILES["surya-2.5.gguf"].decode())
    blobs = computer / "home/.ollama/models/blobs"

    def change(question):
        put(copy, "x" * len(FILES["surya-2.5.gguf"]))  # same size, other bytes
        put(blobs / "sha256-1", "newer and longer")
        put(blobs / "sha256-2")
        return "REMOVE"

    assert exam_mode.remove(ask=change) == 1
    assert copy.exists() and (blobs / "sha256-1").exists() and (blobs / "sha256-2").exists()
    assert capsys.readouterr().out.count("changed after it was listed") == 2


def test_nothing_is_installed_after_the_list_then_removed(computer):
    program = computer / "local/Programs/Ollama"
    exam_mode.shutil.rmtree(program)

    def install(question):
        put(program / "ollama.exe")
        return "REMOVE"

    assert exam_mode.remove(ask=install) == 1
    assert (program / "ollama.exe").exists()


def test_a_model_folder_inside_what_the_uninstaller_deletes_stops_it(computer, monkeypatch, capsys):
    monkeypatch.setenv("OLLAMA_MODELS", str(computer / "local/Ollama/models"))
    assert exam_mode.remove(ask=lambda q: pytest.fail("asked")) == 1
    assert "Nothing was deleted" in capsys.readouterr().out
    assert (computer / "home/.ollama/models/blobs").exists()


def test_from_the_app_a_held_browser_model_says_how_to_delete_it(computer, monkeypatch, capsys):
    lock(monkeypatch, computer / "app/data/.window-profile")
    monkeypatch.setattr(exam_mode, "run", lambda args: 0)
    assert exam_mode.remove(lambda question: "REMOVE", from_app=True) == 1
    assert 'exam_mode.py" remove' in capsys.readouterr().out
