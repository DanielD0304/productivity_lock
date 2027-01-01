"""What the phone did without the PC: entered later, as of the moment it happened, and only once."""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.pages import Pages  # noqa: E402
from app.replay import replay  # noqa: E402
from app.server import STATIC_FILES, LockServer  # noqa: E402
from app.service import LockService  # noqa: E402

CONFIG = {
    "day_rollover_hour": 4,
    "anki": {"profile": "x", "decks": ["Sprachen"], "cards": 200, "minutes": 30, "min_answer_ms": 1000},
    "leetcode": {"username": "someone"},
    "reading": {"minutes": 20, "min_note_chars": 20,
                "progress": {"label": "Seite", "per": "Buch", "rule": "above", "max_step": 150}},
    "custom_tasks": [{"id": "paper", "title": "Paper", "type": "timer", "minutes": 30, "min_note_chars": 5,
                      "prompt": "Welches?", "per_week": 2, "weekdays": ["di", "sa"]}],
    "joker": {"per_week": 3},
}
NOON = dt.datetime(2026, 11, 3, 12, 0)  # A Tuesday.
NOTE = {"note": "Kapitel drei über Graphen gelesen", "number": "40", "subject": "Graphen"}


class ReplayBase(unittest.TestCase):
    config = CONFIG

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.now = NOON.timestamp()
        self.ids = 0
        self.note_check = None
        self.anki = {"done": False, "detail": "offen", "error": None}
        self.service = self.make_service()
        self.pages = Pages(self.config, self.dir, self.dir, now=lambda: dt.datetime.fromtimestamp(self.now))

    def make_service(self):
        return LockService(self.config, self.dir, clock=lambda: self.now, anki_check=lambda now, task: self.anki,
                           leetcode_check=lambda user, start: dict(self.anki), note_check=self.note_check)

    def op(self, path, at, body=None):
        self.ids += 1
        return {"id": f"{self.ids:016x}", "at": at, "path": path, "body": body or {}}

    def send(self, path, at, body=None):
        return replay(self.service, self.pages, self.op(path, at, body))

    def read(self, start, minutes=20, note=NOTE):
        self.send("/tasks/reading/start", start)
        return self.send("/tasks/reading/finish", start + minutes * 60, note)

    def days_later(self, days):
        self.now = (NOON + dt.timedelta(days=days)).timestamp()


class SameDayTest(ReplayBase):
    def test_timer_and_note_count_as_of_their_time(self):
        self.assertEqual(self.read(self.now - 3600), {"result": "ok"})
        check = self.service.status()["checks"]["reading"]
        self.assertTrue(check["done"])
        self.assertIn("Graphen", check["detail"])

    def test_a_note_before_the_timer_was_over_is_refused(self):
        # Long enough ago by the PC's clock, but not by the phone's.
        answer = self.read(self.now - 3600, minutes=5)
        self.assertEqual(answer["result"], "refused")
        self.assertFalse(self.service.status()["checks"]["reading"]["done"])

    def test_pauses_stop_the_clock(self):
        start = self.now - 7200
        self.send("/tasks/reading/start", start)
        self.send("/tasks/reading/pause", start + 600)
        self.send("/tasks/reading/resume", start + 1800)
        self.assertEqual(self.send("/tasks/reading/finish", start + 1500 + 600, NOTE)["result"], "refused")
        self.assertEqual(self.send("/tasks/reading/finish", start + 1800 + 600, NOTE)["result"], "ok")

    def test_the_same_entry_counts_once(self):
        op = self.op("/todos", self.now - 60, {"text": "Koffer packen"})
        self.assertEqual(replay(self.service, self.pages, op)["result"], "ok")
        self.pages.finish_todo("Koffer packen")
        self.assertEqual(replay(self.service, self.pages, op)["result"], "ok")
        self.assertEqual(self.pages.todos(), [])
        self.assertTrue(self.make_service().was_synced(op["id"]))

    def test_an_earlier_start_on_the_phone_wins(self):
        self.service.start_task("reading")
        self.assertEqual(self.read(self.now - 3600)["result"], "ok")

    def test_done_on_both_keeps_the_second_note(self):
        self.read(self.now - 7200)
        answer = self.send("/tasks/reading/finish", self.now - 60, {**NOTE, "note": "Etwas ganz anderes gelesen"})
        self.assertEqual(answer["result"], "ok")
        with open(self.service.log_path, encoding="utf-8") as file:
            entries = [json.loads(line) for line in file]
        self.assertEqual([entry.get("extra", False) for entry in entries], [False, True])

    def test_a_doubt_comes_back_with_its_question(self):
        self.read(self.now - 7200)
        self.days_later(1)
        start = self.now - 3600
        answer = self.read(start, note={**NOTE, "subject": "Topologie"})
        self.assertEqual((answer["result"], answer["confirm"]), ("refused", "subject"))
        answer = self.send("/tasks/reading/finish", start + 1200, {**NOTE, "subject": "Topologie", "confirmed": ["subject"]})
        self.assertEqual(answer["result"], "ok")

    def test_broken_and_foreign_entries(self):
        for op in ({}, {"id": "x", "at": 1, "path": "/todos", "body": {}}, {**self.op("/todos", 1), "at": "gestern"}):
            with self.assertRaises(ValueError):
                replay(self.service, self.pages, op)
        for path in ("/tasks/anki/joker", "/away", "/chats/lernchat/start", "/heartbeat", "/termine/sync"):
            self.assertEqual(self.send(path, self.now)["result"], "refused")
        self.assertEqual(self.send("/todos", self.now - 20 * 86400, {"text": "Zu alt"})["result"], "refused")
        self.assertEqual(self.pages.todos(), [])


