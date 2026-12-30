"""Models loaded as the app opens, and search data kept between questions."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import answer
import search
import server
import switch


class LoadOnOpen(unittest.TestCase):
    def run_load(self, on=True, removed=(), notes=("a.pdf",), others=False):
        calls = []
        with mock.patch.object(switch, "on", on), \
                mock.patch.object(server.exam_mode, "read_record", return_value=list(removed)), \
                mock.patch.object(server, "notes", return_value=dict.fromkeys(notes)), \
                mock.patch.object(server, "use_ollama", lambda: calls.append("ollama")), \
                mock.patch.object(switch, "holds_others", return_value=others), \
                mock.patch.object(answer, "load", lambda: calls.append("answer")), \
                mock.patch.object(search, "embed", lambda texts: calls.append("search")), \
                mock.patch.object(search, "saved_vectors", lambda path: calls.append("saved")):
            server.load_models()
        self.assertFalse(server.busy.locked())
        return calls

    def test_both_models_are_loaded_answer_model_first(self):
        self.assertEqual(self.run_load(), ["ollama", "answer", "search", "saved"])

    def test_ollama_is_left_alone_when_off_in_exam_mode_or_without_notes(self):
        for why in ({"on": False}, {"removed": ["model"]}, {"notes": ()}):
            self.assertEqual(self.run_load(**why), [], why)

    def test_another_programs_model_is_not_pushed_out(self):
        self.assertEqual(self.run_load(others=True), ["ollama"])

    def test_nothing_waits_for_the_loading_and_it_gives_way(self):
        calls = []

        def answering():
            self.assertFalse(server.busy.locked())  # a file or a question need not wait
            server.busy.acquire()  # one arrives while the answer model loads
            calls.append("answer")

        try:
            with mock.patch.object(switch, "on", True), \
                    mock.patch.object(server.exam_mode, "read_record", return_value=[]), \
                    mock.patch.object(server, "notes", return_value={"a.pdf": None}), \
                    mock.patch.object(server, "use_ollama"), \
                    mock.patch.object(switch, "holds_others", return_value=False), \
                    mock.patch.object(answer, "load", answering), \
                    mock.patch.object(search, "embed", lambda texts: calls.append("search")):
                server.load_models()
        finally:
            server.busy.release()
        self.assertEqual(calls, ["answer"])
        self.assertFalse(server.loading.locked())

    def test_exam_mode_refuses_while_the_models_load(self):
        with server.loading, mock.patch.object(server, "unfinished", return_value=None), \
                mock.patch.object(server, "sign_out") as signed_out:
            with self.assertRaisesRegex(ValueError, "still loading"):
                server.exam_mode_change({"action": "confirm"})
        signed_out.assert_not_called()
        self.assertFalse(server.busy.locked())

    def test_a_failure_does_not_stop_the_app(self):
        with mock.patch.object(switch, "on", True), \
                mock.patch.object(server.exam_mode, "read_record", return_value=[]), \
                mock.patch.object(server, "notes", return_value={"a.pdf": None}), \
                mock.patch.object(server, "use_ollama", side_effect=SystemExit("no Ollama")), \
                mock.patch("builtins.print"):
            server.load_models()
        self.assertFalse(server.busy.locked())

    def test_loading_uses_the_settings_of_a_question(self):
        with mock.patch("urllib.request.urlopen") as opened:
            opened.return_value.__enter__.return_value.read.return_value = b"{}"
            answer.load()
            sent = json.loads(opened.call_args.args[0].data)
        asked = json.loads(answer.chat_request([]).data)
        self.assertEqual(sent, asked)
        self.assertEqual(sent["messages"], [])

    def test_only_other_programs_models_count(self):
        with mock.patch.object(switch, "loaded", return_value=["qwen3.5:4b", "embed:latest"]):
            self.assertFalse(switch.holds_others(["qwen3.5:4b", "embed"]))
            self.assertTrue(switch.holds_others(["embed"]))


class SearchDataKept(unittest.TestCase):
    def test_long_questions_keep_keyword_scores_and_ties(self):
        passages = [{"text": text} for text in ("cache cache", "code code", "cache cache", "unrelated")]
        short = "cache code"
        long = short + " " + " ".join(f"q{i:04d}" for i in range(98))
        scores = search.keyword_scores(long, passages)
        self.assertEqual(scores, search.keyword_scores(short, passages))
        self.assertGreater(scores[1], scores[0])
        self.assertEqual(scores[0], scores[2])
        self.assertEqual(scores[3], 0)

    def test_the_file_is_read_again_only_after_it_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "embeddings.json"
            self.assertEqual(search.saved_vectors(path), {})
            path.write_text('{"a": [1.0]}')
            first = search.saved_vectors(path)
            self.assertEqual(first, {"a": [1.0]})
            self.assertIs(search.saved_vectors(path), first)
            path.write_text('{"a": [1.0], "b": [2.0]}')
            self.assertEqual(search.saved_vectors(path), {"a": [1.0], "b": [2.0]})
            path.unlink()
            self.assertEqual(search.saved_vectors(path), {})


if __name__ == "__main__":
    unittest.main()
