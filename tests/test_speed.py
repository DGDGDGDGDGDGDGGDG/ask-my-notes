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
                mock.patch.object(server, "load_index", lambda: calls.append("saved")):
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
