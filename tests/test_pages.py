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

from app import chats  # noqa: E402
from app.pages import Pages  # noqa: E402
from app.server import LockServer  # noqa: E402
from app.service import LockService  # noqa: E402

PLAN = {
    "papers": {
        "a": {"short": "A", "title": "Paper A", "source": "X, 2020", "url": "https://example.org/a"},
        "b": {"short": "B", "title": "Paper B", "source": "Y, 2021", "url": "https://example.org/b"},
    },
    "paths": [{"id": "p", "title": "Pfad", "stages": {"1": "Alle"}, "lanes": [{"id": "l", "title": "L", "tint": "rose"}],
               "items": [{"id": "a", "stage": 1, "lane": "l", "why": "weil"},
                         {"id": "b", "stage": 1, "lane": "l", "why": "auch"}]}],
}
CONFIG = {"day_rollover_hour": 1, "pages": {"papers_file": "papers.json", "min_summary_chars": 10}}
SUMMARY = "Eine Kernaussage in eigenen Worten."


class Clock:
    def __init__(self, moment):
        self.moment = moment

    def __call__(self):
        return self.moment


class PagesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        with open(os.path.join(self.dir, "papers.json"), "w", encoding="utf-8") as file:
            json.dump(PLAN, file)
        self.clock = Clock(dt.datetime(2026, 12, 18, 12, 0))
        self.data = os.path.join(self.dir, "data")
        self.pages = Pages(CONFIG, self.dir, self.data, now=self.clock)

    def test_reading_a_paper_needs_a_summary(self):
        with self.assertRaises(ValueError):
            self.pages.read_paper("a", "zu kurz", "")
        result = self.pages.read_paper("a", SUMMARY, "")
        self.assertEqual(result["progress"]["a"]["read_on"], "2026-12-18")

    def test_unknown_paper_is_refused(self):
        with self.assertRaises(ValueError):
            self.pages.read_paper("zzz", SUMMARY, "")

    def test_read_after_midnight_counts_for_the_lock_day(self):
        self.clock.moment = dt.datetime(2026, 12, 19, 0, 30)
        self.assertEqual(self.pages.read_paper("a", SUMMARY, "")["progress"]["a"]["read_on"], "2026-12-18")

    def test_unread_takes_the_tick_back(self):
        self.pages.read_paper("a", SUMMARY, "")
        self.assertNotIn("a", self.pages.unread_paper("a")["progress"])

    def test_review_is_due_after_seven_days_and_moves_on(self):
        self.pages.read_paper("a", SUMMARY, "")
        with self.assertRaises(ValueError):
            self.pages.review_paper("a", SUMMARY * 3, "sitzt")
        self.clock.moment += dt.timedelta(days=7)
        self.assertEqual(self.pages.papers_due(), 1)
        result = self.pages.review_paper("a", SUMMARY * 3, "sitzt")
        self.assertEqual(result["review"]["next"]["a"], "2027-01-24")
        self.assertEqual(self.pages.papers_due(), 0)

    def test_forgotten_paper_starts_over(self):
        self.pages.read_paper("a", SUMMARY, "")
        self.clock.moment += dt.timedelta(days=7)
        result = self.pages.review_paper("a", SUMMARY * 3, "vergessen")
        self.assertEqual(result["review"]["next"]["a"], "2027-01-01")

    def test_termine_count_down_and_hide_the_past(self):
        self.pages.add_termin({"date": "2026-12-17", "title": "Gestern", "kind": "frist"})
        self.pages.add_termin({"date": "2026-12-25", "time": "9:00", "title": "Weihnachten", "kind": "treffen"})
        upcoming = self.pages.upcoming_termine()
        self.assertEqual([event["title"] for event in upcoming], ["Weihnachten"])
        self.assertEqual(upcoming[0]["days"], 7)
        self.assertEqual(upcoming[0]["time"], "09:00")

    def test_termin_needs_valid_fields(self):
        for body in ({"date": "x", "title": "Abgabe"}, {"date": "2026-12-20", "title": "A"},
                     {"date": "2026-12-20", "title": "Abgabe", "kind": "party"},
                     {"date": "2026-12-20", "end": "2026-12-19", "title": "Abgabe"},
                     {"date": "2026-12-20", "title": "Abgabe", "time": "morgens"}):
            with self.assertRaises(ValueError):
                self.pages.add_termin(body)

    def test_termin_can_be_deleted(self):
        event = self.pages.add_termin({"date": "2026-12-20", "title": "Abgabe"})["events"][0]
        self.assertEqual(self.pages.delete_termin(event["id"])["events"], [])
        with self.assertRaises(ValueError):
            self.pages.delete_termin(event["id"])

    def test_todos_share_the_wochenreview_log(self):
        os.makedirs(self.data)
        review = chats.log_entry(dt.datetime(2026, 12, 13, 18), "woche", "review", "KW 50", 1, ["Miete zahlen"])
        with open(os.path.join(self.data, "wochenreview.jsonl"), "w", encoding="utf-8") as file:
            file.write(json.dumps(review) + "\n")
        self.pages.add_todo("Formular abschicken")
        self.assertEqual([todo["text"] for todo in self.pages.todos()], ["Miete zahlen", "Formular abschicken"])
        self.pages.finish_todo("miete zahlen")
        self.assertEqual([todo["text"] for todo in self.pages.todos()], ["Formular abschicken"])
        with self.assertRaises(ValueError):
            self.pages.add_todo("formular abschicken")
        with self.assertRaises(ValueError):
            self.pages.finish_todo("Miete zahlen")

    def test_todos_never_count_as_a_review(self):
        self.pages.add_todo("Formular abschicken")
        self.pages.finish_todo("Formular abschicken")
        self.assertEqual(chats.read_sessions(os.path.join(self.data, "wochenreview.jsonl"), 1), [])

    def test_semicolon_cannot_split_a_plan(self):
        self.pages.add_todo("eins; zwei")
        self.assertEqual(self.pages.todos()[0]["text"], "eins, zwei")

    def test_news_teaser_takes_the_tldr(self):
        news = os.path.join(self.data, "news")
        os.makedirs(news)
        with open(os.path.join(news, "2026-12-18.md"), "w", encoding="utf-8") as file:
            file.write("# AI News\n\n**TL;DR**\n- Erstens [Link](https://x.org)\n- **Zweitens**\n\n## Top\nText\n")
        teaser = self.pages.news_teaser()
        self.assertEqual(teaser["points"], ["Erstens Link", "Zweitens"])
        self.assertTrue(teaser["today"])
        self.pages.mark_news_read("2026-12-18")
        self.assertTrue(self.pages.news()["read"])

    def test_side_survives_a_broken_file(self):
        os.makedirs(self.data)
        with open(os.path.join(self.data, "termine.json"), "w", encoding="utf-8") as file:
            file.write("{kaputt")
        side = self.pages.side()
        self.assertEqual(side["termine"], [])
        self.assertIsNone(side["news"])


