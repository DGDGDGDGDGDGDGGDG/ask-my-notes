"""A long file has more passages than Ollama takes in one request."""
import io
import json
import unittest
from unittest import mock

import search


class Batches(unittest.TestCase):
    def test_passages_are_sent_a_few_at_a_time(self):
        sizes = []

        def answer(request, timeout):
            texts = json.loads(request.data)["input"]
            sizes.append(len(texts))
            return io.BytesIO(json.dumps({"embeddings": [[int(t)] for t in texts]}).encode())

        with mock.patch("urllib.request.urlopen", answer), mock.patch("switch.require"):
            vectors = search.embed([str(n) for n in range(250)])
        self.assertEqual(sizes, [100, 100, 50])
        self.assertEqual(vectors, [[n] for n in range(250)])


if __name__ == "__main__":
    unittest.main()
