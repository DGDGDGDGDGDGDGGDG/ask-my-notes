"""Battery saver. No battery, model or Ollama is needed."""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import converter  # noqa: E402
import power  # noqa: E402
import server  # noqa: E402
import switch  # noqa: E402


class Battery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.unplugged = True
        for patch in (mock.patch.object(server, "SETTINGS", self.data / "settings.json"),
                      mock.patch.object(power, "saver", True),
                      mock.patch.object(power, "on_battery", lambda: self.unplugged),
                      mock.patch.object(switch, "on", True),
                      mock.patch.object(switch, "keep_alive", "1h"),
                      mock.patch.dict(server.engine, {"signed_in": False, "last_used": 0.0}),
                      mock.patch.dict(converter._watch, {"process": None, "paused": None,
                                                         "problem": ""})):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_setting_is_remembered_beside_the_model_switch(self):
        self.assertTrue(switch.load(server.SETTINGS, "battery_saver"))
        switch.save(server.SETTINGS, False)
        server.set_battery_saver(False)
        self.assertFalse(switch.load(server.SETTINGS, "battery_saver"))
        self.assertFalse(switch.load(server.SETTINGS))
        with self.assertRaises(ValueError):
            server.set_battery_saver("no")

    def test_a_model_stays_loaded_only_briefly(self):
        self.assertEqual(switch.request_options(), {"keep_alive": "2m"})
        self.unplugged = False
        self.assertEqual(switch.request_options(), {"keep_alive": "1h"})
        self.unplugged, power.saver = True, False
        self.assertEqual(switch.request_options(), {"keep_alive": "1h"})

    def test_no_model_is_loaded_as_the_app_opens(self):
        with mock.patch.object(server, "notes", return_value={"a": 1}), \
                mock.patch.object(server, "use_ollama") as use:
            server.load_models()
        use.assert_not_called()

    def test_an_unused_model_is_freed_sooner(self):
        server.engine.update(signed_in=True, last_used=time.time() - 180)
        with mock.patch.object(server, "free_models") as free, \
                mock.patch.object(server, "sign_out") as out:
            self.unplugged = False
            server.rest()
            out.assert_not_called()
            self.unplugged = True
            server.rest()
        free.assert_called_once()
        out.assert_called_once()

    def test_the_watched_folder_pauses_and_carries_on(self):
        with mock.patch.object(converter, "_found"), \
                mock.patch.object(converter, "_launch") as launch:
            converter.start_watch(self.data, str(self.data.parent / (self.data.name + "-inbox")))
            self.addCleanup((self.data.parent / (self.data.name + "-inbox")).rmdir)
            launch.assert_not_called()
            view = converter.view(self.data)
            self.assertTrue(view["watching"] and view["watch_paused"])
            self.unplugged = False
            server.converter.hold(self.data, power.saving())
            launch.assert_called_once()
            self.assertFalse(converter.view(self.data)["watch_paused"])

    def test_stopping_a_paused_watcher_forgets_it(self):
        converter._watch["paused"] = "x"
        converter.stop_watch()
        with mock.patch.object(converter, "_launch") as launch:
            converter.hold(self.data, False)
        launch.assert_not_called()

    def test_a_long_job_does_not_hold_up_the_watched_folder(self):
        with server.busy, mock.patch.object(converter, "hold") as hold:
            server.rest()  # returns, so that the loop looks at the battery again
            self.unplugged = False
            server.rest()
        self.assertEqual([call.args[1] for call in hold.call_args_list], [True, False])

    def test_words_left_on_battery_are_checked_once_plugged_in(self):
        server.words_waiting.add(self.data)
        self.addCleanup(server.words_waiting.clear)
        with mock.patch.object(server, "check_words") as check:
            server.rest()
            check.assert_not_called()
            self.unplugged = False
            server.rest()
        check.assert_called_once_with(self.data)
        self.assertFalse(server.words_waiting)


if __name__ == "__main__":
    unittest.main()
