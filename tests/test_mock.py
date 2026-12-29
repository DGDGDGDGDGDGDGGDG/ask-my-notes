"""The mock exam's topics, run in node on made-up questions."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")

SETUP = """
const vm = require("vm"), fs = require("fs");
const context = { $: () => ({ addEventListener() {} }), addEventListener() {},
  shortName: (name) => name.replace(".pdf", "") };
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), context);
"""


@unittest.skipUnless(NODE, "node is not installed")
class MockTopics(unittest.TestCase):
    def run_js(self, script):
        done = subprocess.run([NODE, "-e", SETUP + script, str(ROOT / "web" / "mock.js")],
                              capture_output=True, text=True, encoding="utf-8", check=True)
        return json.loads(done.stdout)

    def test_sections_with_one_name_stay_apart(self):
        names = self.run_js("""
          const planned = [["Summary", [9, 8]], ["Summary", [3, 4]], ["Cells", [5]]]
            .map(([name, pages]) => ({ source: "a.pdf", name, pages }));
          context.planned = planned;
          console.log(vm.runInContext("JSON.stringify(mockTopics(planned).map((t) => t.name))", context));
        """)
        self.assertEqual(names, ["Summary · a (from page 8)", "Summary · a (from page 3)", "Cells · a"])

    def test_most_missed_comes_first(self):
        order = self.run_js("""
          const of = (topic, right, wrong) => [...Array(right).fill({ topic, right: true }),
            ...Array(wrong).fill({ topic, right: false })];
          context.questions = [...of("one of one", 0, 1), ...of("four of five", 1, 4),
            ...of("one of four", 3, 1), ...of("none", 2, 0)];
          console.log(vm.runInContext("JSON.stringify(weakTopics(questions).map((t) => t.name))", context));
        """)
        self.assertEqual(order, ["four of five", "one of one", "one of four", "none"])


if __name__ == "__main__":
    unittest.main()
