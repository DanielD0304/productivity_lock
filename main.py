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
from app.pages import Pages
from app.phone import serve_phone
from app.private import add_private
from app.server import BASE_URL, LockServer
from app.termin_sync import TerminSync
from app.service import LockService
from app.tray import run_tray

ROOT = os.path.dirname(os.path.abspath(__file__))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=os.path.join(ROOT, "config.json"))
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
        config = add_private(json.load(file), args.data_dir)

    service = LockService(config, args.data_dir)
    pages = Pages(config, ROOT, args.data_dir)
    pages.sync = TerminSync(config, ROOT, args.data_dir, pages)
    threading.Thread(target=pages.sync.run_daily, daemon=True).start()
    if pages.news_source:
        threading.Thread(target=pages.news_source.run, daemon=True).start()
    enforcer = Enforcer(config["blocked_processes"], config["game_process"])

    def make_launcher(chat_id, chat):
        # "desktop" opens the Claude app (readable formatting); "terminal" runs claude.exe in a console window.
        if config.get("chat_app", "desktop") == "desktop":
            return DesktopLauncher(ROOT, chat["skill"])
        return Launcher(ROOT, chat["skill"], config.get("claude_path"),
                        os.path.join(args.data_dir, f"{chat_id}.jsonl"), config[chat_id].get("min_score", 0),
                        model=config.get("chat_model"))

    launchers = {chat_id: make_launcher(chat_id, chat) for chat_id, chat in CHATS.items() if config.get(chat_id)}
    server = LockServer(service, os.path.join(ROOT, "extension"), launchers=launchers, pages=pages)
    threading.Thread(
        target=run_loop,
        args=(service, enforcer, BASE_URL + "/", args.dry_run, time.monotonic),
        daemon=True,
    ).start()
    threading.Thread(
        target=serve_phone,
        args=(service, os.path.join(ROOT, "extension"), config, args.data_dir),
        kwargs={"pages": pages},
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
