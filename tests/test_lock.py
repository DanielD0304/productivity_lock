import base64
import datetime as dt
import hashlib
import http.client
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import chats, checks, history, phone, tray
from app.enforcer import Enforcer, kill_process, run_loop, running_processes
from app import server as server_module
from app.server import LockServer
from app import service as service_module
from app.service import LockService, build_tasks, validate_config

ANKI = {
    "profile": "x",
    "decks": ["Sprachen", "Spanisch"],
    "cards": 200,
    "minutes": 30,
    "min_answer_ms": 1000,
}
CONFIG = {
    "day_rollover_hour": 4,
    "anki": ANKI,
    "leetcode": {"username": "someone"},
    "reading": {"minutes": 20, "min_note_chars": 20},
    "joker": {"per_week": 1},
}
NOW = dt.datetime(2026, 10, 31, 12, 0)
CREATED = dt.datetime(2026, 10, 1, 4, 0)
DECKS = {1: "Sprachen\x1fRussisch", 2: "Spanisch", 3: "Archiv\x1fAlt", 4: "Sprachenzentrum"}
SCHEMA = """
create table col (crt integer);
create table decks (id integer, name text);
create table cards (id integer, did integer, odid integer, queue integer, due integer, odue integer);
create table revlog (id integer, cid integer, ease integer, time integer);
"""


class AnkiFixture:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(SCHEMA)
        self.db.execute("insert into col values (?)", (int(CREATED.timestamp()),))
        self.db.executemany("insert into decks values (?, ?)", DECKS.items())
        self.next_card = 1
        self.next_log = int(NOW.timestamp() * 1000) - 3_000_000

    def card(self, deck=1, odid=0):
        card = self.next_card
        self.next_card += 1
        self.db.execute("insert into cards values (?, ?, ?, 2, 0, 0)", (card, deck, odid))
        return card

    def log(self, card, when=None, ease=3, taken_ms=5000):
        self.next_log += 1
        entry = int(when.timestamp() * 1000) if when else self.next_log
        self.db.execute("insert into revlog values (?, ?, ?, ?)", (entry, card, ease, taken_ms))

    def answered_today(self, count, deck=1, taken_ms=1000):
        for _ in range(count):
            self.log(self.card(deck), taken_ms=taken_ms)

    def evaluate(self):
        return checks.evaluate_anki(self.db, ANKI, NOW, 4)


class AnkiRuleTest(unittest.TestCase):
    def test_nothing_learned_is_open(self):
        result = AnkiFixture().evaluate()
        self.assertFalse(result["done"])
        self.assertEqual(result["detail"], "0/200 Karten oder 0/30 Min")

    def test_200_cards_are_enough(self):
        fixture = AnkiFixture()
        fixture.answered_today(199)
        self.assertFalse(fixture.evaluate()["done"])
        fixture.answered_today(1)
        self.assertTrue(fixture.evaluate()["done"])

    def test_30_minutes_are_enough(self):
        fixture = AnkiFixture()
        fixture.answered_today(29, taken_ms=60000)
        self.assertFalse(fixture.evaluate()["done"])
        fixture.answered_today(1, taken_ms=60000)
        self.assertTrue(fixture.evaluate()["done"])

    def test_other_decks_do_not_count(self):
        fixture = AnkiFixture()
        fixture.answered_today(200, deck=3)
        fixture.answered_today(200, deck=4)
        self.assertFalse(fixture.evaluate()["done"])
        fixture.answered_today(200, deck=2)
        self.assertTrue(fixture.evaluate()["done"])

    def test_flicked_answers_do_not_count_as_cards(self):
        fixture = AnkiFixture()
        fixture.answered_today(300, taken_ms=999)
        self.assertIn("0/200 Karten", fixture.evaluate()["detail"])

    def test_every_answer_of_a_card_counts(self):
        fixture = AnkiFixture()
        card = fixture.card()
        for _ in range(3):
            fixture.log(card)
        self.assertIn("3/200 Karten", fixture.evaluate()["detail"])

    def test_reviews_before_rollover_belong_to_yesterday(self):
        fixture = AnkiFixture()
        fixture.log(fixture.card(), when=dt.datetime(2026, 10, 31, 3, 59))
        fixture.log(fixture.card(), when=dt.datetime(2026, 10, 31, 4, 1))
        self.assertIn("1/200 Karten", fixture.evaluate()["detail"])

    def test_filtered_deck_cards_count_for_their_home_deck(self):
        fixture = AnkiFixture()
        fixture.log(fixture.card(deck=3, odid=1))
        self.assertIn("1/200 Karten", fixture.evaluate()["detail"])

    def test_manual_reschedules_are_ignored(self):
        fixture = AnkiFixture()
        fixture.log(fixture.card(), ease=0)
        self.assertIn("0/200 Karten", fixture.evaluate()["detail"])

    def test_copy_of_exclusively_locked_wal_database_is_readable(self):
        # Same pragmas Anki uses while a collection is open.
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "collection.anki2")
        db = sqlite3.connect(path)
        try:
            db.execute("pragma locking_mode = exclusive")
            db.execute("pragma journal_mode = wal")
            db.executescript(SCHEMA)
            db.execute("insert into col values (?)", (int(CREATED.timestamp()),))
            db.execute("insert into decks values (1, 'Sprachen')")
            db.execute("insert into cards values (1, 1, 0, 2, 999, 0)")
            db.execute("insert into revlog values (?, 1, 3, 5000)", (int(NOW.timestamp() * 1000),))
            db.commit()
            with self.assertRaises(sqlite3.OperationalError):
                other = sqlite3.connect(path, timeout=0)
                try:
                    other.execute("select crt from col").fetchone()
                finally:
                    other.close()
            result = checks.check_anki(path, ANKI, NOW, 4)
            self.assertIn("1/200 Karten", result["detail"])
        finally:
            db.close()
            shutil.rmtree(tmp, ignore_errors=True)


class LeetCodeTest(unittest.TestCase):
    start = dt.datetime(2026, 10, 31, 4, 0)

    def payload(self, *moments):
        submissions = [{"title": f"A{i}", "timestamp": str(int(m.timestamp()))} for i, m in enumerate(moments)]
        return {"data": {"recentAcSubmissionList": submissions}}

    def test_solution_today_counts(self):
        result = checks.parse_leetcode(self.payload(dt.datetime(2026, 10, 31, 4, 0)), self.start)
        self.assertTrue(result["done"])

    def test_solution_before_rollover_does_not_count(self):
        result = checks.parse_leetcode(self.payload(dt.datetime(2026, 10, 31, 3, 59)), self.start)
        self.assertFalse(result["done"])

    def test_weekly_goal_frees_early_days(self):
        # 2026-10-31 is a Saturday: two days are left, so with nothing solved one more day is still free.
        result = checks.parse_leetcode(self.payload(), self.start, per_week=1)
        self.assertFalse(result["done"])
        self.assertTrue(result["optional"])
        self.assertIn("Heute frei", result["detail"])

    def test_weekly_goal_is_due_when_days_run_out(self):
        result = checks.parse_leetcode(self.payload(), self.start, per_week=2)
        self.assertFalse(result["done"])

    def test_weekly_goal_counts_distinct_days_since_monday(self):
        solved = [dt.datetime(2026, 10, 27, 12), dt.datetime(2026, 10, 27, 18), dt.datetime(2026, 10, 29, 9)]
        result = checks.parse_leetcode(self.payload(*solved), self.start, per_week=2)
        self.assertEqual(result["detail"], "Wochenziel geschafft (2/2 diese Woche)")

    def test_weekly_goal_ignores_last_week(self):
        # Monday 3:59 still belongs to the week before.
        solved = [dt.datetime(2026, 10, 26, 3, 59), dt.datetime(2026, 10, 24, 12)]
        result = checks.parse_leetcode(self.payload(*solved), self.start, per_week=2)
        self.assertFalse(result["done"])

    def test_unknown_user_is_an_error(self):
        with self.assertRaises(ValueError):
            checks.parse_leetcode({"data": {"recentAcSubmissionList": None}}, self.start)


class Clock:
    def __init__(self, moment=NOW):
        self.value = moment.timestamp()

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


class ServiceBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.clock = Clock()
        self.anki = {"done": False, "detail": "offen", "error": None}
        self.leetcode = {"done": False, "detail": "offen", "error": None}
        self.leetcode_calls = 0
        self.service = self.make_service()

    def make_service(self):
        return LockService(CONFIG, self.dir, clock=self.clock,
                           anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)

    def fake_leetcode(self, username, start):
        self.leetcode_calls += 1
        if isinstance(self.leetcode, Exception):
            raise self.leetcode
        return self.leetcode

    def read_fully(self):
        self.service.start_task("reading")
        self.clock.advance(20 * 60)
        self.service.finish_task("reading", "Kapitel drei über Graphen gelesen.")


