"""Sources as one Markdown text, to copy or save and use elsewhere. No model and no converter.

The text is the saved passages, so it is what the app itself searches, the student's own
corrections included. Each file is named and each page marked."""
from dataclasses import replace

import transcript
from scope import Scope, catalog, kind_warnings, page_total

EMPTY = "(No text was read from this {}.)"


def _file(name, folder, passages, total):
    """One file's Markdown. total: its number of pages, to mark those with no text too; None
    when the passages were filtered, so only the pages they are from are marked."""
    pages = {}
    for passage in passages:
        pages.setdefault(passage["page"], []).append(passage["text"])
    heard = transcript.is_transcript(name)
    times = transcript.times(folder) if heard else {}
    unit = "part" if heard else "page"
    numbers = sorted(pages) if total is None else sorted({*pages, *(times if heard else range(1, total + 1))})
    blocks = [f"# {name}"]
    if heard:
        blocks.append("Machine transcript: it can mishear names, numbers and terms.")
    for number in numbers:
        heading = f"## {unit.capitalize()} {number}"
        if number in times:
            start, end = times[number]
            heading += f" ({transcript.clock(start)} to {transcript.clock(end)})"
        blocks += [heading, "\n".join(pages.get(number, ())).strip() or EMPTY.format(unit)]
    return "\n\n".join(blocks)


def source(name, added):
    """One whole file. added: search.notes()."""
    if name not in added:  # only names the app holds: never a path taken from the request
        raise ValueError("Those notes are no longer added.")
    folder, passages = added[name]
    return _file(name, folder, passages, page_total(folder, passages)) + "\n"


def preset(use, added):
    """(text, warnings) for what a preset keeps: its files, narrowed by its page range,
    sections and kinds. use: what applying the preset would set (subjects.view)."""
    names = sorted(name for name in use["files"] if name in added)
    pages = use["pages"]
    if pages and pages["to"] is None:  # no end: the last page of the longest file
        longest = max(page_total(*added[name]) for name in names)
        pages = {"from": pages["from"], "to": max(pages["from"], longest)}
    scope = Scope.from_dict(dict(use, pages=pages, files=names))
    narrowed = bool(scope.pages or scope.sections or scope.kinds)
    files = catalog(added)
    every = [p for name in names for p in added[name][1]]
    kept = scope.apply(every, files)
    if not kept:
        raise ValueError("The preset's filters leave no text to copy.")
    blocks = []
    if narrowed:
        # Described over the preset's own files: the others are no part of the copy.
        chosen = {name: files[name] for name in names}
        blocks.append("Only part of these files: " + replace(scope, files=None).describe(chosen))
    for name in names:
        folder, passages = added[name]
        here = [p for p in kept if p["source"] == name]
        if narrowed and not here:
            blocks.append(f"# {name}\n\n(Nothing in this file is within the preset's filters.)")
        else:
            blocks.append(_file(name, folder, here, None if narrowed else page_total(folder, passages)))
    unknown = scope.unknown_kind(replace(scope, kinds=()).apply(every, files))
    return "\n\n".join(blocks) + "\n", kind_warnings(*unknown)
