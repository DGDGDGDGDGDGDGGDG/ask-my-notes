"""Transcribing audio and video, with made-up segments and a stand-in for the model."""
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import corrections  # noqa: E402
import find  # noqa: E402
import ingest  # noqa: E402
import jobs  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
import subjects  # noqa: E402
import transcribe  # noqa: E402
import transcript  # noqa: E402
from test_find import Notes  # noqa: E402


def segment(start, end, text, logprob=-0.2, no_speech=0.05, compression=1.3):
    return {"start": start, "end": end, "text": text, "logprob": logprob,
            "no_speech": no_speech, "compression": compression}


class Marks(unittest.TestCase):
    def test_doubtful_segments_are_marked_and_none_is_removed(self):
        for doubt in ({"logprob": -0.9}, {"no_speech": 0.7}, {"compression": 2.5}):
            found = transcript.unsure([segment(0, 5, "Fine."), segment(5, 9, "Odd.", **doubt)])
            self.assertEqual(found, [{"start": 5, "end": 9, "text": "Odd."}], doubt)
        self.assertEqual(transcript.unsure([segment(0, 5, "Fine."), segment(5, 9, "Also fine.")]), [])

    def test_repeats_are_marked_across_and_within_segments(self):
        said = [segment(0, 2, "Thank you."), segment(2, 4, "thank you"), segment(4, 6, "Thank you!")]
        self.assertEqual(len(transcript.unsure(said)), 3)
        self.assertEqual(transcript.unsure(said[:2]), [])
        self.assertTrue(transcript.loops("so we go and so we go and so we go and so we go and".split()))
        self.assertTrue(transcript.loops(["no"] * 4))
        self.assertFalse(transcript.loops("it is very very very good".split()))

    def test_long_stretches_with_no_words_are_shown(self):
        said = [segment(12, 20, "A."), segment(24, 30, "B."), segment(90, 95, "C.")]
        self.assertEqual(transcript.gaps(said, 100), [[0.0, 12], [20, 24], [30, 90], [95, 100]])
        self.assertEqual(transcript.gaps(said, 110)[-1], [95, 110])


class Model:
    """Stands in for faster-whisper: says one segment for each given (start, end, words)."""

    def __init__(self, said, fail_after=None):
        self.said, self.fail_after, self.heard = said, fail_after, []

    def transcribe(self, audio, **settings):
        self.heard.append((len(audio) / transcribe.RATE, settings))

        def segments():
            for i, (start, end, text) in enumerate(self.said):
                if i == self.fail_after:
                    raise RuntimeError("out of memory")
                yield SimpleNamespace(start=start, end=end, text=text, words=None, avg_logprob=-0.2,
                                      no_speech_prob=0.1, compression_ratio=1.2)
        return segments(), None