class ServiceTest(ServiceBase):
    def test_all_three_unlock(self):
        self.assertFalse(self.service.status()["unlocked"])
        self.anki = {"done": True, "detail": "ok", "error": None}
        self.assertFalse(self.service.status()["unlocked"])
        self.leetcode = {"done": True, "detail": "ok", "error": None}
        self.service.status(refresh=True)
        self.clock.advance(10)
        self.assertFalse(self.service.status(refresh=True)["unlocked"])
        self.read_fully()
        self.assertTrue(self.service.status()["unlocked"])

    def test_timer_must_run_out(self):
        with self.assertRaisesRegex(ValueError, "Timer"):
            self.service.finish_task("reading","Ein viel zu früher langer Satz zum Buch.")
        self.service.start_task("reading")
        self.clock.advance(19 * 60)
        with self.assertRaisesRegex(ValueError, "Timer"):
            self.service.finish_task("reading","Ein viel zu früher langer Satz zum Buch.")

    def test_restart_does_not_reset_timer(self):
        self.service.start_task("reading")
        self.clock.advance(600)
        self.assertEqual(self.service.start_task("reading")["remaining_seconds"], 600)

    def test_timer_survives_restart_of_service(self):
        self.service.start_task("reading")
        self.clock.advance(600)
        self.assertEqual(self.make_service().status()["checks"]["reading"]["remaining_seconds"], 600)

    def test_pause_stops_the_timer_until_resumed(self):
        self.service.start_task("reading")
        self.clock.advance(300)
        self.assertEqual(self.service.pause_task("reading")["state"], "paused")
        self.clock.advance(3600)
        check = self.make_service().status()["checks"]["reading"]
        self.assertEqual((check["state"], check["remaining_seconds"]), ("paused", 900))
        self.assertEqual(self.service.resume_task("reading")["remaining_seconds"], 900)
        self.service.pause_task("reading")
        self.clock.advance(60)
        self.service.resume_task("reading")
        self.clock.advance(899)
        self.assertEqual(self.service.status()["checks"]["reading"]["remaining_seconds"], 1)
        self.clock.advance(1)
        self.assertEqual(self.service.status()["checks"]["reading"]["state"], "note")

    def test_pause_only_while_running(self):
        with self.assertRaisesRegex(ValueError, "läuft"):
            self.service.pause_task("reading")
        with self.assertRaisesRegex(ValueError, "pausiert"):
            self.service.resume_task("reading")

    def test_note_must_be_real(self):
        self.service.start_task("reading")
        self.clock.advance(20 * 60)
        with self.assertRaisesRegex(ValueError, "20 Zeichen"):
            self.service.finish_task("reading","   kurz      ")
        self.assertFalse(self.service.status()["checks"]["reading"]["done"])

    def test_note_is_logged(self):
        self.read_fully()
        with open(os.path.join(self.dir, "notes_log.jsonl"), encoding="utf-8") as file:
            self.assertEqual(json.loads(file.readline())["note"], "Kapitel drei über Graphen gelesen.")

    def test_done_stays_done_when_anki_later_fails(self):
        self.anki = {"done": True, "detail": "10/10", "error": None}
        self.service.status()
        self.anki = {"done": False, "detail": "x", "error": None}
        self.assertTrue(self.service.status()["checks"]["anki"]["done"])

    def test_new_day_locks_again_at_rollover(self):
        self.anki = self.leetcode = {"done": True, "detail": "ok", "error": None}
        self.service.status()
        self.read_fully()
        self.assertTrue(self.service.status()["unlocked"])
        self.clock.value = dt.datetime(2026, 11, 1, 3, 59).timestamp()
        self.assertTrue(self.service.status()["unlocked"])
        self.anki = self.leetcode = {"done": False, "detail": "offen", "error": None}
        self.clock.value = dt.datetime(2026, 11, 1, 4, 0).timestamp()
        status = self.service.status()
        self.assertFalse(status["unlocked"])
        self.assertEqual(status["checks"]["reading"]["state"], "idle")

    def test_anki_failure_keeps_lock(self):
        def fail(now, task):
            raise OSError("kaputt")
        self.service.anki_check = fail
        status = self.service.status()
        self.assertFalse(status["unlocked"])
        self.assertEqual(status["checks"]["anki"]["error"], "kaputt")

    def test_leetcode_failure_keeps_lock(self):
        self.leetcode = OSError("offline")
        status = self.service.status()
        self.assertFalse(status["unlocked"])
        self.assertEqual(status["checks"]["leetcode"]["error"], "offline")

    def test_leetcode_is_cached(self):
        self.service.status()
        self.service.status()
        self.clock.advance(60)
        self.service.status()
        self.assertEqual(self.leetcode_calls, 1)
        self.service.status(refresh=True)
        self.assertEqual(self.leetcode_calls, 2)
        self.clock.advance(1)
        self.service.status(refresh=True)
        self.assertEqual(self.leetcode_calls, 2)

    def test_enforcer_status_uses_no_network(self):
        self.service.status(network=False)
        self.assertEqual(self.leetcode_calls, 0)


class HistoryRulesTest(unittest.TestCase):
    TODAY = "2026-10-31"  # a Saturday

    @staticmethod
    def days(**results):
        return {f"2026-10-{key[1:]}": {"result": value} for key, value in results.items()}

    def summary(self, **results):
        return history.summarize(self.days(**results), self.TODAY)

    def test_empty(self):
        self.assertEqual(history.summarize({}, self.TODAY)["streak"], 0)
        self.assertEqual(history.summarize({}, self.TODAY)["best"], 0)

    def test_open_today_does_not_break_streak(self):
        self.assertEqual(self.summary(d29="done", d30="done")["streak"], 2)

    def test_finished_today_counts(self):
        self.assertEqual(self.summary(d30="done", d31="done")["streak"], 2)

    def test_missing_day_breaks_streak(self):
        self.assertEqual(self.summary(d28="done", d30="done")["streak"], 1)

    def test_partial_day_breaks_streak(self):
        self.assertEqual(self.summary(d28="done", d29="partial", d30="done")["streak"], 1)

    def test_joker_bridges_but_does_not_count(self):
        self.assertEqual(self.summary(d28="done", d29="joker", d30="done")["streak"], 2)
        self.assertEqual(self.summary(d30="done", d31="joker")["streak"], 1)

    def test_best_survives_a_broken_streak(self):
        summary = self.summary(d20="done", d21="done", d22="joker", d23="done", d29="done")
        self.assertEqual(summary["best"], 3)
        self.assertEqual(summary["streak"], 0)

    def test_week_counts_only_this_week_and_since_tracking_began(self):
        week = self.summary(d25="done", d28="done", d29="joker", d31="done")["week"]
        self.assertEqual(week, {"done": 2, "joker": 1, "away": 0, "missed": 3})

    def test_days_before_tracking_are_not_missed(self):
        self.assertEqual(self.summary(d31="partial")["week"], {"done": 0, "joker": 0, "away": 0, "missed": 0})


class HistoryRecordingTest(ServiceBase):
    def test_untouched_day_has_no_entry(self):
        self.assertEqual(self.service.status()["history"]["days"], {})

    def test_progress_then_completion(self):
        self.anki = {"done": True, "detail": "ok", "error": None}
        self.assertEqual(self.service.status()["history"]["days"], {"2026-10-31": "partial"})
        self.leetcode = {"done": True, "detail": "ok", "error": None}
        self.service.status()
        self.read_fully()
        self.assertEqual(self.service.status()["history"]["days"], {"2026-10-31": "done"})

    def test_history_survives_new_day_and_restart(self):
        self.anki = self.leetcode = {"done": True, "detail": "ok", "error": None}
        self.service.status()
        self.read_fully()
        self.service.status()
        self.clock.value = dt.datetime(2026, 11, 1, 12, 0).timestamp()
        status = self.make_service().status()
        self.assertEqual(status["history"]["days"]["2026-10-31"], "done")
        self.assertEqual(status["history"]["streak"], 1)


class CustomTaskTest(ServiceBase):
    def setUp(self):
        super().setUp()
        self.config = {**CONFIG, "custom_tasks": [
            {"id": "sport", "title": "Sport", "type": "check"},
            {"id": "studium", "title": "Studium", "type": "timer", "minutes": 45, "min_note_chars": 10},
        ]}
        self.service = LockService(self.config, self.dir, clock=self.clock,
                                   anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)
        self.anki = self.leetcode = {"done": True, "detail": "ok", "error": None}
        self.service.status()

    def test_custom_tasks_block_until_finished(self):
        self.read_fully()
        status = self.service.status()
        self.assertEqual(list(status["checks"]), ["anki", "leetcode", "reading", "sport", "studium"])
        self.assertFalse(status["unlocked"])
        self.service.finish_task("sport", "5 km gelaufen")
        self.service.start_task("studium")
        self.clock.advance(45 * 60)
        self.service.finish_task("studium", "Serie 3 gerechnet")
        self.assertTrue(self.service.status()["unlocked"])

    def test_check_needs_no_timer(self):
        self.assertEqual(self.service.status()["checks"]["sport"]["state"], "note")

    def test_timer_shows_its_link(self):
        tasks = build_tasks({**CONFIG, "custom_tasks": [
            {"id": "paper", "title": "Paper", "type": "timer", "minutes": 30,
             "link": "https://example.org/roadmap", "link_text": "Roadmap öffnen"}]})
        paper = next(task for task in tasks if task["id"] == "paper")
        self.assertEqual((paper["link"], paper["link_text"]), ("https://example.org/roadmap", "Roadmap öffnen"))

    def test_timer_uses_its_own_minutes(self):
        self.service.start_task("studium")
        self.assertEqual(self.service.status()["checks"]["studium"]["remaining_seconds"], 45 * 60)

    def test_unknown_or_non_timer_task_is_refused(self):
        for task_id in ("nix", "anki"):
            with self.assertRaisesRegex(ValueError, "Unbekannte"):
                self.service.start_task(task_id)

    def test_invalid_definitions_are_refused(self):
        bad_lists = [
            [{"id": "anki", "title": "x", "type": "check"}],
            [{"id": "Mit Leerzeichen", "title": "x", "type": "check"}],
            [{"id": "x", "title": "x", "type": "gibtsnicht"}],
        ]
        for tasks in bad_lists:
            with self.assertRaises(ValueError):
                build_tasks({**CONFIG, "custom_tasks": tasks})

    def test_github_task_uses_its_own_check(self):
        config = {**CONFIG, "custom_tasks": [{"id": "code", "title": "Code", "type": "github", "username": "me"}]}
        service = LockService(config, self.dir, clock=self.clock,
                              anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)
        pushed = {"done": True, "detail": "Push in me/x", "error": None}
        with mock.patch("app.checks.check_github", return_value=pushed) as check:
            status = service.status()
        check.assert_called_once()
        self.assertEqual(check.call_args[0][0], "me")
        self.assertTrue(status["checks"]["code"]["done"])

    def test_failed_github_check_is_retried_after_30_seconds(self):
        config = {**CONFIG, "custom_tasks": [{"id": "code", "title": "Code", "type": "github", "username": "me"}]}
        service = LockService(config, self.dir, clock=self.clock,
                              anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)
        pushed = {"done": True, "detail": "Push in me/x", "error": None}
        with mock.patch("app.checks.check_github", side_effect=OSError("getaddrinfo failed")):
            self.assertEqual(service.status()["checks"]["code"]["error"], "getaddrinfo failed")
        with mock.patch("app.checks.check_github", return_value=pushed) as check:
            self.clock.advance(20)
            service.status()
            check.assert_not_called()
            self.clock.advance(11)
            self.assertTrue(service.status()["checks"]["code"]["done"])
        check.assert_called_once()


