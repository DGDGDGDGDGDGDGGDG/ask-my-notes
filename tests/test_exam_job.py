"""The app's side of exam mode, with a stand-in for exam_mode.py: nothing is removed."""
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import exam_job  # noqa: E402
import exam_mode  # noqa: E402
import server  # noqa: E402

STAND_IN = """
print("the list")
while True:
    print("@@ask", flush=True)
    word = input().strip()
    if word != "list":
        break
    print("every file")
print("pulling abc 10%", end="\\r")
print("pulling abc 100%")
print("got " + word)
raise SystemExit(0 if word == "REMOVE" else 1)
"""


@pytest.fixture(autouse=True)
def stand_in(monkeypatch):
    monkeypatch.setattr(exam_job, "command", lambda action: [sys.executable, "-u", "-c", STAND_IN])
    monkeypatch.setattr(exam_job, "current", {"phase": "idle", "action": None, "ok": None})
    monkeypatch.setattr(exam_job, "models", lambda: {"installed": True, "missing": []})
    monkeypatch.setattr(server, "sign_out", lambda: None)
    monkeypatch.setattr(server.switch, "unload", lambda models: None)
    yield
    if exam_job.current["phase"] in ("working", "ask"):
        exam_job.process.kill()
        wait("done")  # or its reader reports "done" into the next test's run


def wait(phase):
    until = time.monotonic() + 10
    while exam_job.current["phase"] != phase:
        assert time.monotonic() < until, exam_job.view()
        time.sleep(0.02)
    return exam_job.view()


def test_lists_waits_and_removes_only_once_confirmed():
    server.exam_mode_change({"action": "remove"})
    assert "the list" in wait("ask")["text"]
    assert not server.busy.locked()  # reading the list holds nothing up
    server.exam_mode_change({"action": "list"})
    assert "every file" in wait("ask")["text"]
    server.exam_mode_change({"action": "confirm", "run": exam_job.current.get("run")})
    seen = wait("done")
    assert seen["ok"] and "got REMOVE" in seen["text"]
    assert "10%" not in seen["text"] and "100%" in seen["text"]
    until = time.monotonic() + 5
    while server.busy.locked():
        assert time.monotonic() < until
        time.sleep(0.02)


def test_closing_the_dialog_is_a_no():
    server.exam_mode_change({"action": "remove"})
    wait("ask")
    server.exam_mode_change({"action": "cancel"})
    assert "got no" in wait("done")["text"] and not exam_job.current["ok"]


def removed_nothing():
    time.sleep(0.2)
    return exam_job.current["phase"] == "ask" and "got " not in exam_job.view()["text"]


# What reaches the app after a REMOVE typed while the models load: nothing at all from a closed
# window or a lost cancel, a status request from a reloaded page, or a cancel.
@pytest.mark.parametrize("after", ["window closed or cancel lost", "page reloaded", "cancelled"])
def test_a_remove_typed_while_the_models_load_is_never_acted_on(after):
    server.exam_mode_change({"action": "remove"})
    run = wait("ask").get("run")
    with server.loading:
        assert server.exam_view()["loading"]
        with pytest.raises(ValueError, match="still loading"):
            server.exam_mode_change({"action": "confirm", "run": run})
        assert not server.busy.locked()  # nothing is left waiting
        if after == "page reloaded":
            assert server.exam_view()["phase"] == "ask"
        elif after == "cancelled":
            server.exam_mode_change({"action": "cancel"})
    if after == "cancelled":
        assert "got no" in wait("done")["text"]
    else:
        assert removed_nothing() and not server.exam_view()["loading"]


def test_nothing_is_put_back_while_the_models_load():
    with server.loading:
        with pytest.raises(ValueError, match="still loading"):
            server.exam_mode_change({"action": "reinstall"})
    assert exam_job.current["phase"] == "idle" and not server.busy.locked()


def test_once_remove_is_accepted_it_cannot_be_cancelled(monkeypatch):
    server.exam_mode_change({"action": "remove"})
    run = wait("ask").get("run")
    seen = []

    def unloading(models):  # what the page and a cancel get while Ollama lets the models go
        seen.append(server.exam_view()["phase"])
        with pytest.raises(ValueError, match="not waiting"):
            server.exam_mode_change({"action": "cancel"})

    monkeypatch.setattr(server.switch, "unload", unloading)
    server.exam_mode_change({"action": "confirm", "run": run})
    assert seen == ["working"] and "got REMOVE" in wait("done")["text"]


def test_a_remove_that_fails_before_removing_leaves_the_list_waiting(monkeypatch):
    server.exam_mode_change({"action": "remove"})
    run = wait("ask").get("run")

    def broken():
        raise OSError("no")

    monkeypatch.setattr(server, "sign_out", broken)
    with pytest.raises(OSError):
        server.exam_mode_change({"action": "confirm", "run": run})
    assert removed_nothing() and not server.busy.locked() and not server.loading.locked()


def test_a_word_typed_under_another_list_is_refused():
    server.exam_mode_change({"action": "remove"})
    wait("ask")
    with pytest.raises(ValueError, match="not waiting"):
        server.exam_mode_change({"action": "confirm", "run": "an earlier one"})
    assert exam_job.current["phase"] == "ask" and not server.busy.locked()


