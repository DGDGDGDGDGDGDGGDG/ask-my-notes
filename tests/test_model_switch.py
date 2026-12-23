"""The model's on/off switch. No model or Ollama is needed."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import answer  # noqa: E402
import pictures  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
import switch  # noqa: E402


class Switch(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        for patch in (mock.patch.object(server, "SETTINGS", self.data / "settings.json"),
                      mock.patch.object(switch, "on", True),
                      mock.patch.object(switch, "keep_alive", None),
                      mock.patch.dict(server.engine, {"signed_in": False})):
            patch.start()
            self.addCleanup(patch.stop)

    def turn_off(self):
        with mock.patch.object(server, "free_models") as free, \
                mock.patch.object(server.threading, "Thread"):
            self.assertEqual(server.set_model(False), {"on": False})
        free.assert_called_once()

    def test_off_is_remembered_and_on_is_the_default(self):
        self.assertTrue(switch.load(server.SETTINGS))
        self.turn_off()
        self.assertFalse(switch.load(server.SETTINGS))
        server.set_model(True)
        self.assertTrue(switch.load(server.SETTINGS))
        with self.assertRaises(ValueError):
            server.set_model("no")

    def test_off_asks_ollama_for_nothing(self):
        self.turn_off()
        with mock.patch("urllib.request.urlopen") as opened, \
                mock.patch.object(server.ollama_service, "sign_in") as sign_in, \
                mock.patch.object(server.ollama_service, "start") as start:
            for call in (lambda: answer.chat("a", "b"), lambda: search.embed(["a"]),
                         lambda: pictures.read_with_restart("m", b""), server.use_ollama):
                with self.assertRaises(switch.Off):
                    call()
        for asked in (opened, sign_in, start):
            asked.assert_not_called()

    def test_questions_and_study_tools_say_it_is_off(self):
        self.turn_off()
        held = {"a.pdf": (self.data, [{"source": "a.pdf", "page": 1, "text": "Words."}])}
        with mock.patch.object(server, "notes", return_value=held):
            for call in (lambda: server.ask("What?", ["a.pdf"]),
                         lambda: server.quiz(["a.pdf"], []),
                         lambda: server.card(["a.pdf"], [])):
                with self.assertRaisesRegex(switch.Off, "switched off"):
                    call()

    def test_a_file_whose_pictures_need_reading_is_refused(self):
        self.turn_off()
        with self.assertRaisesRegex(switch.Off, "pictures"):
            pictures.read_pictures(self.data / "a.pdf", self.data, {1: ""}, [1])

    def test_keep_alive_is_sent_only_by_the_app(self):
        sent = []

        class Reply:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def read(self):
                return json.dumps({"message": {"content": "x"}, "embeddings": [[1]]}).encode()

        def opened(request, timeout):
            sent.append(json.loads(request.data))
            return Reply()

        with mock.patch("urllib.request.urlopen", opened):
            for keep in (None, "1h"):
                switch.keep_alive = keep
                answer.chat("a", "b")
                search.embed(["a"])
        self.assertEqual([body.get("keep_alive") for body in sent], [None, None, "1h", "1h"])

    def test_unload_touches_only_loaded_models_of_this_app(self):
        calls = []

        def ollama(path, body=None):
            calls.append((path, body))
            return {"models": [{"name": "qwen3.5:4b"}, {"name": "nomic-embed-text:latest"},
                               {"name": "another:7b"}]}

        with mock.patch.object(switch, "_call", ollama):
            switch.unload(["qwen3.5:4b", "nomic-embed-text", "surya-test"])
        self.assertEqual([body for path, body in calls if body],
                         [{"model": "qwen3.5:4b", "keep_alive": 0},
                          {"model": "nomic-embed-text:latest", "keep_alive": 0}])

    def test_unload_does_nothing_when_ollama_is_off(self):
        with mock.patch.object(switch, "_call", side_effect=OSError):
            switch.unload(["qwen3.5:4b"])


if __name__ == "__main__":
    unittest.main()
