"""The app's own window: opening it, noticing it has gone, and starting twice."""

import sys
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import appwindow  # noqa: E402
import server  # noqa: E402


class Browser(unittest.TestCase):
    def test_opens_in_app_mode_with_its_own_profile(self):
        with mock.patch.object(appwindow, "find_browser", return_value="edge"), \
                mock.patch.object(appwindow.subprocess, "Popen") as popen:
            self.assertTrue(appwindow.open_window("http://127.0.0.1:1", Path("profile")))
        command = popen.call_args.args[0]
        self.assertEqual(command[:3], ["edge", "--app=http://127.0.0.1:1/?window",
                                       "--user-data-dir=profile"])
        # The window never takes on the user's browser account
        self.assertIn("--disable-features=msImplicitSignin", command)
        self.assertIn("--disable-sync", command)

    def test_says_when_no_window_can_be_opened(self):
        with mock.patch.object(appwindow, "find_browser", return_value=None):
            self.assertFalse(appwindow.open_window("a", "p"))
        with mock.patch.object(appwindow, "find_browser", return_value="edge"), \
                mock.patch.object(appwindow.subprocess, "Popen", side_effect=OSError):
            self.assertFalse(appwindow.open_window("a", "p"))


class Closing(unittest.TestCase):
    def test_a_window_that_never_connects_is_given_up_on(self):
        windows = appwindow.Windows()
        windows.expect(0.2)
        self.assertFalse(windows.closed())
        time.sleep(0.3)
        self.assertTrue(windows.closed())

    def test_closed_only_after_the_grace_time(self):
        windows = appwindow.Windows()

        def gone(block):
            self.assertFalse(windows.closed())
            raise BrokenPipeError

        with mock.patch.object(appwindow, "GRACE", 0.2):
            windows.hold(gone)
        self.assertFalse(windows.closed())
        time.sleep(0.3)
        self.assertTrue(windows.closed())

    def test_an_expected_window_is_waited_for_until_it_arrives(self):
        windows = appwindow.Windows()
        windows.expect(60)
        self.assertFalse(windows.closed())

        def gone(block):
            raise BrokenPipeError

        with mock.patch.object(appwindow, "GRACE", 0):
            windows.hold(gone)
        self.assertTrue(windows.closed())

    def test_server_stops_after_the_window_goes_but_not_while_busy(self):
        windows, busy, stopped = appwindow.Windows(), threading.Lock(), threading.Event()
        fake = mock.Mock(shutdown=stopped.set)
        with mock.patch.object(appwindow, "BEAT", 0.05):
            with busy:  # a file is being added
                threading.Thread(target=appwindow.quit_when_closed, args=(fake, windows, busy),
                                 daemon=True).start()
                self.assertFalse(stopped.wait(0.3))
            self.assertTrue(stopped.wait(1))


class Served(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.windows = appwindow.Windows()
        for patch in (mock.patch.object(server, "PORT", self.port),
                      mock.patch.object(server, "windows", self.windows),
                      mock.patch.object(appwindow, "BEAT", 0.05)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.address = f"http://127.0.0.1:{self.port}"

    def test_a_window_is_counted_until_it_goes(self):
        reply = urllib.request.urlopen(f"{self.address}/api/window", timeout=5)
        self.assertEqual(reply.readline(), b": open\n")
        self.assertEqual(self.windows.count, 1)
        reply.close()
        for _ in range(100):
            if not self.windows.count:
                break
            time.sleep(0.05)
        self.assertEqual(self.windows.count, 0)

    def test_asked_to_close_it_tells_the_window_and_stops(self):
        reply = urllib.request.urlopen(f"{self.address}/api/window", timeout=5)
        self.assertEqual(reply.readline(), b": open\n")
        stopped, stop = threading.Event(), self.server.shutdown

        def shutdown():
            stopped.set()
            stop()

        with mock.patch.object(self.server, "shutdown", shutdown):
            with server.busy:  # a file is being added: nothing is cut off
                self.assertIn("worked on", appwindow.close(self.address))
            self.assertFalse(self.windows.quitting.is_set())
            with mock.patch.object(appwindow, "running", return_value=False):
                self.assertIsNone(appwindow.close(self.address))
            self.assertIn(b"event: quit\n", reply.read())
            self.assertTrue(stopped.wait(5))
        reply.close()

    def test_a_second_start_finds_the_first_and_only_opens_a_window(self):
        self.assertTrue(appwindow.running(self.address))
        with mock.patch.object(appwindow, "open_window", return_value=True) as opened, \
                mock.patch.object(server, "AppServer") as again, \
                mock.patch("builtins.print"):
            server.main([])
        opened.assert_called_once()
        again.assert_not_called()

    def test_a_start_waits_for_a_copy_that_is_closing(self):
        held = server.AppServer(("127.0.0.1", 0), server.Handler)  # listening, answering nothing
        port = held.server_address[1]
        threading.Timer(0.5, held.server_close).start()
        with mock.patch.object(server, "PORT", port), \
                mock.patch.object(appwindow, "running", return_value=False):
            started = server.listen(f"http://127.0.0.1:{port}")
        self.addCleanup(started.server_close)
        self.assertEqual(started.server_address[1], port)

    def test_a_port_that_stays_taken_is_reported(self):
        with mock.patch.object(appwindow, "running", return_value=False), \
                mock.patch.object(server, "CLOSING_SECONDS", 0), \
                self.assertRaisesRegex(SystemExit, "could not start"):
            server.listen(self.address)

    def test_nothing_running(self):
        self.assertFalse(appwindow.running("http://127.0.0.1:1"))

    def test_icons_are_served(self):
        for path in server.ICONS:
            with urllib.request.urlopen(self.address + path, timeout=5) as reply:
                self.assertEqual(reply.headers["Content-Type"], server.ICONS[path])


if __name__ == "__main__":
    unittest.main()
