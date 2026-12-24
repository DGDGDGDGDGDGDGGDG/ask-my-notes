"""Sharing one Ollama server between programs, with processes and the server simulated
(no Ollama needed). Run: python -m unittest discover tests"""
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import ollama_service as svc

SERVER = 4000  # process id the simulated Ollama gets


class Simulated(unittest.TestCase):
    """A fake process table and a fake Ollama: launch() starts it, kill() stops it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        pid = mock.patch.object(os, "getpid", return_value=3000)  # a real one could be a made-up one
        pid.start()
        self.addCleanup(pid.stop)
        self.processes = {os.getpid(): 1}  # process id -> creation time
        self.running = False
        self.killed, self.launched = [], []

        def launch(args):
            self.launched.append(args[-1])
            if args[-1] == "serve":
                self.processes[SERVER] = 7
                self.running = True
            return mock.Mock(pid=SERVER if args[-1] == "serve" else 4001)

        def kill(pid):
            self.killed.append(pid)
            self.processes.pop(pid, None)
            if pid == SERVER:
                self.running = False

        def kill_any():
            self.killed.append("any")
            self.running = False

        users = Path(folder.name) / "users"
        for name, value in {"USERS": users, "STARTED": users / "started-server", "_depth": 0,
                            "is_running": lambda: self.running, "created": self.processes.get,
                            "launch": launch, "kill": kill, "kill_any": kill_any,
                            "LOCK_WAIT": 1, "WATCH_EVERY": 0}.items():
            patcher = mock.patch.object(svc, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def other_program(self, pid, started=5, by_hand=False):
        """Another running program that is signed in (by hand: an empty file)."""
        self.processes[pid] = started
        svc.USERS.mkdir(parents=True, exist_ok=True)
        path = svc.USERS / str(pid)
        path.write_text("" if by_hand else str(started))
        return path

    def other_signs_out(self, path):
        with svc.locked():
            path.unlink()
            svc.stop_if_unused()

    def signed(self):
        return sorted(p.name for p in svc.USERS.glob("[0-9]*"))


class Sharing(Simulated):
    def test_starts_when_off_and_stops_when_done(self):
        with svc.ollama():
            self.assertTrue(self.running)
            self.assertEqual(self.signed(), [str(os.getpid())])
            self.assertEqual(svc.STARTED.read_text(), str(SERVER))
        self.assertEqual(self.killed, [SERVER])
        self.assertEqual(self.signed(), [])
        self.assertFalse(svc.STARTED.exists())

    def test_watcher_is_started_with_ollama(self):
        with svc.ollama():
            pass
        self.assertEqual(self.launched, ["serve", "watch"])

    def test_not_stopped_while_another_program_uses_it(self):
        other = self.other_program(5000)
        with svc.ollama():
            pass
        self.assertEqual(self.killed, [])
        self.assertTrue(self.running)
        self.assertEqual(self.signed(), [other.name])

    def test_sign_in_by_hand_counts(self):
        self.other_program(5000, by_hand=True)
        with svc.ollama():
            pass
        self.assertTrue(self.running)

    def test_last_user_stops_it_even_if_it_did_not_start_it(self):
        svc.sign_in()  # this program starts Ollama
        other = self.other_program(5000)
        svc.sign_out()  # the starter leaves first
        self.assertTrue(self.running)
        self.other_signs_out(other)
        self.assertEqual(self.killed, [SERVER])

    def test_sign_in_of_ended_program_is_ignored_and_removed(self):
        self.other_program(5000)
        del self.processes[5000]  # it ended without signing out
        with svc.ollama():
            pass
        self.assertEqual(self.killed, [SERVER])
        self.assertEqual(self.signed(), [])

    def test_process_id_reused_by_a_new_process_does_not_count(self):
        self.other_program(5000, started=5)
        self.processes[5000] = 99  # same id, different process
        with svc.ollama():
            pass
        self.assertEqual(self.killed, [SERVER])

    def test_process_that_cannot_be_inspected_counts_as_running(self):
        self.other_program(5000)
        self.processes[5000] = svc.ANY
        with svc.ollama():
            pass
        self.assertEqual(self.killed, [])

    def test_other_files_in_the_folder_are_not_sign_ins(self):
        svc.USERS.mkdir(parents=True)
        (svc.USERS / "123abc").write_text("")
        with svc.ollama():
            pass
        self.assertEqual(self.killed, [SERVER])

    def test_nested_use_in_one_program(self):
        with svc.ollama():
            with svc.ollama():
                pass
            self.assertTrue(self.running)
            self.assertEqual(self.signed(), [str(os.getpid())])
        self.assertEqual(self.killed, [SERVER])

    def test_ollama_started_some_other_way_is_left_running(self):
        self.running = True  # by hand or by the Ollama app: no started-server file
        with svc.ollama():
            pass
        self.assertEqual(self.launched, [])
        self.assertEqual(self.killed, [])
        self.assertTrue(self.running)

    def test_start_restarts_ollama_stopped_by_an_older_program(self):
        svc.sign_in()
        self.running = False  # an older program ignored the convention
        svc.start()
        self.assertTrue(self.running)
        svc.sign_out()
        self.assertFalse(self.running)

    def test_failed_start_signs_out(self):
        with mock.patch.object(svc, "_start_locked", side_effect=SystemExit("Ollama did not start.")):
            with self.assertRaises(SystemExit):
                svc.sign_in()
        self.assertEqual(self.signed(), [])
        self.assertEqual(svc._depth, 0)

    def test_extra_sign_out_does_nothing_harmful(self):
        svc.sign_out()
        self.assertEqual(self.killed, [])


class Watcher(Simulated):
    def test_stops_ollama_when_last_user_ended_without_signing_out(self):
        svc.sign_in()
        del self.processes[os.getpid()]  # as if this program had been killed
        svc.watch()
        self.assertEqual(self.killed, [SERVER])

    def test_waits_while_in_use(self):
        other = self.other_program(5000)
        svc.start()
        checks = []
        real = svc.stop_if_unused

        def stop_if_unused(everything=False):
            checks.append(1)
            if len(checks) == 3:
                other.unlink()
            return real(everything)

        with mock.patch.object(svc, "stop_if_unused", stop_if_unused):
            svc.watch()
        self.assertEqual(len(checks), 3)
        self.assertEqual(self.killed, [SERVER])

    def test_ends_when_ollama_is_already_gone(self):
        with svc.ollama():
            pass
        svc.watch()  # returns at once
        self.assertEqual(self.killed, [SERVER])


class CommandLine(Simulated):
    def test_stop_respects_sign_ins(self):
        svc.start()
        self.other_program(5000)
        with mock.patch("builtins.print"):
            svc.main(["stop"])
        self.assertTrue(self.running)

    def test_stop_stops_an_unused_server_the_convention_started(self):
        svc.start()
        with mock.patch("builtins.print"):
            svc.main(["stop"])
        self.assertEqual(self.killed, [SERVER])

    def test_stop_any_stops_an_ollama_not_started_by_the_convention(self):
        self.running = True
        with mock.patch("builtins.print"):
            svc.main(["stop"])
            self.assertTrue(self.running)
            svc.main(["stop", "--any"])
        self.assertEqual(self.killed, ["any"])

    def test_stop_any_still_respects_sign_ins(self):
        self.running = True
        self.other_program(5000)
        with mock.patch("builtins.print"):
            svc.main(["stop", "--any"])
        self.assertTrue(self.running)


class Lock(Simulated):
    def test_second_holder_waits_and_then_times_out(self):
        entered, leave = threading.Event(), threading.Event()

        def hold():
            with svc.locked():
                entered.set()
                leave.wait(5)

        holder = threading.Thread(target=hold)
        holder.start()
        entered.wait(5)
        try:
            with self.assertRaises(TimeoutError):
                with svc.locked():
                    pass
        finally:
            leave.set()
            holder.join()
        with svc.locked():  # free again
            pass


class RealProcesses(unittest.TestCase):
    def test_this_process_is_alive_and_a_reused_id_is_not(self):
        when = svc.created(os.getpid())
        self.assertTrue(svc.alive(os.getpid(), when))
        self.assertFalse(svc.alive(os.getpid(), when + 1))

    def test_ended_process_is_not_alive(self):
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        self.assertFalse(svc.alive(child.pid))


if __name__ == "__main__":
    unittest.main()
