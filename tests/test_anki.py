"""The flashcard file for Anki, on made-up cards."""
import csv
import io
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node is not installed")
class AnkiFile(unittest.TestCase):
    def test_each_card_is_one_row_with_its_source_and_its_text_kept(self):
        card = {"question": '#1: is "a<b" & b>c?', "answer": "Yes,\tboth\nhold.",
                "source": "L 4.pdf", "page": 3, "place": "page 3", "quote": "a<b\r\nb>c",
                "notes": ["Rests on a correction."]}
        script = (f"const {{ ankiText }} = require({json.dumps(str(ROOT / 'web' / 'anki.js'))});"
                  f"process.stdout.write(ankiText({json.dumps([card, card])}));")
        made = subprocess.run([NODE, "-e", script], capture_output=True, check=True,
                              encoding="utf-8").stdout
        lines = made.splitlines()
        self.assertEqual(["#separator:tab", "#html:true", "#notetype:Basic",
                          "#deck:Ask My Notes", "#guid column:1", "#tags column:4"], lines[:6])
        rows = list(csv.reader(io.StringIO("\n".join(lines[6:])), delimiter="\t"))
        self.assertEqual(2, len(rows))
        self.assertEqual(['ask-my-notes ' + json.dumps(["L 4.pdf", 3, card["question"]],
                                               separators=(",", ":")),
                          '#1: is "a&lt;b" &amp; b&gt;c?',
                          "Yes, both<br>hold.<br><small>L 4.pdf, page 3</small><br>"
                          "<blockquote>a&lt;b<br>b&gt;c</blockquote><br>"
                          "<small>Rests on a correction.</small>",
                          "L_4.pdf"], rows[0])


if __name__ == "__main__":
    unittest.main()
