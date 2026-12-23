"""Recording the computer's sound, with a stand-in for the device and no sound card."""
import array
import ctypes
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import jobs  # noqa: E402
import record  # noqa: E402
import recordings  # noqa: E402
import server  # noqa: E402

RATE = record.RATE


def sound(seconds, loud=1000):
    return array.array("h", [loud]).tobytes() * int(seconds * RATE)


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class Device:
    """Gives each listed (seconds that pass, sound) in turn. What is not bytes is done instead."""

    def __init__(self, clock, stop, steps):
        self.clock, self.stop, self.steps = clock, stop, steps
        self.moved = self.closed = False

    def read(self, timeout):
        if not self.steps:
            self.stop.set()
            return b""
        passes, data = self.steps.pop(0)
        self.clock.now += passes
        if data == "move":
            self.moved = True
            return b""
        if isinstance(data, Exception):
            raise data
        return data

    def changed(self):
        return self.moved

    def close(self):
        self.closed = True


class Recorder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.clock, self.stop, self.reports = Clock(), threading.Event(), []

    def run_with(self, *lists):
        self.devices = [Device(self.clock, self.stop, list(steps)) for steps in lists]
        opened = iter(self.devices)
        self.stop.wait = lambda seconds: setattr(self.clock, "now", self.clock.now + seconds)
        record.record(self.folder, lambda: next(opened), self.stop, self.reports.append, self.clock)
        return record.read_meta(self.folder)

    def frames(self, path):
        with wave.open(str(path), "rb") as file:
            self.assertEqual((file.getnchannels(), file.getsampwidth(), file.getframerate()), (1, 2, RATE))
            return file.getnframes()

    def test_sound_is_kept_in_one_minute_files_and_joined(self):
        meta = self.run_with([(25, sound(25))] * 5)
        self.assertEqual([self.frames(p) / RATE for p in record.parts(self.folder)], [60, 60, 5])
        self.assertEqual(record.length(self.folder), 125)
        self.assertEqual(meta["gaps"], [])
        record.join(self.folder, self.folder / "all.wav")
        self.assertEqual(self.frames(self.folder / "all.wav"), 125 * RATE)
        self.assertTrue(self.devices[0].closed)

    def test_a_file_cut_off_before_its_header_was_finished_is_still_read(self):
        self.run_with([(2, sound(2))])
        part = record.parts(self.folder)[0]
        data = bytearray(part.read_bytes())
        data[4:8] = data[40:44] = bytes(4)  # the sizes in the header were never written
        part.write_bytes(bytes(data) + b"\x01")  # and half a sample was
        self.assertEqual(record.length(self.folder), 2)
        record.join(self.folder, self.folder / "all.wav")
        self.assertEqual(self.frames(self.folder / "all.wav"), 2 * RATE)

    def test_a_changed_output_is_reopened_and_the_gap_filled_with_silence(self):
        meta = self.run_with([(1, sound(1)), (1, "move")], [(1.5, sound(1))])
        self.assertTrue(self.devices[0].closed)
        self.assertEqual(meta["gaps"], [{"at": 1.0, "seconds": 2.0}])
        self.assertAlmostEqual(record.length(self.folder), 4, places=2)

    def test_a_device_that_fails_or_goes_quiet_is_opened_again(self):
        meta = self.run_with([(1, sound(1)), (0.2, OSError("gone"))], [(3, sound(1))])
        self.assertEqual(len(meta["gaps"]), 1)
        self.assertAlmostEqual(record.length(self.folder), 1 + 0.2 + 0.5 + 3, places=2)

    def test_recording_ends_when_sound_is_lost_for_too_long(self):
        meta = self.run_with([(1, sound(1)), (record.GIVE_UP_AFTER + 2, sound(1))])
        self.assertIn("ended", meta)
        self.assertEqual(record.length(self.folder), 1)

    def test_a_recording_left_on_silence_ends_and_keeps_the_sound(self):
        silent = [(600, sound(600, 0))] * 2
        meta = self.run_with([(1, sound(1)), *silent, (600, sound(600, 0)), (1, sound(1))])
        self.assertEqual(meta["ended"], "Only silence for 30 minutes, so the recording ended.")
        self.assertEqual(record.length(self.folder), 1801)
        self.assertFalse(self.stop.is_set())
        self.assertTrue(self.devices[0].closed)

    def test_any_sound_starts_the_silence_count_again(self):
        with mock.patch.object(record, "QUIET_LIMIT", 60):
            meta = self.run_with([(59, sound(59, 0)), (1, sound(1)), (59, sound(59, 0))])
        self.assertNotIn("ended", meta)
        self.assertEqual(record.length(self.folder), 119)

    def test_sound_still_lost_at_stop_is_filled_and_listed(self):
        meta = self.run_with([(1, sound(1)), (1, "move")], [(1, b"")])
        self.assertEqual(meta["gaps"], [{"at": 1.0, "seconds": 2.5}])
        self.assertAlmostEqual(record.length(self.folder), 3.5, places=2)
        self.assertNotIn("ended", meta)

    def test_an_output_that_never_returns_before_stop_is_filled(self):
        def open_device():
            if opened:
                raise OSError("no output")
            opened.append(Device(self.clock, self.stop, [(1, sound(1)), (0.2, OSError("gone"))]))
            return opened[0]

        def wait(seconds):
            self.clock.now += seconds
            if self.clock.now >= 111:
                self.stop.set()

        opened, self.stop.wait = [], wait
        record.record(self.folder, open_device, self.stop, self.reports.append, self.clock)
        [gap] = record.read_meta(self.folder)["gaps"]
        self.assertEqual(gap["at"], 1.0)
        self.assertAlmostEqual(record.length(self.folder), self.clock.now - 100, places=2)

    def test_a_stop_after_too_long_without_sound_adds_no_silence(self):
        def sleep_then_stop(seconds):
            self.clock.now += record.GIVE_UP_AFTER + 5
            self.stop.set()

        self.stop.wait = sleep_then_stop
        device = Device(self.clock, self.stop, [(1, sound(1)), (0.2, OSError("gone"))])
        opened = iter([device])
        record.record(self.folder, lambda: next(opened), self.stop, self.reports.append, self.clock)
        self.assertIn("ended", record.read_meta(self.folder))
        self.assertEqual(record.length(self.folder), 1)

    def test_why_a_recording_stopped_early_is_noted(self):
        with mock.patch.object(record.Writer, "silence", side_effect=OSError("disk full")), \
                self.assertRaises(OSError):
            self.run_with([(1, sound(1)), (5, sound(1))])
        self.assertIn("disk full", record.read_meta(self.folder)["ended"])
        self.assertEqual(record.length(self.folder), 1)

    def test_level_and_silence_are_reported(self):
        self.run_with([(1, sound(1, 16384)), (31, sound(31, 0))])
        self.assertEqual(self.reports[0]["level"], 0.5)
        self.assertEqual(self.reports[-1]["quiet"], 31)
        self.assertEqual(self.reports[-1]["level"], 0)

    def test_the_folder_is_marked_as_in_use_only_while_recording(self):
        seen = []
        record.record(self.folder, lambda: Device(self.clock, self.stop, [(1, sound(1))]), self.stop,
                      lambda status: seen.append(record.in_use(self.folder)), self.clock)
        self.assertEqual(set(seen), {True})
        self.assertFalse(record.in_use(self.folder))

    def test_outputs_whose_cut_names_match_are_told_apart(self):
        class Winmm:
            number, endpoint, has_ids = 0, "{0.0.0}.{first}", True

            def waveOutMessage(self, device, message, first, second):
                if message == 0x2015:
                    first._obj.value = self.number
                    return 0
                if not self.has_ids:
                    return 1
                first.value = self.endpoint
                return 0

            def waveOutGetDevCapsW(self, device, caps, size):
                caps._obj.name = "Speakers (USB Audio Device num"
                return 0

        winmm = Winmm()
        with mock.patch.object(ctypes, "WinDLL", lambda name: winmm, create=True), \
                mock.patch.object(record.os, "name", "nt"):
            for winmm.has_ids in (True, False):
                winmm.number, winmm.endpoint = 0, "{0.0.0}.{first}"
                first = record.windows_default()
                winmm.number, winmm.endpoint = 1, "{0.0.0}.{second}"
                self.assertNotEqual(record.windows_default(), first)

    def test_the_loopback_of_exactly_this_output_is_taken(self):
        devices = [{"name": "Left Speakers [Loopback]"}, {"name": "Speakers [Loopback]"}]
        audio = mock.Mock()
        audio.get_loopback_device_info_generator.return_value = devices
        self.assertEqual(record.loopback_of(audio, {"name": "Speakers"}), devices[1])

    def test_a_device_that_cannot_be_opened_records_nothing(self):
        def fail():
            raise OSError("no output")

        with self.assertRaises(OSError):
            record.record(self.folder, fail, self.stop, self.reports.append)
        self.assertEqual(record.parts(self.folder), [])


