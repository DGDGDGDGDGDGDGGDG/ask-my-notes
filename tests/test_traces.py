"""The trace of each question: what is recorded, and that recording changes no answer."""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import answer  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
import traces  # noqa: E402

PAGE = {"page": 3, "source": "a.pdf", "needs_check": False,
        "text": "The membrane controls what enters the cell."}
QUESTION = "What does the membrane control?"
BACKED = "The membrane controls what enters the cell."
UNBACKED = "The nucleus stores genes."


def generate(*said):
    with mock.patch.object(answer, "chat", side_effect=list(said)):
        return answer.generate(QUESTION, [(1, PAGE)])


def recorded(*said):
    """(the reply, the saved trace) of one answer."""
    with traces.recording(QUESTION) as trace:
        reply = generate(*said)
    return reply, traces.get(trace["id"])


def titles(trace):
    return [step["title"] for step in trace["steps"]]


class Traces(unittest.TestCase):
    def test_recording_changes_no_answer(self):
        for said in ((BACKED, "YES"), (BACKED, "NO"), (UNBACKED, UNBACKED),
                     ("Not found in your notes.", BACKED, "YES")):
            self.assertEqual(recorded(*said)[0], generate(*said), said)

    def test_each_draft_the_check_that_refused_it_and_the_second_check_are_kept(self):
        _, trace = recorded(UNBACKED, BACKED, "No, another step")
        self.assertEqual(titles(trace), [
            "Writing an answer", "Check refused it: too few words", "Checking again",
            "Check refused it: too few words", "Trying the answer again", "Checks passed",
            "Second check by the model"])
        self.assertIn(UNBACKED, trace["steps"][0]["text"])
        self.assertIn("No, another step", trace["steps"][-1]["text"])
        self.assertTrue(all(step["seconds"] >= 0 for step in trace["steps"]))

    def test_a_named_check_is_said_with_its_reason(self):
        _, trace = recorded("The membrane controls what enters 7 cells.",
                            "The membrane controls what enters 7 cells.")
        step = next(s for s in trace["steps"] if s["title"] == "Check refused it: made_up")
        self.assertIn("7", step["text"])

    def test_a_crash_is_kept_with_the_full_error(self):
        with self.assertRaises(SystemExit):
            with traces.recording(QUESTION):
                raise SystemExit("Could not reach Ollama.")
        (trace,) = traces.load()
        self.assertEqual(titles(trace), ["Error: Could not reach Ollama."])
        self.assertIn("Traceback", trace["steps"][0]["text"])
        self.assertFalse(traces.active())

    def test_a_trace_that_cannot_be_saved_breaks_nothing(self):
        said = io.StringIO()
        with mock.patch.object(traces, "_save", side_effect=OSError("disk full")), \
                contextlib.redirect_stderr(said):
            with traces.recording(QUESTION) as trace:
                reply = generate(BACKED, "YES")
        self.assertEqual((reply["status"], trace["id"]), ("supported", None))
        self.assertIn("disk full", said.getvalue())

    def test_only_the_latest_are_kept_and_they_can_be_cleared(self):
        with mock.patch.object(traces, "MAX_TRACES", 2):
            for question in ("one", "two", "three"):
                with traces.recording(question):
                    pass
        self.assertEqual([t["question"] for t in traces.load()], ["two", "three"])
        traces.clear()
        self.assertEqual(traces.load(), [])
        with self.assertRaisesRegex(ValueError, "no longer saved"):
            traces.get("gone")

    def test_a_damaged_file_is_started_afresh(self):
        traces._path().parent.mkdir(parents=True)
        traces._path().write_text("{", encoding="utf-8")
        with traces.recording(QUESTION):
            pass
        self.assertEqual(len(traces.load()), 1)

    def test_the_search_keeps_scores_and_what_just_missed(self):
        passages = [{"source": "a.pdf", "page": n, "text": f"membrane number{n} thing{n}"}
                    for n in range(1, 9)]
        vectors = [[1.0, n / 10] for n in range(8)]
        with mock.patch.object(search, "embed", lambda texts: [[1.0, 0.0]]):
            plain = search.search("membrane", passages, vectors)
            with traces.recording("membrane") as trace, mock.patch.object(
                    search, "keyword_scores", wraps=search.keyword_scores) as scores:
                self.assertEqual(search.search("membrane", passages, vectors), plain)
                scores.assert_called_once_with("membrane", passages)
        found = traces.get(trace["id"])["steps"][0]["passages"]
        self.assertEqual([p["page"] for p in found if not p.get("missed")],
                         [p["page"] for _, p in plain])
        self.assertEqual(len([p for p in found if p.get("missed")]), 3)
        self.assertEqual(found[0]["meaning"], 1.0)

    def test_the_app_gives_each_answer_its_trace_and_a_failure_one_too(self):
        folder = traces._path().parent
        patches = (mock.patch.object(server, "HISTORY", folder / "history.json"),
                   mock.patch.object(server, "scoped", lambda s, d: (None, None, False, [])),
                   mock.patch.object(server, "in_subject", lambda s, subject: s),
                   mock.patch.object(server, "use_ollama"),
                   mock.patch.object(server, "load_index", lambda *a: ([], [])),
                   mock.patch.object(server, "search", lambda *a: [(1, PAGE)]))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        with mock.patch.object(answer, "chat", side_effect=[BACKED, "YES"]):
            reply = server.ask(QUESTION, ["a.pdf"])
        self.assertEqual(titles(traces.get(reply["trace"]))[0], "Started the model")
        self.assertIn("Result: supported", titles(traces.get(reply["trace"])))
        with mock.patch.object(answer, "chat", side_effect=RuntimeError("model broke")):
            with self.assertRaises(RuntimeError) as raised:
                server.ask(QUESTION, ["a.pdf"])
        self.assertEqual(titles(traces.get(raised.exception.trace))[-1], "Error: model broke")

    def test_a_full_disk_loses_neither_the_answer_nor_the_error_reply(self):
        class Full(io.StringIO):
            def write(self, text):
                raise OSError(28, "No space left on device")

        full = OSError(28, "No space left on device")
        with mock.patch.object(traces, "_save", side_effect=full), \
                contextlib.redirect_stderr(Full()):
            with traces.recording(QUESTION) as trace:
                reply = generate(BACKED, "YES")
            self.assertEqual(reply, generate(BACKED, "YES"))
            self.assertIsNone(trace["id"])
            with self.assertRaisesRegex(RuntimeError, "model broke"):
                with traces.recording(QUESTION):
                    raise RuntimeError("model broke")

    def test_an_error_recording_the_search_keeps_its_results(self):
        passages = [PAGE]
        with mock.patch.object(search, "embed", lambda texts: [[1.0, 0.0]]):
            plain = search.search("membrane", passages, [[1.0, 0.0]])
            with mock.patch.object(search, "note_search", side_effect=RuntimeError("broke")), \
                    contextlib.redirect_stderr(io.StringIO()) as log:
                with traces.recording("membrane"):
                    self.assertEqual(search.search("membrane", passages, [[1.0, 0.0]]), plain)
        self.assertIn("broke", log.getvalue())

    def test_no_half_written_file_is_left_behind(self):
        with traces.recording(QUESTION):
            pass
        part = traces._part(traces._path())
        with mock.patch.object(traces.os, "replace", side_effect=OSError("stopped")), \
                contextlib.redirect_stderr(io.StringIO()):
            with traces.recording(QUESTION):
                pass
        self.assertFalse(part.exists())
        part.write_text("bits of the notes", encoding="utf-8")  # the app stopped during a save
        traces.clear()
        self.assertFalse(part.exists())
        self.assertFalse(traces._path().exists())


if __name__ == "__main__":
    unittest.main()
