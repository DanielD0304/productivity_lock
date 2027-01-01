"""The rules against cheating oneself: joker budget, days away, growing numbers, checked notes, early stages, night lock."""
import datetime as dt
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import history, note_check, rules, tray
from app.server import EXTENSION_ORIGIN, LockServer
from app.service import LockService, validate_config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DONE = {"done": True, "detail": "ok", "error": None}
OPEN = {"done": False, "detail": "offen", "error": None}
MINUTE, HOUR = 60, 3600
PIMSLEUR = {"id": "pimsleur", "title": "Pimsleur", "type": "check", "min_note_chars": 0, "prompt": "Welche Lektion?",
            "progress": {"label": "Lektion", "rule": "not_below", "max_step": 3, "hint": "Neues Level? Zähl weiter."}}
PAGES = {"label": "Seite", "rule": "above", "per": "Buch", "max_step": 150}
CONFIG = {
    "day_rollover_hour": 1,
    "anki": {"profile": "x", "decks": ["A"], "cards": 10},
    "leetcode": {"username": "someone"},
    "reading": {"minutes": 0, "min_note_chars": 5},
    "joker": {"per_week": 3, "delay_minutes": 15},
    "away": {"krank": {"max_days": 3, "open_days": 5}, "reise": {"max_days": 14, "open_days": 21}},
}