def test_nothing_is_removed_while_the_app_is_busy():
    server.exam_mode_change({"action": "remove"})
    wait("ask")
    with server.busy:
        with pytest.raises(ValueError, match="Wait first"):
            server.exam_mode_change({"action": "confirm", "run": exam_job.current.get("run")})
    assert exam_job.current["phase"] == "ask"


def test_a_word_nobody_asked_for_is_refused():
    with pytest.raises(ValueError):
        server.exam_mode_change({"action": "confirm", "run": exam_job.current.get("run")})
    with pytest.raises(ValueError):
        server.exam_mode_change({"action": "anything"})
    assert not server.busy.locked()


def test_from_the_app_the_app_is_not_closed(monkeypatch):
    called = []
    monkeypatch.setattr(exam_mode, "remove", lambda ask, from_app: called.append(from_app) or 0)
    assert exam_mode.main(["remove", "--app"]) == 0 and called == [True]


def test_the_check_only_looks_and_a_model_not_put_back_is_named(monkeypatch):
    monkeypatch.undo()  # the real command and models
    assert exam_job.command("check")[-1] == "check"
    assert exam_job.command("remove")[-2:] == ["remove", "--app"]
    monkeypatch.setattr(exam_mode, "model_dirs", lambda: [])
    monkeypatch.setattr(exam_mode, "installed_models", lambda folders: exam_mode.NEEDED)
    monkeypatch.setattr(exam_mode, "find_ollama", lambda: "ollama")
    monkeypatch.setattr(exam_mode, "read_record", lambda: ["me/mine:v1"])
    assert exam_job.models() == {"installed": True, "missing": ["me/mine:v1"]}


def test_the_full_checks_result_is_kept_only_once_it_was_made(monkeypatch):
    for output, code, clear in (("Exam mode check, today", 0, True), ("Exam mode check, today", 1, False),
                                ("Nothing was deleted.", 1, None)):
        script = f"print({output!r}); raise SystemExit({code})"
        monkeypatch.setattr(exam_job, "command", lambda action: [sys.executable, "-c", script])
        exam_job.start("check")
        assert wait("done")["clear"] is clear


# web/exammode.js with a stand-in page and server: the status requests in `replies`, in turn.
PAGE = """
const vm = require("vm"), fs = require("fs");
const elements = {}, sent = [];
const $ = (id) => elements[id] ||= { dataset: {}, on: {}, addEventListener(name, run) { this.on[name] = run; },
  showModal() { this.open = true; } };
const replies = JSON.parse(process.argv[2]);
const api = async (url, options) => {
  sent.push(options ? JSON.parse(options.body).action : "status");
  const reply = replies.shift();
  if (!reply) throw new Error("lost");
  return { available: true, missing: [], installed: false, text: "", clear: null, ...reply };
};
const context = { $, api, console, setTimeout: (run) => setTimeout(run, 5), clearTimeout };
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), context);
setTimeout(() => {
  $("exam-mode-button").on.click();
  setTimeout(() => {
    console.log(JSON.stringify({ sent, heading: $("exam-mode-state").textContent, error: $("exam-mode-error").textContent,
      form_hidden: $("exam-mode-form").hidden }));
    process.exit(0);
  }, 300);
}, 20);
"""


def page(*replies):
    if not shutil.which("node"):
        pytest.skip("needs node")
    script = Path(__file__).parent.parent / "web/exammode.js"
    done = subprocess.run(["node", "-e", PAGE, str(script), json.dumps(replies)],
                          capture_output=True, text=True, check=True, timeout=20)
    return json.loads(done.stdout)


def test_the_dialog_keeps_asking_after_a_failed_status_request():
    idle, working = {"phase": "idle"}, {"phase": "working", "action": "check"}
    seen = page(idle, idle, working, None, {"phase": "done", "action": "check", "clear": False})
    assert seen["sent"] == ["status", "status", "check", "status", "status"]
    assert seen["heading"] == "Not everything is removed. See the list below." and not seen["error"]


def test_a_missing_model_alone_is_not_called_not_installed():
    seen = page({"phase": "idle"}, None, {"phase": "idle"}, {"phase": "done", "action": "check"})
    assert seen["sent"] == ["status", "status", "status", "check"]  # opening is picked up after a failure
    assert seen["heading"] == "Not all of the models the app needs are here."


def test_the_dialog_has_no_box_to_type_in_while_the_models_load():
    loading = {"phase": "ask", "action": "remove", "installed": True, "loading": True}
    seen = page({"phase": "idle"}, loading, loading, loading)
    assert seen["heading"].startswith("The models are still loading.") and seen["form_hidden"]


def test_the_box_appears_once_the_models_have_loaded():
    asking = {"phase": "ask", "action": "remove", "installed": True}
    seen = page({"phase": "idle"}, {**asking, "loading": True}, {**asking, "loading": False})
    assert seen["sent"] == ["status", "status", "status"] and not seen["form_hidden"]