class PagesServerTest(unittest.TestCase):
    PORT = 47698

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        with open(os.path.join(self.dir, "papers.json"), "w", encoding="utf-8") as file:
            json.dump(PLAN, file)
        ready = {"done": False, "detail": "offen", "error": None}
        config = {"day_rollover_hour": 4, "leetcode": {"username": "x"}, "joker": {"per_week": 1},
                  "anki": {"profile": "x", "decks": ["A"], "cards": 1, "minutes": 1, "min_answer_ms": 1},
                  "reading": {"minutes": 20, "min_note_chars": 20}, **CONFIG}
        service = LockService(config, self.dir, anki_check=lambda now, task: ready,
                              leetcode_check=lambda user, start: ready)
        self.server = LockServer(service, os.path.join(ROOT, "extension"), port=self.PORT,
                                 pages=Pages(config, self.dir, self.dir))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.PORT}{path}",
                                         data=json.dumps(body).encode() if body is not None else None)
        request.add_header("Host", "127.0.0.1:47615")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def test_status_carries_the_side_column(self):
        self.request("/termine", {"date": "2099-01-01", "title": "Weit weg"})
        self.request("/todos", {"text": "Etwas tun"})
        side = json.loads(self.request("/status")[1])["side"]
        self.assertEqual(side["termine"][0]["title"], "Weit weg")
        self.assertEqual(side["todos"][0]["text"], "Etwas tun")

    def test_pages_are_served(self):
        for path in ("/papers", "/termine", "/news", "/shell.js", "/side.css", "/tokens.css"):
            self.assertEqual(self.request(path)[0], 200, path)

    def test_paper_routes(self):
        code, body = self.request("/papers/a/read", {"summary": SUMMARY, "takeaway": ""})
        self.assertEqual(code, 200)
        self.assertIn("a", json.loads(body)["progress"])
        self.assertEqual(self.request("/papers/zzz/read", {"summary": SUMMARY})[0], 400)

    def test_sync_routes_need_a_sync(self):
        self.assertEqual(self.request("/termine/sync", {})[0], 400)
        self.assertEqual(self.request("/termine/vorschlaege/0123456789/dismiss", {})[0], 400)

    def test_sync_routes(self):
        from app.termin_sync import TerminSync
        pages = self.server.pages
        with open(os.path.join(self.dir, "quellen.json"), "w", encoding="utf-8") as file:
            json.dump({"calendars": [{"name": "Uni", "url": "https://example.org/x.ics"}]}, file)
        soon = (dt.date.today() + dt.timedelta(days=10)).strftime("%Y%m%d")
        feed = (f"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:a\r\nDTSTART;VALUE=DATE:{soon}\r\nSUMMARY:Synced\r\n"
                "END:VEVENT\r\nEND:VCALENDAR\r\n")
        pages.sync = TerminSync({"day_rollover_hour": 4, "termine_sync": {"sources_file": "quellen.json"}},
                                self.dir, self.dir, pages, fetch=lambda url: feed, mailbox=lambda account, since: [])
        code, body = self.request("/termine/sync", {})
        self.assertEqual(code, 200)
        result = json.loads(body)
        self.assertEqual(result["events"][0]["title"], "Synced")
        self.assertEqual(result["sync"]["sources"][0]["name"], "Uni")
        self.assertEqual(self.request("/termine/vorschlaege/0123456789/accept", {})[0], 400)

    def test_missing_news_is_a_404(self):
        self.assertEqual(self.request("/news/data")[0], 404)
        self.assertEqual(self.request("/news/data?day=gestern")[0], 404)


if __name__ == "__main__":
    unittest.main()
