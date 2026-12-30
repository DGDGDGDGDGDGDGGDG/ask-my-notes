"""Exercise the failure paths without benchmarking a slow machine."""
import unittest
from unittest.mock import patch

import compare


def sample(ms, text="same"):
    return {"outputs": {"result": text}, "metrics": {"elapsed_ms": ms}}


@patch.object(compare, "report")
class Checks(unittest.TestCase):
    def check_pairs(self, samples, expected):
        with patch.object(compare, "measure", side_effect=samples) as probe:
            self.assertEqual(compare.compare("base", "candidate", 25), expected)
            self.assertEqual(probe.call_count, len(samples))

    def test_output_change(self, report):
        self.check_pairs([sample(10), sample(9, "changed")], 1)

    def test_threshold(self, report):
        self.check_pairs([sample(100), sample(125)], 0)

    def test_temporary_spike(self, report):
        self.check_pairs(list(map(sample, [100, 200, 110, 100, 100, 105])), 0)

    def test_sustained_slowdown(self, report):
        self.check_pairs(list(map(sample, [100, 140, 140, 100, 100, 105])), 1)

    def test_unstable_baseline(self, report):
        self.check_pairs([sample(100), sample(140), sample(140), sample(100, "changed")], 1)


if __name__ == "__main__":
    unittest.main()
