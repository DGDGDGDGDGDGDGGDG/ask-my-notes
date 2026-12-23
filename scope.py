"""The part of the notes to search: files, a page range, sections and kinds of content.

All parts apply together. A scope only removes content; it never changes how what is left is
read or labelled. A choice that cannot be honoured (a reversed page range, a section that no
longer exists) is an error, never quietly widened.

The "catalog" tells a scope about each file: {name: {"pages": n, "sections": <sections.json>}}.
"""
import json
from dataclasses import dataclass

import pdfdoc
import sections
import transcript

KINDS = {"text": "text", "table": "table", "picture": "picture text", "notes": "speaker notes",
         "transcript": "transcript"}
# Lines that only announce what follows: a passage trimmed down to them holds nothing.
MARKERS = ("[Table rows]", "[Links and notes]", "[Text read from the page picture]")


def page_total(folder, passages):
    """How many pages a file has, counting any with no text. If the original is missing or
    damaged, the last page the saved notes name: one bad file must not stop a search."""
    shown = folder / "source.pdf"
    if shown.exists():
        try:
            return pdfdoc.page_count(shown)
        except Exception:
            pass
    pages = [p["page"] for p in passages]
    try:
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        pages += [p["page"] for p in report["pages"] if type(p["page"]) is int]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return max(pages)


def catalog(notes):
    """The catalog of the added files, from search.notes()."""
    files = {}
    for name, (folder, passages) in notes.items():
        files[name] = {"pages": page_total(folder, passages), "sections": sections.read(folder)}
    return files


def kind_warnings(whole, partly):
    """What to tell the student when a kind filter could not judge some of the notes."""
    warnings = []
    if whole:
        warnings.append(f"Passages from older notes, with no record of their kind, were left out "
                        f"by the kind filter: {whole}. Add the file again to include them.")
    if partly:
        warnings.append(f"Passages holding lines of unknown kind: {partly}. The kind filter did "
                        "not search those lines.")
    return warnings