class Worker(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.audio = [0] * (20 * transcribe.RATE)

    def test_saves_as_it_goes_and_carries_on_after_the_last_segment(self):
        with self.assertRaisesRegex(RuntimeError, "memory"):
            transcribe.run(self.folder, self.audio, Model([(0, 4, " One. "), (4, 8, "Two.")], fail_after=1))
        saved, duration, done = transcribe.read_segments(self.folder)
        self.assertEqual(([s["text"] for s in saved], duration, done), (["One."], 20, False))
        with (self.folder / transcribe.SEGMENTS).open("a") as file:
            file.write('{"start": 4, "end"')  # cut off by a stop
        model = Model([(0, 4, "Two."), (4, 30, "Three.")])
        transcribe.run(self.folder, self.audio, model)
        saved, _, done = transcribe.read_segments(self.folder)
        self.assertEqual([(s["start"], s["end"], s["text"]) for s in saved],
                         [(0, 4, "One."), (4, 8, "Two."), (8, 20, "Three.")])
        self.assertTrue(done)
        length, settings = model.heard[0]
        self.assertEqual(length, 16)  # only what was left
        self.assertEqual((settings["vad_filter"], settings["condition_on_previous_text"],
                          settings["word_timestamps"], settings["language"]), (True, False, True, "en"))
        transcribe.run(self.folder, self.audio, None)  # done: the model is not used

    def test_a_segment_is_cut_where_it_runs_across_a_long_silence(self):
        words = [SimpleNamespace(start=a, end=b, word=w) for a, b, w in
                 ((0, 1, " Full"), (1, 2, " stop."), (30, 31, " After"), (31, 32, " that."))]
        segment = SimpleNamespace(start=0, end=32, text=" Full stop. After that.", words=words)
        self.assertEqual(transcribe.pieces(segment), [(0, 2, " Full stop."), (30, 32, " After that.")])
        segment.words = words[:2]
        self.assertEqual(transcribe.pieces(segment), [(0, 32, segment.text)])


# A stand-in for transcribe.py: saves one segment, then does what the first line of the file says.
WORKER = """
import json, sys, time
from pathlib import Path
if "--check" in sys.argv:
    sys.exit()
folder = Path(sys.argv[1])
job = json.loads((folder / "job.json").read_text())
what = Path(job["media"]).read_text().split()
device = sys.argv[sys.argv.index("--device") + 1]
path = folder / "segments.jsonl"
saved = path.read_text() if path.exists() else ""
segment = dict(start=0, end=5, text="Ribosomes make proteins.", logprob=-0.2, no_speech=0, compression=1)
with path.open("a") as file:
    if not saved:
        file.write(json.dumps({"duration": 40}) + "\\n" + json.dumps(segment) + "\\n")
        file.flush()
    if "slow" in what and not saved:
        time.sleep(60)
    if "nogpu" in what and device == "cuda":
        sys.exit("RuntimeError: no graphics card")
    if "broken" in what:
        sys.exit("No sound could be read from that file.")
    if "quiet" in what:
        path.write_text(json.dumps({"duration": 40}) + "\\n" + json.dumps({"done": True}) + "\\n")
    else:
        file.write(json.dumps(dict(segment, start=20, end=25, text="Later words.")) + "\\n")
        file.write(json.dumps({"done": True}) + "\\n")
"""


class Tail(unittest.TestCase):
    def test_what_is_left_after_the_last_words_is_heard_again_and_marked(self):
        class Twice:
            calls = 0

            def transcribe(self, audio, **settings):
                self.calls += 1
                said = [(0, 4, "One.")] if self.calls == 1 else [(0, 2, "One."), (2, 4, "Thank you.")]
                return Model(said).transcribe(audio, **settings)

        with tempfile.TemporaryDirectory() as folder:
            transcribe.run(Path(folder), [0] * (10 * transcribe.RATE), Twice())
            saved = transcribe.read_segments(Path(folder))[0]
        self.assertEqual([(s["start"], s["text"], s.get("again", False)) for s in saved],
                         [(0, "One.", False), (6, "Thank you.", True)])
        self.assertEqual(transcript.doubtful(saved), [1])


class Folders(Notes):
    """Notes in temporary folders, with a stand-in transcriber."""

    def setUp(self):
        super().setUp()
        worker = self.data.parent / f"{self.data.name}-worker.py"
        worker.write_text(WORKER, encoding="utf-8")
        self.addCleanup(worker.unlink)
        for patch in (mock.patch.object(search, "DATA", self.data),
                      mock.patch.object(server, "DATA", self.data),
                      mock.patch.object(subjects, "DATA", self.data),
                      mock.patch.object(ingest, "DATA", self.data),
                      mock.patch.object(jobs, "DATA", self.data),
                      mock.patch.object(jobs, "WORKER", worker),
                      mock.patch.object(jobs, "python", lambda: sys.executable),
                      mock.patch.object(server, "use_ollama", lambda: None),
                      mock.patch.object(server, "load_index", lambda *a: None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(jobs.stop)

    def add(self, name, content, subject=None):
        data = content.encode()
        server.add_media(name, io.BytesIO(data), len(data), subject)

    def wait(self):
        thread = jobs.current.get("thread")
        if thread:
            thread.join(30)

    def until_saved(self):
        for _ in range(300):
            if jobs.listed()[0]["done"]:
                return
            time.sleep(0.1)
        self.fail("nothing was saved")

class Jobs(Folders):
    def test_a_file_becomes_a_source_when_all_of_it_is_done(self):
        subject = subjects.create("Biology")
        self.add("talk.mp4", "fine", subject)
        self.wait()
        self.assertEqual(jobs.listed(), [])
        note, = server.list_notes()
        self.assertEqual((note["name"], note["seconds"], note["subject"], note["to_check"],
                          note["has_original"], note["can_show"]),
                         ("talk.mp4", 25, subject, [1], False, False))
        context = find.context("talk.mp4", 1)
        self.assertEqual(context["text"], "Ribosomes make proteins.\nLater words.")
        self.assertEqual((context["gaps"], context["unsure"]), ([[5, 20], [25, 40]], []))
        self.assertEqual(find.search("ribosomes")["exact"][0]["kind"], "transcript")
        with self.assertRaisesRegex(ValueError, "already added"):
            self.add("Talk.MP4", "fine")
        server.remove_notes("talk.mp4")
        self.assertEqual((search.notes(), list((self.data / "uploads").iterdir())), ({}, []))

    def test_the_processor_takes_over_where_the_card_fails(self):
        self.add("talk.mp3", "nogpu")
        self.wait()
        self.assertEqual(search.notes()["talk.mp3"][1][0]["text"],
                         "Ribosomes make proteins.\nLater words.")

    def test_stop_keeps_what_was_done_and_it_can_be_resumed(self):
        self.add("talk.wav", "slow")
        self.until_saved()
        self.add("next.wav", "fine")  # one at a time: this one waits
        rows = {row["name"]: row for row in jobs.listed()}
        self.assertEqual((rows["talk.wav"]["state"], rows["next.wav"]["state"]), ("running", "stopped"))
        with self.assertRaisesRegex(ValueError, "talk.wav is being transcribed"):
            jobs.start("next.wav", server.finish_media)
        server.change_transcription("POST", ["stop"], "talk.wav")
        row = next(r for r in jobs.listed() if r["name"] == "talk.wav")
        self.assertEqual((row["state"], row["done"], row["total"]), ("stopped", 5, 40))
        self.assertEqual(search.notes(), {})  # part of a lecture is not a source
        server.change_transcription("POST", ["resume"], "talk.wav")
        self.wait()
        self.assertEqual(search.notes()["talk.wav"][1][0]["text"],
                         "Ribosomes make proteins.\nLater words.")

    def test_a_failure_is_shown_and_the_file_can_be_removed(self):
        for name, content, why in (("a.m4a", "broken", "No sound could be read"),
                                   ("b.m4a", "quiet", "No speech was heard")):
            self.add(name, content)
            self.wait()
            row, = jobs.listed()
            self.assertEqual(row["state"], "failed")
            self.assertIn(why, row["error"])
            server.change_transcription("DELETE", [], name)
            self.assertEqual((jobs.listed(), list((self.data / "uploads").iterdir()), search.notes()),
                             ([], [], {}))

    def test_a_file_still_arriving_keeps_the_app_open(self):
        seen = []

        class Slow(io.BytesIO):
            def read(self, size=-1):
                seen.append(server.unfinished())
                return super().read(size)

        server.add_media("talk.mp3", Slow(b"fine"), 4)
        self.assertEqual(seen, ["a question or a file is being worked on"])
        self.assertEqual(server.arriving, set())

    def test_a_refused_or_cut_off_upload_leaves_nothing(self):
        for name, stream, length, why in (
                ("talk.txt", b"x", 1, "not an audio or video"),
                ("a:b.mp3", b"x", 1, "colon"),
                ("talk.mp3", b"x", 2, "did not arrive"),
                ("talk.mp3", b"", 0, "empty")):
            with self.assertRaisesRegex(ValueError, why):
                server.add_media(name, io.BytesIO(stream), length)
        self.assertEqual([p for p in self.data.rglob("*") if p.is_file()], [])
        with mock.patch.object(jobs, "check", side_effect=ValueError("not installed")), \
                self.assertRaisesRegex(ValueError, "not installed"):
            self.add("talk.mp3", "fine")
        self.assertEqual(jobs.listed(), [])

    def test_unsure_stretches_are_parts_to_check_and_never_in_the_text(self):
        said = [segment(0, 5, "Clear words."), segment(100, 105, "Unclear words.", logprob=-1.2),
                segment(106, 110, "Clear again.")]
        transcript.ingest_segments("talk.mp3", self.data / "talk-1", said, 110)
        folder, passages = search.notes()["talk.mp3"]
        self.assertEqual([p["page"] for p in passages], [1, 2])
        self.assertNotIn("Check", " ".join(p["text"] for p in passages))
        self.assertEqual(corrections.overview(folder),
                         [{"page": 1, "reason": "Check by listening: no words written from 0:05 to 1:40",
                           "status": None},
                          {"page": 2, "reason": "Check by listening: unsure at 1:40", "status": None}])
        page = server.checks("GET", {"source": "talk.mp3", "page": "2"})
        self.assertEqual(page["unsure"], [{"start": 100, "end": 105, "text": "Unclear words."}])
        self.assertEqual(transcript.marks(folder, 1)["gaps"], [[5, 100]])

    def test_an_unsure_stretch_over_two_parts_marks_both(self):
        said = [segment(0, 30, "Cells hold"), segment(50, 58, "one nucleus."),
                segment(59, 70, "Most do. Ribosomes make", logprob=-1.2),
                segment(70, 75, "proteins.")]
        transcript.ingest_segments("talk.mp3", self.data / "talk-1", said, 75)
        folder, passages = search.notes()["talk.mp3"]
        self.assertEqual(len(passages), 2)
        for number in (1, 2):
            self.assertEqual([s["start"] for s in transcript.marks(folder, number)["unsure"]], [59])

    def test_words_after_a_long_pause_are_not_timed_from_before_it(self):
        said = [segment(0, 4, "So the answer"), segment(305, 310, "is ribosomes.")]
        transcript.ingest_segments("talk.mp3", self.data / "talk-1", said, 310)
        folder, _ = search.notes()["talk.mp3"]
        self.assertEqual(transcript.times(folder), {1: (0, 4), 2: (305, 310)})
        self.assertEqual(corrections.overview(folder)[0]["reason"],
                         "Check by listening: no words written from 0:04 to 5:05")

    def test_an_answer_citing_an_unsure_part_says_so(self):
        transcript.ingest_segments("talk.mp3", self.data / "talk-1",
                                   [segment(0, 5, "Ribosomes make proteins.", logprob=-1.2)], 5)
        folder, passages = search.notes()["talk.mp3"]
        reply = {"status": "supported", "text": "Ribosomes make proteins.", "page": 1,
                 "quote": "Ribosomes make proteins.", "source": "talk.mp3"}

        def asked():
            with mock.patch.object(server, "standalone", lambda q, h: q), \
                    mock.patch.object(server, "search", lambda *a: [(1.0, passages[0])]), \
                    mock.patch.object(server, "generate", lambda *a: dict(reply)), \
                    mock.patch.object(server, "save_history", lambda entry: None), \
                    mock.patch.object(server, "load_index", lambda *a: ()):
                return server.ask("What makes proteins?", ["talk.mp3"])["transcript"]

        def studied():
            """The unsure mark on a quiz question, a card and a guide line citing the part."""
            item = {"source": "talk.mp3", "page": 1}
            with mock.patch.object(server, "next_question", lambda *a, **k: dict(item)), \
                    mock.patch.object(server, "unused_pages", lambda *a: [("talk.mp3", 1)]), \
                    mock.patch.object(server.guide, "write",
                                      lambda part: {"lines": [dict(item)], "left_out": 0}), \
                    mock.patch.object(server, "load_index", lambda *a: ([], None)):
                made = (server.quiz(["talk.mp3"], []), server.card(["talk.mp3"], [])["card"],
                        server.study_guide(["talk.mp3"], [])["part"]["lines"][0])
            return [bool(each.get("unsure")) for each in made]

        self.assertEqual(asked(), "unsure")
        self.assertEqual(studied(), [True] * 3)
        corrections.save(folder, 1, "ok", passages[0]["text"], passages[0]["text"])
        self.assertEqual(asked(), "cited")
        self.assertEqual(studied(), [False] * 3)


if __name__ == "__main__":
    unittest.main()
