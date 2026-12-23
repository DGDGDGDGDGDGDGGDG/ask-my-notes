"""Caption files (.vtt, .srt, and .txt laid out as .srt) as transcript sources. No model and no converter.

A transcript is cut into parts of about a minute at sentence ends. A part is stored where a
page is, as its number, with the times it starts and ends, so that search, answers, filters
and corrections work on it. transcript.json in the file's folder keeps the times of the parts.
Every word of the captions is kept: a file that cannot be read in full is refused.
"""
import html
import json
import re
import shutil
from itertools import accumulate
from pathlib import Path

from grounding import tokens

CAPTIONS = (".vtt", ".srt", ".txt")  # some sites download SRT captions as .txt
# Transcribed by the app itself (transcribe.py).
MEDIA = (".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma",
         ".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi")
KIND = "transcript"
FILE = "transcript.json"
PART_SECONDS = 60  # a part ends at the first sentence end after this long
LONGEST_SECONDS = 90  # or here, where the captions have no punctuation
LINE_CHARS = 200  # a sentence longer than this is carried over to another line

TIME = r"(?:(\d+):)?([0-5]?\d):([0-5]?\d)[.,](\d{1,3})"
TIMING = re.compile(rf"^\s*{TIME}\s*-->\s*{TIME}(?:\s.*)?$")
# Signs that a stretch may be wrong. Not yet set on real lectures.
LOW_LOGPROB = -0.8
HIGH_NO_SPEECH = 0.5
HIGH_COMPRESSION = 2.2
REPEATS = 3  # the same words this many times running
# A caption file with fewer words than this (under half a minute of speech) may be cut short.
FEW_WORDS = 50
GAP_SECONDS = 10  # no words for this long: a sentence ends there, and the part is one to check
PAUSE_SECONDS = 2  # no words for this long is shown with the part, as it may be speech left out
# Only tags written as tags: "a <b and c> d" is maths, and its words stay.
_CLASSES = r"(?:\.[\w-]+)*"
TAG = re.compile(rf"</?(?:[cibu]|ruby|rt){_CLASSES}\s*>|</(?:v|lang|font)\s*>"
                 r"""|<font(?:\s+(?:color|face|size)\s*=\s*(?:"[^"<>]*"|'[^'<>]*'|[^\s"'<>]+))+\s*>"""
                 r"|<(?:\d+:)?\d\d:\d\d\.\d{3}>")
# Speaker and language tags hold free words, so they are only taken as tags in a .vtt file.
VTT_TAG = re.compile(rf"<(?:v{_CLASSES}\s[^<>]*|lang{_CLASSES}\s+[\w-]+\s*)>")
SENTENCE_END = re.compile(r"(?:[.!?\u2026]+[\"'\u201d\u2019)\]]*|[\u3002\uff01\uff1f])$")
# Blocks of a .vtt file that hold no speech: comments, and settings before the first caption.
COMMENT = re.compile(r"^NOTE(?:\s|$)")
SETTINGS = re.compile(r"^(?:STYLE|REGION)\s*$")


def is_captions(name):
    return Path(name).suffix.casefold() in CAPTIONS


def is_media(name):
    return Path(name).suffix.casefold() in MEDIA


def is_transcript(name):
    """Whether a source of this name is a transcript, from captions or from sound."""
    return is_captions(name) or is_media(name)


def few_words(passages):
    """The number of words in a caption file's passages if there are so few that the download
    may have stopped early, else None. A line in two passages is counted once."""
    lines = {(p["page"], n): line for p in passages
             for n, line in enumerate(p["text"].splitlines(), (p.get("lines") or [0])[0])}
    found = sum(len(tokens(line)) for line in lines.values())
    return found if found < FEW_WORDS else None


