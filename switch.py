"""The app's on/off switch for the local model. Off frees the graphics memory: the models are
unloaded, and nothing in the running app asks Ollama to load one until it is turned on again.
Programs run by hand (evaluate.py and the like) are not affected: here the switch stays on."""
import json
import os
import urllib.request

OLLAMA = "http://127.0.0.1:11434"
MESSAGE = ("The model is switched off, so this is not available. Find in notes and Important "
           "dates still work. Turn the model on with the button at the top.")
on = True
# How long Ollama keeps a model loaded after a request. None leaves it to Ollama's own setting.
keep_alive = None


class Off(ValueError):
    """Something needed the model while it was switched off."""


def require():
    if not on:
        raise Off(MESSAGE)


def request_options():
    """What to add to a request that loads a model."""
    return {} if keep_alive is None else {"keep_alive": keep_alive}


def load(path):
    """Whether the switch was left on. On unless the file says off."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))["model_on"] is not False
    except (OSError, ValueError, KeyError, TypeError):
        return True


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps({"model_on": value}), encoding="utf-8")
    os.replace(part, path)


def _call(path, body=None):
    request = urllib.request.Request(OLLAMA + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def _full(name):
    return name if ":" in name else f"{name}:latest"


def loaded():
    """Names of the models Ollama holds now."""
    return [m["name"] for m in _call("/api/ps").get("models", [])]


def holds_others(models):
    """True if Ollama holds a model that is not one of these, so another program is using it."""
    return bool({_full(name) for name in loaded()} - {_full(model) for model in models})


def unload(models):
    """Unload those of these models that Ollama holds. Never starts Ollama or loads a model."""
    wanted = {_full(model) for model in models}
    try:
        held = loaded()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return  # Ollama is off, so nothing is loaded
    for name in held:
        if _full(name) in wanted:
            try:  # an empty request with keep_alive 0 unloads, for any kind of model
                _call("/api/generate", {"model": name, "keep_alive": 0})
            except (OSError, ValueError):
                pass
