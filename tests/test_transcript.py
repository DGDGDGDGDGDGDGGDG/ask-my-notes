"""Caption files as transcript sources, on made-up captions. No converter, no model."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import corrections  # noqa: E402
import find  # noqa: E402
import ingest  # noqa: E402
import notebook  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
import subjects  # noqa: E402
import transcript  # noqa: E402
from grounding import correction_used  # noqa: E402
from scope import Scope, catalog  # noqa: E402
from test_find import Notes  # noqa: E402

VTT = """WEBVTT
Kind: captions

NOTE made up for this test

1
00:00:01.000 --> 00:00:04.000 align:start
<v Speaker>Cells are held by a

2
00:00:04.000 --> 00:00:09.500
<c.yellow>membrane.</c> The nucleus holds DNA &amp; more.

00:01:02.000 --> 00:01:05.000
Ribosomes make proteins.

00:01:05.000 --> 00:01:09.000
If a < b then b > a.

01:02:03.000 --> 01:02:08.000
That is all for today.
"""
SRT = "1\r\n00:00:01,500 --> 00:00:03,000\r\n<i>Hello</i> there.\r\n\r\n2\r\n00:00:03,000 --> 00:00:05,000\r\nSecond line.\r\n"


class CutShort(unittest.TestCase):
    def test_a_file_of_a_few_words_is_told_apart_from_a_whole_one(self):
        def passage(text, page=1, first=1):
            return {"page": page, "lines": [first, first + text.count("\n")], "text": text}
        self.assertEqual(transcript.few_words([passage("That is all.")]), 3)
        # A line held by two passages is counted once.
        self.assertEqual(transcript.few_words([passage("one two"), passage("one two")]), 2)
        self.assertIsNone(transcript.few_words([passage("word " * transcript.FEW_WORDS)]))


class Parsing(unittest.TestCase):
    def test_vtt_keeps_every_word_and_drops_the_markup(self):
        found = transcript.cues(VTT.encode())
        self.assertEqual(found[0], (1.0, 4.0, "Cells are held by a"))
        self.assertEqual(found[1][2], "membrane. The nucleus holds DNA & more.")
        self.assertEqual(found[3][2], "If a < b then b > a.")
        self.assertEqual(found[-1][0], 3723.0)

    def test_srt_with_windows_lines_and_encodings(self):
        wanted = [(1.5, 3.0, "Hello there."), (3.0, 5.0, "Second line.")]
        for data in (SRT.encode(), SRT.encode("utf-8-sig"), SRT.encode("utf-16")):
            self.assertEqual(transcript.cues(data), wanted)

    def test_words_in_angle_brackets_are_not_taken_as_tags(self):
        said = ("while a <b and c> d then <i or j> it <u v> is <5> under "
                "<font size> and <ruby on rails> stops")
        cue = "00:00:01.000 --> 00:00:02.000\n"
        for head in ("", "WEBVTT\n\n"):
            self.assertEqual(transcript.cues((head + cue + said).encode())[0][2], said)
        marked = ('<b>A</b> <c.red.big>B</c> <font color="#fff" size=2>C</font> '
                  "<00:00:01.500><ruby>D<rt>E</rt></ruby>")
        self.assertEqual(transcript.cues((cue + marked).encode())[0][2], "A B C DE")
        voiced = "WEBVTT\n\n" + cue + "<v.loud Speaker One><lang en-GB>Hi</lang></v>"
        self.assertEqual(transcript.cues(voiced.encode())[0][2], "Hi")
        self.assertEqual(transcript.cues((cue + "if <v and w> hold").encode())[0][2],
                         "if <v and w> hold")

    def test_words_after_a_blank_line_in_a_caption_are_not_skipped(self):
        start = "1\n00:00:01,000 --> 00:00:02,000\nThe answer is\n\n"
        after = "\n\n2\n00:00:02,000 --> 00:00:03,000\nNext."
        for stray in ("42", "NOTE the sign", "STYLE matters", "REGION", "STYLE"):
            for end in ("", after):
                with self.subTest(stray=stray, end=end), self.assertRaisesRegex(ValueError, "not separated"):
                    transcript.cues((start + stray + end).encode())
        for stray in ("42", "STYLE", "REGION"):
            with self.subTest(vtt=stray), self.assertRaisesRegex(ValueError, "not separated"):
                transcript.cues(("WEBVTT\n\n" + start + stray).encode())
        named = "NOTE\n00:00:01.000 --> 00:00:02.000\nHi."
        self.assertEqual(transcript.cues(("WEBVTT\n\nSTYLE\n::cue {}\n\n" + named).encode())[0][2], "Hi.")
        self.assertEqual(transcript.cues(named.encode())[0][2], "Hi.")

    def test_a_txt_download_is_read_as_srt_and_plain_notes_are_refused(self):
        self.assertTrue(transcript.is_captions("Week 1_Captions.TXT"))
        data = b"1\n00:00:01,000 --> 00:00:02,000\nHello there.\n"
        self.assertEqual(transcript.cues(data), [(1.0, 2.0, "Hello there.")])
        with self.assertRaisesRegex(ValueError, "no caption times"):
            transcript.cues(b"Shopping list\n\nmilk\n", "list.txt")

    def test_the_page_knows_every_caption_type(self):
        script = (Path(transcript.__file__).parent / "web" / "sources.js").read_text(encoding="utf-8")
        line = next(line for line in script.splitlines() if line.startswith("const CAPTION_TYPES"))
        for suffix in transcript.CAPTIONS:
            self.assertIn(f'"{suffix[1:]}"', line)

    def test_damaged_and_empty_files_are_refused_with_the_reason(self):
        for data, reason in (
                (b"", "empty"),
                (b"WEBVTT\n\n", "no captions"),
                (b"just some words\nand more", "not separated"),
                (b"1\n00:00:01,000 --> soon\nHi.", "cannot be read"),
                (b"00:00:05.000 --> 00:00:01.000\nHi.", "ends before"),
                (b"00:00:01.000 --> 00:00:02.000\nHi.\n\nstray words", "not separated"),
                (b"00:00:01.000 --> 00:00:02.000\nHi.\n00:00:02.000 --> 00:00:03.000\nYo.", "not separated"),
                (b"WEBVTT\n00:00:01.000 --> 00:00:02.000\nHi.", "no blank line"),
                (b"\xff\x00\x81", "readable|text file"),
                (b"ab\x00cd", "not a text file")):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, reason):
                transcript.cues(data)

    def test_parts_end_at_a_sentence_after_about_a_minute(self):
        made = transcript.parts(transcript.cues(VTT.encode()))
        self.assertEqual([p["page"] for p in made], [1, 2, 3])
        self.assertEqual((made[0]["start"], made[0]["end"]), (1, 65))
        self.assertEqual(made[0]["text"].splitlines(), [
            "Cells are held by a membrane.", "The nucleus holds DNA & more.", "Ribosomes make proteins."])

    def test_captions_with_no_punctuation_are_still_cut_and_lose_nothing(self):
        found = [(n * 5.0, n * 5.0 + 5, f"word{n} and more words here") for n in range(100)]
        made = transcript.parts(found)
        self.assertTrue(all(p["end"] - p["start"] <= transcript.LONGEST_SECONDS + 30 for p in made))
        self.assertGreater(len(made), 4)
        self.assertEqual(" ".join(p["text"] for p in made).split(),
                         " ".join(words for _, _, words in found).split())
        self.assertTrue(all(len(line) <= transcript.LINE_CHARS
                            for p in made for line in p["text"].splitlines()))


class Source(Notes):
    """A transcript added as a source, beside a made-up document."""

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(search, "DATA", self.data),
                      mock.patch.object(server, "DATA", self.data),
                      mock.patch.object(subjects, "DATA", self.data),
                      mock.patch.object(notebook, "DATA", self.data),
                      mock.patch.object(ingest, "DATA", self.data),
                      mock.patch.object(server, "use_ollama", lambda: None),
                      mock.patch.object(server, "load_index", lambda *a: None)):
            patch.start()
            self.addCleanup(patch.stop)
        server.add_notes("week 1.vtt", VTT.encode())
        self.folder, self.passages = search.notes()["week 1.vtt"]

    def test_listed_as_a_source_with_its_length(self):
        note, = server.list_notes()
        self.assertEqual((note["seconds"], note["pages"], note["can_show"], note["has_original"]),
                         (3728, 3, False, True))
        self.assertEqual(server.original("week 1.vtt"), (VTT.encode(), "text/vtt"))
        with self.assertRaisesRegex(ValueError, "no page pictures"):
            server.page_image("week 1.vtt", 1)

    def test_a_bad_file_is_refused_and_leaves_nothing(self):
        before = sorted(p.name for p in self.data.rglob("*"))
        with self.assertRaisesRegex(ValueError, "Could not read bad.srt: it is empty"):
            server.add_notes("bad.srt", b"")
        self.assertEqual(sorted(p.name for p in self.data.rglob("*")), before)

    def test_removing_and_subjects(self):
        subject = subjects.create("Biology")
        subjects.move(subject, ["week 1.vtt"], search.notes())
        self.assertEqual(server.list_notes()[0]["subject"], subject)
        server.remove_notes("week 1.vtt")
        self.assertEqual(search.notes(), {})
        self.assertEqual(subjects.files_of(subject), [])

    def test_removing_waits_out_a_file_written_while_the_folder_is_deleted(self):
        real = server.os.rmdir
        late = []

        def rmdir(path, *args, **kwargs):
            if not late and Path(path).name.startswith("week 1"):
                late.append(Path(path) / "misheard.json")
                late[0].write_text("{}", encoding="utf-8")
            return real(path, *args, **kwargs)

        with mock.patch.object(server.os, "rmdir", rmdir):
            server.remove_notes("week 1.vtt")
        self.assertTrue(late)
        self.assertFalse(late[0].parent.exists())

    def test_find_gives_the_time_and_the_transcript_kind(self):
        hit, = find.search("ribosomes")["exact"]
        self.assertEqual((hit["kind"], hit["start"], hit["end"], hit["page"]), ("transcript", 1, 65, 1))
        self.assertEqual(find.search("ribosomes", Scope(kinds=("transcript",)))["exact_total"], 1)
        self.assertEqual(find.search("ribosomes", Scope(kinds=("text",)))["exact_total"], 0)

    def test_context_cites_times_and_turns_by_part(self):
        context = find.context("week 1.vtt", 3)
        self.assertEqual((context["start"], context["pages"], context["text"]),
                         (3723, 3, "That is all for today."))

    def test_a_page_range_leaves_transcripts_out_and_says_so(self):
        self.add("a.pdf", "Ribosomes again.")
        added = search.notes()
        files = catalog(added)
        passages = [p for _, group in added.values() for p in group]
        scope = Scope(pages=(1, 1))
        self.assertEqual({p["source"] for p in scope.apply(passages, files)}, {"a.pdf"})
        self.assertIn("transcripts left out", scope.describe(files))
        only = Scope(files=("week 1.vtt",), pages=(1, 1))
        self.assertEqual(only.apply(passages, files), [])

    def test_correction_and_undo(self):
        seen = server.checks("GET", {"source": "week 1.vtt", "page": "3"})
        self.assertEqual((seen["start"], seen["end"]), (3723, 3728))
        changed = server.change_checks(json.dumps(
            {"source": "week 1.vtt", "page": 3, "status": "fixed", "seen": seen["text"],
             "text": "That is all for this week."}).encode())
        self.assertEqual((changed["status"], changed["start"]), ("fixed", 3723))
        hit, = find.search("week")["exact"]
        self.assertEqual((hit["kind"], hit["start"], hit["corrected"]), ("transcript", 3723, True))
        corrections.undo(self.folder, 3)
        self.assertEqual(search.notes()["week 1.vtt"][1], self.passages)

    def test_adding_the_same_captions_again_keeps_corrections(self):
        corrections.save(self.folder, 3, "fixed", "Goodbye.", "That is all for today.")
        again = transcript.ingest(self.data / "uploads" / "week 1.vtt")
        self.assertEqual([p["text"] for p in again if p["page"] == 3], ["Goodbye."])

    def test_saved_notes_keep_the_time_and_the_mark(self):
        notebook.add("Q", "A", "supported", [{"source": "week 1.vtt", "page": 1, "start": 1}],
                     transcript="cited")
        note, = notebook.load()
        self.assertEqual((note["cites"][0]["start"], note["transcript"]), (1, "cited"))


class Marking(unittest.TestCase):
    def test_an_answer_resting_on_a_transcript_says_so_whatever_its_label(self):
        heard = {"source": "a.vtt", "page": 1, "text": "Ribosomes make proteins."}
        page = {"source": "b.pdf", "page": 2, "text": "Mitochondria make energy."}
        results = [(1, heard), (1, page)]
        marked = lambda p: transcript.is_captions(p["source"])
        for reply, wanted in (
                ({"status": "supported", "source": "a.vtt", "page": 1, "text": "Ribosomes."}, "cited"),
                ({"status": "unverified", "source": None, "page": None, "text": "Cells."}, "searched"),
                ({"status": "supported", "source": "b.pdf", "page": 2, "text": "Mitochondria."}, None),
                ({"status": "supported", "source": "b.pdf", "page": 2, "text": "Proteins."}, "used")):
            self.assertEqual(correction_used(reply, "What?", results, marked), wanted, reply)


if __name__ == "__main__":
    unittest.main()