class RulesBase(unittest.TestCase):
    """A lock with a clock to set. The tests begin on Monday, 2 November 2026, at noon."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.now = 0
        self.anki = self.leetcode = OPEN
        self.asked = []
        self.verdict = (True, "")
        self.at(2, 12)
        self.service = self.make()

    def make(self, note_check=None, **config):
        return LockService({**CONFIG, **config}, self.dir, clock=lambda: self.now, note_check=note_check,
                           anki_check=lambda now, task: self.anki, leetcode_check=lambda user, start: self.leetcode)

    def at(self, day, hour, minute=0, month=11):
        self.now = dt.datetime(2026, month, day, hour, minute).timestamp()

    def later(self, seconds):
        self.now += seconds

    def status(self):
        self.now += 6  # past the shortest pause between two remote checks
        return self.service.status(refresh=True)

    def check(self, task_id):
        return self.status()["checks"][task_id]

    def read(self):
        self.service.start_task("reading")
        self.service.finish_task("reading", "Kapitel drei gelesen")

    def finish_day(self):
        self.anki = self.leetcode = DONE
        self.read()
        status = self.status()
        self.anki = self.leetcode = OPEN
        return status

    def day_result(self, day):
        return self.service.state["history"].get(f"2026-11-{day:02d}", {}).get("result")

    def ask(self, title, question, note):
        self.asked.append(note)
        if isinstance(self.verdict, Exception):
            raise self.verdict
        return self.verdict


class JokerBudgetTest(RulesBase):
    def test_joker_works_only_after_the_wait(self):
        joker = self.service.use_joker("anki", "Zahnarzt")
        self.assertEqual((joker["active"], joker["pending_minutes"], joker["left"]), (False, 15, 2))
        check = self.check("anki")
        self.assertFalse(check["done"])
        self.assertEqual(check["detail"], "Joker wirkt in 15 Min")
        self.later(15 * MINUTE)
        check = self.check("anki")
        self.assertTrue(check["done"] and check["joker_used"])
        self.assertEqual(check["detail"], "Joker: Zahnarzt")

    def test_three_for_all_tasks_together(self):
        for task_id in ("anki", "leetcode", "reading"):
            self.service.use_joker(task_id, "frei")
        self.at(3, 12)
        with self.assertRaisesRegex(ValueError, "3 Joker dieser Woche sind verbraucht"):
            self.service.use_joker("anki", "nochmal")
        self.at(9, 12)
        self.assertEqual(self.status()["joker"], {"left": 3, "per_week": 3, "delay_minutes": 15})

    def test_taking_it_back_while_waiting_costs_nothing(self):
        self.service.use_joker("anki", "kein bock")
        self.assertEqual(self.service.cancel_joker("anki")["left"], 3)
        self.assertEqual(self.check("anki")["detail"], "offen")
        self.service.use_joker("anki", "doch")
        self.later(HOUR)
        with self.assertRaisesRegex(ValueError, "wirkt schon"):
            self.service.cancel_joker("anki")

    def test_task_done_while_waiting_gives_it_back(self):
        self.service.use_joker("anki", "keine Zeit")
        self.anki = DONE
        self.assertEqual(self.status()["joker"]["left"], 3)
        self.later(HOUR)
        self.assertFalse(self.check("anki")["joker_used"])

    def test_joker_that_would_work_only_after_the_day_costs_nothing(self):
        self.at(3, 0, 50)
        self.service.use_joker("anki", "zu spät")
        self.at(3, 12)
        self.assertEqual(self.status()["joker"]["left"], 3)

    def test_joker_that_took_effect_after_the_pc_went_off_still_saves_the_day(self):
        self.anki = self.leetcode = DONE
        self.status()
        self.at(2, 23)
        self.service.use_joker("reading", "müde")
        self.status()
        self.assertEqual(self.day_result(2), "partial")
        self.at(3, 12)
        self.anki = self.leetcode = OPEN
        self.assertEqual(self.status()["history"]["streak"], 1)
        entry = self.service.state["history"]["2026-11-02"]
        self.assertEqual((entry["result"], entry["jokers"], entry["open"], entry["done"]), ("done", ["Lesen"], [], 3))

    def test_old_jokers_without_a_wait_count_at_once(self):
        self.service._today()["jokers"].append({"day": "2026-11-02", "task": "anki", "reason": "alt"})
        self.assertTrue(self.check("anki")["done"])


class AwayTest(RulesBase):
    def ill(self, **dates):
        self.service.set_away("krank", **dates)
        self.later(16 * MINUTE)

    def test_ill_frees_the_tasks_opens_the_sites_but_not_the_games(self):
        self.service.set_away("krank")
        status = self.status()
        self.assertEqual(status["away"]["current"]["pending_minutes"], 15)
        self.assertFalse(status["open"]["rest"])
        self.later(15 * MINUTE)
        status = self.status()
        self.assertTrue(status["open"]["rest"])
        self.assertFalse(status["unlocked"])
        self.assertEqual(tray.open_tasks(status), [])
        self.assertEqual(status["checks"]["anki"]["detail"], "Heute frei (Krank)")
        self.assertEqual(status["joker"]["left"], 3)

    def test_games_open_when_the_usual_tasks_are_done_anyway(self):
        self.ill()
        self.read()
        self.anki = DONE
        self.assertFalse(self.status()["unlocked"])
        self.leetcode = DONE
        self.assertTrue(self.status()["unlocked"])
        self.assertEqual(self.day_result(2), "done")

    def test_day_away_neither_breaks_nor_extends_the_streak(self):
        self.finish_day()
        self.at(3, 12)
        self.ill()
        self.read()
        self.status()
        self.assertEqual(self.day_result(3), "away")
        self.at(4, 12)
        self.assertEqual(self.status()["history"]["streak"], 1)
        self.finish_day()
        self.assertEqual(self.status()["history"]["streak"], 2)
        self.assertEqual(self.status()["history"]["week"], {"done": 2, "joker": 0, "away": 1, "missed": 0})

    def test_back_again_makes_today_a_normal_day(self):
        self.finish_day()
        self.at(3, 12)
        self.ill(until="2026-11-05")
        self.status()
        self.service.end_away()
        status = self.status()
        self.assertFalse(status["open"]["rest"])
        self.assertIsNone(status["away"]["current"])
        self.assertEqual(self.day_result(3), "open")
        self.at(4, 12)
        self.assertEqual(self.status()["history"]["streak"], 0)

    def test_days_with_the_pc_off_count_as_away(self):
        self.finish_day()
        self.service.set_away("reise", "2026-11-03", "2026-11-08")
        self.at(9, 12)
        status = self.status()
        self.assertEqual([self.day_result(day) for day in range(3, 9)], ["away"] * 6)
        self.assertEqual(status["history"]["streak"], 1)
        self.assertIsNone(status["away"]["current"])

    def test_ill_before_the_pc_goes_off_saves_the_day(self):
        self.finish_day()
        self.at(3, 11)
        self.anki = DONE
        self.status()
        self.service.set_away("krank")
        self.status()
        self.assertEqual(self.day_result(3), "partial")
        self.anki = OPEN
        self.at(4, 12)
        self.assertEqual(self.status()["history"]["streak"], 1)

    def test_ill_too_late_for_the_day_does_not_save_it(self):
        self.finish_day()
        self.at(4, 0, 50)
        self.service.set_away("krank")
        self.at(4, 12)
        status = self.status()
        self.assertNotEqual(self.day_result(3), "away")
        self.assertIsNone(status["away"]["current"])

    def test_ill_with_the_pc_off_can_be_entered_afterwards(self):
        self.finish_day()
        self.at(6, 12)
        self.assertEqual(self.status()["away"]["back_to"], "2026-11-03")
        self.service.set_away("krank", "2026-11-03")
        self.assertEqual(self.status()["history"]["streak"], 1)
        with self.assertRaisesRegex(ValueError, "PC aus"):
            self.service.set_away("krank", "2026-11-01")

    def test_days_with_the_pc_on_cannot_be_excused_afterwards(self):
        self.finish_day()
        self.at(3, 12)
        self.status()
        self.at(4, 12)
        self.assertEqual(self.status()["away"]["back_to"], "2026-11-04")
        with self.assertRaisesRegex(ValueError, "PC aus"):
            self.service.set_away("krank", "2026-11-03")

    def test_ill_again_and_again_stops_opening_the_sites(self):
        opened = []
        for day in range(2, 9):
            self.at(day, 12)
            self.status()
            self.ill()
            status = self.status()
            opened.append(status["open"]["rest"])
            self.assertTrue(status["checks"]["anki"]["optional"])
        self.assertEqual(opened, [True] * 5 + [False] * 2)

    def test_open_days_run_out_within_a_period(self):
        period = {"kind": "krank", "from": "2026-11-02", "until": "2026-11-04"}
        used = {f"2026-10-{day}": "krank" for day in (20, 21, 22)}
        today = dt.date(2026, 11, 2)
        self.assertEqual(rules.away_open_until(period, used, 5, today), "2026-11-03")
        self.assertEqual(rules.away_open_until(period, {**used, "2026-10-23": "krank", "2026-10-24": "krank"}, 5, today), None)
        self.assertEqual(rules.away_open_until(period, {day: "reise" for day in used}, 5, today), "2026-11-04")

    def test_a_planned_trip_waits_for_its_day_and_survives_the_rollover(self):
        self.service.set_away("reise", "2026-11-04", "2026-11-06")
        status = self.status()
        self.assertIsNone(status["away"]["current"])
        self.assertEqual(status["away"]["planned"]["from"], "2026-11-04")
        self.assertFalse(status["open"]["rest"])
        self.at(3, 12)
        self.status()
        self.at(4, 1, 5)
        self.assertTrue(self.status()["open"]["rest"])

    def test_falling_ill_leaves_a_planned_trip_alone(self):
        self.service.set_away("reise", "2026-11-04", "2026-11-08")
        self.ill(until="2026-11-03")
        self.assertEqual(self.status()["away"]["planned"]["until"], "2026-11-08")
        with self.assertRaisesRegex(ValueError, "4. 11."):
            self.service.set_away("krank", until="2026-11-04")
        self.service.end_away()
        self.assertIsNotNone(self.status()["away"]["planned"])
        self.service.end_away(planned=True)
        self.assertIsNone(self.status()["away"]["planned"])

    def test_going_on_longer_needs_no_new_wait(self):
        self.ill()
        self.at(2, 20)
        self.service.set_away("krank", until="2026-11-04")
        self.assertTrue(self.status()["open"]["rest"])
        self.assertEqual(self.status()["away"]["current"]["until"], "2026-11-04")

    def test_ill_first_and_then_travelling_waits_again(self):
        self.ill()
        self.assertTrue(self.status()["open"]["rest"])
        self.service.set_away("reise", until="2026-11-08")
        self.assertFalse(self.status()["open"]["rest"])
        self.later(16 * MINUTE)
        self.assertTrue(self.status()["open"]["rest"])

    def test_a_trip_entered_just_before_its_day_waits_too(self):
        self.at(3, 0, 59)
        self.service.set_away("reise", "2026-11-03", "2026-11-05")
        self.at(3, 1, 5)
        self.assertFalse(self.status()["open"]["rest"])
        self.later(10 * MINUTE)
        self.assertTrue(self.status()["open"]["rest"])

    def test_a_planned_trip_knows_the_days_of_the_one_before_it(self):
        self.service.set_away("reise", until="2026-11-15")
        self.service.set_away("reise", "2026-11-17", "2026-11-30")
        # 14 days now leave 7 of the 21 within 30 days.
        self.assertEqual(self.status()["away"]["planned"]["open_until"], "2026-11-23")

    def test_the_page_learns_when_the_open_days_are_used_up(self):
        self.assertEqual(self.status()["away"]["used_up"], [])
        for day in range(2, 7):
            self.at(day, 12)
            self.ill()
            self.status()
        self.at(7, 12)
        self.assertEqual(self.status()["away"]["used_up"], ["krank"])

    def test_a_trip_in_the_far_future_is_refused(self):
        for start in ("9999-12-31", "2028-01-01"):
            with self.assertRaisesRegex(ValueError, "ein Jahr"):
                self.service.set_away("reise", start, start)
        self.status()

    def test_bad_dates_are_refused(self):
        for kind, start, until, message in [
            ("urlaub", None, None, "krank oder auf Reise"), ("krank", "2026-11-03", None, "ab heute"),
            ("krank", None, "2026-11-05", "Höchstens 3"), ("reise", None, "2026-11-01", "vor dem Anfang"),
            ("reise", "2026-11-01", "2026-11-03", "Zurück"), ("reise", "morgen", None, "Datum"), ("reise", 5, None, "Datum"),
        ]:
            with self.subTest(kind=kind, start=start, until=until), self.assertRaisesRegex(ValueError, message):
                self.service.set_away(kind, start, until)

    def test_without_the_setting_there_is_no_away(self):
        service = self.make(away=None)
        self.assertIsNone(service.status(network=False)["away"])
        with self.assertRaises(ValueError):
            service.set_away("krank")

    def test_pending_jokers_come_back_when_the_day_is_free(self):
        self.service.use_joker("anki", "Fieber")
        self.service.set_away("krank")
        self.now += 14 * MINUTE + 50
        self.service._today()["jokers"][0]["active_from"] += HOUR
        self.later(MINUTE)
        self.assertEqual(self.status()["joker"]["left"], 3)


class AwayWeekTest(RulesBase):
    PROJECT = {"id": "projekt", "title": "Projekt", "type": "check", "per_week": 3}

    def setUp(self):
        super().setUp()
        self.service = self.make(custom_tasks=[self.PROJECT])

    def test_goal_shrinks_with_the_days_lost(self):
        monday = dt.date(2026, 11, 2)
        lost = {monday + dt.timedelta(days=n) for n in range(3)}
        self.assertEqual(rules.week_goal(3, set(), dt.date(2026, 11, 5)), (3, 4))
        self.assertEqual(rules.week_goal(3, lost, dt.date(2026, 11, 5)), (2, 4))
        self.assertEqual(rules.week_goal(7, lost, dt.date(2026, 11, 5)), (4, 4))
        self.assertEqual(rules.week_goal(1, {monday + dt.timedelta(days=n) for n in range(6)}, dt.date(2026, 11, 8)), (0, 1))

    def test_three_days_ill_lower_the_weekly_goal(self):
        self.finish_day()
        self.at(3, 12)
        self.service.set_away("krank", until="2026-11-05")
        self.at(6, 12)
        self.assertEqual(self.check("projekt")["detail"], "Heute frei (0/2 diese Woche)")

    def test_a_finished_day_is_not_lost_even_when_ill(self):
        for day in range(2, 7):
            self.at(day, 12)
            self.finish_day()
            self.service.set_away("krank")
            self.later(HOUR)
            self.anki = self.leetcode = DONE
            self.status()
        self.at(7, 12)
        self.anki = self.leetcode = OPEN
        self.assertIn("/3 diese Woche", self.check("projekt")["detail"])

    def test_entering_a_trip_makes_nothing_due_today(self):
        self.at(5, 12)
        self.assertTrue(self.check("projekt")["optional"])
        self.service.set_away("reise", "2026-11-07", "2026-11-08")
        self.assertTrue(self.check("projekt")["optional"])
        self.at(6, 12)
        self.assertEqual(self.check("projekt")["detail"][:14], "0/2 diese Woch")

    def test_weekly_chat_and_leetcode_use_the_same_goal(self):
        service = self.make(lernchat={"per_week": 5, "min_score": 0}, leetcode={"username": "x", "per_week": 5})
        self.service = service
        self.finish_day()
        self.at(3, 12)
        service.set_away("krank", until="2026-11-05")
        self.at(6, 12)
        self.assertIn("0/3 diese Woche", self.check("lernchat")["detail"])
        seen = []
        service.leetcode_check = service._read_leetcode
        from app import checks
        original, checks.check_leetcode = checks.check_leetcode, lambda *args: seen.append(args[2:]) or OPEN
        self.addCleanup(setattr, checks, "check_leetcode", original)
        self.status()
        self.assertEqual(seen, [(3, 3)])

    def test_review_missed_on_a_trip_is_not_made_up_for(self):
        self.service = self.make(wochenreview={"weekday": "so", "min_score": 0})
        self.at(6, 12)
        self.finish_day()
        self.service.set_away("reise", "2026-11-07", "2026-11-09")
        self.at(10, 12)
        self.assertNotIn("wochenreview", self.status()["checks"])
        self.at(15, 12)
        self.assertFalse(self.check("wochenreview")["done"])


class ProgressTest(RulesBase):
    def setUp(self):
        super().setUp()
        self.service = self.make(custom_tasks=[PIMSLEUR], reading={**CONFIG["reading"], "progress": PAGES})

    def lesson(self, number, *confirmed, note=""):
        return self.service.finish_task("pimsleur", note, number, None, confirmed)

    def pages(self, book, number, *confirmed):
        return self.service.finish_task("reading", "Raskolnikow gesteht", number, book, confirmed)

    def log(self):
        with open(self.service.log_path, encoding="utf-8") as file:
            return [json.loads(line) for line in file]

    def test_lesson_may_repeat_but_not_go_down(self):
        self.at(2, 12)
        self.assertEqual(self.lesson(9)["detail"], "Lektion 9")
        self.at(3, 12)
        self.assertEqual(self.check("pimsleur")["progress"], {"label": "Lektion", "per": None, "rule": "not_below", "max_step": 3,
                                                              "last": [{"name": None, "number": 9}]})
        self.lesson("9")
        self.at(4, 12)
        with self.assertRaisesRegex(ValueError, "Zuletzt war es Lektion 9, zurück geht es nicht. Neues Level"):
            self.lesson(8)
        self.lesson(11)
        self.assertEqual([entry["number"] for entry in self.log()], [9, 9, 11])

    def test_a_big_jump_asks_first(self):
        self.lesson(9)
        self.at(3, 12)
        with self.assertRaises(rules.ConfirmNeeded) as asked:
            self.lesson(90)
        self.assertEqual((str(asked.exception), asked.exception.reason), ("Von Lektion 9 auf 90, stimmt das?", "step"))
        self.lesson(90, "step")

    def test_a_typo_can_be_taken_back(self):
        self.lesson(9)
        self.at(3, 12)
        self.lesson(12)
        self.at(4, 12)
        with self.assertRaises(rules.ConfirmNeeded) as asked:
            self.lesson(11)
        self.assertEqual(asked.exception.reason, "typo")
        self.lesson(11, "typo")
        self.assertTrue(self.log()[-1]["corrected"])
        self.at(5, 12)
        with self.assertRaisesRegex(ValueError, "zurück geht es nicht"):
            self.lesson(8, "typo")

    def test_the_last_lesson_comes_from_earlier_notes(self):
        with open(self.service.log_path, "w", encoding="utf-8") as file:
            for day, note in (("2026-10-30", "Lektion 8"), ("2026-10-31", "lektion 9"), ("2026-11-01", "nix")):
                file.write(json.dumps({"day": day, "task": "pimsleur", "note": note}) + "\n")
        self.assertEqual(self.check("pimsleur")["progress"]["last"][0]["number"], 9)

    def test_a_page_from_before_the_update_still_works(self):
        self.assertEqual(self.lesson(None, note="Lektion 4")["detail"], "Lektion 4")
        with self.assertRaisesRegex(ValueError, "Welche Lektion"):
            self.at(3, 12)
            self.lesson(None, note="keine")

    def test_pages_must_grow_within_a_book(self):
        self.assertEqual(self.pages("Weiße Nächte", 64)["detail"], "Weiße Nächte, Seite 64: Raskolnikow gesteht")
        self.at(3, 12)
        for number in (64, 0, "x", -3, 10 ** 9):
            with self.subTest(number=number), self.assertRaises(ValueError):
                self.pages("Weiße Nächte", number)
        self.pages("weiße  nächte!", 84)
        self.assertEqual(self.check("reading")["progress"]["last"], [{"name": "Weiße Nächte", "number": 84}])

    def test_a_new_book_asks_and_is_marked(self):
        with self.assertRaisesRegex(ValueError, "Buch dazu"):
            self.pages("  ", 5)
        self.pages("Schuld und Sühne", 40)
        self.at(3, 12)
        with self.assertRaises(rules.ConfirmNeeded) as asked:
            self.pages("Der Spieler", 3)
        self.assertEqual(str(asked.exception), "Neues Buch? In „Schuld und Sühne“ warst du auf Seite 40.")
        self.pages("Der Spieler", 3, "subject")
        self.assertTrue(self.log()[-1]["new_subject"])
        self.assertNotIn("new_subject", self.log()[0])

    def test_reading_a_book_again_needs_its_own_title(self):
        self.pages("Der Spieler", 100)
        self.at(3, 12)
        self.pages("Der Spieler", 180)
        self.at(4, 12)
        with self.assertRaisesRegex(ValueError, r"„Der Spieler \(2\)“"):
            self.pages("Der Spieler", 5)
        self.pages("Der Spieler (2)", 5, "subject")

    def test_an_empty_number_field_is_not_filled_from_the_note(self):
        with self.assertRaisesRegex(ValueError, "Welche Seite"):
            self.service.finish_task("reading", "In 1984 lernt Winston die Partei hassen", "", "1984")
        self.service.finish_task("pimsleur", "Lektion 7")  # A page from before the update, without the field.
        self.assertEqual(self.log()[-1]["number"], 7)

    def test_bad_progress_fails_at_start(self):
        for progress in ({}, {"label": "Seite", "rule": "up"}, {"label": "Seite", "rule": "above", "max": 3}):
            with self.subTest(progress=progress), self.assertRaises(ValueError):
                validate_config({**CONFIG, "custom_tasks": [{**PIMSLEUR, "progress": progress}]})


class NoteCheckedTest(RulesBase):
    def setUp(self):
        super().setUp()
        self.service = self.make(self.ask, reading={**CONFIG["reading"], "check_note": True})
        self.service.start_task("reading")

    def finish(self, note, *confirmed):
        return self.service.finish_task("reading", note, confirmed=confirmed)

    def log(self):
        with open(self.service.log_path, encoding="utf-8") as file:
            return json.loads(file.readlines()[-1])

    def test_accepted_note_ends_the_task(self):
        self.assertTrue(self.check("reading")["checks_note"])
        self.assertTrue(self.finish("Kapitel drei gelesen")["done"])
        self.assertEqual(self.asked, ["Kapitel drei gelesen"])
        self.assertEqual(self.log(), {"day": "2026-11-02", "task": "reading", "note": "Kapitel drei gelesen"})

    def test_refused_note_leaves_it_open_and_is_not_asked_twice(self):
        self.verdict = (False, "Du schreibst, dass du nichts gelesen hast.")
        for note in ("nix gelesen", "Nix  gelesen"):
            with self.assertRaisesRegex(ValueError, "nichts gelesen hast") as refused:
                self.finish(note)
            self.assertNotIsInstance(refused.exception, rules.ConfirmNeeded)
        self.assertEqual(len(self.asked), 1)
        self.assertFalse(self.check("reading")["done"])

    def test_after_two_refusals_the_user_may_insist(self):
        self.verdict = (False, "Zu dünn.")
        with self.assertRaises(ValueError):
            self.finish("Kapitel drei")
        with self.assertRaises(rules.ConfirmNeeded) as asked:
            self.finish("Kapitel drei, ehrlich")
        self.assertEqual(asked.exception.reason, "dispute")
        self.finish("Kapitel drei, ehrlich", "dispute")
        self.assertEqual(self.log()["disputed"], "Zu dünn.")

    def test_insisting_at_once_does_not_work(self):
        self.verdict = (False, "Zu dünn.")
        with self.assertRaisesRegex(ValueError, "^Zu dünn.$"):
            self.finish("nix gelesen", "dispute")

    def test_without_claude_the_note_counts_only_after_ten_minutes(self):
        self.verdict = note_check.NoteCheckError("offline")
        with self.assertRaisesRegex(ValueError, "ab 12:10 zählt die Notiz auch ungeprüft"):
            self.finish("Kapitel drei gelesen")
        self.later(5 * MINUTE)
        with self.assertRaisesRegex(ValueError, "ab 12:10"):
            self.finish("Kapitel drei gelesen")
        self.later(5 * MINUTE)
        self.finish("Kapitel drei gelesen")
        self.assertTrue(self.log()["unchecked"])

    def test_short_before_the_day_ends_claude_is_not_asked(self):
        self.at(3, 0, 59)
        self.later(40)
        self.finish("Kapitel drei gelesen")
        self.assertEqual(self.asked, [])
        self.assertTrue(self.log()["unchecked"])

    def test_the_wait_for_claude_does_not_hold_the_lock(self):
        free = []

        def slow(title, question, note):
            other = threading.Thread(target=lambda: free.append(self.service.status(network=False)))
            other.start()
            other.join(5)
            return True, ""

        self.service.note_check = slow
        self.finish("Kapitel drei gelesen")
        self.assertEqual(len(free), 1)

    def test_other_tasks_are_not_sent(self):
        service = self.make(self.ask)
        service.start_task("reading")
        self.assertFalse(service.status(network=False)["checks"]["reading"]["checks_note"])
        service.finish_task("reading", "privat und kurz")
        self.assertEqual(self.asked, [])


class NoteCheckerTest(unittest.TestCase):
    @staticmethod
    def answer(text, **extra):
        return json.dumps({"is_error": False, "result": text, **extra})

    def test_answers(self):
        self.assertEqual(note_check.parse_answer(self.answer('{"ok": true, "grund": ""}')), (True, ""))
        self.assertEqual(note_check.parse_answer(self.answer('```json\n{"ok": false, "grund": "Zu kurz."}\n```')), (False, "Zu kurz."))

    def test_unusable_answers(self):
        for output in ("", "kaputt", "[]", self.answer("ja"), self.answer('{"ok": "ja"}'), self.answer("{}"),
                       self.answer("Limit erreicht", is_error=True), json.dumps({"result": None})):
            with self.subTest(output=output), self.assertRaises(note_check.NoteCheckError):
                note_check.parse_answer(output)

    def test_note_goes_through_stdin_and_never_into_the_command(self):
        calls = []

        def run(command, **options):
            calls.append((command, options))
            return SimpleNamespace(stdout=self.answer('{"ok": true}'))

        checker = note_check.NoteChecker({"model": "haiku", "timeout_seconds": 9}, sys.executable, run)
        self.assertEqual(checker("Lesen", "Was?", "--geheim"), (True, ""))
        command, options = calls[0]
        self.assertNotIn("--geheim", command)
        self.assertIn("--geheim", options["input"])
        self.assertEqual(options["timeout"], 9)
        self.assertNotEqual(os.path.abspath(options["cwd"]), ROOT)

    def test_failures_become_one_error(self):
        def slow(command, **options):
            raise subprocess.TimeoutExpired(command, 1)
        with self.assertRaises(note_check.NoteCheckError):
            note_check.NoteChecker({}, sys.executable, slow)("Lesen", "Was?", "x")


class StageTest(RulesBase):
    STAGE = {"name": "YouTube", "after": ["anki", "reading"], "sites": ["youtube.com"], "apps": ["com.youtube"]}

    def setUp(self):
        super().setUp()
        self.service = self.make(stages=[self.STAGE])

    def test_stage_opens_after_its_tasks_and_games_wait(self):
        self.anki = DONE
        status = self.status()
        self.assertEqual((status["stages"][0]["open"], status["stages"][0]["missing"]), (False, ["Lesen"]))
        self.assertEqual(status["open"], {"rest": False, "sites": [], "apps": []})
        self.read()
        status = self.status()
        self.assertEqual(status["open"], {"rest": False, "sites": ["youtube.com"], "apps": ["com.youtube"]})
        self.assertFalse(status["unlocked"])
        self.leetcode = DONE
        status = self.status()
        self.assertTrue(status["unlocked"] and status["open"]["rest"])

    def test_free_tasks_do_not_hold_a_stage_but_waived_ones_do(self):
        items = lambda **values: {"anki": {"title": "Anki", "done": False}, "reading": {"title": "Lesen", "done": False, **values}}
        self.assertEqual(rules.stage_missing(self.STAGE, items(optional=True)), ["Anki"])
        self.assertEqual(rules.stage_missing(self.STAGE, items(optional=True, waived=True)), ["Anki", "Lesen"])
        self.assertIsNone(rules.stage_missing({**self.STAGE, "after": ["reading"]}, items(optional=True)))
        self.assertIsNone(rules.stage_missing({**self.STAGE, "after": ["paper"]}, items()))

    def test_stage_without_any_of_its_tasks_needs_everything(self):
        self.service = self.make(stages=[{**self.STAGE, "after": ["sprachchat"]}], sprachchat={"per_week": 2, "paused": True})
        self.anki = DONE
        self.read()
        self.assertFalse(self.status()["stages"][0]["open"])
        self.leetcode = DONE
        self.assertTrue(self.status()["stages"][0]["open"])

    def test_bad_stages_fail_at_start(self):
        for stage in ({"name": "X"}, {**self.STAGE, "after": ["ankii"]}, {**self.STAGE, "domains": []}):
            with self.subTest(stage=stage), self.assertRaises(ValueError):
                validate_config({**CONFIG, "stages": [stage]})


class NightTest(RulesBase):
    NIGHT = {"from": "23:30", "until": "06:00", "skip": ["2026-11-03", "sa"]}

    def setUp(self):
        super().setUp()
        self.service = self.make(night=self.NIGHT, stages=[StageTest.STAGE])

    def active(self, *moment):
        return rules.night_active(rules.night_settings({"night": self.NIGHT}), dt.datetime(2026, 11, *moment))

    def test_hours_and_skipped_evenings(self):
        self.assertEqual([self.active(2, 23, 29), self.active(2, 23, 30), self.active(3, 5, 59), self.active(3, 6, 0)],
                         [False, True, True, False])
        self.assertEqual([self.active(3, 23, 45), self.active(4, 3, 0), self.active(4, 23, 45)], [False, False, True])
        self.assertEqual([self.active(7, 23, 45), self.active(8, 3, 0), self.active(8, 23, 45)], [False, False, True])

    def test_a_night_after_midnight_belongs_to_the_evening_before(self):
        night = rules.night_settings({"night": {"from": "0:30", "until": "6:00", "skip": ["fr"]}})
        self.assertFalse(rules.night_active(night, dt.datetime(2026, 11, 7, 1, 0)))
        self.assertTrue(rules.night_active(night, dt.datetime(2026, 11, 6, 1, 0)))
        self.assertFalse(rules.night_active(night, dt.datetime(2026, 11, 6, 0, 29)))

    def test_night_closes_what_the_day_has_opened(self):
        self.at(2, 23, 20)
        self.assertTrue(self.finish_day()["unlocked"])
        self.at(2, 23, 31)
        status = self.status()
        self.assertFalse(status["unlocked"])
        self.assertEqual(status["open"], {"rest": False, "sites": [], "apps": []})
        self.assertTrue(status["earned"]["all"])
        self.assertTrue(status["night"]["active"])
        self.assertEqual(self.day_result(2), "done")

    def test_the_phone_gets_the_skipped_evenings_as_dates(self):
        skip = self.status()["night"]["skip"]
        self.assertEqual(skip[:3], ["2026-11-03", "2026-11-07", "2026-11-14"])

    def test_bad_times_fail_at_start(self):
        for night in ({"from": "23:30"}, {"from": "24:00", "until": "06:00"}, {"from": "06:00", "until": "6:00"},
                      {"from": "23:30", "until": "06:00", "skip": ["samstag"]}):
            with self.subTest(night=night), self.assertRaises(ValueError):
                validate_config({**CONFIG, "night": night})

    def test_tray_warns_once_before_the_night(self):
        self.at(2, 20)
        status = self.finish_day()
        warned, at = set(), lambda *moment: dt.datetime(2026, 11, *moment)
        self.assertFalse(tray.night_warning_due(at(2, 23, 19), status, warned))
        self.assertTrue(tray.night_warning_due(at(2, 23, 20), status, warned))
        self.assertFalse(tray.night_warning_due(at(2, 23, 21), status, warned))
        self.assertFalse(tray.night_warning_due(at(3, 23, 25), {**status, "day": "2026-11-03"}, warned))
        locked = {**status, "day": "2026-11-04", "unlocked": False, "open": {"rest": False, "sites": [], "apps": []}}
        self.assertFalse(tray.night_warning_due(at(4, 23, 25), locked, warned))


class HistoryDetailTest(RulesBase):
    def test_times_and_open_tasks_are_kept(self):
        self.at(2, 9, 30)
        self.anki = DONE
        self.status()
        self.at(2, 19, 5)
        self.read()
        self.status()
        entry = self.service.state["history"]["2026-11-02"]
        self.assertEqual(entry["times"], {"anki": "09:30", "reading": "19:05"})
        self.assertEqual((entry["open"], entry["joker_ids"]), (["leetcode"], []))

    def test_a_day_with_nothing_done_is_kept_and_breaks_the_streak(self):
        self.finish_day()
        self.at(3, 12)
        self.status()
        self.assertEqual(self.service.state["history"]["2026-11-03"]["result"], "open")
        self.at(4, 12)
        history_now = self.status()["history"]
        self.assertEqual((history_now["streak"], history_now["week"]["missed"]), (0, 1))

    def test_patterns(self):
        entry = lambda result, times, **extra: {"result": result, "times": times, "open": [], "joker_ids": [], **extra}
        days = {
            "2026-10-05": entry("done", {"anki": "08:00"}),  # more than four weeks ago
            "2026-10-26": entry("done", {"anki": "08:00", "paper": "00:20"}),
            "2026-10-27": entry("partial", {"anki": "10:00"}, open=["paper"]),
            "2026-10-28": entry("done", {"anki": "23:00"}, joker_ids=["paper"]),
            "2026-10-29": entry("away", {}),
            "2026-10-30": {"result": "done"},  # from before the times were kept
            "2026-11-02": entry("open", {}, open=["anki", "paper"]),
            "2026-11-03": entry("partial", {"anki": "09:00"}, open=["paper"]),  # today
        }
        found = history.patterns(days, dt.date(2026, 11, 3), 1)
        self.assertEqual(found["days"], 4)
        self.assertEqual(found["tasks"]["anki"], {"done": 3, "joker": 0, "open": 1, "typical": "10:00"})
        self.assertEqual(found["tasks"]["paper"], {"done": 1, "joker": 1, "open": 2, "typical": "00:20"})
        self.assertEqual(found["weekdays"]["Mo"], {"days": 2, "open": 2})


class RulesServerTest(RulesBase):
    def setUp(self):
        super().setUp()
        self.service = self.make(custom_tasks=[PIMSLEUR], stages=[StageTest.STAGE], night=NightTest.NIGHT)
        self.pc = self.serve()
        self.phone = self.serve(token="geheim", phone={"blocked_apps": ["a", "b"], "game_apps": ["b"]})

    def serve(self, **options):
        server = LockServer(self.service, os.path.join(ROOT, "extension"), port=0, **options)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def request(self, server, method, path, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        headers = {"Authorization": "Bearer geheim"} if server.token else {"Origin": EXTENSION_ORIGIN}
        connection.putrequest(method, path, skip_host=True)
        raw = json.dumps(body).encode() if body is not None else b""
        for name, value in {"Host": "127.0.0.1:47615", "Content-Length": str(len(raw)), **headers}.items():
            connection.putheader(name, value)
        connection.endheaders(raw)
        response = connection.getresponse()
        payload = json.loads(response.read())
        connection.close()
        return response.status, payload

    def test_joker_can_be_taken_back(self):
        self.assertEqual(self.request(self.pc, "POST", "/tasks/anki/joker", {"reason": "Zahnarzt"})[1]["pending_minutes"], 15)
        self.assertEqual(self.request(self.pc, "POST", "/tasks/anki/joker-cancel", {})[1]["left"], 3)

    def test_a_doubt_comes_back_as_a_question(self):
        self.request(self.pc, "POST", "/tasks/pimsleur/finish", {"note": "", "number": 9})
        self.at(3, 12)
        code, answer = self.request(self.pc, "POST", "/tasks/pimsleur/finish", {"number": "90"})
        self.assertEqual((code, answer["confirm"]), (400, "step"))
        code, answer = self.request(self.pc, "POST", "/tasks/pimsleur/finish", {"number": "90", "confirmed": ["step"]})
        self.assertEqual((code, answer["done"]), (200, True))

    def test_wrong_types_are_refused(self):
        for body in ({"note": 5}, {"note": "x", "number": [1]}, {"note": "x", "subject": {}}, {"note": "x", "confirmed": "step"}):
            with self.subTest(body=body):
                self.assertEqual(self.request(self.pc, "POST", "/tasks/pimsleur/finish", body)[0], 400)
        for body in ({}, {"kind": ["krank"]}, {"kind": "krank", "until": 7}):
            with self.subTest(body=body):
                self.assertEqual(self.request(self.pc, "POST", "/away", body)[0], 400)

    def test_away_from_the_phone(self):
        code, away = self.request(self.phone, "POST", "/away", {"kind": "krank", "until": "2026-11-03"})
        self.assertEqual((code, away["current"]["kind"], away["current"]["active"]), (200, "krank", False))
        self.later(HOUR)
        status = self.request(self.phone, "GET", "/status")[1]
        self.assertTrue(status["away"]["current"]["open"])
        self.assertEqual(status["away"]["current"]["open_until"], "2026-11-03")
        self.assertEqual(status["phone"]["game_apps"], ["b"])
        self.assertIsNone(self.request(self.phone, "POST", "/away/end", {})[1]["current"])
        self.assertEqual(self.request(self.phone, "POST", "/away/end", {})[0], 400)

    def test_the_extension_can_ask_without_the_network(self):
        calls = []
        self.service.leetcode_check = lambda user, start: calls.append(1) or OPEN
        self.request(self.pc, "GET", "/status?network=0")
        self.assertEqual(calls, [])
        self.request(self.pc, "GET", "/status")
        self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
