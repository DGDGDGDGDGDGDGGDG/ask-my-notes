"""Turns one audio or video file into segments, in a process of its own (jobs.py starts it).

Usage: python transcribe.py <job folder> --device cuda|cpu [--parent PID]
       python transcribe.py --check       says what is missing, if anything
       python transcribe.py --download    fetches the model once; needs the network

Each segment is added to segments.jsonl in the job folder as soon as it is made, so that a
stop or a crash loses little and the next run carries on after the last one. The model is
loaded from this computer only. Needs the packages in requirements-transcribe.txt.
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

# The converter's Python does not add the script's folder to the import path.
sys.path.insert(0, str(Path(__file__).parent))
from transcript import GAP_SECONDS  # noqa: E402

MODEL = os.environ.get("STUDY_TRANSCRIBE_MODEL") or "large-v3-turbo"
SEGMENTS = "segments.jsonl"
JOB = "job.json"
RATE = 16000
TAIL_SECONDS = 1.5  # this much sound after the last words is heard again
HINT = "Install the packages in requirements-transcribe.txt and fetch the model (see README, Transcribing)."


def read_segments(folder):
    """(segments saved so far, the file's length or None, whether all of it was done).
    A line cut off by a stop is left out."""
    found, duration, done = [], None, False
    try:
        lines = (folder / SEGMENTS).read_text(encoding="utf-8").split("\n")
    except FileNotFoundError:
        return found, duration, done
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if "text" in record:
            found.append(record)
        elif "duration" in record:
            duration = record["duration"]
        elif record.get("done"):
            done = True
    return found, duration, done


def _trim(path):
    """Drop a half-written last line, so that the next one does not join on to it."""
    if path.exists():
        data = path.read_bytes()
        keep = data.rfind(b"\n") + 1
        if keep < len(data):
            with path.open("r+b") as file:
                file.truncate(keep)


def pieces(segment):
    """(start, end, words) of a segment, cut where a long pause falls inside it. With the
    voice filter a sentence can otherwise run across minutes of silence, which would hide
    the gap and give the words after it the wrong time."""
    words = segment.words or []
    cuts = [i for i in range(1, len(words)) if words[i].start - words[i - 1].end >= GAP_SECONDS]
    if not cuts:
        return [(segment.start, segment.end, segment.text)]
    return [(words[a].start, words[b - 1].end, "".join(w.word for w in words[a:b]))
            for a, b in zip([0, *cuts], [*cuts, len(words)])]


def _bare(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def run(folder, audio, model):
    """Transcribe what is left of audio (16 kHz samples) and save each segment as it comes."""
    path = folder / SEGMENTS
    _trim(path)
    saved, _, done = read_segments(folder)
    if done:
        return
    start = saved[-1]["end"] if saved else 0.0
    duration = len(audio) / RATE
    with path.open("a", encoding="utf-8") as file:
        def write(record):
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            file.flush()

        write({"duration": round(duration, 2)})
        def hear(since, again=False):
            """Transcribe from here on, saving each segment. Returns their words."""
            rest, words = audio[int(since * RATE):], []
            if len(rest) < RATE // 2:  # less than half a second holds no words
                return words
            segments, _ = model.transcribe(
                rest, language="en", vad_filter=True, condition_on_previous_text=False,
                word_timestamps=True, hallucination_silence_threshold=2.0)
            for segment in segments:
                records = [{"start": round(since + a, 2), "end": round(min(since + b, duration), 2),
                            "text": " ".join(text.split()),
                            "logprob": round(segment.avg_logprob, 3),
                            "no_speech": round(segment.no_speech_prob, 3),
                            "compression": round(segment.compression_ratio, 3),
                            **({"again": True} if again else {})}
                           for a, b, text in pieces(segment) if text.strip()]
                if again:  # not the last words over again, where the first pass timed them short
                    records = [r for r in records if _bare(r["text"]) not in _bare(heard[-1]["text"])]
                # In one write, so that a stop cannot keep only the start of a segment.
                if records:
                    file.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
                    file.flush()
                    words += records
            return words

        heard = saved + hear(start)
        # The model can stop before a closing sentence, such as "Thank you for watching", so
        # what is left after its last words is heard once more, and marked as one to check.
        if heard and duration - heard[-1]["end"] >= TAIL_SECONDS:
            hear(heard[-1]["end"], again=True)
        write({"done": True})


def add_cuda_libraries():
    """NVIDIA's libraries installed with pip are not found on Windows unless on the path."""
    spec = importlib.util.find_spec("nvidia")
    for root in (spec.submodule_search_locations if spec else []):
        for name in ("cublas", "cudnn", "cuda_nvrtc"):
            folder = Path(root) / name / "bin"
            if folder.is_dir():
                os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"


def problem():
    """Why transcribing cannot work here, or None."""
    if not importlib.util.find_spec("faster_whisper"):
        return f"The transcriber is not installed. {HINT}"
    if not os.path.isdir(MODEL):
        try:
            from faster_whisper.utils import download_model
            folder = download_model(MODEL, local_files_only=True)
            if not (Path(folder) / "model.bin").exists():
                raise FileNotFoundError
        except Exception:
            return f"The transcription model {MODEL} is not on this computer. {HINT}"
    return None


def stop_with(parent):
    """End this process when the app that started it is gone, however it ended."""
    from ollama_service import created
    born = created(parent)

    def watch():
        while born is not None and created(parent) == born:
            time.sleep(2)
        os._exit(1)

    threading.Thread(target=watch, daemon=True).start()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", nargs="?", type=Path)
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cpu")
    parser.add_argument("--parent", type=int)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download:
        from faster_whisper.utils import download_model
        print(f"Model saved in {download_model(MODEL)}")
        return
    # Nothing is fetched or reported: the model comes from this computer.
    os.environ["HF_HUB_OFFLINE"] = os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if args.check:
        if why := problem():
            sys.exit(why)
        return
    if args.parent:
        stop_with(args.parent)
    if why := problem():
        sys.exit(why)
    add_cuda_libraries()
    from faster_whisper import WhisperModel, decode_audio
    job = json.loads((args.folder / JOB).read_text(encoding="utf-8"))
    try:
        audio = decode_audio(job["media"], sampling_rate=RATE)
    except Exception as error:
        # A file with no sound track raises IndexError; anything else is taken as damage.
        why = "it has no sound track" if isinstance(error, IndexError) else "it may be damaged"
        sys.exit(f"No sound could be read from that file: {why}.")
    model = WhisperModel(MODEL, device=args.device, compute_type="int8", local_files_only=True)
    run(args.folder, audio, model)


if __name__ == "__main__":
    main()
