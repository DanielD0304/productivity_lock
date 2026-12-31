import datetime as dt
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import chats, todos  # noqa: E402
from app.pages import Pages  # noqa: E402
from scripts import mail_check  # noqa: E402

NOW = dt.datetime(2026, 12, 31, 8, 0)
TERMIN = {"date": "2027-01-06", "time": "14:00", "title": "Schlüssel abholen", "kind": "treffen"}
TODO = "Miete überweisen bis Mo 4.1."


class MailCheckTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = folder.name
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as file:
            self.pages = Pages(json.load(file), self.data, self.data)
        self.log = os.path.join(self.data, "wochenreview.jsonl")

    def apply(self, **found):
        return mail_check.apply(found, self.pages, self.data, 1, NOW)

    def events(self):
        return self.pages.termine()["events"]

    def test_adds_both_and_does_not_count_as_review(self):
        self.apply(seen=["a"], termine=[TERMIN], vorhaben=[TODO])
        self.assertEqual([event["title"] for event in self.events()], ["Schlüssel abholen"])
        self.assertEqual([todo["due"] for todo in todos.read(self.log, 1)], [dt.date(2027, 1, 4)])
        self.assertEqual(chats.read_sessions(self.log, 1), [])
        self.assertEqual(mail_check.read_state(self.data)["seen"], ["a"])

    def test_nothing_comes_back(self):
        self.apply(termine=[TERMIN], vorhaben=[TODO])
        self.pages.delete_termin(self.events()[0]["id"])
        todos.log(self.log, NOW, done=[TODO])
        self.apply(termine=[TERMIN], vorhaben=[TODO])
        self.assertEqual(self.events(), [])
        self.assertEqual(todos.open_ones(todos.read(self.log, 1)), [])

    def test_bad_entries_are_refused_and_the_rest_goes_in(self):
        lines = self.apply(termine=[{**TERMIN, "date": "2026-12-01"}, {**TERMIN, "kind": "quatsch"}, TERMIN], vorhaben=["x"])
        self.assertEqual(sum(line.startswith("Nicht eingetragen") for line in lines), 3)
        self.assertEqual(len(self.events()), 1)

    def test_search_reaches_back_to_the_last_run(self):
        days = lambda last: mail_check.search_days({"last_run": last}, NOW.date())  # noqa: E731
        self.assertEqual([days(None), days("2026-12-31"), days("2026-12-21"), days("2026-01-01")], [7, 2, 11, 30])


if __name__ == "__main__":
    unittest.main()
