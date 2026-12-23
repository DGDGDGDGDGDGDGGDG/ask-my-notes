"""Records the sound this computer plays, in a process of its own (recordings.py starts it).

Usage: python record.py <folder>    records until a line arrives on stdin, or stdin closes
       python record.py --check     says what is missing, if anything

The sound goes into the folder as 16 kHz mono WAV files of a minute each, written as it
arrives, so that a stop of any kind loses very little. What it hears is reported on stdout,
a line of JSON twice a second. Only the output is captured, never the microphone. Needs
Windows and the packages in requirements-transcribe.txt.
"""
import argparse
import array
import contextlib
import importlib.util
import json
import os
import queue
import sys
import threading
import time
import wave
from datetime import datetime
from pathlib import Path

RATE = 16000
PART_SECONDS = 60
HEADER = 44            # bytes before the sound in the WAV files written here
SILENT = 33            # a peak below this (of 32767) counts as silence: about -60 dB
LOST_AFTER = 2.0       # no sound at all for this long: the capture is opened again
GIVE_UP_AFTER = 600    # and after this long the recording ends, keeping what it has
QUIET_LIMIT = 1800     # it also ends after this long with only silence: it was likely forgotten
META = "meta.json"
LOCK = "lock"          # held by the process recording into the folder
HINT = "Install the packages in requirements-transcribe.txt (see README, Recording)."


class Writer:
    """Sound written into the folder's one-minute files."""

    def __init__(self, folder):
        self.folder, self.samples, self.number = folder, 0, 0
        self.file = self.wave = None

    @property
    def seconds(self):
        return self.samples / RATE

    def write(self, data):
        while data:
            if not self.wave:
                self.number += 1
                self.file = (self.folder / f"{self.number:05}.wav").open("wb")
                self.wave = wave.open(self.file, "wb")
                self.wave.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            room = (PART_SECONDS * RATE - self.wave.tell()) * 2
            piece, data = data[:room], data[room:]
            self.wave.writeframes(piece)
            self.file.flush()
            self.samples += len(piece) // 2
            if len(piece) == room:
                self.close()

    def silence(self, seconds):
        left = int(seconds * RATE)
        while left > 0:
            self.write(bytes(2 * min(left, RATE)))
            left -= RATE

    def close(self):
        if self.wave:
            self.wave.close()
            self.file.close()
            self.file = self.wave = None


def parts(folder):
    return sorted(folder.glob("[0-9]*.wav"))


