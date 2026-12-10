"""Starts the lock again when it is not running. The Windows Task Scheduler runs this every 5 minutes."""
import logging
import os
import socket
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from app.server import PORT  # noqa: E402

SHORTCUT = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs", "Startup",
                        "Productivity Lock.lnk")


def lock_running(port=PORT, timeout=3):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def start_lock(shortcut=SHORTCUT, popen=subprocess.Popen):
    # Through Explorer, like install_autostart.ps1: the lock then belongs to the desktop,
    # not to this scheduled task, and keeps running after the task ends.
    popen(["explorer.exe", shortcut])


def check(running=lock_running, start=start_lock, shortcut=SHORTCUT, exists=os.path.exists):
    """Returns True when it started the lock."""
    if running():
        return False
    if not exists(shortcut):
        logging.warning("Wächter: Lock läuft nicht, aber die Autostart-Verknüpfung fehlt")
        return False
    logging.warning("Wächter: Lock lief nicht, neu gestartet")
    start(shortcut)
    return True


if __name__ == "__main__":
    logging.basicConfig(
        filename=os.path.join(ROOT, "data", "lock.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )
    check()