class WeekdayChatTest(unittest.TestCase):
    SETTINGS = {"weekday": "so", "min_score": 0}

    def status(self, today, *done):
        sessions = [{"day": day, "mode": "review", "score": 1.0} for day in done]
        return chats.status(sessions, today, self.SETTINGS, "Wochenreview")

    def test_due_on_sunday_and_hidden_before(self):
        self.assertFalse(self.status(dt.date(2026, 12, 20))["done"])  # Sunday
        self.assertTrue(self.status(dt.date(2026, 12, 19), dt.date(2026, 12, 13))["hidden"])  # Saturday

    def test_missed_sunday_stays_due(self):
        result = self.status(dt.date(2026, 12, 22), dt.date(2026, 12, 13))
        self.assertFalse(result["done"])
        self.assertFalse(result.get("optional"))
        self.assertIn("20. 12.", result["detail"])

    def test_made_up_later_counts_for_that_week(self):
        self.assertTrue(self.status(dt.date(2026, 12, 22), dt.date(2026, 12, 22))["done"])
        self.assertTrue(self.status(dt.date(2026, 12, 23), dt.date(2026, 12, 22))["hidden"])

    def test_hidden_review_leaves_the_list(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        config = {**CONFIG, "wochenreview": {**self.SETTINGS}}
        service = LockService(config, directory, clock=lambda: dt.datetime(2026, 12, 19, 12).timestamp())
        with open(service.chat_paths["wochenreview"], "w", encoding="utf-8") as file:
            file.write(json.dumps(chats.log_entry(dt.datetime(2026, 12, 13, 18), "woche", "review", "KW", 1.0)) + "\n")
        self.assertNotIn("wochenreview", service.status(network=False)["checks"])


class LernchatTest(ServiceBase):
    CHAT = {"per_week": 3, "min_score": 0.7}

    def setUp(self):
        super().setUp()
        self.config = {**CONFIG, "lernchat": self.CHAT}
        self.anki = self.leetcode = {"done": True, "detail": "ok", "error": None}
        self.restart()
        self.read_fully()

    def restart(self):
        self.service = LockService(self.config, self.dir, clock=self.clock,
                                   anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)

    def chat(self, day, mode="quiz", score=0.8, hour=20):
        moment = dt.datetime(2026, 10, day, hour)
        entry = chats.log_entry(moment, "Mathe", mode, "Thema", score)
        with open(self.service.chat_paths["lernchat"], "a", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")

    def status(self):
        return self.service.status(network=False)["checks"]["lernchat"]

    def set_day(self, day):
        self.clock.value = dt.datetime(2026, 10, day, 12).timestamp()

    def test_early_in_the_week_the_chat_is_free(self):
        self.set_day(26)  # Monday
        self.assertFalse(self.status()["done"])
        self.assertTrue(self.status()["optional"])
        self.assertIn("frei", self.status()["detail"])
        self.assertNotIn("Lernchat", tray.open_tasks(self.service.status(network=False)))

    def test_free_chat_does_not_block(self):
        self.set_day(26)
        self.read_fully()
        status = self.service.status()
        self.assertTrue(status["unlocked"])
        self.assertEqual(status["history"]["week"]["done"], 1)

    def test_free_chat_has_no_joker(self):
        self.set_day(26)
        with self.assertRaisesRegex(ValueError, "frei"):
            self.service.use_joker("lernchat", "Ich habe heute keine Zeit dafür")

    def test_saturday_without_chats_blocks(self):
        self.set_day(31)
        self.assertFalse(self.status()["done"])
        self.assertFalse(self.service.status(network=False)["unlocked"])

    def test_passed_chat_today_unlocks(self):
        self.set_day(31)
        self.chat(31, "feynman")
        self.assertTrue(self.status()["done"])

    def test_low_score_does_not_count(self):
        self.set_day(31)
        self.chat(31, score=0.5)
        self.assertFalse(self.status()["done"])

    def test_two_chats_on_one_day_count_once(self):
        self.chat(26)
        self.chat(26)
        progress = chats.week_progress(
            chats.read_sessions(self.service.chat_paths["lernchat"], 4), dt.date(2026, 10, 27), self.CHAT)
        self.assertEqual(progress["total"], 1)

    def test_goal_reached_frees_the_rest_of_the_week(self):
        self.chat(26)
        self.chat(27)
        self.chat(28, "feynman")
        self.set_day(31)
        self.assertFalse(self.status()["done"])
        self.assertTrue(self.status()["optional"])
        self.assertIn("Wochenziel", self.status()["detail"])
        self.chat(31)  # more than the goal still counts
        self.assertTrue(self.status()["done"])
        self.assertIn("4/3", self.status()["detail"])

    def test_new_week_starts_at_zero(self):
        for day in (19, 20, 21):
            self.chat(day, "feynman")
        self.set_day(31)
        self.assertFalse(self.status()["done"])

    def test_chat_before_rollover_belongs_to_yesterday(self):
        self.chat(31, hour=2)
        progress = chats.week_progress(
            chats.read_sessions(self.service.chat_paths["lernchat"], 4), dt.date(2026, 10, 31), self.CHAT)
        self.assertFalse(progress["today"])

    def test_broken_lines_are_skipped(self):
        with open(self.service.chat_paths["lernchat"], "w", encoding="utf-8") as file:
            file.write('kaputt\n{"at": "heute"}\n')
        self.set_day(31)
        self.assertFalse(self.status()["done"])

    def test_done_stays_done_when_log_disappears(self):
        self.set_day(31)
        self.chat(31)
        self.assertTrue(self.status()["done"])
        os.remove(self.service.chat_paths["lernchat"])
        self.assertTrue(self.status()["done"])

    def test_failed_chat_today_must_be_repeated(self):
        self.set_day(27)  # a free day
        self.assertTrue(self.status()["optional"])
        self.chat(27, score=0.4)
        self.assertFalse(self.status()["done"])
        self.assertIn("nochmal", self.status()["detail"])
        self.assertFalse(self.service.status(network=False)["unlocked"])
        self.chat(27, score=0.9)
        self.assertTrue(self.status()["done"])

    def test_free_day_is_not_remembered_as_done(self):
        self.set_day(27)
        self.assertTrue(self.status()["optional"])
        self.assertNotIn("lernchat", self.service.state["done"])

    def test_weak_points_stay_open_until_fixed(self):
        def entry(day, weak=(), fixed=()):
            return chats.log_entry(dt.datetime(2026, 10, day, 20), "SML", "quiz", "Rejection", 0.5, weak, fixed)
        entries = [entry(26, weak=["Envelope", "Akzeptanzrate"]), entry(27, fixed=["envelope"]),
                   entry(28, weak=["Importance Weights"])]
        for item in entries:
            item["at"] = dt.datetime.fromisoformat(item["at"])
        points = [p["point"] for p in chats.open_weak_points(entries)]
        self.assertEqual(points, ["Akzeptanzrate", "Importance Weights"])

    def test_weak_points_are_read_from_the_log(self):
        with open(self.service.chat_paths["lernchat"], "w", encoding="utf-8") as file:
            file.write(json.dumps(chats.log_entry(NOW, "SML", "quiz", "MCMC", 0.5, ["Burn-in"])) + "\n")
        points = chats.open_weak_points(chats.read_entries(self.service.chat_paths["lernchat"]))
        self.assertEqual([p["point"] for p in points], ["Burn-in"])

    def test_invalid_entries_are_refused(self):
        with self.assertRaises(ValueError):
            chats.log_entry(NOW, "Mathe", "raten", "x", 0.5, modes=chats.CHATS["lernchat"]["modes"])
        with self.assertRaises(ValueError):
            chats.log_entry(NOW, "Mathe", "quiz", "x", 1.5)

    def test_task_is_absent_without_config(self):
        self.assertNotIn("lernchat", [task["id"] for task in build_tasks(CONFIG)])


class SprachchatTest(ServiceBase):
    CONFIG = {**CONFIG,
              "lernchat": {"per_week": 5, "min_score": 0.7},
              "sprachchat": {"per_week": 5, "min_score": 0.7, "languages": {"en": "Englisch", "es": "Spanisch"}}}

    def setUp(self):
        super().setUp()
        self.service = LockService(self.CONFIG, self.dir, clock=self.clock,
                                   anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)

    def log(self, language, mode, day=26, score=0.8, **extra):
        entry = chats.log_entry(dt.datetime(2026, 10, day, 20), language, mode, "Thema", score, **extra,
                                modes=chats.CHATS["sprachchat"]["modes"])
        with open(self.service.chat_paths["sprachchat"], "a", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")

    def test_both_chats_are_separate_tasks(self):
        checks_ = self.service.status(network=False)["checks"]
        self.assertEqual(checks_["lernchat"]["action_path"], "/chats/lernchat/start")
        self.assertEqual(checks_["sprachchat"]["action_path"], "/chats/sprachchat/start")
        self.assertEqual(checks_["sprachchat"]["title"], "Sprachchat")

    def test_chats_do_not_count_for_each_other(self):
        self.clock.value = dt.datetime(2026, 10, 31, 12).timestamp()
        self.log("es", "lernen", day=31)
        checks_ = self.service.status(network=False)["checks"]
        self.assertTrue(checks_["sprachchat"]["done"])
        self.assertFalse(checks_["lernchat"]["done"])

    def test_unknown_mode_is_refused(self):
        with self.assertRaises(ValueError):
            chats.log_entry(NOW, "es", "quiz", "x", 0.5, modes=chats.CHATS["sprachchat"]["modes"])

    def test_level_is_the_latest_one_named(self):
        self.log("es", "evaluation", day=26, level="A2")
        self.log("es", "lernen", day=27)
        self.log("en", "evaluation", day=27, level="B2")
        self.log("es", "lernen", day=28, level="B1")
        entries = chats.read_entries(self.service.chat_paths["sprachchat"])
        self.assertEqual(chats.latest_levels(entries), {"es": "B1", "en": "B2"})

    def test_weak_points_are_kept_per_language(self):
        self.log("es", "lernen", day=26, weak=["ser/estar"])
        self.log("en", "lernen", day=27, weak=["present perfect"])
        self.log("es", "lernen", day=28, fixed=["Ser/Estar"])
        entries = chats.read_entries(self.service.chat_paths["sprachchat"])
        self.assertEqual([p["point"] for p in chats.open_weak_points(entries, "en")], ["present perfect"])
        self.assertEqual(chats.open_weak_points(entries, "es"), [])

    def test_failed_language_chat_must_be_repeated(self):
        self.clock.value = dt.datetime(2026, 10, 27, 12).timestamp()
        self.log("es", "lernen", day=27, score=0.3)
        item = self.service.status(network=False)["checks"]["sprachchat"]
        self.assertFalse(item["done"])
        self.assertIn("Sprachchat", item["detail"])


class ConceptProgressTest(unittest.TestCase):
    TODAY = dt.date(2026, 12, 20)

    @staticmethod
    def entry(day, concepts, mode="quiz", weak=()):
        entry = chats.log_entry(dt.datetime(2026, 12, day, 12), "Sampling", mode, "Test", 0.8, weak,
                                concepts=chats.parse_concepts(concepts))
        entry["at"] = dt.datetime.fromisoformat(entry["at"])
        return entry

    def progress(self, *entries):
        return {c["key"]: c for c in chats.concept_progress(list(entries), self.TODAY)}

    def test_parse_concepts(self):
        self.assertEqual(chats.parse_concepts("K07 Box-Muller=1; K08 CVT = 0.5 ;"),
                         {"K07 Box-Muller": 1.0, "K08 CVT": 0.5})
        for bad in ("K07 Box-Muller", "K07=hoch", "K07=1.5", "=1"):
            with self.assertRaises(ValueError):
                chats.parse_concepts(bad)

    def test_states_follow_successive_relearning(self):
        concepts = self.progress(self.entry(10, "K01 Sample-Typen=1;K02 CVT=0.4;K03 MC-Pi=0.9"),
                                 self.entry(15, "K01 Sample-Typen=0.9;K03 Monte-Carlo-Pi=0.5"))
        self.assertEqual({key: c["state"] for key, c in concepts.items()},
                         {"K01": "sitzt", "K02": "wackelt", "K03": "wackelt"})
        self.assertEqual(concepts["K03"]["name"], "K03 Monte-Carlo-Pi")
        self.assertEqual(concepts["K01"]["due"], dt.date(2026, 12, 29))
        self.assertTrue(concepts["K02"]["due_now"])

    def test_right_on_one_day_is_due_after_three_days(self):
        concept = self.progress(self.entry(18, "K04 Box-Muller=1"))["K04"]
        self.assertEqual((concept["state"], concept["due"], concept["due_now"]),
                         ("einmal", dt.date(2026, 12, 21), False))

    def test_most_urgent_first(self):
        keys = [c["key"] for c in chats.concept_progress(
            [self.entry(18, "K04 Box-Muller=1;K02 CVT=0.3")], self.TODAY)]
        self.assertEqual(keys, ["K02", "K04"])

    def test_simulation_status_counts_wobbly_concepts_and_weak_points(self):
        entries = [self.entry(10, "K01 A=1;K02 B=0.4", weak=["x", "y"]), self.entry(11, "K01 A=1", "simulation"),
                   self.entry(12, "K02 B=0.9")]
        status = chats.simulation_status(entries, self.TODAY)
        self.assertEqual((status["tested"], status["wobbly"], status["weak"], status["simulations"],
                          status["since_last"]), (2, 0, 2, 1, 1))


class DesktopLauncherTest(unittest.TestCase):
    def test_opens_a_code_session_with_the_skill_and_folder(self):
        opened = []
        launcher = chats.DesktopLauncher("C:\\proj dir", "/lernchat", opener=opened.append)
        launcher.start()
        self.assertEqual(opened, ["claude://code/new?q=%2Flernchat&folder=C%3A%5Cproj%20dir"])
        self.assertFalse(launcher.running())
        with self.assertRaises(ValueError):
            launcher.stop()

    def test_missing_app_is_explained(self):
        def fail(url):
            raise OSError("kein Programm")
        with self.assertRaisesRegex(ValueError, "Claude-App"):
            chats.DesktopLauncher("proj", "/lernchat", opener=fail).start()


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.finished = None
        self.exe = os.path.join(tempfile.mkdtemp(), "claude.exe")
        self.addCleanup(shutil.rmtree, os.path.dirname(self.exe), ignore_errors=True)
        open(self.exe, "w").close()

    def popen(self, command, **options):
        self.calls.append((command, options))
        return mock.Mock(poll=lambda: self.finished)

    def test_starts_claude_with_the_skill_in_the_project(self):
        chats.Launcher("proj", "/sprachchat", self.exe, popen=self.popen).start()
        self.assertEqual(self.calls[0][0], [self.exe, "/sprachchat"])
        self.assertEqual(self.calls[0][1]["cwd"], "proj")

    def test_model_is_passed_to_claude(self):
        chats.Launcher("proj", "/lernchat", self.exe, popen=self.popen, model="sonnet").start()
        self.assertEqual(self.calls[0][0], [self.exe, "--model", "sonnet", "/lernchat"])

    def test_second_start_is_refused_while_running(self):
        launcher = chats.Launcher("proj", "/lernchat", self.exe, popen=self.popen)
        launcher.start()
        with self.assertRaises(ValueError):
            launcher.start()
        self.finished = 0
        launcher.start()
        self.assertEqual(len(self.calls), 2)

    def test_stop_kills_the_running_window(self):
        killed = []
        launcher = chats.Launcher("proj", "/lernchat", self.exe, popen=self.popen, kill=killed.append)
        with self.assertRaises(ValueError):
            launcher.stop()
        self.process_pid = 42
        launcher.start()
        launcher.process.pid = 42
        launcher.stop()
        self.assertEqual(killed, [42])

    def test_window_closes_after_a_passed_chat(self):
        log = os.path.join(os.path.dirname(self.exe), "log.jsonl")
        open(log, "w").write('{"score": 0.1}\n')
        killed, waits = [], []
        process = mock.Mock(pid=7, poll=lambda: None)
        launcher = chats.Launcher("proj", "/lernchat", self.exe, log, 0.7, 15, popen=lambda *a, **k: process,
                                  kill=killed.append, sleep=waits.append)
        offset = launcher._log_size()
        open(log, "a").write('{"score": 0.5}\n')
        self.assertFalse(launcher._passed_since(offset))
        open(log, "a").write('{"score": 0.9}\n')
        launcher._close_when_done(process, offset)
        self.assertEqual(killed, [7])
        self.assertIn(15, waits)

    def test_old_results_do_not_close_a_new_window(self):
        log = os.path.join(os.path.dirname(self.exe), "log.jsonl")
        open(log, "w").write('{"score": 0.9}\n')
        launcher = chats.Launcher("proj", "/lernchat", self.exe, log, 0.7)
        self.assertFalse(launcher._passed_since(launcher._log_size()))

    def test_missing_claude_is_explained(self):
        with mock.patch.object(chats, "find_claude", return_value=None):
            with self.assertRaises(ValueError) as caught:
                chats.Launcher("proj", popen=self.popen).start()
        self.assertIn("claude_path", str(caught.exception))
        self.assertEqual(self.calls, [])


class GitHubParseTest(unittest.TestCase):
    start = dt.datetime(2026, 10, 31, 4, 0)

    @staticmethod
    def event(kind, moment, payload=None):
        created = moment.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"type": kind, "created_at": created, "repo": {"name": "me/x"}, "payload": payload or {}}

    def pr(self, action, merged=None, hour=12):
        payload = {"action": action, "pull_request": {"merged": merged}}
        return self.event("PullRequestEvent", dt.datetime(2026, 10, 31, hour, 0), payload)

    def test_opened_or_merged_pull_request_counts(self):
        for event in (self.pr("opened"), self.pr("merged"), self.pr("closed", merged=True)):
            result = checks.parse_github([event], self.start)
            self.assertTrue(result["done"], event["payload"])
            self.assertEqual(result["detail"], "Pull Request in me/x")

    def test_closed_unmerged_or_old_pull_request_does_not_count(self):
        events = [self.pr("closed", merged=False), self.pr("opened", hour=3)]
        self.assertFalse(checks.parse_github(events, self.start)["done"])

    def test_push_today_counts(self):
        result = checks.parse_github([self.event("PushEvent", dt.datetime(2026, 10, 31, 4, 0))], self.start)
        self.assertTrue(result["done"])

    def test_old_push_and_other_events_do_not_count(self):
        events = [self.event("PushEvent", dt.datetime(2026, 10, 31, 3, 59)),
                  self.event("WatchEvent", dt.datetime(2026, 10, 31, 12, 0))]
        self.assertFalse(checks.parse_github(events, self.start)["done"])


    def test_ignored_repo_does_not_count(self):
        events = [self.event("PushEvent", dt.datetime(2026, 10, 31, 12, 0))]
        self.assertFalse(checks.parse_github(events, self.start, ignore=("me/x",))["done"])


class GitHubLoginTest(unittest.TestCase):
    start = dt.datetime(2026, 10, 31, 4, 0)

    def fetch(self, token):
        seen = []

        def urlopen(request, timeout):
            seen.append(request)
            raise OSError("offline")

        with mock.patch("urllib.request.urlopen", urlopen), self.assertRaises(OSError):
            checks.check_github("me", self.start, token_source=lambda refresh=False: token)
        return seen[0]

    def test_with_login_reads_private_events(self):
        request = self.fetch("abc")
        self.assertTrue(request.full_url.endswith("/users/me/events?per_page=100"))
        self.assertEqual(request.get_header("Authorization"), "Bearer abc")

    def test_without_login_reads_public_events(self):
        request = self.fetch(None)
        self.assertIn("/events/public", request.full_url)
        self.assertIsNone(request.get_header("Authorization"))


class WeeklyTaskTest(ServiceBase):
    TASK = {"id": "paper", "title": "Paper", "type": "check", "per_week": 2}

    def service_at(self, *moment, task=None):
        self.clock.value = dt.datetime(*moment).timestamp()
        config = {**CONFIG, "custom_tasks": [task or self.TASK]}
        return LockService(config, self.dir, clock=self.clock,
                           anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)

    def check(self, service, task_id="paper"):
        return service.status(network=False)["checks"].get(task_id)

    def test_free_early_in_the_week(self):
        service = self.service_at(2026, 10, 26, 12)
        check = self.check(service)
        self.assertFalse(check["done"])
        self.assertTrue(check["optional"])
        self.assertNotIn("Paper", tray.open_tasks(service.status(network=False)))
        self.assertEqual(check["detail"], "Heute frei (0/2 diese Woche)")

    def test_due_when_days_run_out(self):
        check = self.check(self.service_at(2026, 10, 31, 12))
        self.assertFalse(check["done"])
        self.assertTrue(check["detail"].startswith("0/2 diese Woche: heute dran"))

    def test_done_days_count_across_the_week(self):
        service = self.service_at(2026, 10, 26, 12)
        service.finish_task("paper", "erledigt")
        self.assertEqual(self.check(service)["detail"], "erledigt (1/2 diese Woche)")
        self.clock.value = dt.datetime(2026, 10, 31, 12).timestamp()
        self.assertEqual(self.check(service)["detail"], "Heute frei (1/2 diese Woche)")
        self.clock.value = dt.datetime(2026, 11, 1, 12).timestamp()
        self.assertFalse(self.check(service)["done"])
        service.finish_task("paper", "erledigt")
        self.clock.value = dt.datetime(2026, 11, 2, 12).timestamp()
        self.assertEqual(self.check(service)["detail"], "Heute frei (0/2 diese Woche)")

    def test_goal_reached_frees_the_rest_of_the_week(self):
        service = self.service_at(2026, 10, 26, 12, task={**self.TASK, "per_week": 1})
        service.finish_task("paper", "erledigt")
        self.clock.value = dt.datetime(2026, 11, 1, 12).timestamp()
        self.assertEqual(self.check(service)["detail"], "Wochenziel geschafft (1/1 diese Woche)")

    def test_weekdays_limit_the_task_to_those_days(self):
        task = {"id": "review", "title": "Review", "type": "check", "weekdays": ["so"]}
        self.assertIsNone(self.check(self.service_at(2026, 10, 31, 12, task=task), "review"))
        self.assertIsNotNone(self.check(self.service_at(2026, 11, 1, 12, task=task), "review"))

    def test_skip_holidays_takes_the_task_off_on_holidays(self):
        task = {"id": "studium", "title": "Studium", "type": "check", "skip_holidays": True}
        config = {**CONFIG, "custom_tasks": [task], "holidays": ["2026-12-25"]}
        ids = lambda day: [t["id"] for t in build_tasks(config, day)]
        self.assertNotIn("studium", ids(dt.date(2026, 12, 25)))
        self.assertIn("studium", ids(dt.date(2026, 12, 28)))
        other = {**config, "custom_tasks": [{**task, "skip_holidays": False}]}
        self.assertIn("studium", [t["id"] for t in build_tasks(other, dt.date(2026, 12, 25))])

    def test_only_holiday_tasks_block_on_holidays(self):
        tasks = [{"id": "pimsleur", "title": "Pimsleur", "type": "check"},
                 {"id": "paper", "title": "Paper", "type": "check"},
                 {"id": "projekt", "title": "Projekt", "type": "check", "per_week": 7}]
        config = {**CONFIG, "custom_tasks": tasks, "holidays": ["2026-10-26"], "holiday_tasks": ["anki", "pimsleur"]}
        self.clock = Clock(dt.datetime(2026, 10, 26, 12))
        service = LockService(config, tempfile.mkdtemp(), clock=self.clock,
                              anki_check=lambda now, task: {"done": True, "detail": "120", "error": None},
                              leetcode_check=lambda user, start: {"done": False, "detail": "offen", "error": None})
        status = service.status(network=False)
        blocking = [key for key, item in status["checks"].items() if not item["done"] and not item.get("optional")]
        self.assertEqual(blocking, ["pimsleur"])
        self.assertEqual(status["checks"]["paper"]["detail"], "Heute frei (Feiertag)")
        service.finish_task("pimsleur", "Lektion 4")
        self.assertTrue(service.status(network=False)["unlocked"])
        service.finish_task("projekt", "trotzdem gemacht")
        self.assertIn("1/7 diese Woche", self.check(service, "projekt")["detail"])
        self.clock.value = dt.datetime(2026, 10, 27, 12).timestamp()
        self.assertFalse(service.status(network=False)["unlocked"])
        self.assertFalse(self.check(service).get("optional"))

    def test_unknown_holiday_task_fails_at_start(self):
        with self.assertRaises(ValueError):
            validate_config({**CONFIG, "holiday_tasks": ["pimsler"]})

    def test_bad_holidays_fail_at_start(self):
        with self.assertRaises(ValueError):
            validate_config({**CONFIG, "holidays": ["25.12.2026"]})

    def test_suggestions_take_turns_per_day(self):
        task = {**self.TASK, "suggestions": ["eins", "zwei"]}
        first = self.check(self.service_at(2026, 10, 26, 12, task=task))["hint"]
        second = self.check(self.service_at(2026, 10, 27, 12, task=task))["hint"]
        self.assertEqual({first, second}, {"Idee für heute: eins", "Idee für heute: zwei"})

    def test_bad_per_week_and_weekdays_fail_at_start(self):
        for task in ({**self.TASK, "per_week": 0}, {**self.TASK, "per_week": "2"}, {**self.TASK, "weekdays": ["sun"]}):
            with self.assertRaises(ValueError):
                build_tasks({**CONFIG, "custom_tasks": [task]})


class TrayTest(unittest.TestCase):
    @staticmethod
    def status(anki=True, reading=False):
        return {
            "day": "2026-10-31",
            "unlocked": anki and reading,
            "checks": {"anki": {"title": "Anki", "done": anki}, "reading": {"title": "Lesen", "done": reading}},
            "history": {"streak": 4},
        }

    def test_texts(self):
        self.assertEqual(tray.open_tasks(self.status()), ["Lesen"])
        self.assertEqual(tray.tooltip(self.status()), "Productivity Lock: 1 von 2 erledigt · Serie 4")
        self.assertEqual(tray.icon_label(self.status()), "1")

    def test_icon_can_be_drawn(self):
        self.assertEqual(tray.draw_icon(self.status()).size, (tray.ICON_SIZE, tray.ICON_SIZE))

    def test_reminder_fires_once_per_time(self):
        sent = set()
        times = ["19:00", "21:30"]
        self.assertFalse(tray.reminder_due(dt.datetime(2026, 10, 31, 18, 59), times, sent))
        self.assertTrue(tray.reminder_due(dt.datetime(2026, 10, 31, 19, 0), times, sent))
        self.assertFalse(tray.reminder_due(dt.datetime(2026, 10, 31, 20, 0), times, sent))
        self.assertTrue(tray.reminder_due(dt.datetime(2026, 10, 31, 21, 30), times, sent))

    def test_late_start_sends_a_single_reminder(self):
        sent = set()
        self.assertTrue(tray.reminder_due(dt.datetime(2026, 10, 31, 22, 0), ["19:00", "21:30"], sent))
        self.assertFalse(tray.reminder_due(dt.datetime(2026, 10, 31, 22, 0), ["19:00", "21:30"], sent))

    def test_no_reminder_when_unlocked(self):
        icon = mock.Mock()
        with mock.patch("app.tray.dt") as fake_dt:
            fake_dt.datetime.now.return_value = dt.datetime(2026, 10, 31, 20, 0)
            tray._remind_if_due(icon, self.status(reading=True), ["19:00"], {})
            icon.notify.assert_not_called()
            tray._remind_if_due(icon, self.status(), ["19:00"], {})
            icon.notify.assert_called_once()
        self.assertIn("Lesen", icon.notify.call_args[0][0])


class ExtensionFilesTest(unittest.TestCase):
    def test_every_blocked_site_is_in_rules_and_permissions(self):
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extension")
        with open(os.path.join(root, "rules.json"), encoding="utf-8") as file:
            rules = json.load(file)
        with open(os.path.join(root, "manifest.json"), encoding="utf-8") as file:
            permissions = json.load(file)["host_permissions"]
        with open(os.path.join(root, "background.js"), encoding="utf-8") as file:
            background = file.read()
        for domain in ("youtube.com", "netflix.com", "instagram.com", "linkedin.com", "reddit.com"):
            for rule in rules:
                self.assertIn(domain, rule["condition"]["requestDomains"])
            self.assertIn(f"*://*.{domain}/*", permissions)
            self.assertIn(f"*://*.{domain}/*", background)


class JokerTest(ServiceBase):
    # NOW is Saturday, 2026-10-31.
    def at(self, *moment):
        self.clock.value = dt.datetime(*moment).timestamp()

    def check(self, task="anki"):
        return self.service.status(network=False)["checks"][task]

    def finish_others(self, *skip):
        done = {"done": True, "detail": "ok", "error": None}
        if "anki" not in skip:
            self.anki = done
        if "leetcode" not in skip:
            self.leetcode = done
        self.service.status()
        if "reading" not in skip:
            self.read_fully()

    def test_joker_excuses_only_that_task_and_only_today(self):
        self.finish_others("anki")
        self.assertFalse(self.service.status()["unlocked"])
        self.service.use_joker("anki", "krank")
        status = self.service.status()
        self.assertTrue(status["unlocked"])
        self.assertTrue(status["checks"]["anki"]["done"])
        self.assertTrue(status["checks"]["anki"]["joker_used"])
        self.assertEqual(status["checks"]["anki"]["detail"], "Joker: krank")
        self.at(2026, 11, 1, 3, 59)
        self.assertTrue(self.service.status()["unlocked"])
        self.at(2026, 11, 1, 4, 0)
        self.assertFalse(self.check()["done"])

    def test_one_joker_does_not_excuse_other_tasks(self):
        self.service.use_joker("anki", "krank")
        status = self.service.status()
        self.assertFalse(status["unlocked"])
        self.assertFalse(status["checks"]["leetcode"]["done"])

    def test_all_tasks_share_the_jokers_of_a_week(self):
        self.service.use_joker("anki", "krank")
        self.at(2026, 11, 1, 12, 0)
        self.assertEqual(self.check("anki")["joker"]["left"], 0)
        self.assertEqual(self.check("leetcode")["joker"]["left"], 0)
        with self.assertRaisesRegex(ValueError, "verbraucht"):
            self.service.use_joker("leetcode", "Reise")
        self.assertFalse(self.check("leetcode")["done"])

    def test_new_week_brings_new_jokers_at_rollover(self):
        self.service.use_joker("anki", "krank")
        self.at(2026, 11, 2, 3, 59)
        self.assertEqual(self.check()["joker"]["left"], 0)
        self.at(2026, 11, 2, 4, 0)
        self.assertEqual(self.check()["joker"]["left"], 1)
        self.service.use_joker("anki", "Klausur")
        self.assertTrue(self.check()["done"])

    def test_using_it_twice_today_costs_one(self):
        self.service.use_joker("anki", "krank")
        self.service.use_joker("anki", "anders")
        joker = self.check()["joker"]
        self.assertEqual(joker["reason"], "krank")
        self.assertEqual(joker["left"], 0)

    def test_reason_is_required(self):
        with self.assertRaisesRegex(ValueError, "warum"):
            self.service.use_joker("anki", "  a  ")
        self.assertEqual(self.check()["joker"]["left"], 1)

    def test_joker_is_not_spent_on_a_finished_task(self):
        self.anki = {"done": True, "detail": "ok", "error": None}
        self.service.status()
        with self.assertRaisesRegex(ValueError, "erledigt"):
            self.service.use_joker("anki", "krank")
        self.assertEqual(self.check()["joker"]["left"], 1)

    def test_unknown_task_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Unbekannt"):
            self.service.use_joker("nope", "krank")

    def test_used_joker_survives_restart(self):
        self.service.use_joker("anki", "krank")
        self.at(2026, 11, 1, 12, 0)
        self.service.status()
        self.assertEqual(self.make_service().status()["checks"]["anki"]["joker"]["left"], 0)

    def test_state_file_from_before_task_jokers_still_works(self):
        with open(os.path.join(self.dir, "state.json"), "w", encoding="utf-8") as file:
            json.dump({"day": "2026-10-31", "done": {}, "jokers": [{"day": "2026-10-25", "reason": "alt"}]}, file)
        service = self.make_service()
        self.assertEqual(service.status()["checks"]["anki"]["joker"]["left"], 1)
        service.use_joker("anki", "krank")
        self.assertTrue(service.status()["checks"]["anki"]["done"])

    def test_day_with_jokers_is_recorded_with_them(self):
        self.finish_others("anki")
        self.service.use_joker("anki", "krank")
        self.service.status()
        entry = self.service.state["history"]["2026-10-31"]
        self.assertEqual((entry["result"], entry["done"], entry["jokers"]), ("done", 3, ["Anki"]))
        details = self.service.status()["history"]["details"]["2026-10-31"]
        self.assertEqual(details, {"done": 3, "total": 3, "jokers": ["Anki"]})

    def test_day_with_only_jokers_does_not_count_for_the_streak(self):
        self.service.config = {**CONFIG, "joker": {"per_week": 3}}
        for task in ("anki", "leetcode", "reading"):
            self.service.use_joker(task, "frei")
        days = self.service.status()["history"]
        self.assertEqual(days["days"], {"2026-10-31": "joker"})
        self.assertEqual(days["streak"], 0)


class EnforcerTest(unittest.TestCase):
    def make(self, running):
        self.killed = []
        return Enforcer(["LeagueClient.exe", "League of Legends.exe"], "League of Legends.exe",
                        lister=lambda: set(running), killer=self.killed.append)

    def test_locked_closes_client(self):
        self.make({"leagueclient.exe", "chrome.exe"}).tick(False)
        self.assertEqual(self.killed, ["LeagueClient.exe"])

    def test_unlocked_closes_nothing(self):
        self.make({"leagueclient.exe"}).tick(True)
        self.assertEqual(self.killed, [])

    def test_allowed_match_survives_rollover(self):
        enforcer = self.make({"leagueclient.exe", "league of legends.exe"})
        enforcer.tick(True)
        enforcer.tick(False)
        self.assertEqual(self.killed, [])

    def test_client_closes_once_match_ended(self):
        running = {"leagueclient.exe", "league of legends.exe"}
        self.killed = []
        enforcer = Enforcer(["LeagueClient.exe"], "League of Legends.exe",
                            lister=lambda: running, killer=self.killed.append)
        enforcer.tick(True)
        enforcer.tick(False)
        running.discard("league of legends.exe")
        enforcer.tick(False)
        self.assertEqual(self.killed, ["LeagueClient.exe"])

    def test_match_started_while_locked_is_closed(self):
        self.make({"league of legends.exe"}).tick(False)
        self.assertEqual(self.killed, ["League of Legends.exe"])

    def test_real_process_listing_and_kill_on_dummy(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        name = "productivitylockdummy.exe"
        exe = os.path.join(tmp, name)
        shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), exe)
        process = subprocess.Popen([exe, "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL)
        self.addCleanup(process.kill)
        self.assertIn(name, running_processes())
        kill_process(name)
        process.wait(timeout=10)
        self.assertNotIn(name, running_processes())


class RunLoopTest(unittest.TestCase):
    def run_loop_once(self, dry_run):
        killed = []
        opened = []
        stop = threading.Event()
        enforcer = Enforcer(["LeagueClient.exe"], "League of Legends.exe",
                            lister=lambda: {"leagueclient.exe"}, killer=killed.append)

        class Locked:
            def status(self, network):
                return {"unlocked": False}

        with mock.patch("app.enforcer.LOOP_SECONDS", 0.01), \
                mock.patch("app.enforcer.webbrowser.open", opened.append):
            thread = threading.Thread(target=run_loop, args=(Locked(), enforcer, "page", dry_run, time.monotonic, stop))
            thread.start()
            time.sleep(0.2)
            stop.set()
            thread.join(timeout=5)
        return killed, opened

    def test_dry_run_never_closes_anything(self):
        self.assertEqual(self.run_loop_once(dry_run=True), ([], []))

    def test_lock_closes_and_explains_once(self):
        killed, opened = self.run_loop_once(dry_run=False)
        self.assertGreater(len(killed), 1)
        self.assertEqual(opened, ["page"])


class ServerTest(unittest.TestCase):
    PORT = 47699

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        ready = {"done": False, "detail": "offen", "error": None}
        self.service = LockService(CONFIG, self.dir, anki_check=lambda now, task: ready,
                                   leetcode_check=lambda user, start: ready)
        static = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extension")
        self.launches = []
        self.stops = []
        self.server = LockServer(self.service, static, port=self.PORT, launchers={"lernchat": self})
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def start(self):
        self.launches.append(1)

    def stop(self):
        self.stops.append(1)

    def running(self):
        return getattr(self, "running_now", False)

    def request(self, path, method="GET", body=None, origin=None, host=None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.PORT}{path}", method=method,
                                         data=json.dumps(body).encode() if body is not None else None)
        request.add_header("Host", host or f"127.0.0.1:47615")
        if origin:
            request.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read(), response.headers
        except urllib.error.HTTPError as error:
            return error.code, error.read(), error.headers

    def test_status_is_locked(self):
        code, body, _ = self.request("/status")
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(body)["unlocked"])

    def test_extension_origin_gets_cors(self):
        origin = server_module.EXTENSION_ORIGIN
        _, _, headers = self.request("/status", origin=origin)
        self.assertEqual(headers["Access-Control-Allow-Origin"], origin)

    def test_other_extension_is_refused(self):
        code, _, _ = self.request("/chats/lernchat/start", method="POST", body={}, origin="chrome-extension://other")
        self.assertEqual(code, 403)
        self.assertEqual(self.launches, [])
        self.assertEqual(self.request("/status", origin="chrome-extension://other")[0], 403)

    def test_pc_access_never_serves_the_app(self):
        self.assertEqual(self.server.apk_dir, None)
        self.assertEqual(self.request("/app/latest.apk")[0], 404)

    def test_extension_id_matches_manifest_key(self):
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extension")
        with open(os.path.join(root, "manifest.json"), encoding="utf-8") as file:
            key = base64.b64decode(json.load(file)["key"])
        digest = hashlib.sha256(key).hexdigest()[:32]
        extension_id = "".join(chr(ord("a") + int(char, 16)) for char in digest)
        self.assertEqual(server_module.EXTENSION_ORIGIN, f"chrome-extension://{extension_id}")

    def test_bad_content_length_returns_400(self):
        for value in ("-1", "abc"):
            connection = http.client.HTTPConnection("127.0.0.1", self.PORT, timeout=5)
            connection.putrequest("POST", "/tasks/reading/start", skip_accept_encoding=True)
            connection.putheader("Host", "127.0.0.1:47615")
            connection.putheader("Content-Length", value)
            connection.endheaders()
            self.assertEqual(connection.getresponse().status, 400)
            connection.close()
        self.assertEqual(self.service.status()["checks"]["reading"]["state"], "idle")

    def test_foreign_website_is_refused(self):
        code, _, _ = self.request("/tasks/reading/start", method="POST", body={}, origin="https://evil.example")
        self.assertEqual(code, 403)
        self.assertEqual(self.service.status()["checks"]["reading"]["state"], "idle")

    def test_joker_endpoint(self):
        self.assertEqual(self.request("/tasks/anki/joker", method="POST", body={"reason": "x"})[0], 400)
        self.assertEqual(self.request("/tasks/nope/joker", method="POST", body={"reason": "krank"})[0], 400)
        code, body, _ = self.request("/tasks/anki/joker", method="POST", body={"reason": "krank"})
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["active"])

    def test_foreign_website_cannot_use_joker(self):
        code, _, _ = self.request("/tasks/anki/joker", method="POST", body={"reason": "krank"},
                                  origin="https://evil.example")
        self.assertEqual(code, 403)
        self.assertFalse(self.service.status()["checks"]["anki"]["joker"]["active"])

    def test_lernchat_start_launches_once_per_request(self):
        self.assertEqual(self.request("/chats/lernchat/start", method="POST", body={})[0], 200)
        self.assertEqual(len(self.launches), 1)

    def test_stop_endpoint_and_running_state(self):
        self.running_now = True
        self.service.config = {**CONFIG, "lernchat": {"per_week": 3, "min_score": 0.7}}
        self.service.tasks = build_tasks(self.service.config)
        status = json.loads(self.request("/status")[1])["checks"]["lernchat"]
        self.assertEqual(status["action_path"], "/chats/lernchat/stop")
        self.assertEqual(self.request("/chats/lernchat/stop", method="POST", body={})[0], 200)
        self.assertEqual(self.stops, [1])

    def test_foreign_website_cannot_launch_lernchat(self):
        code, _, _ = self.request("/chats/lernchat/start", method="POST", body={}, origin="https://evil.example")
        self.assertEqual(code, 403)
        self.assertEqual(self.launches, [])

    def test_rebinding_host_is_refused(self):
        self.assertEqual(self.request("/status", host="evil.example:47615")[0], 403)

    def test_early_finish_returns_message(self):
        code, body, _ = self.request("/tasks/reading/finish", method="POST", body={"note": "x"})
        self.assertEqual(code, 400)
        self.assertIn("Timer", json.loads(body)["error"])

    def test_malformed_json_returns_400(self):
        request = urllib.request.Request(f"http://127.0.0.1:{self.PORT}/tasks/reading/finish", method="POST", data=b"{nope")
        request.add_header("Host", "127.0.0.1:47615")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 400)

    def test_lock_page_is_served(self):
        code, body, _ = self.request("/")
        self.assertEqual(code, 200)
        self.assertIn(b"locked.js", body)

    def test_unknown_static_path_is_404(self):
        self.assertEqual(self.request("/../config.json")[0], 404)

    def test_second_instance_cannot_bind(self):
        with self.assertRaises(OSError):
            LockServer(self.service, ".", port=self.PORT)


