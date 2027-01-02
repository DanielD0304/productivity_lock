"""The AI news from the Pi: writing them there, handing them out and fetching them on the PC."""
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
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.news import News, NewsSource  # noqa: E402
from app.pages import Pages  # noqa: E402
from pi import news_job  # noqa: E402
from pi.news_server import make_server  # noqa: E402

TODAY = dt.date(2027, 1, 3)
TEXT = "# AI News – Test\n\n**TL;DR**\n- Erstens\n- Zweitens\n\n## Top\n" + "Ein Satz über Ähren. " * 100


class Folder(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.pi = News(os.path.join(self.dir, "pi"))
        self.pc = News(os.path.join(self.dir, "pc"))


class SourceTest(Folder):
    def setUp(self):
        super().setUp()
        self.server = make_server(self.pi.folder, port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.source = NewsSource(self.url, self.pc, today=lambda: TODAY)

    def test_fetches_what_is_missing_and_keeps_what_is_there(self):
        for day in ("2026-11-01", "2027-01-01", "2027-01-02", "2027-01-03"):
            self.pi.add(day, TEXT + day)
        self.pc.add("2027-01-02", "vom PC")
        self.assertEqual(self.source.fetch(), ["2027-01-03", "2027-01-01"])
        self.assertEqual(self.pc.read("2027-01-02"), "vom PC")
        self.assertEqual(self.pc.read("2027-01-01"), TEXT + "2027-01-01")
        self.assertNotIn("2026-11-01", self.pc.days())
        self.assertEqual(self.source.fetch(), [])

    def test_only_a_tailscale_address_goes_to_the_phone(self):
        self.pi.add("2027-01-03", TEXT)
        self.source.fetch()
        self.assertIsNone(self.source.phone_url)
        self.source.url = "http://100.101.102.103:47620/"
        self.assertEqual(self.source._phone_url(), "http://100.101.102.103:47620")

    def test_a_missing_or_broken_pi_changes_nothing(self):
        with self.assertLogs(level="WARNING"):
            self.assertFalse(self.source.try_fetch())  # No briefing yet: 404.
        for answer in ([], {"days": None, "day": "x"}, {"days": ["../../x", 5], "day": "x"}, {"days": ["2027-01-03"], "day": "2027-01-03"}):
            self.source._get = lambda query="", answer=answer: answer
            self.source.try_fetch()
        self.assertEqual(self.pc.days(), [])

    def test_the_server_only_reads_briefings(self):
        self.pi.add("2027-01-03", TEXT)
        for path in ("/", "/news/data?day=../x", "/news/data?day=2027-01-01", "/../../etc/passwd"):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(self.url + path)
            self.assertEqual(caught.exception.code, 404)
            caught.exception.close()
        with urllib.request.urlopen(self.url + "/news/data") as answer:
            news = json.load(answer)
        self.assertEqual((news["day"], news["points"], news["read"]), ("2027-01-03", ["Erstens", "Zweitens"], False))

    def test_the_phone_may_have_read_one_the_pc_has_not_fetched(self):
        now = lambda: dt.datetime(2027, 1, 3, 9)  # noqa: E731
        config = {"day_rollover_hour": 1, "pages": {"news_url": self.url}}
        pages = Pages(config, self.dir, os.path.join(self.dir, "data"), now=now)
        pages.mark_news_read("2027-01-03")
        with self.assertRaises(ValueError):
            pages.mark_news_read("2027-01-04")
        self.pi.add("2027-01-03", TEXT)
        pages.news_source.today = lambda: TODAY
        pages.news_source.fetch()
        self.assertTrue(pages.news_teaser()["read"])


class JobTest(Folder):
    def run_job(self, answer):
        prompt = os.path.join(self.dir, "auftrag.md")
        with open(prompt, "w", encoding="utf-8") as file:
            file.write("Schreib die {News}.")
        self.asked = []

        def ask(text, claude, model):
            self.asked.append(text)
            if isinstance(answer, Exception):
                raise answer
            return answer

        return news_job.main([self.pi.folder, "--prompt", prompt], today=lambda: TODAY, ask=ask)

    def test_writes_once_and_knows_the_last_briefings(self):
        for day in range(28, 32):
            self.pi.add(f"2026-12-{day}", f"Ausgabe {day}")
        self.assertEqual(self.run_job("Hier ist es:\n```markdown\n" + TEXT + "\n```"), 0)
        self.assertEqual(self.pi.read("2027-01-03"), TEXT.strip() + "\n")
        self.assertIn("Sonntag, 3. Januar 2027", self.asked[0])
        self.assertIn("Ausgabe 29", self.asked[0])
        self.assertNotIn("Ausgabe 28", self.asked[0])
        self.assertEqual(self.run_job(TEXT), 0)
        self.assertEqual(self.asked, [])

    def test_a_failed_run_leaves_the_day_open(self):
        for answer in (ValueError("Limit erreicht"), "You've hit your limit", "# AI News\n\n**TL;DR**\n- kurz\n\n## Top\n"):
            self.assertEqual(self.run_job(answer), 1)
        self.assertEqual(self.pi.days(), [])

    def test_claude_gets_the_web_tools_only(self):
        seen = {}

        def run(command, **options):
            seen.update(command=command, **options)
            return SimpleNamespace(returncode=0, stdout=json.dumps({"is_error": False, "result": "ok"}), stderr="")

        self.assertEqual(news_job.ask_claude("Auftrag", "claude", "sonnet", run=run), "ok")
        self.assertEqual(seen["command"][seen["command"].index("--tools") + 1], "WebSearch,WebFetch")
        self.assertEqual(seen["input"], "Auftrag")
        for code, out in ((1, json.dumps({"is_error": True, "result": "limit"})), (0, json.dumps({"is_error": True})), (1, "kaputt"), (0, "[]")):
            with self.assertRaises(ValueError):
                news_job.ask_claude("x", "claude", run=lambda *a, **k: SimpleNamespace(returncode=code, stdout=out, stderr=""))


if __name__ == "__main__":
    unittest.main()
