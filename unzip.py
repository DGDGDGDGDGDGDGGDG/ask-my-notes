"""The files the app can read, taken out of a zip (such as several course files downloaded at
once). Nothing is added from here: the files wait in data/unzipping until server.py adds each.

A zip is not trusted: each file is written under a name made here, never under a path the zip
gives, and the number of files and their unpacked size are limited.
"""
import hashlib
import lzma
import re
import shutil
import uuid
import zipfile
import zlib
from pathlib import Path, PurePosixPath

import transcript
from ingest import is_office
from search import DATA

MAX_FILES = 200  # files the app can read, in one zip
MAX_DOCUMENT = 100 * 1024 * 1024  # as for a file added by itself
MAX_MEDIA = 4 * 1024 * 1024 * 1024
MAX_TOTAL = 8 * 1024 * 1024 * 1024  # unpacked
# Lower case. A zip holding one of these is worth offering from the watched folder. Not .txt:
# most are not captions.
OFFERED = (".pdf", ".docx", ".pptx", ".vtt", ".srt")
UNREADABLE = (zipfile.BadZipFile, zlib.error, lzma.LZMAError, EOFError, NotImplementedError)


def is_zip(name):
    return Path(name).suffix.casefold() == ".zip"


def _folder():
    return DATA / "unzipping"


def _inside(archive):
    """(name without folders, entry) of each file in the zip, leaving out what a computer adds
    by itself."""
    for entry in archive.infolist():
        path = PurePosixPath(entry.filename.replace("\\", "/"))
        if entry.is_dir() or not path.name or path.name.startswith((".", "~$")) \
                or "__MACOSX" in path.parts:
            continue
        yield path.name, entry


def safe_name(name):
    """A name Windows accepts, short enough to keep."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).rstrip(" .")
    stem, suffix = Path(name).stem, Path(name).suffix
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", stem):
        stem = "_" + stem
    return stem[:150] + suffix[:10]


def worth_offering(path):
    """Whether this zip holds a document or caption file. False if it is not a sound zip.
    OSError if the file cannot be read just now, so that it is looked at again."""
    try:
        with zipfile.ZipFile(path) as archive:
            return any(Path(name).suffix.casefold() in OFFERED for name, _ in _inside(archive))
    except (ValueError, *UNREADABLE):
        return False


def unpack(path, shown):
    """Take the readable files out of the zip at path, called shown when speaking of it.
    Returns (id, their names, [(name, why it was left out)])."""
    identity = uuid.uuid4().hex
    folder = _folder() / identity
    names, left_out, taken, seen, total = [], [], set(), set(), 0
    try:
        with zipfile.ZipFile(path) as archive:
            for original, entry in _inside(archive):
                name = safe_name(original)
                media = transcript.is_media(name)
                if not (media or transcript.is_captions(name) or name.casefold().endswith(".pdf")
                        or is_office(Path(name))):
                    why = ("a zip inside a zip is not opened" if is_zip(name)
                           else "not a kind of file the app reads")
                elif entry.flag_bits & 1:
                    why = "it is protected by a password"
                elif entry.file_size > (MAX_MEDIA if media else MAX_DOCUMENT):
                    why = "it is too large"
                elif len(names) >= MAX_FILES:
                    why = f"only {MAX_FILES} files are taken from one zip"
                elif total + entry.file_size > MAX_TOTAL:
                    why = "the zip unpacks to too much"
                else:
                    why = None
                if why:
                    left_out.append((original, why))
                    continue
                target = folder / str(len(names)) / name
                target.parent.mkdir(parents=True)
                try:  # zipfile gives no more than file_size, and checks what it gave
                    with archive.open(entry) as source, target.open("wb") as out:
                        shutil.copyfileobj(source, out, 1 << 20)
                except (OSError, *UNREADABLE) as error:
                    # Damaged bzip2 is an OSError with no number. A full disk has one.
                    if isinstance(error, OSError) and error.errno is not None:
                        raise
                    shutil.rmtree(target.parent)
                    left_out.append((original, "it could not be unpacked"))
                    continue
                with target.open("rb") as file:
                    digest = hashlib.file_digest(file, "sha256").digest()
                # Two folders of a zip can hold files of the same name.
                if (name.casefold(), digest) in seen:
                    shutil.rmtree(target.parent)  # the same file twice
                    continue
                number = 1
                while (new := f"{target.stem} ({number})" if number > 1 else target.stem) \
                        and (new + target.suffix).casefold() in taken:
                    number += 1
                seen.add((name.casefold(), digest))
                target = target.rename(target.with_name(new + target.suffix))
                taken.add(target.name.casefold())
                total += entry.file_size
                names.append(target.name)
    except (ValueError, *UNREADABLE):
        clear(identity)
        raise ValueError(f"Could not open {shown}: it is damaged, or is not really a zip.") from None
    except OSError as error:
        clear(identity)
        raise ValueError(f"Could not unpack {shown}: {error.strerror or error}.") from None
    if not names:
        clear(identity)
        why = "; ".join(f"{name} ({reason})" for name, reason in left_out[:4])
        if len(left_out) > 4:
            why += f"; and {len(left_out) - 4} more"
        raise ValueError(f"Nothing in {shown} can be added{': ' + why if why else ''}. "
                         "The app reads PDF, Word (.docx), PowerPoint (.pptx), caption, "
                         "audio and video files.")
    return identity, names, left_out


def find(identity, name):
    """An unpacked file that is waiting. Only one that unpack named can be asked for."""
    if re.fullmatch(r"[0-9a-f]{32}", identity):
        for path in (_folder() / identity).glob("*/*"):
            if path.name == name:
                return path
    raise ValueError(f"{name} is no longer unpacked. Add the zip again.")


def clear(identity=None):
    """Delete what one zip left waiting, or with no identity what every zip left."""
    if identity is None:
        shutil.rmtree(_folder(), ignore_errors=True)
    elif re.fullmatch(r"[0-9a-f]{32}", identity):
        shutil.rmtree(_folder() / identity, ignore_errors=True)