class PhoneServerTest(unittest.TestCase):
    PORT = 47698
    TOKEN = "geheim-123"

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        ready = {"done": False, "detail": "offen", "error": None}
        config = {**CONFIG, "lernchat": {"per_week": 3, "min_score": 0}}
        self.service = LockService(config, self.dir, anki_check=lambda now, task: ready,
                                   leetcode_check=lambda user, start: ready)
        static = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extension")
        self.launches = []
        self.server = LockServer(self.service, static, port=self.PORT, launchers={"lernchat": self},
                                 token=self.TOKEN, phone={"blocked_apps": ["com.example"]})
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def start(self):
        self.launches.append(1)

    def request(self, path, method="GET", body=None, token=TOKEN, cookie=False, origin=None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.PORT}{path}", method=method,
                                         data=json.dumps(body).encode() if body is not None else None)
        request.add_header("Host", f"100.64.0.1:{self.PORT}")
        if token and cookie:
            request.add_header("Cookie", f"other=1; plock_token={token}")
        elif token:
            request.add_header("Authorization", f"Bearer {token}")
        if origin:
            request.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def test_without_token_is_refused(self):
        self.assertEqual(self.request("/status", token=None)[0], 403)
        self.assertEqual(self.request("/", token=None)[0], 403)
        self.assertEqual(self.request("/status", token="falsch")[0], 403)

    def test_token_by_header_or_cookie(self):
        self.assertEqual(self.request("/status")[0], 200)
        self.assertEqual(self.request("/", cookie=True)[0], 200)

    def test_status_carries_phone_settings_and_day_rule(self):
        status = json.loads(self.request("/status")[1])
        self.assertEqual(status["phone"], {"blocked_apps": ["com.example"]})
        self.assertEqual(status["rollover_hour"], 4)
        self.assertFalse(status["unlocked"])

    def test_chats_cannot_be_started_from_the_phone(self):
        status = json.loads(self.request("/status")[1])
        self.assertNotIn("action_path", status["checks"]["lernchat"])
        self.assertEqual(self.request("/chats/lernchat/start", method="POST", body={})[0], 404)
        self.assertEqual(self.launches, [])

    def test_timer_and_joker_work_from_the_phone(self):
        self.assertEqual(self.request("/tasks/reading/start", method="POST", body={})[0], 200)
        code, body = self.request("/tasks/anki/joker", method="POST", body={"reason": "krank"})
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["active"])

    def test_latest_app_is_served_with_its_version(self):
        apk_dir = os.path.join(self.dir, "apk")
        os.makedirs(apk_dir)
        with open(os.path.join(apk_dir, "output-metadata.json"), "w", encoding="utf-8") as file:
            json.dump({"elements": [{"versionCode": 7, "versionName": "1.6", "outputFile": "app-release.apk"}]}, file)
        self.assertEqual(self.request("/app/version")[0], 404)
        self.server.apk_dir = apk_dir
        self.assertEqual(self.request("/app/version")[0], 404)  # Metadata without the APK itself.
        with open(os.path.join(apk_dir, "app-release.apk"), "wb") as file:
            file.write(b"PK-apk")
        code, body = self.request("/app/version")
        self.assertEqual((code, json.loads(body)), (200, {"versionCode": 7, "versionName": "1.6"}))
        self.assertEqual(self.request("/app/latest.apk"), (200, b"PK-apk"))
        self.assertEqual(self.request("/app/latest.apk", token=None)[0], 403)

    def test_foreign_page_cannot_ride_the_cookie(self):
        code, _ = self.request("/tasks/anki/joker", method="POST", body={"reason": "krank"}, cookie=True,
                               origin="https://evil.example")
        self.assertEqual(code, 403)
        self.assertFalse(self.service.status()["checks"]["anki"]["joker"]["active"])