def length(folder):
    """Seconds recorded, from the sizes of the files: their headers may not have been finished."""
    return sum(max(0, part.stat().st_size - HEADER) // 2 for part in parts(folder)) / RATE


def join(folder, target):
    """Put the parts together as one WAV file, whether or not the recording ended properly."""
    with wave.open(str(target), "wb") as whole:
        whole.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        for part in parts(folder):
            data = part.read_bytes()[HEADER:]
            whole.writeframes(data[:len(data) // 2 * 2])


@contextlib.contextmanager
def held(folder):
    """Mark the folder as being recorded into, for as long as this lasts or this process
    lives. Raises OSError if it is already marked."""
    with (folder / LOCK).open("a+b") as file:
        file.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            if os.name == "nt":
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


def in_use(folder):
    """Is a process, of this copy of the app or another, recording into the folder now?"""
    if not (folder / LOCK).exists():
        return False
    try:
        with held(folder):
            return False
    except OSError:
        return True


def read_meta(folder):
    try:
        meta = json.loads((folder / META).read_text(encoding="utf-8"))
        return meta if isinstance(meta, dict) else {}
    except (OSError, ValueError):
        return {}


def write_meta(folder, meta):
    part = folder / (META + ".part")
    part.write_text(json.dumps(meta), encoding="utf-8")
    os.replace(part, folder / META)


def peak(data):
    """The loudest sample in 16-bit sound, from 0 to 32767."""
    samples = array.array("h", data)
    return min(32767, max(max(samples), -min(samples))) if samples else 0


def _record(folder, open_device, stop, report, clock=time.monotonic):
    """Write what open_device() hears into the folder until stop is set.

    The times in a transcript are times in the lecture, so whenever sound is lost (the output
    device changed, or the computer paused) silence of the same length takes its place, and
    the gap is noted. A device has read(timeout), changed() and close().
    """
    writer = Writer(folder)
    meta = {"started": datetime.now().isoformat(timespec="seconds"), "gaps": []}
    write_meta(folder, meta)
    device = open_device()  # a failure here is the caller's: nothing has been recorded
    started = heard = loud = checked = told = opened = clock()
    level, reopened = 0, False
    why = None  # why it ended by itself, if it did
    lost = "The sound could not be captured for 10 minutes, so the recording ended."
    try:
        while not stop.is_set():
            data = b""
            if device:
                try:
                    data = device.read(0.2)
                except Exception:  # the device went away
                    device = _close(device)
            else:
                stop.wait(0.5)
                with contextlib.suppress(Exception):
                    device, reopened, opened = open_device(), True, clock()
            now = clock()
            if data:
                missing = now - started - writer.seconds - len(data) / 2 / RATE
                if missing >= (0.1 if reopened else LOST_AFTER):
                    if missing > GIVE_UP_AFTER:
                        break
                    meta["gaps"].append({"at": round(writer.seconds, 1), "seconds": round(missing, 1)})
                    write_meta(folder, meta)
                    writer.silence(missing)
                reopened = False
                writer.write(data)
                heard = now
                loudest = peak(data)
                level = max(level, loudest)
                if loudest >= SILENT:
                    loud = now
                elif now - loud >= QUIET_LIMIT:
                    why = f"Only silence for {QUIET_LIMIT // 60} minutes, so the recording ended."
                    break
            if now - heard > GIVE_UP_AFTER:
                break
            if device and now - checked >= 1:
                checked = now
                if device.changed() or now - max(heard, opened) > LOST_AFTER:
                    device = _close(device)
            if now - told >= 0.5:
                report({"seconds": round(now - started, 1), "level": round(level / 32767, 4),
                        "quiet": round(now - loud, 1), "lost": now - heard > LOST_AFTER})
                told, level = now, 0
        if not why and stop.is_set():  # stopped while the sound was lost: the end is still owed its time
            missing = clock() - started - writer.seconds
            if missing >= (0.1 if reopened or not device else LOST_AFTER):
                if missing <= GIVE_UP_AFTER:
                    meta["gaps"].append({"at": round(writer.seconds, 1), "seconds": round(missing, 1)})
                    write_meta(folder, meta)
                    writer.silence(missing)
                else:
                    why = lost
        elif not why:
            why = lost
        if why:
            meta["ended"] = why
            write_meta(folder, meta)
    except Exception as error:  # say why on the page, if the folder can still be written
        meta["ended"] = f"The recording stopped early: {error}"
        with contextlib.suppress(OSError):
            write_meta(folder, meta)
        raise
    finally:
        _close(device)
        writer.close()


def record(folder, open_device, stop, report, clock=time.monotonic):
    """_record, with the folder marked as in use meanwhile."""
    with held(folder):
        _record(folder, open_device, stop, report, clock)


def _close(device):
    if device:
        with contextlib.suppress(Exception):
            device.close()
    return None


def windows_default():
    """What tells the output Windows is using now from every other, or None if it cannot be
    asked. PortAudio keeps the list it made when it started, so it cannot see the device
    being changed. The name alone will not do: Windows cuts it at 31 characters, and two
    outputs can share that much."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class Caps(ctypes.Structure):
        _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD), ("version", wintypes.UINT),
                    ("name", wintypes.WCHAR * 32), ("formats", wintypes.DWORD),
                    ("channels", wintypes.WORD), ("reserved", wintypes.WORD),
                    ("support", wintypes.DWORD)]

    winmm = ctypes.WinDLL("winmm")
    number, flags = wintypes.DWORD(), wintypes.DWORD()
    mapper = ctypes.c_void_p(-1)  # WAVE_MAPPER
    preferred = 0x2015            # DRVM_MAPPER_PREFERRED_GET
    if winmm.waveOutMessage(mapper, preferred, ctypes.byref(number), ctypes.byref(flags)):
        return None
    endpoint = ctypes.create_unicode_buffer(512)
    query_id = 0x0811             # DRV_QUERYFUNCTIONINSTANCEID: the endpoint's own id
    if not winmm.waveOutMessage(ctypes.c_void_p(number.value), query_id, endpoint,
                                ctypes.c_size_t(ctypes.sizeof(endpoint))) and endpoint.value:
        return endpoint.value
    caps = Caps()
    if winmm.waveOutGetDevCapsW(ctypes.c_size_t(number.value), ctypes.byref(caps), ctypes.sizeof(caps)):
        return None
    return f"{number.value} {caps.name}"


def loopback_of(audio, output):
    """The loopback of this output. The library's own choice takes the first whose name
    merely contains the output's, which can be another output's."""
    name = f"{output['name']} [Loopback]"
    for device in audio.get_loopback_device_info_generator():
        if device["name"] == name:
            return device
    return audio.get_default_wasapi_loopback()


class Loopback:
    """What the default output plays, as 16 kHz mono 16-bit. Silence is played to the same
    output meanwhile: a loopback delivers nothing while nothing is playing."""

    def __init__(self):
        import av
        import numpy
        import pyaudiowpatch as pyaudio
        self.av, self.numpy, self.default = av, numpy, windows_default()
        self.heard = queue.Queue()
        self.audio, self.streams = pyaudio.PyAudio(), []
        try:
            output = self.audio.get_default_wasapi_device(d_out=True)
            source = loopback_of(self.audio, output)
            self.channels, self.rate = source["maxInputChannels"], int(source["defaultSampleRate"])
            self.resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            width = 2 * output["maxOutputChannels"]

            def play(_, frames, *__):
                return bytes(frames * width), pyaudio.paContinue

            def take(data, *_):
                self.heard.put(data)
                return None, pyaudio.paContinue

            rate = int(output["defaultSampleRate"])
            self.streams.append(self.audio.open(
                format=pyaudio.paInt16, channels=output["maxOutputChannels"], rate=rate,
                output=True, output_device_index=output["index"], stream_callback=play,
                frames_per_buffer=rate // 10))
            self.streams.append(self.audio.open(
                format=pyaudio.paInt16, channels=self.channels, rate=self.rate, input=True,
                input_device_index=source["index"], stream_callback=take,
                frames_per_buffer=self.rate // 10))
        except BaseException:
            self.close()
            raise

    def read(self, timeout):
        try:
            data = [self.heard.get(timeout=timeout)]
        except queue.Empty:
            return b""
        while not self.heard.empty():
            data.append(self.heard.get())
        samples = self.numpy.frombuffer(b"".join(data), dtype="int16").reshape(-1, self.channels)
        mono = samples.mean(axis=1).round().astype("int16").reshape(1, -1)
        frame = self.av.AudioFrame.from_ndarray(mono, format="s16", layout="mono")
        frame.sample_rate = self.rate
        return b"".join(out.to_ndarray().tobytes() for out in self.resampler.resample(frame))

    def changed(self):
        return windows_default() != self.default

    def close(self):
        for stream in self.streams:
            with contextlib.suppress(Exception):
                stream.close()
        self.streams = []
        self.audio.terminate()


@contextlib.contextmanager
def awake():
    """Stop Windows from going to sleep by itself. Closing the lid can still do it."""
    if os.name != "nt":
        yield
        return
    import ctypes
    continuous, system_required = 0x80000000, 0x00000001
    ctypes.windll.kernel32.SetThreadExecutionState(continuous | system_required)
    try:
        yield
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(continuous)


def problem():
    """Why recording cannot work here, or None."""
    if os.name != "nt":
        return "Recording the computer's sound only works on Windows."
    if not all(importlib.util.find_spec(name) for name in ("pyaudiowpatch", "av", "numpy")):
        return f"The recorder is not installed. {HINT}"
    return None


def own_stdin():
    """The pipe the app writes to, moved off standard input, which then reads nothing.

    On Windows, loading a library hangs while another thread is waiting to read the pipe on
    standard input, and the sound libraries are loaded after that wait has begun.
    """
    pipe = os.fdopen(os.dup(0))
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    return pipe


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", nargs="?", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if why := problem():
        sys.exit(why)
    if args.check:
        return
    stop, pipe = threading.Event(), own_stdin()

    def wait():
        pipe.readline()  # also returns when the app is gone, however it ended
        stop.set()

    def report(status):
        with contextlib.suppress(OSError):  # the app is gone: stdin will say so
            print(json.dumps(status), flush=True)

    threading.Thread(target=wait, daemon=True).start()
    try:
        with awake():
            record(args.folder, Loopback, stop, report)
    except KeyboardInterrupt:
        pass  # what was recorded is in the folder
    except Exception as error:
        sys.exit(f"The sound could not be recorded: {error}")


if __name__ == "__main__":
    main()
