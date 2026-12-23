"""Adding a lecture from a link, with a stand-in for the downloader. Nothing goes online."""
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch  # noqa: E402
import jobs  # noqa: E402
import server  # noqa: E402
from test_transcribing import Folders  # noqa: E402

LINK = "https://example.invalid/watch?id=1"
SAVE = ("import pathlib, sys; print('PROGRESS  50.0%', flush=True); "
        "pathlib.Path(sys.argv[1], 'Week 1.m4a').write_bytes(b'sound')")


class Command(unittest.TestCase):
    def test_the_link_cannot_be_read_as_an_option_or_by_a_shell(self):
        command = fetch.command(LINK + "&x=$(y)", "firefox", Path("out"))
        self.assertEqual(command[-2:], ["--", LINK + "&x=$(y)"])
        self.assertEqual(command[command.index("--cookies-from-browser") + 1], "firefox")
        self.assertEqual(command[command.index("-f") + 1], "ba/b")
        self.assertIn("--ignore-config", command)
        self.assertNotIn("--cookies", command)  # which would write them to a file
        self.assertNotIn("--cookies-from-browser", fetch.command(LINK, "", Path("out")))

    def test_only_https_links_and_listed_browsers(self):
        self.assertEqual(fetch.valid(f"  {LINK} \n", "edge"), LINK)
        for link in ("", "http://example.invalid/a", "file:///etc/passwd", "--exec=x",
                     "example.invalid/a", "https://", "https://[", "https://a b", None):
            with self.assertRaisesRegex(ValueError, "https", msg=link):
                fetch.valid(link, "firefox")
        with self.assertRaisesRegex(ValueError, "browser"):
            fetch.valid(LINK, "firefox:/somewhere")

    def test_each_failure_is_explained(self):
        for printed, said in (
                ("ERROR: [x] 1: This video is DRM protected", "copy-protected"),
                ("ERROR: Could not copy Chrome cookie database. See more", "locked"),
                ("ERROR: Failed to decrypt with DPAPI", "choose Firefox"),
                ("ERROR: could not find chrome cookies database in 'x'", "Could not read Chrome"),
                ("ERROR: [x] 1: This video is only available for registered users", "Not signed in"),
                ("ERROR: [x] 1: HTTP Error 403: Forbidden", "Not signed in, or download not available"),
                ("ERROR: Unsupported URL: https://x", "No video was found"),
                ("ERROR: [x] 1: Unable to download webpage: <urlopen error getaddrinfo>", "reach the site"),
                ("[download] Downloading playlist: DRM\n[download] DRM does not pass filter",
                 "list of videos"),
                ("[download] About logins does not pass filter (x), skipping", "live stream")):
            self.assertIn(said, fetch.explain(printed, "chrome"), printed)
        other = fetch.explain("ERROR: Something new at https://x/secret?token=1", "chrome")
        self.assertIn("Something new", other)
        self.assertNotIn("secret", other)


class Download(Folders):

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(fetch, "DATA", self.data), mock.patch.object(fetch, "check")):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(fetch.clear)  # runs first, while the folders are still the temporary ones

    def stand_in(self, code):
        patch = mock.patch.object(fetch, "command", lambda link, browser, folder:
                                  [sys.executable, "-c", code, str(folder)])
        patch.start()
        self.addCleanup(patch.stop)

    def post(self):
        return server.change_link("POST", json.dumps({"link": LINK, "browser": "firefox"}).encode())

    def ended(self):
        for _ in range(500):
            if fetch.status()["state"] != "running":
                return fetch.status()
            time.sleep(0.02)
        self.fail("the download did not end")

    def test_a_download_goes_on_to_be_transcribed(self):
        self.stand_in(SAVE)
        self.post()
        state = self.ended()
        self.assertEqual((state["state"], state["name"]), ("done", "Week 1.m4a"), state["error"])
        self.wait()
        self.assertEqual([note["name"] for note in server.list_notes()], ["Week 1.m4a"])
        self.assertFalse((self.data / "downloading").exists())
        self.post()  # the same title again is numbered, not refused after downloading
        self.assertEqual(self.ended()["name"], "Week 1 (2).m4a")
        self.wait()

    def test_a_failure_leaves_nothing_behind(self):
        self.stand_in("import sys; print('ERROR: This video is DRM protected'); sys.exit(1)")
        self.post()
        state = self.ended()
        self.assertEqual(state["state"], "failed")
        self.assertIn("copy-protected", state["error"])
        self.assertFalse((self.data / "downloading").exists())
        self.assertEqual(jobs.listed(), [])
        self.assertIsNone(server.change_link("DELETE", b"")["state"])

    def test_temporary_files_go_where_they_are_cleared(self):
        # As yt-dlp does with its copy of the cookies, and then the download is stopped.
        self.stand_in("import tempfile, time; tempfile.mkstemp(); "
                      "print('PROGRESS 10.0%', flush=True); time.sleep(60)")
        self.post()
        for _ in range(500):
            if fetch.status()["percent"] == 10:
                break
            time.sleep(0.02)
        self.assertEqual(len(list((self.data / "downloading").iterdir())), 1)
        fetch.clear()
        self.assertFalse((self.data / "downloading").exists())

    def test_a_type_the_app_cannot_use_is_named(self):
        self.stand_in(SAVE.replace("Week 1.m4a", "Week 1.flv"))
        self.post()
        state = self.ended()
        self.assertEqual(state["state"], "failed")
        self.assertIn(".flv file", state["error"])
        self.assertFalse((self.data / "downloading").exists())

    def test_stop_ends_it_and_only_one_runs_at_a_time(self):
        self.stand_in("import time; print('PROGRESS 10.0%', flush=True); time.sleep(60)")
        self.post()
        with self.assertRaisesRegex(ValueError, "already"):
            self.post()
        for _ in range(500):
            if fetch.status()["percent"] == 10:
                break
            time.sleep(0.02)
        process = fetch.current["process"]
        self.assertIsNone(server.change_link("DELETE", b"")["state"])
        self.assertIsNotNone(process.poll())
        self.assertFalse((self.data / "downloading").exists())

    def test_nothing_is_started_for_a_bad_request(self):
        for body in (b"[]", b'{"link": 1}', b'{"link": "http://example.invalid"}'):
            with self.assertRaises(ValueError, msg=body):
                server.change_link("POST", body)
        self.assertIsNone(fetch.status()["state"])


if __name__ == "__main__":
    unittest.main()