class PhoneSetupTest(unittest.TestCase):
    def test_token_is_created_once(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        token = phone.load_token(folder)
        self.assertGreaterEqual(len(token), 20)
        self.assertEqual(phone.load_token(folder), token)

    def test_waits_for_tailscale_then_serves(self):
        calls = []
        ips = iter([None, None, "127.0.0.1"])
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        with mock.patch.object(phone, "LockServer") as server:
            phone.serve_phone("svc", "static", {"phone": {"port": 1}}, folder,
                              find_ip=lambda: next(ips), sleep=calls.append)
        self.assertEqual(len(calls), 2)
        self.assertEqual(server.call_args.kwargs["host"], "127.0.0.1")
        server.return_value.serve_forever.assert_called_once()

    def test_linkedin_and_reddit_are_blocked_by_default(self):
        settings = phone.phone_settings({})
        self.assertIn("com.linkedin.android", settings["blocked_apps"])
        self.assertIn("com.reddit.frontpage", settings["blocked_apps"])
        for site in ("instagram.com", "linkedin.com", "reddit.com"):
            self.assertIn(site, settings["blocked_sites"])

    def test_can_be_switched_off(self):
        with mock.patch.object(phone, "LockServer") as server:
            phone.serve_phone("svc", "static", {"phone": {"enabled": False}}, "unused",
                              find_ip=lambda: "127.0.0.1", sleep=lambda s: None)
        server.assert_not_called()

    def test_tailscale_ip_picks_the_ipv4(self):
        result = mock.Mock(stdout="fd7a::1\n100.101.102.103\n")
        with mock.patch.object(phone.shutil, "which", return_value="tailscale"):
            self.assertEqual(phone.tailscale_ip(run=lambda *a, **k: result), "100.101.102.103")


DONE = {"done": True, "detail": "ok", "error": None}


class PhaseTest(ServiceBase):
    # Monday 2026-11-02 starts the phase: Norwegisch comes in, reading gets 30 minutes, the old Sport goes.
    PHASE = {"from": "2026-11-02", "name": "Intensiv", "disable": ["sport"],
             "tasks": [{"id": "norsk", "title": "Norsk", "type": "check"},
                       {"id": "ord", "title": "Wörter", "type": "check"}],
             "override": {"reading": {"minutes": 30}}}

    def setUp(self):
        super().setUp()
        self.config = {**CONFIG, "custom_tasks": [{"id": "sport", "title": "Sport", "type": "check"}],
                       "phases": [self.PHASE]}

    def at(self, *moment):
        self.clock.value = dt.datetime(*moment).timestamp()

    def service_with(self, config=None):
        return LockService(config or self.config, self.dir, clock=self.clock,
                           anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)

    def ids(self, service):
        return list(service.status(network=False)["checks"])

    def finish_all(self, service, minutes=20):
        self.anki = self.leetcode = DONE
        service.status(refresh=True)
        self.clock.advance(10)
        service.start_task("reading")
        self.clock.advance(minutes * 60)
        service.finish_task("reading", "Kapitel drei über Graphen gelesen.")
        for task_id in ("sport", "norsk", "ord"):
            if task_id in self.ids(service):
                service.finish_task(task_id, "erledigt")
        return service.status(network=False)

    def test_without_phases_nothing_changes(self):
        config = {**CONFIG, "custom_tasks": self.config["custom_tasks"]}
        self.assertEqual(build_tasks(config, dt.date(2026, 11, 2)), build_tasks(config))

    def test_phase_starts_at_rollover_not_at_midnight(self):
        self.at(2026, 11, 2, 3, 59)
        service = self.service_with()
        self.assertEqual(self.ids(service), ["anki", "leetcode", "reading", "sport"])
        self.clock.advance(60)  # 4:00, without a restart
        self.assertEqual(self.ids(service), ["anki", "leetcode", "reading", "norsk", "ord"])
        service.start_task("reading")
        self.assertEqual(service.status(network=False)["checks"]["reading"]["remaining_seconds"], 30 * 60)

    def test_latest_reached_phase_wins(self):
        later = {"from": "2026-11-05", "tasks": [{"id": "frei", "title": "Frei", "type": "check"}]}
        self.config["phases"] = [later, self.PHASE]  # Order in the file does not matter.
        self.at(2026, 11, 4, 12, 0)
        self.assertIn("norsk", self.ids(self.service_with()))
        self.at(2026, 11, 5, 12, 0)
        self.assertEqual(self.ids(self.service_with()), ["anki", "leetcode", "reading", "sport", "frei"])

    def test_changed_task_count_keeps_old_days_and_streak(self):
        self.at(2026, 11, 1, 12, 0)
        service = self.service_with()
        status = self.finish_all(service)
        self.assertEqual(status["history"]["details"]["2026-11-01"]["total"], 4)
        self.at(2026, 11, 2, 12, 0)
        self.anki = self.leetcode = {"done": False, "detail": "offen", "error": None}
        service.remote_cache = {}
        service.finish_task("norsk", "Hei!")
        status = service.status(network=False)
        details = status["history"]["details"]
        self.assertEqual(details["2026-11-01"], {"done": 4, "total": 4, "jokers": []})
        self.assertEqual(details["2026-11-02"], {"done": 1, "total": 5, "jokers": []})
        self.assertEqual(status["history"]["streak"], 1)  # An open today does not break it.
        status = self.finish_all(service, minutes=30)
        self.assertTrue(status["unlocked"])
        self.assertEqual(status["history"]["days"], {"2026-11-01": "done", "2026-11-02": "done"})
        self.assertEqual(status["history"]["streak"], 2)
        self.assertEqual(status["history"]["details"]["2026-11-01"]["total"], 4)

    def test_joker_stays_used_when_the_phase_changes_the_task(self):
        self.config["phases"] = [{**self.PHASE, "from": "2026-11-03"}]
        self.at(2026, 11, 2, 12, 0)
        service = self.service_with()
        service.use_joker("reading", "krank")
        self.at(2026, 11, 3, 12, 0)
        joker = service.status(network=False)["checks"]["reading"]["joker"]
        self.assertEqual((joker["active"], joker["left"]), (False, 0))

    def test_switched_off_task_cannot_be_used(self):
        self.at(2026, 11, 2, 12, 0)
        service = self.service_with()
        with self.assertRaisesRegex(ValueError, "Unbekannte"):
            service.start_task("sport")
        with self.assertRaisesRegex(ValueError, "Unbekannte"):
            service.use_joker("sport", "krank")

    def test_broken_phases_fail_at_start(self):
        broken = [
            {"from": "7.12.2026"},
            {"tasks": []},
            {"from": "2026-11-02", "disable": ["gibtsnicht"]},
            {"from": "2026-11-02", "override": {"reading": {"type": "check"}}},
            {"from": "2026-11-02", "override": {"sport": {"minutes": 5}}, "disable": ["sport"]},
            {"from": "2026-11-02", "tasks": [{"id": "anki", "title": "x", "type": "check"}]},
            {"from": "2026-11-02", "tasks": [{"id": "x", "title": "x", "type": "gibtsnicht"}]},
            {"from": "2026-11-02", "extra": 1},
        ]
        for phase in broken:
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                self.service_with({**self.config, "phases": [phase]})


class MultiAnkiTest(unittest.TestCase):
    NORSK = {"id": "anki_no", "title": "Anki Norwegisch", "type": "anki", "decks": ["Norwegisch"],
             "cards": 30, "minutes": 25}

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, "collection.anki2")
        self.fixture = AnkiFixture()
        self.fixture.db.executemany("insert into decks values (?, ?)",
                                    [(5, "Norwegisch"), (6, "SprachenNorwegisch")])

    def save(self):
        if os.path.exists(self.path):
            os.remove(self.path)
        self.fixture.db.commit()  # backup() waits for an open transaction.
        target = sqlite3.connect(self.path)
        self.fixture.db.backup(target)
        target.close()

    def service(self, *tasks):
        config = {**CONFIG, "custom_tasks": list(tasks)}
        clock = Clock()
        return LockService(config, os.path.join(self.dir, "data"), clock=clock,
                           leetcode_check=lambda user, start: {"done": False, "detail": "", "error": None})

    def checks(self, service):
        with mock.patch.object(checks, "anki_db_path", return_value=self.path):
            return service.status(network=False)["checks"]

    def test_each_task_counts_its_own_decks(self):
        self.fixture.answered_today(30, deck=5)
        self.fixture.answered_today(3, deck=1)
        self.save()
        result = self.checks(self.service(self.NORSK))
        self.assertEqual(result["anki_no"]["detail"], "30/30 Karten oder 0/25 Min")
        self.assertTrue(result["anki_no"]["done"])
        self.assertEqual(result["anki"]["detail"], "3/200 Karten oder 0/30 Min")
        self.assertEqual(result["anki_no"]["hint"], result["anki"]["hint"])

    def test_subdeck_of_another_task_is_not_counted_twice(self):
        # Norwegisch under Sprachen belongs to the Norwegian task only.
        self.fixture.answered_today(10, deck=6)
        self.fixture.answered_today(2, deck=1)
        self.save()
        result = self.checks(self.service({**self.NORSK, "decks": ["Sprachen::Norwegisch"]}))
        self.assertIn("10/30 Karten", result["anki_no"]["detail"])
        self.assertIn("2/200 Karten", result["anki"]["detail"])

    def test_one_copy_per_check_for_all_anki_tasks(self):
        self.save()
        second = {**self.NORSK, "id": "anki_b", "decks": ["Archiv"]}
        service = self.service(self.NORSK, second)
        real = checks._snapshot
        with mock.patch.object(checks, "_snapshot", side_effect=real) as snapshot:
            self.checks(service)
            self.assertEqual(snapshot.call_count, 1)
            self.checks(service)  # Anki has not written since: no new copy.
            self.assertEqual(snapshot.call_count, 1)

    def test_only_minutes_is_a_valid_goal(self):
        self.fixture.answered_today(14, deck=5, taken_ms=60000)
        self.save()
        service = self.service({"id": "anki_no", "title": "Anki Norwegisch", "type": "anki",
                                "decks": ["Norwegisch"], "minutes": 15})
        result = self.checks(service)["anki_no"]
        self.assertEqual((result["done"], result["detail"]), (False, "14/15 Min"))

    def test_invalid_anki_tasks_are_refused(self):
        broken = [
            {**self.NORSK, "decks": ["Sprachen"]},  # Same deck as the built-in task.
            {**self.NORSK, "decks": []},
            {"id": "x", "title": "x", "type": "anki", "decks": ["Norwegisch"]},
        ]
        for task in broken:
            with self.subTest(task=task), self.assertRaises(ValueError):
                build_tasks({**CONFIG, "custom_tasks": [task]})

    def test_phase_can_change_the_built_in_anki(self):
        config = {**CONFIG, "phases": [{"from": "2026-10-01", "override": {"anki": {"cards": 50}}}]}
        task = build_tasks(config, dt.date(2026, 10, 31))[0]
        self.assertEqual(task["settings"]["cards"], 50)
        self.assertEqual(task["settings"]["decks"], ANKI["decks"])


