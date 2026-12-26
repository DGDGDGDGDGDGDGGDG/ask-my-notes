"""When Ollama refuses a request, its own explanation is shown."""
import io
import unittest
import urllib.error
from unittest import mock

import answer
import search


def refused(body):
    return urllib.error.HTTPError("http://localhost", 400, "Bad Request", {}, io.BytesIO(body))


class Refusal(unittest.TestCase):
    def test_the_explanation_is_shown(self):
        for ask in (lambda: search._embed(["a"]), lambda: answer.chat("a", "b")):
            with mock.patch("urllib.request.urlopen",
                            side_effect=refused(b'{"error": "input too long"}')), \
                    self.assertRaises(SystemExit) as stopped:
                ask()
            self.assertIn("Bad Request: input too long", str(stopped.exception))

    def test_a_server_that_does_not_answer_is_still_unreachable(self):
        with mock.patch("urllib.request.urlopen",
                        side_effect=urllib.error.URLError("refused")), \
                self.assertRaises(SystemExit) as stopped:
            search._embed(["a"])
        self.assertIn("Could not reach Ollama (refused)", str(stopped.exception))


if __name__ == "__main__":
    unittest.main()
