"""Checks on the page's own files. Nothing here needs a browser or a model."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402

WEB = Path(__file__).resolve().parents[1] / "web"


class WebFiles(unittest.TestCase):
    def test_no_outside_address_is_named(self):
        for path in WEB.iterdir():
            text = path.read_text(encoding="utf-8")
            self.assertEqual([], re.findall(r"(?:https?:|wss?:|[\"'(=]\s*//)[^\s\"')]*", text), path.name)

    def test_every_file_is_served_and_every_served_file_exists(self):
        self.assertEqual(sorted(path.name for path in WEB.iterdir()),
                         sorted(file for file, _ in server.FILES.values()))

    def test_fonts_are_in_the_app_and_served(self):
        named = re.findall(r'url\("(/fonts/[^"]+)"\)', (WEB / "style.css").read_text(encoding="utf-8"))
        self.assertEqual(sorted(named), sorted(server.FONTS))
        for path in server.FONTS:
            self.assertEqual((server.ROOT / path[1:]).read_bytes()[:4], b"wOF2", path)
        self.assertEqual(2, len(list((server.ROOT / "fonts").glob("OFL-*.txt"))))

    def test_every_script_is_loaded_by_the_page(self):
        page = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertEqual(sorted(server.SCRIPTS), sorted(re.findall(r'<script src="/(\w+)\.js"', page)))

    def test_no_two_scripts_define_the_same_name(self):
        # The scripts share one set of names, so the later one would silently replace the other.
        names = [name for script in server.SCRIPTS for name in re.findall(
            r"^(?:async )?(?:function|const|let) +([\w$]+)",
            (WEB / f"{script}.js").read_text(encoding="utf-8"), re.M)]
        self.assertEqual([], sorted({name for name in names if names.count(name) > 1}))

    def test_page_has_no_inline_style_or_script(self):
        # The content security policy refuses both, so they would silently do nothing.
        page = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\sstyle=|<style|\son\w+=|<script(?![^>]*\ssrc=)", page))


if __name__ == "__main__":
    unittest.main()