class NotePatternTest(ServiceBase):
    PIMSLEUR = {"id": "pimsleur", "title": "Pimsleur", "type": "timer", "minutes": 30, "min_note_chars": 1,
                "prompt": "Welche Lektion?", "note_pattern": r"\d+",
                "note_pattern_error": "Schreib bitte die Nummer der Lektion dazu."}

    def finish(self, task, note):
        service = LockService({**CONFIG, "custom_tasks": [task]}, self.dir, clock=self.clock,
                              anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)
        service.start_task(task["id"])
        self.clock.advance(task["minutes"] * 60)
        return service.finish_task(task["id"], note)

    def test_note_needs_a_lesson_number(self):
        with self.assertRaisesRegex(ValueError, "^Schreib bitte die Nummer der Lektion dazu.$"):
            self.finish(self.PIMSLEUR, "Lektion vier")
        self.assertEqual(self.finish(self.PIMSLEUR, "Lektion 4")["state"], "done")

    def test_default_message_repeats_the_question(self):
        task = {**self.PIMSLEUR, "note_pattern_error": None}
        with self.assertRaisesRegex(ValueError, r"Welche Lektion\?"):
            self.finish(task, "keine")

    def test_without_pattern_any_note_counts(self):
        task = {key: value for key, value in self.PIMSLEUR.items() if not key.startswith("note_pattern")}
        self.assertEqual(self.finish(task, "keine")["state"], "done")

    def test_broken_pattern_is_refused_at_start(self):
        with self.assertRaisesRegex(ValueError, "regulärer Ausdruck"):
            build_tasks({**CONFIG, "custom_tasks": [{**self.PIMSLEUR, "note_pattern": r"(\d"}]})