class PastDayTest(ReplayBase):
    def test_a_day_with_the_pc_off_enters_the_history(self):
        self.service.status()
        self.days_later(2)
        self.service.status()
        self.assertEqual(self.read(self.now - 86400), {"result": "ok"})
        entry = self.service.state["history"]["2026-11-04"]
        self.assertEqual((entry["done"], entry["total"], entry["result"]), (1, 3, "partial"))
        self.assertEqual(entry["times"], {"reading": "12:20"})
        self.assertEqual(sorted(entry["open"]), ["anki", "leetcode"])
        self.assertFalse(self.service.status()["checks"]["reading"]["done"])  # Today is a day of its own.

    def test_the_last_open_task_makes_the_day_done(self):
        self.anki = {"done": True, "detail": "fertig", "error": None}
        self.send("/tasks/paper/start", self.now - 3600)
        self.send("/tasks/paper/finish", self.now - 1800, {"note": "Attention"})
        self.service.status()
        self.assertEqual(self.service.state["history"]["2026-11-03"]["open"], ["reading"])
        evening = self.now + 8 * 3600
        self.days_later(1)
        self.service.status()
        self.assertEqual(self.read(evening)["result"], "ok")
        entry = self.service.state["history"]["2026-11-03"]
        self.assertEqual((entry["result"], entry["open"]), ("done", []))
        self.assertEqual(self.service.status()["history"]["streak"], 1)

    def test_a_timer_begun_on_the_pc_ends_on_the_phone(self):
        self.service.start_task("reading")
        end = self.now + 1800
        self.days_later(1)
        self.service.status()
        self.assertEqual(self.send("/tasks/reading/finish", end, NOTE)["result"], "ok")

    def test_a_weekly_task_counts_for_its_week(self):
        self.service.status()
        start = self.now
        self.days_later(1)
        self.send("/tasks/paper/start", start)
        self.assertEqual(self.send("/tasks/paper/finish", start + 1800, {"note": "Attention"})["result"], "ok")
        self.assertIn("1/2", self.service.status()["checks"]["paper"]["detail"])

    def test_a_late_page_does_not_turn_the_book_back(self):
        start = self.now
        self.days_later(1)
        self.read(self.now - 3600, note={**NOTE, "number": "80"})
        self.assertEqual(self.read(start)["result"], "ok")
        last = self.service.status()["checks"]["reading"]["progress"]["last"]
        self.assertEqual(last, [{"name": "Graphen", "number": 80}])

    def test_a_plan_ticked_on_its_day(self):
        self.pages.add_todo("Koffer packen am 3.11.")
        check = next(key for key in self.service.status()["checks"] if key.startswith("vorhaben-"))
        at = self.now + 3600
        self.days_later(1)
        self.assertEqual(self.send(f"/tasks/{check}/done", at)["result"], "ok")
        self.assertNotIn(check, self.service.status()["checks"])
        self.assertIn(check, self.service.state["history"]["2026-11-03"]["times"])


class ClaudeTest(ReplayBase):
    config = {**CONFIG, "reading": {**CONFIG["reading"], "check_note": True}}

    def test_without_claude_the_phone_asks_again(self):
        def down(*args):
            raise OSError("weg")
        self.service.note_check = down
        self.assertEqual(self.read(self.now - 3600)["result"], "retry")
        self.now += 601
        self.assertEqual(self.send("/tasks/reading/finish", self.now - 60, NOTE)["result"], "ok")

    def test_notes_of_a_past_day_are_checked_too(self):
        asked = []
        self.service.note_check = lambda *args: (asked.append(args), (False, "Zu dünn"))[1]
        start = self.now
        self.days_later(1)
        self.assertEqual(self.read(start), {"result": "refused", "error": "Zu dünn"})
        self.assertEqual(len(asked), 1)


