"""One failed request to Ollama, as after it runs out of graphics memory, is tried again."""
import io
import json
import unittest
import urllib.error
from unittest import mock

import answer


def failure(code):
    return urllib.error.HTTPError("http://localhost", code, "Failed", {}, None)


def reply():
    return io.BytesIO(json.dumps({"message": {"content": " Ready. "}}).encode())


class Retry(unittest.TestCase):
    def ask(self, *results):
        with mock.patch("urllib.request.urlopen", side_effect=list(results)) as opened:
            try:
                return answer.chat("Instructions", "Message"), opened.call_count
            except SystemExit as stopped:
                return str(stopped), opened.call_count

    def test_a_server_error_is_tried_once_more(self):
        self.assertEqual(self.ask(failure(500), reply()), ("Ready.", 2))

    def test_it_stops_after_the_second_server_error(self):
        message, calls = self.ask(failure(500), failure(500))
        self.assertEqual(calls, 2)
        self.assertIn("graphics memory", message)

    def test_a_missing_model_is_not_tried_again(self):
        message, calls = self.ask(failure(404))
        self.assertEqual(calls, 1)
        self.assertIn("installed", message)


if __name__ == "__main__":
    unittest.main()