NTNU = {"id": "ntnu", "title": "NTNU", "type": "browser_time", "domains": ["ntnu.edu/now", "ntnu.edu/web/now"],
        "minutes": 3, "min_note_chars": 5, "prompt": "Welches Kapitel?", "link": "https://www.ntnu.edu/now"}
LESSON = "https://www.ntnu.edu/web/now/1/ken"


class BrowserTimeTest(ServiceBase):
    def make_service(self):
        return LockService({**CONFIG, "custom_tasks": [NTNU]}, self.dir, clock=self.clock,
                           anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)

    def check(self):
        return self.service.status(network=False)["checks"]["ntnu"]

    def beat(self, url=LESSON, wait=60):
        counted = self.service.heartbeat(url)["counted"]
        self.clock.advance(wait)
        return counted

    def test_counts_a_minute_per_beat_and_then_asks_for_a_note(self):
        self.assertEqual((self.check()["state"], self.check()["detail"]), ("counting", "0/3 Min im Browser"))
        self.assertEqual(self.check()["link"], "https://www.ntnu.edu/now")
        with self.assertRaisesRegex(ValueError, "3 Minuten sind noch nicht erreicht"):
            self.service.finish_task("ntnu", "Kapitel 1")
        for _ in range(3):
            self.assertEqual(self.beat(), ["ntnu"])
        self.assertEqual((self.check()["state"], self.check()["detail"]), ("note", "Welches Kapitel?"))
        with self.assertRaisesRegex(ValueError, "mindestens 5 Zeichen"):
            self.service.finish_task("ntnu", "K1")
        self.service.finish_task("ntnu", "Kapitel 1, Ken")
        self.assertTrue(self.check()["done"])
        self.assertEqual(self.beat(), [])  # Done: nothing more to count.

    def test_double_beats_count_once(self):
        # Two browsers or tabs beat in the same minute.
        self.assertEqual(self.beat(wait=5), ["ntnu"])
        self.assertEqual(self.beat("https://ntnu.edu/now/info", wait=40), [])
        self.assertEqual(self.beat(wait=15), [])
        self.assertEqual(self.beat(), ["ntnu"])  # The next minute counts again.
        self.assertEqual(self.check()["counted_minutes"], 2)

    def test_only_the_configured_sites_count(self):
        for url in ("https://www.ntnu.edu/studies", "https://evilntnu.edu/now", "https://example.com/?ntnu.edu/now",
                    "file:///ntnu.edu/now", "kein link"):
            self.assertEqual(self.beat(url), [], url)
        self.assertEqual(self.check()["counted_minutes"], 0)

    def test_minutes_start_again_at_rollover(self):
        self.beat()
        self.clock.value = dt.datetime(2026, 11, 1, 4, 0).timestamp()
        self.assertEqual(self.check()["counted_minutes"], 0)

    def test_timer_routes_do_not_apply(self):
        with self.assertRaisesRegex(ValueError, "Unbekannte"):
            self.service.start_task("ntnu")

    def test_needs_domains_and_minutes(self):
        for broken in ({**NTNU, "domains": []}, {**NTNU, "minutes": 0}):
            with self.assertRaises(ValueError):
                build_tasks({**CONFIG, "custom_tasks": [broken]})


