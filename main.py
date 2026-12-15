"""Starts the lock service. --dry-run only reports and never closes a program."""
import argparse
import atexit
import faulthandler
import json
import logging
import os
import threading
import time

from app.enforcer import Enforcer, run_loop
from app.chats import CHATS, DesktopLauncher, Launcher
from app.phone import serve_phone
from app.server import BASE_URL, LockServer
from app.service import LockService
from app.settings import config_path
from app.tray import run_tray

ROOT = os.path.dirname(os.path.abspath(__file__))


def resolve_paths(config, folder):
    """Files named in the config (reading plan, deadlines, news) are relative to the config itself."""
    tasks = config.get("custom_tasks", []) + [task for phase in config.get("phases", [])
                                              for task in phase.get("tasks", [])]
    for task in tasks:
        if task.get("file"):
            task["file"] = os.path.join(folder, task["file"])
    for key in ("termine_file", "news_dir"):
        if config.get(key):
            config[key] = os.path.join(folder, config[key])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=config_path(ROOT))
    parser.add_argument("--data-dir", default=os.path.join(ROOT, "data"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    os.makedirs(args.data_dir, exist_ok=True)
    logging.basicConfig(
        filename=os.path.join(args.data_dir, "lock.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )
    # A crash below Python (no traceback) lands in crash.log. A missing "Beendet" line before
    # the next "Gestartet" means the process was killed from outside.
    faulthandler.enable(open(os.path.join(args.data_dir, "crash.log"), "a", encoding="utf-8"))
    atexit.register(logging.info, "Beendet")
    with open(args.config, encoding="utf-8") as file:
        config = json.load(file)
    resolve_paths(config, os.path.dirname(os.path.abspath(args.config)))

    service = LockService(config, args.data_dir)
    enforcer = Enforcer(config["blocked_processes"], config["game_process"])

    def make_launcher(chat_id, chat):
        # "desktop" opens the Claude app (readable formatting); "terminal" runs claude.exe in a console window.
        if config.get("chat_app", "desktop") == "desktop":
            return DesktopLauncher(ROOT, chat["skill"])
        return Launcher(ROOT, chat["skill"], config.get("claude_path"),
                        os.path.join(args.data_dir, f"{chat_id}.jsonl"), config[chat_id].get("min_score", 0),
                        model=config.get("chat_model"))

    launchers = {chat_id: make_launcher(chat_id, chat) for chat_id, chat in CHATS.items() if config.get(chat_id)}
    server = LockServer(service, os.path.join(ROOT, "extension"), launchers=launchers)
    threading.Thread(
        target=run_loop,
        args=(service, enforcer, BASE_URL + "/", args.dry_run, time.monotonic),
        daemon=True,
    ).start()
    threading.Thread(
        target=serve_phone,
        args=(service, os.path.join(ROOT, "extension"), config, args.data_dir),
        daemon=True,
    ).start()
    if not args.dry_run:
        threading.Thread(
            target=run_tray,
            args=(service, BASE_URL + "/", config.get("reminders", [])),
            daemon=True,
        ).start()
    logging.info("Gestartet%s", " (Testlauf)" if args.dry_run else "")
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("Start fehlgeschlagen")
        raise