class Stdin(unittest.TestCase):
    def test_the_apps_pipe_is_moved_off_standard_input(self):
        # Left there, a thread waiting on it stops the sound libraries loading on Windows.
        code = ("import os, record; pipe = record.own_stdin(); "
                "print(repr(os.read(0, 10)), pipe.readline().strip())")
        result = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, sys.argv[1]); {code}",
                                 str(Path(record.__file__).parent)],
                                input="stop\n", capture_output=True, text=True, timeout=60)
        self.assertEqual(result.stdout.strip(), "b'' stop", result.stderr)


# Stands in for record.py as a process: writes a second of sound, reports, and waits to be stopped.
FAKE = """
import sys
sys.path.insert(0, {root!r})
from pathlib import Path
import record
folder = Path(sys.argv[1])
if {fail!r}:
    sys.exit("The sound could not be recorded: no output")
mark = record.held(folder)
mark.__enter__()
writer = record.Writer(folder)
writer.write(bytes(2 * record.RATE))
writer.file.flush()
record.write_meta(folder, {{"started": "2026-03-05T10:30:00", "gaps": []}})
print('{{"seconds": 1.0, "level": 0.2, "quiet": 0, "lost": false}}', flush=True)
sys.stdin.readline()
writer.close()
"""


class Held(unittest.TestCase):
    """The app's side: starting, stopping, saving and deleting."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.worker = self.data / "fake.py"
        self.fake()
        for target, name, value in ((recordings, "DATA", self.data), (jobs, "DATA", self.data),
                                    (server, "DATA", self.data), (recordings, "check", lambda: None),
                                    (recordings, "command", lambda *a: [sys.executable, str(self.worker), *a]),
                                    (server, "notes", lambda: {})):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(recordings.stop)

    def fake(self, fail=False):
        root = str(Path(__file__).resolve().parents[1])
        self.worker.write_text(FAKE.format(root=root, fail=fail), encoding="utf-8")

    def record_one(self):
        recordings.start()
        self.assertEqual(recordings.state()["running"]["level"], 0.2)
        self.assertEqual(recordings.state()["kept"], [])  # not while it runs
        with self.assertRaisesRegex(ValueError, "already running"):
            recordings.start()
        state = server.change_recording("POST", ["stop"], {})
        self.assertIsNone(state["running"])
        [kept] = state["kept"]
        self.assertEqual((kept["name"], kept["seconds"]), ("Lecture 5 Mar 2026 10.30", 1.0))
        return kept

    def test_a_stopped_recording_is_saved_to_be_transcribed_later(self):
        kept = self.record_one()
        saved = server.change_recording("POST", ["save"], {"id": kept["id"], "name": kept["name"]})
        self.assertEqual(saved["kept"], [])
        self.assertEqual(saved["name"], "Lecture 5 Mar 2026 10.30.wav")
        self.assertTrue((self.data / "uploads" / saved["name"]).exists())
        [job] = jobs.listed()
        self.assertEqual((job["name"], job["state"], job["done"]), (saved["name"], "stopped", 0))
        self.assertEqual(list((self.data / "uploads").glob("*.part")), [])

    def test_saving_and_transcribing_now_keeps_the_sound_when_the_model_is_missing(self):
        kept = self.record_one()
        with mock.patch.object(jobs, "check", side_effect=ValueError("No model.")):
            saved = server.save_recording(kept["id"], "Week 3", now=True)
        self.assertIn("No model.", saved["note"])
        self.assertEqual([job["name"] for job in jobs.listed()], ["Week 3.wav"])

    def test_the_saved_file_is_flushed_before_the_pieces_are_deleted(self):
        kept = self.record_one()
        done = []
        with mock.patch.object(server.os, "fsync", lambda number: done.append("flushed")), \
                mock.patch.object(recordings, "discard", lambda identity: done.append("deleted")):
            server.save_recording(kept["id"], "Week 3")
        self.assertEqual(done, ["flushed", "flushed", "deleted"])  # the sound, then its listing

    def test_a_bad_or_taken_name_leaves_the_recording(self):
        kept = self.record_one()
        for name in ("", "  ", "a/b", "..\\up", "a:b", "why?"):
            with self.assertRaises(ValueError, msg=name):
                server.save_recording(kept["id"], name)
        jobs.add("Week 3.wav", self.data / "other.wav", "other")
        with self.assertRaisesRegex(ValueError, "already added"):
            server.save_recording(kept["id"], "week 3")
        self.assertEqual(len(recordings.state()["kept"]), 1)

    def test_only_recordings_the_app_holds_can_be_deleted(self):
        kept = self.record_one()
        for identity in ("..", ".", "../uploads", "nothing"):
            with self.assertRaises(ValueError):
                recordings.discard(identity)
        self.assertEqual(server.change_recording("DELETE", [], {"id": kept["id"]})["kept"], [])

    def test_another_copy_of_the_app_leaves_a_running_recording_alone(self):
        recordings.start()
        identity = recordings.current["id"]
        with mock.patch.object(recordings, "current", {}):  # what a second copy holds: nothing
            self.assertEqual(recordings.state(), {"running": None, "kept": []})
            with self.assertRaisesRegex(ValueError, "no longer there"):
                recordings.discard(identity)
        recordings.stop()
        self.assertEqual([kept["id"] for kept in recordings.state()["kept"]], [identity])

    def test_pieces_that_cannot_be_removed_after_saving_are_not_offered_again(self):
        kept = self.record_one()
        with mock.patch.object(recordings.shutil, "rmtree"), \
                mock.patch.object(jobs, "check"), mock.patch.object(jobs, "start") as begin:
            saved = server.change_recording(
                "POST", ["save"], {"id": kept["id"], "name": "Week 3", "now": "1"})
            self.assertEqual(saved["kept"], [])
        begin.assert_called_once()
        self.assertEqual(recordings.state()["kept"], [])  # tried again, and now removed
        self.assertEqual(list((self.data / "recording").iterdir()), [])

    def test_stopping_while_already_stopping_does_no_harm(self):
        recordings.start()
        recordings.current["process"].stdin.close()  # as the other call leaves it
        recordings.stop()
        self.assertIsNone(recordings.state()["running"])

    def test_a_recording_left_by_a_crash_is_offered(self):
        folder = self.data / "recording" / "old"
        folder.mkdir(parents=True)
        (folder / "00001.wav").write_bytes(bytes(record.HEADER + 2 * RATE))  # no meta either
        (folder / record.LOCK).touch()  # no longer held by anyone
        [kept] = recordings.state()["kept"]
        self.assertEqual(kept["seconds"], 1.0)
        self.assertTrue(kept["name"].startswith("Lecture "))

    def test_a_recorder_that_fails_says_why_and_leaves_nothing(self):
        self.fake(fail=True)
        with self.assertRaisesRegex(ValueError, "no output"):
            recordings.start()
        self.assertEqual(recordings.state(), {"running": None, "kept": []})
        self.assertEqual(list((self.data / "recording").iterdir()), [])

    def test_missing_packages_are_named(self):
        with mock.patch.object(record.importlib.util, "find_spec", return_value=None), \
                mock.patch.object(record.os, "name", "nt"):
            self.assertIn("not installed", record.problem())


if __name__ == "__main__":
    unittest.main()