def decode(data):
    """The file's text, or ValueError if it is not in an encoding that can be told for sure."""
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        raise ValueError("it is not readable text. Save it again as UTF-8.") from None
    if "\0" in text:
        raise ValueError("it is not a text file.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _seconds(hours, minutes, seconds, fraction):
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(fraction.ljust(3, "0")) / 1000


def cues(data, name=""):
    """(start, end, words) for each caption, in time order. ValueError says why a file is refused."""
    text = decode(data)
    if not text.strip():
        raise ValueError("it is empty.")
    blocks, block = [], []
    for number, line in enumerate(text.split("\n"), 1):
        if line.strip():
            block.append((number, line))
        elif block:
            blocks.append(block)
            block = []
    blocks += [block] if block else []
    vtt = blocks[0][0][1].startswith("WEBVTT")
    if vtt:  # the header, with any lines that describe the file
        if any("-->" in line for _, line in blocks[0]):
            raise ValueError("it is damaged: there is no blank line after the WEBVTT heading.")
        blocks = blocks[1:]
    elif name.casefold().endswith(".txt") and "-->" not in text:
        raise ValueError("it has no caption times, so it is not a caption file.")
    found = []
    for block in blocks:
        number, first = block[0]
        timings = [i for i, (_, line) in enumerate(block) if "-->" in line]
        # In an .srt file, or with a time in it, such a block is words and not a comment.
        if vtt and not timings and (COMMENT.match(first) or not found and SETTINGS.match(first)):
            continue
        # A timing line comes first, or after one line naming the caption. Anything else
        # would leave words out without saying so.
        if len(timings) != 1 or timings[0] > 1:
            raise ValueError(f"it is damaged: the captions near line {number} are not separated "
                             "as a time and then its words.")
        at = timings[0]
        match = TIMING.match(block[at][1])
        if not match:
            raise ValueError(f"it is damaged: the time on line {block[at][0]} cannot be read.")
        start, end = _seconds(*match.groups()[:4]), _seconds(*match.groups()[4:])
        if end < start:
            raise ValueError(f"it is damaged: the caption on line {block[at][0]} ends before it starts.")
        lines = [VTT_TAG.sub("", line) if vtt else line for _, line in block[at + 1:]]
        words = " ".join(html.unescape(TAG.sub("", line)) for line in lines)
        words = " ".join(words.split())
        if words:
            found.append((start, end, words))
    if not found:
        raise ValueError("it has no captions with words in them.")
    return sorted(found, key=lambda cue: cue[0])


def sentences(found):
    """(start, end, sentence) from captions, which often break a sentence in two."""
    line, start, end = [], 0, 0
    for cue_start, cue_end, words in found:
        # Words after a long pause are not timed from before it.
        if line and cue_start - end >= GAP_SECONDS:
            yield start, end, " ".join(line)
            line = []
        for word in words.split():
            if line and len(" ".join(line)) + len(word) >= LINE_CHARS:
                yield start, end, " ".join(line)
                line = []
            if not line:
                start, end = cue_start, cue_end
            line.append(word)
            end = max(end, cue_end)
            if SENTENCE_END.search(word):
                yield start, end, " ".join(line)
                line = []
    if line:
        yield start, end, " ".join(line)


def parts(found):
    """The captions as parts: {"page", "start", "end", "text"}, one sentence to a line."""
    made, lines = [], []

    def close():
        if lines:
            made.append({"page": len(made) + 1, "start": int(lines[0][0]),
                         "end": int(max(end for _, end, _ in lines)),
                         "at": [int(start) for start, _, _ in lines],  # of each line
                         "text": "\n".join(text for _, _, text in lines)})
            lines.clear()

    for start, end, text in sentences(found):
        if lines and start - lines[0][0] >= LONGEST_SECONDS:
            close()
        lines.append((start, end, text))
        if end - lines[0][0] >= PART_SECONDS and SENTENCE_END.search(text):
            close()
    close()
    return made


def loops(words):
    """Whether some words are said over and over, as a transcriber stuck in a loop writes."""
    for size in range(1, 9):
        run = 0
        for i in range(size, len(words)):
            run = run + 1 if words[i] == words[i - size] else 0
            if run >= size * REPEATS:  # the words, and then this many more of them
                return True
    return False


def doubtful(segments):
    """Which segments to check by listening, as their positions in order."""
    plain = [[w.strip(".,!?;:\"'").casefold() for w in s["text"].split()] for s in segments]
    marked = set()
    for i, segment in enumerate(segments):
        if (segment["logprob"] < LOW_LOGPROB or segment["no_speech"] > HIGH_NO_SPEECH
                or segment["compression"] > HIGH_COMPRESSION or loops(plain[i])
                or segment.get("again")):  # written only on a second pass (transcribe.py)
            marked.add(i)
        if i >= REPEATS - 1 and all(plain[j] == plain[i] for j in range(i - REPEATS + 1, i)):
            marked.update(range(i - REPEATS + 1, i + 1))
    return sorted(marked)


def unsure(segments):
    """The segments to check by listening, as {"start", "end", "text"}. None is removed."""
    return [{k: segments[i][k] for k in ("start", "end", "text")} for i in doubtful(segments)]


def gaps(segments, duration):
    """[start, end] of each stretch with no words: silence, or speech left out."""
    edges = [0.0, *(t for s in segments for t in (s["start"], s["end"])), duration]
    return [[a, b] for a, b in zip(edges[::2], edges[1::2]) if b - a >= PAUSE_SECONDS]


def _saved(folder):
    try:
        return json.loads((folder / FILE).read_text(encoding="utf-8"))["parts"]
    except FileNotFoundError:
        return []


def times(folder):
    """{part number: (start, end)} in seconds, or {} for a folder that is not a transcript."""
    return {p["page"]: (p["start"], p["end"]) for p in _saved(folder)}


def marks(folder, number):
    """What to say of one part: {"unsure": segments, "gaps": [start, end] pairs}."""
    part = next((p for p in _saved(folder) if p["page"] == number), {})
    return {"unsure": part.get("unsure", []), "gaps": part.get("gaps", [])}


def line_times(folder):
    """{part number: the time each of its lines starts}. Transcripts saved before these were
    kept have none."""
    return {p["page"]: p["at"] for p in _saved(folder) if "at" in p}


def reasons(folder):
    """{part number: why it should be checked by listening}."""
    found = {}
    for part in _saved(folder):
        why = []
        if part.get("unsure"):
            why.append("unsure at " + ", ".join(clock(s["start"]) for s in part["unsure"]))
        why += [f"no words written from {clock(a)} to {clock(b)}"
                for a, b in part.get("gaps", []) if b - a >= GAP_SECONDS]
        if why:
            found[part["page"]] = "Check by listening: " + "; ".join(why)
    return found


def clock(seconds):
    hours, rest = divmod(int(seconds), 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def _save(name, out, made):
    """Write a transcript's parts and passages into its folder."""
    import corrections  # these import ingest, which imports this module when it needs it
    from ingest import chunk_lines
    out.mkdir(parents=True, exist_ok=True)

    def write(file, value):
        (out / file).write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")

    try:
        write(FILE, {"parts": [{k: v for k, v in p.items() if k != "text"} for p in made]})
        write("report.json", {"pages": [{"page": p["page"], "reasons": []} for p in made]})
        write("sections.json", {"method": "none", "sections": []})
        passages = [{"source": name, "page": p["page"], "needs_check": False, "text": text,
                     "title": None, "section": None, "lines": [first, last],
                     "kinds": [[first, last, KIND]], "start": p["start"], "end": p["end"]}
                    for p in made for text, first, last in chunk_lines(p["text"])]
        passages = corrections.apply(out, passages)
        write("passages.json", passages)
    except OSError:
        shutil.rmtree(out, ignore_errors=True)
        raise
    print(f"{len(passages)} passages from {name}")
    return passages


def ingest(path):
    """Save a caption file's passages, as ingest.ingest does for a document."""
    from ingest import folder_for
    data = path.read_bytes()
    try:
        made = parts(cues(data, path.name))
    except ValueError as error:
        raise ValueError(f"Could not read {path.name}: {error}") from None
    return _save(path.name, folder_for(path.name, data), made)


def ingest_segments(name, out, segments, duration):
    """Save what transcribe.py made of an audio or video file. Its words are all kept; the
    unsure stretches and the gaps are recorded beside the parts, never in their text, so
    that a mark can never be searched or back an answer."""
    made = parts([(s["start"], s["end"], s["text"]) for s in segments])
    if not made:
        raise ValueError(f"No speech was heard in {name}.")
    for part in made:
        part["unsure"], part["gaps"] = [], []
    # Every word is kept and in order, so counting them shows which parts hold a segment's.
    said = [0, *accumulate(len(s["text"].split()) for s in segments)]
    held = [0, *accumulate(len(p["text"].split()) for p in made)]
    for i, item in zip(doubtful(segments), unsure(segments)):
        for part, first, last in zip(made, held, held[1:]):
            if first < said[i + 1] and said[i] < last:
                part["unsure"].append(item)
    for gap in gaps(segments, duration):
        # The part under way when it began: the last to have begun.
        [p for p in made if p["page"] == 1 or p["start"] <= gap[0]][-1]["gaps"].append(gap)
    return _save(name, out, made)
