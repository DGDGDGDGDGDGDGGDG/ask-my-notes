"""Playing and deleting the sound behind a transcript. Made-up segments, no model."""
import json
import sys
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import find  # noqa: E402
import server  # noqa: E402
from test_transcribing import Jobs  # noqa: E402

# Borrowed for its setting only: its own tests are run from their own file.
Setting = type("Setting", (Jobs,), {n: None for n in dir(Jobs) if n.startswith("test_")})
del Jobs


class Ranges(unittest.TestCase):
    def test_what_is_asked_for(self):
        for header, expected in ((None, None), ("bytes=0-", (0, 9)), ("bytes=2-5", (2, 5)),
                                 ("bytes=4-400", (4, 9)), ("bytes=-3", (7, 9)), ("bytes=-30", (0, 9)),
                                 ("bytes=-", None), ("bytes=5-2", None), ("bytes=0-1,4-5", None),
                                 ("lines=1-2", None)):
            self.assertEqual(server.byte_range(header, 10), expected, header)
        for header in ("bytes=10-", "bytes=-0"):
            with self.assertRaises(ValueError, msg=header):
                server.byte_range(header, 10)


class Sound(Setting):
    """A transcribed file, served by the app's own handler."""

    def setUp(self):
        super().setUp()
        self.add("talk.mp4", "fine")
        self.wait()
        self.held = self.data / "uploads" / "talk.mp4"
        self.held.write_bytes(bytes(range(256)) * 40)  # stands in for the sound
        web = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = web.server_address[1]
        patch = mock.patch.object(server, "PORT", self.port)
        patch.start()
        self.addCleanup(patch.stop)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)

    def call(self, method="GET", name="talk.mp4", **headers):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, f"/api/sound?source={name}", headers=headers)
        reply = connection.getresponse()
        return reply.status, dict(reply.getheaders()), reply.read()

    def test_the_whole_file_or_a_stretch_of_it(self):
        data = self.held.read_bytes()
        status, headers, body = self.call()
        self.assertEqual((status, headers["Content-Type"], headers["Accept-Ranges"], body),
                         (200, "video/mp4", "bytes", data))
        with mock.patch.object(server, "SOUND_BLOCK", 7):  # sent in pieces
            status, headers, body = self.call(Range="bytes=1000-1099")
        self.assertEqual((status, headers["Content-Range"], headers["Content-Length"], body),
                         (206, f"bytes 1000-1099/{len(data)}", "100", data[1000:1100]))
        status, headers, _ = self.call(Range=f"bytes={len(data)}-")
        self.assertEqual((status, headers["Content-Range"]), (416, f"bytes */{len(data)}"))

    def test_no_other_site_can_frame_the_page(self):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request("GET", "/")
        policy = connection.getresponse().getheader("Content-Security-Policy")
        self.assertIn("frame-ancestors 'none'", policy)

    def test_only_the_sound_of_a_source_is_served(self):
        (self.data / "uploads" / "loose.mp3").write_bytes(b"not a source")
        for name in ("loose.mp3", "..%2Fuploads%2Ftalk.mp4"):
            status, _, body = self.call(name=name)
            self.assertEqual(status, 400, name)
            self.assertIn("no longer added", json.loads(body)["error"])
        self.assertEqual(self.call(Host="elsewhere.example")[0], 403)

    def test_the_sound_is_deleted_and_the_transcript_kept(self):
        self.assertTrue(server.list_notes()[0]["sound"])
        self.assertEqual(self.call("DELETE")[0], 403)  # not from another website
        self.assertTrue(self.held.exists())
        status, _, body = self.call("DELETE", **{"X-Footnote": "1"})
        note, = json.loads(body)
        self.assertEqual((status, note["name"], note["sound"], self.held.exists()),
                         (200, "talk.mp4", False, False))
        self.assertIn("Ribosomes", find.context("talk.mp4", 1)["text"])
        status, _, body = self.call()
        self.assertEqual(status, 400)
        self.assertIn("no longer has the sound", json.loads(body)["error"])
        with self.assertRaisesRegex(ValueError, "already added"):
            self.add("talk.mp4", "fine")  # its name is still the transcript's
        server.remove_notes("talk.mp4")

    def test_a_source_whose_sound_is_in_use_is_not_removed(self):
        with mock.patch.object(server.Path, "unlink", side_effect=PermissionError("open")), \
                self.assertRaisesRegex(ValueError, "nothing was removed"):
            server.remove_notes("talk.mp4")
        note, = server.list_notes()
        self.assertEqual((note["name"], note["sound"]), ("talk.mp4", True))
        self.assertIn("Ribosomes", find.context("talk.mp4", 1)["text"])

    def test_captions_have_no_sound(self):
        server.add_notes("words.vtt", b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello there.\n")
        self.assertEqual({n["name"]: n["sound"] for n in server.list_notes()},
                         {"talk.mp4": True, "words.vtt": False})
        self.assertEqual(self.call(name="words.vtt")[0], 400)


if __name__ == "__main__":
    unittest.main()