class PagesReplayTest(ReplayBase):
    def test_a_termin_made_and_deleted_on_the_phone(self):
        body = {"id": "00c0ffee", "title": "Zahnarzt", "date": "2026-11-20"}
        self.assertEqual(self.send("/termine", self.now - 60, body)["result"], "ok")
        self.assertEqual(self.pages.termine()["events"][0]["id"], "00c0ffee")
        self.assertEqual(self.send("/termine/00c0ffee/delete", self.now - 30)["result"], "ok")
        self.assertEqual(self.pages.termine()["events"], [])

    def test_entries_carry_the_day_they_were_made(self):
        self.send("/todos", self.now - 3 * 86400, {"text": "Koffer packen"})
        self.assertEqual(self.pages.todos()[0]["since"], "2026-10-31")
        self.assertEqual(self.pages.now(), NOON)


class ForecastTest(ReplayBase):
    def test_every_coming_day_starts_fresh_and_nothing_is_saved(self):
        self.read(self.now - 3600)
        self.service.status()
        before = json.dumps(self.service.state, sort_keys=True)
        with open(self.service.state_path, encoding="utf-8") as file:
            saved = file.read()
        days = self.service.forecast(days=5)
        self.assertEqual(list(days), [f"2026-11-0{n}" for n in range(4, 9)])
        tomorrow = days["2026-11-04"]
        self.assertFalse(tomorrow["unlocked"])
        self.assertEqual(tomorrow["day"], "2026-11-04")
        self.assertFalse(tomorrow["checks"]["reading"]["done"])
        self.assertEqual(tomorrow["checks"]["reading"]["progress"]["last"], [{"name": "Graphen", "number": 40}])
        self.assertNotIn("optional", {key for key, value in days["2026-11-07"]["checks"]["paper"].items() if value})
        self.assertEqual(json.dumps(self.service.state, sort_keys=True), before)
        with open(self.service.state_path, encoding="utf-8") as file:
            self.assertEqual(file.read(), saved)
        self.assertTrue(self.service.status()["checks"]["reading"]["done"])

    def test_the_real_config_has_a_forecast(self):
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as file:
            config = json.load(file)
        self.now = dt.datetime(2026, 12, 30, 12).timestamp()
        service = LockService(config, self.dir, clock=lambda: self.now, anki_check=lambda now, task: self.anki)
        days = service.forecast()
        self.assertEqual(len(days), 14)
        self.assertTrue(all(status["checks"] and status["plan"] for status in days.values()))


class PhoneRoutesTest(ReplayBase):
    PORT = 47694

    def setUp(self):
        super().setUp()
        self.now = dt.datetime.now().timestamp()
        self.serve("geheim")

    def serve(self, token):
        self.server = LockServer(self.service, os.path.join(ROOT, "extension"), port=self.PORT, token=token, pages=self.pages)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None, op_id=None, token="geheim"):
        request = urllib.request.Request(f"http://127.0.0.1:{self.PORT}{path}",
                                         data=None if body is None else json.dumps(body).encode())
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        if op_id:
            request.add_header("X-Plock-Op", op_id)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_files_days_and_sync_need_the_token(self):
        for path in ("/offline/files", "/offline/days"):
            self.assertEqual(self.request(path, token=None)[0], 403)
        self.assertEqual(self.request("/sync", {}, token=None)[0], 403)
        self.assertEqual(set(self.request("/offline/files")[1]["files"]), set(STATIC_FILES))
        days = self.request("/offline/days")[1]["days"]
        self.assertEqual(len(days), 14)
        self.assertTrue(all("rollover_hour" in day and "side" in day for day in days.values()))

    def test_a_request_whose_answer_got_lost_does_not_count_twice(self):
        body = {"title": "Zahnarzt", "date": "2027-11-20"}
        self.assertEqual(self.request("/termine", body, op_id="a" * 16)[0], 200)
        answer = self.request("/sync", {"id": "a" * 16, "at": self.now, "path": "/termine", "body": body})
        self.assertEqual(answer, (200, {"result": "ok"}))
        self.assertEqual(len(self.pages.termine()["events"]), 1)


if __name__ == "__main__":
    unittest.main()
