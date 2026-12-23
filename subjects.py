"""Subjects (named groups of files) and the filter presets saved inside them.

Kept in data/subjects.json. Nothing here reads, changes or deletes any notes.
"""
import json
import os
import threading
import uuid

from scope import Scope
from search import DATA

MODES = ("these-files", "whole-subject")
MAX_NAME = 100
_lock = threading.RLock()  # requests run at the same time, and each change rewrites the file


def load():
    try:
        return json.loads((DATA / "subjects.json").read_text(encoding="utf-8"))["subjects"]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        # Carrying on would overwrite it with the next change and lose what it holds.
        raise ValueError("The saved subjects could not be read: subjects.json in the data folder "
                         "is damaged.") from None


def _save(subjects):
    DATA.mkdir(parents=True, exist_ok=True)
    part = DATA / "subjects.json.part"
    part.write_text(json.dumps({"subjects": subjects}, ensure_ascii=False), encoding="utf-8")
    os.replace(part, DATA / "subjects.json")


def _find(items, wanted, what):
    found = next((item for item in items if item["id"] == wanted), None)
    if not found:
        raise ValueError(f"That {what} no longer exists.")
    return found


def _name(name, others):
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not 0 < len(name) <= MAX_NAME:
        raise ValueError(f"Give it a name of up to {MAX_NAME} characters.")
    if name.casefold() in (other["name"].casefold() for other in others):
        raise ValueError(f"The name {name} is already used.")
    return name


def create(name):
    with _lock:
        subjects = load()
        new = {"id": uuid.uuid4().hex[:8], "name": _name(name, subjects), "files": [], "presets": []}
        _save(subjects + [new])
        return new["id"]


def rename(subject, name):
    with _lock:
        subjects = load()
        found = _find(subjects, subject, "subject")
        found["name"] = _name(name, [s for s in subjects if s is not found])
        _save(subjects)


def delete(subject):
    with _lock:
        subjects = load()
        subjects.remove(_find(subjects, subject, "subject"))
        _save(subjects)


def move(subject, files, added):
    """Make these the subject's files. A file is in one subject at most; one left out of the
    list is then in none. added: the names of the files there are."""
    with _lock:
        subjects = load()
        found = _find(subjects, subject, "subject")
        if set(files) - set(added):
            raise ValueError("Some of those notes are no longer added.")
        for other in subjects:
            other["files"] = [name for name in other["files"] if name not in files]
        found["files"] = list(dict.fromkeys(files))
        _save(subjects)


def files_of(subject):
    return _find(load(), subject, "subject")["files"]


def subject_of():
    return {name: subject["id"] for subject in load() for name in subject["files"]}


def forget(name):
    """Drop a removed file. Sections saved for it stay, so a preset that used them says so
    rather than applying without them, which would search more. A whole-subject preset also
    remembers that it had the file, so one it left out by section stays out if added again."""
    with _lock:
        subjects = load()
        before = json.dumps(subjects)
        for subject in subjects:
            subject["files"] = [n for n in subject["files"] if n != name]
            for preset in subject["presets"]:
                if preset["mode"] != "whole-subject":
                    preset["files_at_save"] = [n for n in preset["files_at_save"] if n != name]
                if preset["scope"]["files"] is not None:
                    preset["scope"]["files"] = [n for n in preset["scope"]["files"] if n != name]
        if json.dumps(subjects) != before:
            _save(subjects)


def save_preset(subject, preset, name, scope, mode):
    """Add a preset (preset None) or replace one with the filters given. A page range may
    have no end ("to": null), meaning the last page of each file, including later ones."""
    with _lock:
        subjects = load()
        found = _find(subjects, subject, "subject")
        old = _find(found["presets"], preset, "preset") if preset else None
        if mode not in MODES:
            raise ValueError("Choose which files the preset covers.")
        try:
            pages = scope.get("pages")
            end = pages["to"] if pages else None
            checked = Scope.from_dict(dict(scope, pages=pages and {
                "from": pages["from"], "to": pages["from"] if end is None else end}))
        except (AttributeError, KeyError, TypeError):
            raise ValueError("The filters could not be read.") from None
        files = None
        if mode == "these-files":
            files = [n for n in found["files"] if checked.files is None or n in checked.files]
            if not files:
                raise ValueError("Tick at least one set of notes in this subject.")
        new = {"id": old["id"] if old else uuid.uuid4().hex[:8],
               "name": _name(name, [p for p in found["presets"] if p is not old]),
               "scope": {"files": files,
                         "pages": {"from": checked.pages[0], "to": end} if checked.pages else None,
                         "sections": [{"file": f, "id": i} for f, i in checked.sections],
                         "kinds": list(checked.kinds)},
               "mode": mode, "files_at_save": list(found["files"])}
        if old:
            found["presets"][found["presets"].index(old)] = new
        else:
            found["presets"].append(new)
        _save(subjects)
        return new["id"]


def rename_preset(subject, preset, name):
    """Change a preset's name only; its filters stay as saved."""
    with _lock:
        subjects = load()
        presets = _find(subjects, subject, "subject")["presets"]
        found = _find(presets, preset, "preset")
        found["name"] = _name(name, [p for p in presets if p is not found])
        _save(subjects)


def delete_preset(subject, preset):
    with _lock:
        subjects = load()
        presets = _find(subjects, subject, "subject")["presets"]
        presets.remove(_find(presets, preset, "preset"))
        _save(subjects)


def _applied(preset, files, sections):
    """What applying a preset would do now: the scope to use, or why it cannot be used."""
    saved, whole = preset["scope"], preset["mode"] == "whole-subject"
    newer = [n for n in files if n not in preset["files_at_save"]]
    chosen = list(files) if whole else [n for n in files if n in saved["files"]]
    shown = {"id": preset["id"], "name": preset["name"], "mode": preset["mode"],
             "left_out": [] if whole else newer,
             "gone": 0 if whole else len(set(preset["files_at_save"]) - set(files)),
             "use": None, "problem": None}
    catalog = {n: {"sections": sections[n]} for n in files}
    wanted = tuple((s["file"], s["id"]) for s in saved["sections"])
    missing = Scope(sections=wanted).missing_sections(catalog)
    # "Pages in no section" is a choice only in a file that has sections and such pages. Where
    # it cannot be ticked any more, applying the preset without it would search more.
    missing += [(f, i) for f, i in wanted if i is None and f in catalog
                and not (sections[f]["sections"] and sections[f]["outside"])]
    if not chosen:
        shown["problem"] = "None of its notes are in this subject."
    elif missing:
        shown["problem"] = ("A saved section is no longer there: "
                            + ", ".join(f"{i or 'pages in no section'} in {f}" for f, i in missing)
                            + ". Change the preset to save the filters again.")
    else:
        used = list(saved["sections"])
        if whole and used:  # a later file is taken whole, not shut out by the section choice
            chosen_by_section = {s["file"] for s in used}  # as a file removed and re-added can be
            used += [{"file": n, "id": i} for n in newer if n not in chosen_by_section
                     for i in [None] + [s["id"] for s in sections[n]["sections"]]]
        shown["use"] = dict(saved, files=chosen, sections=used)
    return shown


def view(sections):
    """The subjects as the page shows them. sections: {file: sections.json} of the files
    there are now."""
    listed = []
    for subject in load():
        files = [n for n in subject["files"] if n in sections]
        listed.append({"id": subject["id"], "name": subject["name"], "files": files,
                       "presets": [_applied(p, files, sections) for p in subject["presets"]]})
    return listed
