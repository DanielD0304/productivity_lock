import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import watchdog


class WatchdogTest(unittest.TestCase):
    def test_running_lock_is_left_alone(self):
        started = []
        self.assertFalse(watchdog.check(running=lambda: True, start=started.append, exists=lambda _: True))
        self.assertEqual(started, [])

    def test_stopped_lock_is_started_through_the_shortcut(self):
        started = []
        with self.assertLogs(level="WARNING") as logs:
            result = watchdog.check(running=lambda: False, start=started.append, shortcut="x.lnk",
                                    exists=lambda _: True)
        self.assertTrue(result)
        self.assertEqual(started, ["x.lnk"])
        self.assertIn("neu gestartet", logs.output[0])

    def test_no_start_without_shortcut(self):
        # After uninstall_autostart.ps1 the lock must stay off.
        started = []
        with self.assertLogs(level="WARNING"):
            self.assertFalse(watchdog.check(running=lambda: False, start=started.append, exists=lambda _: False))
        self.assertEqual(started, [])

    def test_lock_running_sees_a_listening_port(self):
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            port = server.getsockname()[1]
            self.assertTrue(watchdog.lock_running(port))
        self.assertFalse(watchdog.lock_running(port, timeout=0.5))

    def test_start_lock_goes_through_explorer(self):
        calls = []
        watchdog.start_lock("a.lnk", popen=calls.append)
        self.assertEqual(calls, [["explorer.exe", "a.lnk"]])


if __name__ == "__main__":
    unittest.main()
