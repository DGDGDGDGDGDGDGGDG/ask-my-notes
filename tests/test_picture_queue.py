"""Page pictures read in the background, so that questions need not wait. The converter and the
models are stood in for; all text is made up."""
import contextlib
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import corrections  # noqa: E402
import ingest  # noqa: E402
import picture_queue  # noqa: E402
import pictures  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
import switch  # noqa: E402

PAGES = 3


def wait_for(condition, seconds=5):
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("still waiting")
        time.sleep(0.01)


class Made(unittest.TestCase):
    """A file of three pages, each with a picture that only the models can read."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        records = [{"page": n, "text": f"Heading {n}", "tables": [], "notes": []}
                   for n in range(1, PAGES + 1)]

        self.records = records

        def convert(pdf):
            out = ingest.folder_for(pdf.name, pdf.read_bytes())
            out.mkdir(parents=True, exist_ok=True)
            (out / "extracted.md").write_text("x", encoding="utf-8")
            (out / "pages.json").write_text(json.dumps(records), encoding="utf-8")
            (out / "report.json").write_text(json.dumps(
                {"pages": [{"page": r["page"], "reasons": ["image"]} for r in records]}),
                encoding="utf-8")
            return out

        self.asked = []  # the page of each call to a model
        self.slow = threading.Event()  # set: a page takes until it is stopped, or release
        self.release = threading.Event()

        def read(model, png, stop=None):
            self.asked.append((model, int(png)))
            while self.slow.is_set() and not self.release.is_set():
                if stop and stop():
                    raise pictures.Interrupted
                time.sleep(0.01)
            return f"Oven {int(png)} is set to medium"

        patches = [
            mock.patch.object(ingest, "DATA", self.data),
            mock.patch.object(server, "DATA", self.data),
            mock.patch.object(search, "DATA", self.data),
            mock.patch.object(server, "HISTORY", self.data / "history.json"),
            mock.patch.object(ingest, "convert", convert),
            mock.patch.object(ingest.pdfdoc, "problem", lambda path: None),
            mock.patch.object(ingest.pdfdoc, "page_lines", lambda path: []),
            mock.patch.object(ingest.pdfdoc, "hidden_lines", lambda path: {}),
            mock.patch.object(ingest.pdfdoc, "bookmarks", lambda path: []),
            mock.patch.object(pictures.pdfdoc, "page_png", lambda path, n: str(n).encode()),
            mock.patch.object(pictures, "read_with_restart", read),
            mock.patch.object(pictures, "unload", lambda model: None),
            mock.patch.object(pictures.ollama_service, "ollama", contextlib.nullcontext),
            mock.patch.object(pictures, "MODEL", "first"),
            mock.patch.object(pictures, "SECOND", "second"),
            mock.patch.object(server, "use_ollama", lambda: None),
            mock.patch.object(server, "load_index", lambda names: None),
            mock.patch.object(server.exam_mode, "read_record", lambda: None),
            mock.patch.object(picture_queue, "QUIET", 0),
            mock.patch.dict(server.engine, {"last_used": 0.0}),
            mock.patch.object(switch, "on", True),
            mock.patch("builtins.print"),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.queue = self.new_queue()

    def new_queue(self):
        return picture_queue.Queue(
            server.pictures_waiting, server.reading_hold,
            lambda: server.busy.locked() or not switch.on, lambda: None, server.finish_reading)

    def add(self):
        server.add_notes("made.pdf", b"%PDF made up")
        return server.notes()["made.pdf"][0]

    def text(self):
        return "\n".join(p["text"] for p in server.notes()["made.pdf"][1])

    def in_background(self):
        thread = threading.Thread(target=self.queue.run, daemon=True)
        thread.start()
        self.addCleanup(lambda: (self.release.set(), self.queue.closing.set(), thread.join(5)))
        return thread


class Reading(Made):
    def test_a_scan_with_ollama_down_is_not_blamed_on_the_file(self):
        for record in self.records:  # no text of its own
            record["text"] = ""

        def down(*args, **kwargs):
            sys.exit("Ollama did not start.")

        with mock.patch.object(pictures.ollama_service, "ollama", down):
            with self.assertRaisesRegex(ValueError, "Check that Ollama is running"):
                self.add()
        self.assertEqual(server.notes(), {})

    def test_a_file_is_listed_and_usable_before_its_pictures_are_read(self):
        folder = self.add()
        self.assertEqual(self.asked, [])
        self.assertIn("Heading 2", self.text())
        self.assertTrue((folder / pictures.WAITING).exists())
        listed, = server.list_notes()
        self.assertEqual(listed["pictures_waiting"], {"step": None, "paused": None})
        # Not yet read is not the same as could not be read.
        self.assertEqual((listed["unread_pictures"], listed["to_check"]), (0, []))

    def test_answers_and_lists_say_the_pictures_were_not_searched(self):
        self.add()
        warnings = server.scoped(["made.pdf"], None)[3]
        self.assertIn("made.pdf have not been read yet", warnings[0])
        self.assertIn("made.pdf", server.find_in_notes({"query": "heading"})["warnings"][0])
        self.assertIn("made.pdf", server.important_dates()["warnings"][0])
        self.queue.step()
        self.assertEqual(server.scoped(["made.pdf"], None)[3], [])
        self.assertEqual(server.important_dates()["warnings"], [])

    def test_what_is_read_is_added_to_the_passages(self):
        folder = self.add()
        self.assertTrue(self.queue.step())
        self.assertIn("Oven 3 is set to medium", self.text())
        self.assertFalse((folder / pictures.WAITING).exists())
        self.assertIsNone(server.list_notes()[0]["pictures_waiting"])
        self.assertFalse(self.queue.step())

    def test_a_question_stops_the_page_being_read_which_is_read_afterwards(self):
        self.add()
        self.slow.set()
        self.in_background()
        wait_for(lambda: self.asked)
        with server.busy:  # a question
            wait_for(lambda: not picture_queue.lock.locked())
            calls = len(self.asked)
            time.sleep(0.3)
            self.assertEqual(len(self.asked), calls)  # nothing is read meanwhile
        self.release.set()
        wait_for(lambda: "Oven 3" in self.text())
        self.assertEqual(self.asked[:2], [("first", 1), ("first", 1)])

    def test_closing_midway_keeps_the_file_and_the_pages_read(self):
        folder = self.add()
        first = pictures.read_with_restart

        def stop_at_page_two(model, png, stop=None):
            if int(png) == 2:
                self.queue.closing.set()
                raise pictures.Interrupted
            return first(model, png, stop)

        with mock.patch.object(pictures, "read_with_restart", stop_at_page_two):
            self.queue.run()
        self.assertTrue((folder / pictures.WAITING).exists())
        self.assertIn("Heading 3", self.text())
        self.assertNotIn("Oven", self.text())
        self.asked.clear()
        self.new_queue().step()  # the app is opened again
        self.assertNotIn(("first", 1), self.asked)
        self.assertIn("Oven 3 is set to medium", self.text())

    def test_removing_the_file_midway_leaves_nothing(self):
        folder = self.add()
        self.slow.set()
        self.in_background()
        wait_for(lambda: self.asked)
        server.remove_notes("made.pdf")
        time.sleep(0.3)
        self.assertFalse(folder.exists())
        self.assertEqual(server.notes(), {})

    def test_switched_off_the_file_is_added_and_waits(self):
        switch.on = False
        folder = self.add()
        self.assertFalse(self.queue.step())
        self.assertEqual(self.asked, [])
        self.assertIn("switched off", server.list_notes()[0]["pictures_waiting"]["paused"])
        switch.on = True
        self.queue.step()
        self.assertFalse((folder / pictures.WAITING).exists())

    def test_the_battery_saver_and_exam_mode_hold_reading_back(self):
        self.add()
        with mock.patch.object(server.power, "saving", lambda: True):
            self.assertFalse(self.queue.step())
        with mock.patch.object(server.exam_mode, "read_record", lambda: {"removed": []}):
            self.assertFalse(self.queue.step())
        self.assertEqual(self.asked, [])

    def test_exam_mode_removes_only_once_reading_has_stopped(self):
        self.add()
        self.slow.set()
        self.in_background()
        wait_for(lambda: self.asked)
        held = []
        with mock.patch.object(server.exam_job, "claim", lambda run: None), \
                mock.patch.object(server, "sign_out", lambda: None), \
                mock.patch.object(server.switch, "unload",
                                  lambda models: held.append((picture_queue.lock.locked(), models))), \
                mock.patch.object(server.exam_job, "send",
                                  lambda word, ended: ended()), \
                mock.patch.object(server, "exam_view", lambda: {}), \
                mock.patch.object(server.exam_mode, "read_record", lambda: None):
            server.exam_mode_change({"action": "confirm", "run": 1})
        (locked, models), = held
        self.assertTrue(locked)  # held by the removal, so no page was being read
        self.assertIn("first", models)

    def test_a_correction_made_while_waiting_is_kept(self):
        folder = self.add()
        seen = corrections.page(folder, 2)["text"]
        corrections.save(folder, 2, "fixed", "My own words for page two", seen)
        self.queue.step()
        self.assertIn("My own words for page two", self.text())
        self.assertNotIn("Oven 2", self.text())
        self.assertIn("Oven 3", self.text())

    def fails(self, which="first"):
        """read_with_restart, with one reader failing on every page."""
        real = pictures.read_with_restart
        self.tried = 0

        def read(model, png, stop=None):
            if model == which:
                self.tried += 1
                raise ConnectionError("no model")
            return real(model, png, stop)

        return mock.patch.object(pictures, "read_with_restart", read)

    def due(self):
        """As if the wait before the next try had passed."""
        for folder, (until, *rest) in self.queue.failed.items():
            if until != float("inf"):
                self.queue.failed[folder] = (0, *rest)

    def test_a_brief_failure_is_tried_again_and_stays_marked_until_read(self):
        for reader in ("first", "second"):
            with self.subTest(reader):
                folder = self.add()
                with self.fails(reader):
                    self.queue.step()
                self.assertTrue((folder / pictures.WAITING).exists())
                self.assertIn("not been read", server.scoped(["made.pdf"], None)[3][0])
                self.assertIn("tried again", self.queue.state(folder)["paused"])
                self.assertFalse(self.queue.step())  # not at once
                self.due()
                self.assertTrue(self.queue.step())
                self.assertFalse((folder / pictures.WAITING).exists())
                self.assertIn("Oven 3 is set to medium", self.text())
                server.remove_notes("made.pdf")

    def test_a_picture_that_always_fails_is_given_up_and_stays_marked(self):
        folder = self.add()
        with self.fails():
            for _ in range(10):
                self.queue.step()
                self.due()
            tried = self.tried
            self.assertFalse(self.queue.step())
        self.assertEqual(tried, self.tried)
        self.assertEqual(tried, 1 + len(picture_queue.RETRIES))
        self.assertTrue((folder / pictures.WAITING).exists())
        self.assertIn("several tries", self.queue.state(folder)["paused"])
        self.assertIn("not been read", server.scoped(["made.pdf"], None)[3][0])
        server.remove_notes("made.pdf")
        time.sleep(0.05)
        self.add()  # added again, it is tried again
        self.assertTrue(self.queue.step())
        self.assertIn("Oven 3", self.text())

    def test_a_file_with_words_only_in_pictures_is_read_before_it_is_listed(self):
        with mock.patch.object(ingest, "page_parts", lambda record: [("text", "")]):
            folder = self.add()
        self.assertIn("Oven 3 is set to medium", self.text())
        self.assertFalse((folder / pictures.WAITING).exists())

    def test_the_quiz_and_exam_notes_say_pictures_were_not_searched(self):
        self.add()
        question = {"question": "q", "source": "made.pdf", "page": 1}
        with mock.patch.object(server, "next_question", lambda *args: dict(question)), \
                mock.patch.object(server, "load_index", lambda *args: ([], [])), \
                mock.patch.object(server, "using_ollama", contextlib.nullcontext):
            self.assertIn("not been read", server.quiz(["made.pdf"], [])["warnings"][0])
        reply = server.change_exam_notes(json.dumps({"sources": ["made.pdf"]}))
        self.assertIn("not been read", reply["warnings"][0])

    def test_a_page_opened_before_its_picture_is_read_says_so(self):
        folder = self.add()
        self.assertTrue(corrections.page(folder, 2)["picture_unread"])
        self.queue.step()
        self.assertFalse(corrections.page(folder, 2)["picture_unread"])

    def test_ollama_not_starting_leaves_the_file_waiting(self):
        folder = self.add()

        def no_ollama():
            raise SystemExit("Ollama could not be started.")

        self.queue.sign_in = no_ollama
        self.queue.step()
        self.assertTrue((folder / pictures.WAITING).exists())
        self.assertIn("could not be started", self.queue.state(folder)["paused"])


class Dropping(unittest.TestCase):
    """A request to Ollama that is no longer wanted."""

    def serve(self, delay):
        closed = threading.Event()

        class Ollama(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.connection.settimeout(delay)
                try:
                    if not self.connection.recv(1):
                        closed.set()  # the app hung up, as Ollama sees it
                        return
                except OSError:
                    pass
                body = json.dumps({"message": {"content": "read"}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        patch = mock.patch.object(pictures, "URL", f"http://127.0.0.1:{httpd.server_port}")
        patch.start()
        self.addCleanup(patch.stop)
        return closed

    def test_a_reply_comes_back(self):
        self.serve(0.1)
        self.assertEqual(pictures.read_page("m", b"png", stop=lambda: False), "read")

    def test_nothing_is_sent_when_already_stopped(self):
        with mock.patch("http.client.HTTPConnection") as connection, \
                self.assertRaises(pictures.Interrupted):
            pictures.read_page("m", b"png", stop=lambda: True)
        connection.assert_not_called()

    def test_stopping_hangs_up_at_once(self):
        closed = self.serve(30)
        started = time.monotonic()
        with self.assertRaises(pictures.Interrupted):
            pictures.read_page("m", b"png", stop=lambda: time.monotonic() - started > 0.3)
        self.assertLess(time.monotonic() - started, 2)
        self.assertTrue(closed.wait(2))


if __name__ == "__main__":
    unittest.main()