@dataclass(frozen=True)
class Scope:
    files: tuple | None = None  # None: every file
    pages: tuple | None = None  # (from, to), in each chosen file
    sections: tuple = ()  # (file, section id); id None: that file's pages that are in no section
    kinds: tuple = ()  # empty: every kind

    @classmethod
    def from_dict(cls, data):
        """A Scope from the form sent with a request and saved in presets."""
        data = data or {}
        try:
            files, pages = data.get("files"), data.get("pages")
            if pages:
                pages = (pages["from"], pages["to"])
                if not all(type(n) is int for n in pages):
                    raise ValueError("Page numbers must be whole numbers.")
                if min(pages) < 1:
                    raise ValueError("Page numbers start at 1.")
                if pages[0] > pages[1]:
                    raise ValueError("The page range starts after it ends.")
            chosen = tuple((s["file"], s["id"]) for s in data.get("sections") or ())
            if (files is not None and not (isinstance(files, (list, tuple))
                                           and all(isinstance(name, str) for name in files))
                    or not all(isinstance(file, str) and isinstance(wanted, (str, type(None)))
                               for file, wanted in chosen)):
                raise ValueError("The filters could not be read.")
            kinds = tuple(k for k in KINDS if k in (data.get("kinds") or ()))
            if set(data.get("kinds") or ()) - set(KINDS):
                raise ValueError("Unknown kind of content.")
            return cls(None if files is None else tuple(files), pages or None, chosen, kinds)
        except (TypeError, KeyError, AttributeError):
            raise ValueError("The filters could not be read.") from None

    @property
    def filtered(self):
        return self.files is not None or bool(self.pages or self.sections or self.kinds)

    def chosen_files(self, catalog):
        return [name for name in catalog if self.files is None or name in self.files]

    def missing_sections(self, catalog):
        """Chosen sections that are not in their file any more, as (file, id)."""
        return [(file, wanted) for file, wanted in self.sections
                if file not in catalog or wanted is not None
                and wanted not in [s["id"] for s in catalog[file]["sections"]["sections"]]]

    def check(self, catalog):
        """Raise if the scope cannot be honoured for these files."""
        for file, wanted in self.missing_sections(catalog):
            raise ValueError(f"Section not found: {wanted or 'no section'} in {file}. "
                             "Choose the sections again.")
        chosen = [name for name in self.chosen_files(catalog) if not transcript.is_transcript(name)]
        longest = max((catalog[name]["pages"] for name in chosen), default=0)
        if self.pages and chosen and self.pages[0] > longest:
            raise ValueError(f"The page range starts past the last page ({longest}).")

    def _in_sections(self, passage, catalog):
        if not self.sections:
            return True
        found = catalog[passage["source"]]["sections"]
        if not found["sections"]:  # no reliable sections: a section filter cannot judge the file
            return True
        return (passage["source"], sections.section_of(found, passage["page"])) in self.sections

    def _of_kinds(self, passage):
        """The passage cut down to lines of the chosen kinds, or None if none are left."""
        if not self.kinds:
            return passage
        if not passage.get("lines"):
            return None  # kind unknown
        lines, first = passage["text"].splitlines(), passage["lines"][0]
        runs = [run for run in passage["kinds"] if run[2] in self.kinds]
        parts = [lines[a - first:b - first + 1] for a, b, _ in runs]
        if not any(line.strip() and not line.startswith(MARKERS) for part in parts for line in part):
            return None
        if sum(map(len, parts)) == len(lines):
            return passage
        text, end = [], None
        for (a, b, _), part in zip(runs, parts):
            if end is not None and a > end + 1 and text[-1] and part[0]:
                text.append("")  # lines were left out here: do not run the two together
            text += part
            end = b
        printed_parts = [line for run, part in zip(runs, parts) if run[2] != "picture" for line in part]
        return dict(passage, text="\n".join(text).strip(), lines=[runs[0][0], runs[-1][1]], kinds=runs,
                    printed="\n".join(printed_parts),
                    picture="\n".join(line for run, part in zip(runs, parts) if run[2] == "picture"
                                      for line in part))

    def apply(self, passages, catalog):
        """The passages inside the scope, trimmed to the chosen kinds. An empty list means
        there is nothing in the scope."""
        self.check(catalog)
        chosen = set(self.chosen_files(catalog))
        inside = (p for p in passages
                  if p["source"] in chosen
                  # A transcript has no pages: a page range leaves it out and never widens.
                  and (not self.pages or not transcript.is_transcript(p["source"])
                       and self.pages[0] <= p["page"] <= self.pages[1])
                  and self._in_sections(p, catalog))
        return [trimmed for p in inside if (trimmed := self._of_kinds(p))]

    def unknown_kind(self, passages):
        """What a kind filter cannot judge: (passages with no record of kinds, which are left
        out whole; passages holding some lines of unknown kind, which are not searched)."""
        if not self.kinds:
            return 0, 0
        whole = partly = 0
        for passage in passages:
            if not passage.get("lines"):
                whole += 1
                continue
            lines, first = passage["text"].splitlines(), passage["lines"][0]
            partly += any(line.strip() and not line.startswith(MARKERS)
                          for a, b, kind in passage["kinds"] if kind == "unknown"
                          for line in lines[a - first:b - first + 1])
        return whole, partly

    def describe(self, catalog):
        """The scope in words, to show with results and answers. Empty if nothing is filtered."""
        parts = []
        chosen = self.chosen_files(catalog)
        if self.files is not None:
            parts.append("files: " + (", ".join(chosen) or "none"))
        if self.pages:
            first, last = self.pages
            parts.append(f"page {first}" if first == last else f"pages {first} to {last}")
            if any(transcript.is_transcript(name) for name in chosen):
                parts.append("transcripts left out, as they have no pages")
        if self.sections:
            names = []
            for file, wanted in self.sections:
                if file in chosen:
                    listed = catalog[file]["sections"]["sections"] if file in catalog else []
                    name = next((s["name"] for s in listed if s["id"] == wanted),
                                "pages in no section" if wanted is None else "section not found")
                    names.append(f"{name} ({file})")
            names += [f"all of {file} ("
                      + ("sections unknown" if catalog[file]["sections"].get("method") == "unknown"
                         else "no reliable sections") + ")"
                      for file in chosen if not catalog[file]["sections"]["sections"]]
            parts.append("sections: " + (", ".join(names) or "none"))
        if self.kinds:
            parts.append("only " + ", ".join(KINDS[k] for k in self.kinds))
        return "; ".join(parts)