class BrowserTimeServerTest(unittest.TestCase):
    PORT = 47697

    def serve(self, token=None):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        ready = {"done": False, "detail": "offen", "error": None}
        self.clock = Clock()
        self.service = LockService({**CONFIG, "custom_tasks": [{**NTNU, "minutes": 1}]}, directory, clock=self.clock,
                                   anki_check=lambda now, task: ready, leetcode_check=lambda user, start: ready)
        static = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extension")
        self.server = LockServer(self.service, static, port=self.PORT, token=token)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def post(self, path, body, origin=None, token=None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.PORT}{path}", method="POST",
                                         data=json.dumps(body).encode())
        request.add_header("Host", "100.64.0.1:1" if token else "127.0.0.1:47615")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        if origin:
            request.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_extension_heartbeat_counts(self):
        self.serve()
        code, body = self.post("/heartbeat", {"url": LESSON}, origin=server_module.EXTENSION_ORIGIN)
        self.assertEqual((code, body), (200, {"counted": ["ntnu"]}))
        self.assertEqual(self.post("/heartbeat", {"url": 5})[0], 400)

    def test_foreign_website_cannot_beat(self):
        self.serve()
        self.assertEqual(self.post("/heartbeat", {"url": LESSON}, origin="https://evil.example")[0], 403)
        self.assertEqual(self.service.status(network=False)["checks"]["ntnu"]["counted_minutes"], 0)

    def test_phone_only_shows_the_state(self):
        self.serve(token="geheim")
        self.service.heartbeat(LESSON)
        self.assertEqual(self.post("/heartbeat", {"url": LESSON}, token="geheim")[0], 404)
        code, body = self.post("/tasks/ntnu/finish", {"note": "Kapitel 1"}, token="geheim")
        self.assertEqual((code, body["error"]), (400, "Diese Aufgabe zählt nur am PC"))
        request = urllib.request.Request(f"http://127.0.0.1:{self.PORT}/status",
                                         headers={"Authorization": "Bearer geheim", "Host": "100.64.0.1:1"})
        with urllib.request.urlopen(request, timeout=5) as response:
            check = json.loads(response.read())["checks"]["ntnu"]
        self.assertEqual(check["state"], "counting")
        self.assertEqual(check["hint"], "Zählt nur am PC im Browser.")
        self.assertEqual(self.post("/tasks/ntnu/joker", {"reason": "krank"}, token="geheim")[0], 200)


class LearningSitesFileTest(unittest.TestCase):
    def test_every_learning_site_in_the_config_has_a_host_permission(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "config.json"), encoding="utf-8") as file:
            config = json.load(file)
        with open(os.path.join(root, "extension", "manifest.json"), encoding="utf-8") as file:
            permissions = json.load(file)["host_permissions"]
        with open(os.path.join(root, "extension", "background.js"), encoding="utf-8") as file:
            background = file.read()
        self.assertNotIn("<all_urls>", permissions)
        tasks = config.get("custom_tasks", []) + [task for phase in config.get("phases", [])
                                                   for task in phase.get("tasks", [])]
        for task in tasks:
            for domain in task.get("domains", []) if task["type"] == "browser_time" else []:
                host = domain.split("/")[0]
                patterns = [p for p in permissions if p.split("/")[2].removeprefix("*.") in (host, host.removeprefix("www."))
                            or host.endswith("." + p.split("/")[2].removeprefix("*."))]
                self.assertTrue(patterns, f"{domain} fehlt in host_permissions")
                for pattern in patterns:
                    self.assertIn(f'"{pattern}"', background)


class ChatPhaseTest(ServiceBase):
    SPRACH = {"per_week": 5, "min_score": 0, "languages": {"en": "Englisch", "zh": "Chinesisch"}}

    def config(self):
        return {**CONFIG, "lernchat": {"per_week": 5, "min_score": 0, "paused": True}, "sprachchat": self.SPRACH,
                "phases": [{"from": "2026-11-02", "override": {"sprachchat": {"per_week": 3,
                                                                              "languages": {"no": "Norwegisch"}}}}]}

    def test_paused_chat_is_no_task(self):
        ids = [task["id"] for task in build_tasks(self.config())]
        self.assertNotIn("lernchat", ids)
        self.assertIn("sprachchat", ids)
        self.assertIsNone(service_module.chat_settings(self.config(), "lernchat", dt.date(2026, 11, 2)))

    def test_phase_changes_weekly_goal_and_languages(self):
        before = service_module.chat_settings(self.config(), "sprachchat", dt.date(2026, 11, 1))
        after = service_module.chat_settings(self.config(), "sprachchat", dt.date(2026, 11, 2))
        self.assertEqual((before["per_week"], list(before["languages"])), (5, ["en", "zh"]))
        self.assertEqual((after["per_week"], after["languages"]), (3, {"no": "Norwegisch"}))
        self.clock.value = dt.datetime(2026, 11, 7, 12, 0).timestamp()  # Saturday of the phase's first week.
        service = LockService(self.config(), self.dir, clock=self.clock,
                              anki_check=lambda now, task: self.anki, leetcode_check=self.fake_leetcode)
        self.assertEqual(service.status(network=False)["checks"]["sprachchat"]["detail"],
                         "0/3 diese Woche: heute ist ein Sprachchat dran")


if __name__ == "__main__":
    unittest.main()
