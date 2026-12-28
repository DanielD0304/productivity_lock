"""Fixed study days: the usual ones, a week planned in the Wochenreview, and what may still be changed."""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import chat  # noqa: E402
from app import checks, history, rules, todos, tray, weekplan  # noqa: E402
from app.pages import Pages  # noqa: E402
from app.service import LockService  # noqa: E402

OPEN = {"done": False, "detail": "offen", "error": None}
STUDY = {"id": "selbststudium", "title": "Selbststudium", "type": "timer", "minutes": 120, "weekdays": ["mo", "di"]}
PIMSLEUR = {"id": "pimsleur", "title": "Pimsleur", "type": "timer", "minutes": 30, "min_note_chars": 0, "skip_timer": True,
            "progress": {"label": "Lektion", "rule": "not_below", "max_step": 3}}
CONFIG = {"day_rollover_hour": 1, "anki": {"profile": "x", "decks": ["A"], "minutes": 10},
          "leetcode": {"username": "someone"}, "reading": {"minutes": 0, "min_note_chars": 5},
          "joker": {"per_week": 3, "delay_minutes": 15}, "custom_tasks": [STUDY, PIMSLEUR]}
MONDAY = dt.date(2027, 1, 18)


class WeekPlanBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, "wochenplan.json")

    def plan(self, days, today, week=None):
        return chat.plan_week(CONFIG, self.path, "selbststudium", days, week, today)

    def service(self, day):
        self.now = dt.datetime.combine(day, dt.time(12)).timestamp()
        return LockService(CONFIG, self.dir, clock=lambda: self.now, anki_check=lambda now, task: OPEN,
                           leetcode_check=lambda user, start: OPEN)


class WeekPlanTest(WeekPlanBase):
    def test_on_sunday_the_next_week_is_planned(self):
        self.plan(["di", "fr"], MONDAY - dt.timedelta(days=1))
        due = [n for n in range(7) if "selbststudium" in self.service(MONDAY + dt.timedelta(days=n)).status()["checks"]]
        self.assertEqual(due, [1, 4])
        self.assertIn("selbststudium", self.service(MONDAY + dt.timedelta(days=7)).status()["checks"])

    def test_the_plan_holds_from_the_next_day_without_a_restart(self):
        service = self.service(MONDAY)
        service.status()
        self.plan(["mi"], MONDAY)
        self.now += 86400
        self.assertNotIn("selbststudium", service.status()["checks"])
        self.now += 86400
        self.assertIn("selbststudium", service.status()["checks"])

    def test_today_and_past_days_stay_as_they_were(self):
        tuesday = MONDAY + dt.timedelta(days=1)
        self.assertEqual(self.plan([], tuesday), [0, 1])
        self.assertEqual(self.plan(["mo", "do"], MONDAY - dt.timedelta(days=1)), [0, 3])
        self.assertEqual(self.plan(["mi", "di"], tuesday), [0, 2])
        with self.assertRaisesRegex(ValueError, "vorbei"):
            self.plan(["fr"], MONDAY + dt.timedelta(days=7), week=MONDAY)

    def test_mistakes_are_named_and_change_nothing(self):
        with self.assertRaisesRegex(ValueError, "montag"):
            self.plan(["montag"], MONDAY)
        with self.assertRaisesRegex(ValueError, "keine festen Tage"):
            chat.plan_week(CONFIG, self.path, "pimsleur", ["mo"], None, MONDAY)
        self.assertFalse(os.path.exists(self.path))

    def test_a_broken_plan_means_the_usual_days(self):
        for text in ("kaputt", "[]", '{"selbststudium": 3}', '{"selbststudium": {"2027-01-18": 5}}'):
            with open(self.path, "w", encoding="utf-8") as file:
                file.write(text)
            self.assertIn("selbststudium", self.service(MONDAY).status()["checks"], text)

    def test_old_weeks_are_forgotten(self):
        self.plan(["fr"], MONDAY)
        self.plan(["do"], MONDAY + dt.timedelta(days=7))
        with open(self.path, encoding="utf-8") as file:
            self.assertEqual(json.load(file), {"selbststudium": {"2027-01-25": ["mo", "do"]}})

    def test_the_review_shows_the_days(self):
        self.plan(["di", "fr"], MONDAY)
        week = chat.week_view(CONFIG, self.dir, MONDAY)[0]
        shown = [chat.dt.date.fromisoformat(day["day"]).weekday() for day in week["days"] if day["items"]]
        self.assertEqual((shown, week["daily"]), ([0, 1, 4], ["Anki", "LeetCode", "Lesen", "Pimsleur"]))


class SkipTimerTest(WeekPlanBase):
    def test_done_without_the_timer(self):
        service = self.service(MONDAY)
        self.assertTrue(service.status()["checks"]["pimsleur"]["can_skip"])
        self.assertEqual(service.finish_task("pimsleur", "", 9)["detail"], "Lektion 9")
        self.now += 86400
        service.start_task("pimsleur")
        with self.assertRaisesRegex(ValueError, "Lektion"):
            service.finish_task("pimsleur", "", "")
        with self.assertRaisesRegex(ValueError, "9"):
            service.finish_task("pimsleur", "", 8)
        self.assertTrue(service.finish_task("pimsleur", "", 10)["done"])

    def test_other_timers_still_have_to_run(self):
        service = self.service(MONDAY)
        self.assertFalse(service.status()["checks"]["selbststudium"]["can_skip"])
        with self.assertRaisesRegex(ValueError, "noch nicht abgelaufen"):
            service.finish_task("selbststudium", "K07 sitzt")


def day(n):
    return MONDAY + dt.timedelta(days=n)


class FixedDayRuleTest(unittest.TestCase):
    """rules.fixed_day_state for a task on Tuesday and Saturday."""

    def states(self, made=(), lost=(), days=(1, 5)):
        return [rules.fixed_day_state(days, {day(n) for n in lost}, {day(n) for n in made if n <= today}, day(today))["state"]
                for today in range(7)]

    def test_due_on_its_days_only(self):
        self.assertEqual(self.states(made=(1, 5)), ["free", "done", "free", "free", "free", "done", "reached"])

    def test_a_missed_day_comes_back_at_the_end_of_the_week_only(self):
        self.assertEqual(self.states(made=(5,)), ["free", "due", "free", "free", "free", "done", "late"])
        self.assertEqual(self.states(), ["free", "due", "free", "free", "free", "due", "late"])

    def test_done_ahead_frees_the_next_day(self):
        self.assertEqual(self.states(made=(0,)), ["done", "free", "free", "free", "free", "due", "late"])
        self.assertEqual(self.states(made=(0, 2))[3:], ["reached"] * 4)

    def test_a_lost_day_is_not_made_up_for(self):
        self.assertEqual(self.states(lost=(1,)), ["free", "free", "free", "free", "free", "due", "late"])
        self.assertEqual(self.states(lost=(1,), made=(5,))[6], "reached")
        self.assertEqual(self.states(lost=(1, 5)), ["reached"] * 7)
        self.assertEqual(self.states(lost=(6,))[6], "free")  # Nothing is due on a holiday.

    def test_the_next_day(self):
        self.assertEqual(rules.next_fixed_day([1, 5], set(), set(), day(2)), day(5))
        self.assertEqual(rules.next_fixed_day([1], set(), set(), day(2)), day(6))
        self.assertIsNone(rules.next_fixed_day([1], set(), {day(1)}, day(2)))


class FixedDaysTest(unittest.TestCase):
    """Weekly tasks with fixed days on the checklist: a timer, LeetCode and a chat."""
    PAPER = {"id": "paper", "title": "Paper", "type": "check", "per_week": 2, "weekdays": ["sa", "di"]}
    CONFIG = {**CONFIG, "leetcode": {"username": "someone", "per_week": 2, "weekdays": ["fr", "so"]},
              "sprachchat": {"per_week": 1, "weekdays": ["fr"], "min_score": 0.7, "languages": {"no": "Norwegisch"}},
              "wochenreview": {"weekday": "so", "min_score": 0}, "holidays": ["2027-01-23"], "holiday_tasks": ["anki"],
              "custom_tasks": [PAPER, STUDY]}

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.solved, self.offline = [], False
        self.service = self.make(self.CONFIG)
        self.at(-1)
        self.log("wochenreview", subject="woche", mode="review")
        self.at(0)

    def make(self, config):
        self.now = dt.datetime.combine(MONDAY, dt.time(12)).timestamp()
        return LockService(config, self.dir, clock=lambda: self.now, anki_check=lambda now, task: {**OPEN, "done": True},
                           leetcode_check=self.leetcode)

    def leetcode(self, user, start):
        if self.offline:
            raise OSError("kein Netz")
        return {**OPEN, "done": start.date().isoformat() in self.solved, "made": list(self.solved)}

    def at(self, n):
        self.now = dt.datetime.combine(day(n), dt.time(12)).timestamp()

    def due(self):
        checks_ = self.service.status()["checks"]
        return [task_id for task_id, item in checks_.items() if not item["done"] and not item.get("optional") and task_id != "reading"]

    def log(self, name, **entry):
        with open(os.path.join(self.dir, f"{name}.jsonl"), "a", encoding="utf-8") as file:
            file.write(json.dumps({"at": dt.datetime.fromtimestamp(self.now).isoformat(), "score": 1, **entry}) + "\n")

    def test_each_day_asks_for_its_own_tasks(self):
        found = []
        for n in range(5):
            self.at(n)
            found.append(self.due())
            if n == 1:
                self.service.finish_task("paper", "Kapitel zwei")
        self.assertEqual(found, [["selbststudium"], ["paper", "selbststudium"], [], [], ["leetcode", "sprachchat"]])

    def test_the_page_says_when_a_free_task_is_due(self):
        paper = self.service.status()["checks"]["paper"]
        self.assertEqual((paper["optional"], paper["detail"]), (True, "Heute frei, am Dienstag dran (0/1 diese Woche)"))
        self.at(1)
        self.assertTrue(self.service.status()["checks"]["paper"]["detail"].startswith("0/1 diese Woche: heute dran."))

    def test_a_holiday_drops_its_fixed_day(self):
        self.at(1)
        self.service.finish_task("paper", "Kapitel zwei")
        for n in (5, 6):
            self.at(n)
            self.assertNotIn("paper", self.due())

    def test_leetcode_counts_what_was_solved_with_the_pc_off_and_needs_no_network_on_free_days(self):
        self.offline = True
        self.assertNotIn("leetcode", self.due())
        self.at(4)
        self.assertIn("leetcode", self.due())
        self.offline, self.solved = False, [day(2).isoformat()]
        self.now += 300
        self.assertNotIn("leetcode", self.due())
        self.at(6)
        self.assertIn("leetcode", self.due())
        self.solved.append(day(6).isoformat())
        self.now += 300
        self.assertEqual(self.service.status()["checks"]["leetcode"]["detail"], "offen (2/2 diese Woche)")

    def test_a_weak_chat_does_not_count(self):
        self.at(4)
        self.log("sprachchat", subject="no", mode="lernen", score=0.2)
        self.assertIn("zu schwach", self.service.status()["checks"]["sprachchat"]["detail"])
        self.assertIn("sprachchat", self.due())
        self.log("sprachchat", subject="no", mode="lernen", score=0.9)
        self.assertEqual(self.service.status()["checks"]["sprachchat"]["detail"], "Heute erledigt (1/1 diese Woche)")

    def test_a_trip_drops_the_days_it_covers(self):
        config = {**self.CONFIG, "holidays": [], "away": {"reise": {}}, "joker": {"per_week": 3}}
        self.service = self.make(config)
        self.service.set_away("reise", day(4).isoformat(), day(5).isoformat())
        self.at(1)
        self.assertEqual(self.service.status()["checks"]["paper"]["detail"][:16], "0/1 diese Woche:")
        self.service.finish_task("paper", "Kapitel zwei")
        self.at(4)
        self.assertTrue(self.service.status()["checks"]["leetcode"]["waived"])
        self.at(6)
        self.assertEqual(self.due(), ["leetcode", "wochenreview"])

    def test_replanned_for_one_week(self):
        chat.plan_week(self.CONFIG, os.path.join(self.dir, "wochenplan.json"), "paper", ["mi"], None, MONDAY)
        found = []
        for n in (1, 2, 8):
            self.at(n)
            found.append("paper" in self.due())
        self.assertEqual(found, [False, True, True])
        with self.assertRaisesRegex(ValueError, "Feiertag"):
            chat.plan_week(self.CONFIG, os.path.join(self.dir, "wochenplan.json"), "leetcode", ["sa"], None, MONDAY)

    def test_per_week_has_to_fit_the_days(self):
        with self.assertRaisesRegex(ValueError, "per_week"):
            self.make({**self.CONFIG, "custom_tasks": [{**self.PAPER, "per_week": 3}]})

    def test_the_week_on_the_page_matches_the_checklist(self):
        self.log("wochenreview", subject="woche", mode="todo", weak=["Koffer packen bis Mi 20.1.", "Mama anrufen"])
        expected = [[item["id"] for item in day_["items"]] for day_ in self.weeks()[0]["days"]]
        found = []
        for n in range(7):
            self.at(n)
            found.append(self.due())
            for task_id in found[-1]:
                self.do(task_id)
        self.assertEqual(found, expected)
        self.assertEqual(self.weeks()[0]["daily"], ["Anki", "Lesen"])
        self.assertEqual({item["state"] for day_ in self.weeks()[0]["days"] for item in day_["items"]}, {"done"})
        self.assertEqual([item["id"] for item in self.weeks()[1]["days"][5]["items"]], ["paper"])

    def do(self, task_id):
        if task_id == "leetcode":
            self.solved.append(dt.datetime.fromtimestamp(self.now).date().isoformat())
        elif task_id in ("sprachchat", "wochenreview"):
            self.log(task_id, subject="no" if task_id == "sprachchat" else "woche", mode="lernen")
        elif task_id.startswith("vorhaben-"):
            self.service.finish_todo(task_id)
        elif task_id == "selbststudium":
            self.service.start_task(task_id)
            self.now += 7300
            self.service.finish_task(task_id, "Kapitel zwei")
        else:
            self.service.finish_task(task_id, "Kapitel zwei")
        self.now += 300
        self.service.status()

    def weeks(self):
        return self.service.weeks(self.service.status()["checks"])

    def test_missed_days_show_and_come_back(self):
        self.at(1)
        self.service.status()
        self.at(2)
        week = self.weeks()[0]["days"]
        self.assertEqual([(item["id"], item["state"]) for item in week[1]["items"]], [("paper", "open"), ("selbststudium", "open")])
        self.assertEqual((week[0]["known"], week[5]["free"]), (False, "feiertag"))
        self.assertIn("paper", [item["id"] for item in week[6]["items"]])


class TodoTest(unittest.TestCase):
    SINCE = dt.date(2026, 12, 27)

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, "wochenreview.jsonl")
        self.now = dt.datetime(2026, 12, 27, 14)
        self.service = LockService(CONFIG, self.dir, clock=lambda: self.now.timestamp(), anki_check=lambda now, task: OPEN,
                                   leetcode_check=lambda user, start: OPEN)
        self.pages = Pages(CONFIG, ROOT, self.dir, now=lambda: self.now)

    def shown(self):
        return {item["title"]: item["detail"] for item in self.service.status()["checks"].values() if item["kind"] == "todo"}

    def test_the_day_in_the_text(self):
        for text, expected in (("Paper: eine Session am Di 29.12. um 18 Uhr", "2026-12-29"), ("bis So 03.01. den Rest packen", "2027-01-03"),
                               ("30.12. Keller", "2026-12-30"), ("Abgabe bis 5. 1.", "2027-01-05"), ("Miete zum 1.2.2027", "2027-02-01"),
                               ("Vom Mi 30.12. alles bis Fr 1.1.", "2027-01-01"), ("Kapitel 3.1. lesen", None), ("Version 1.2.3 am Laptop", None),
                               ("Nachtrag bis 31.2.", None), ("Mama anrufen", None)):
            due = todos.due_day(text, self.SINCE)
            self.assertEqual(due.isoformat() if due else None, expected, text)

    def test_due_on_its_day_and_until_it_is_ticked(self):
        self.pages.add_todo("Koffer packen bis Mi 30.12.")
        self.pages.add_todo("Mama anrufen")
        self.assertEqual(self.shown(), {})
        self.now += dt.timedelta(days=3)
        self.assertEqual(self.shown(), {"Koffer packen bis Mi 30.12.": "Vorhaben, heute dran"})
        self.assertEqual([todo["text"] for todo in self.pages.side()["todos"]], ["Mama anrufen"])
        self.now += dt.timedelta(days=1)
        self.assertEqual(self.shown(), {"Koffer packen bis Mi 30.12.": "Vorhaben, offen seit Mittwoch, 30. 12."})
        task_id = todos.todo_id("Koffer packen bis Mi 30.12.")
        self.assertFalse(self.service.status()["unlocked"])
        self.service.finish_todo(task_id)
        self.assertTrue(self.service.status()["checks"][task_id]["done"])
        self.now += dt.timedelta(days=1)
        self.assertEqual(self.shown(), {})
        with self.assertRaisesRegex(ValueError, "nicht mehr offen"):
            self.service.finish_todo(task_id)

    def test_a_joker_excuses_it_for_one_day(self):
        self.pages.add_todo("Koffer packen bis So 27.12.")
        task_id = todos.todo_id("Koffer packen bis So 27.12.")
        self.service.use_joker(task_id, "Zahnarzt")
        self.now += dt.timedelta(minutes=16)
        self.assertTrue(self.service.status()["checks"][task_id]["joker_used"])
        self.now += dt.timedelta(days=1)
        self.assertFalse(self.service.status()["checks"][task_id]["done"])

    def move(self, text, to):
        return todos.move(self.path, self.now, 1, text, dt.date.fromisoformat(to))

    def test_moving(self):
        self.pages.add_todo("Umzug: bis Mi 30.12. die Hälfte packen")
        self.pages.add_todo("Mama anrufen")
        self.pages.add_todo("27.12. Keller")
        self.assertEqual(self.move("Umzug: bis Mi 30.12. die Hälfte packen", "2027-01-02"), "Umzug: bis Sa 2.1. die Hälfte packen")
        self.assertEqual(self.move("mama anrufen", "2026-12-28"), "Mama anrufen am Mo 28.12.")
        with self.assertRaisesRegex(ValueError, "Joker"):
            self.move("27.12. Keller", "2026-12-30")
        with self.assertRaisesRegex(ValueError, "nach heute"):
            self.move("Mama anrufen am Mo 28.12.", "2026-12-27")
        with self.assertRaisesRegex(ValueError, "nicht offen"):
            self.move("Mama", "2026-12-30")
        self.now += dt.timedelta(days=1)
        self.assertEqual(self.move("27.12. Keller", "2026-12-30"), "Mi 30.12. Keller")
        self.assertEqual(self.shown(), {"Mama anrufen am Mo 28.12.": "Vorhaben, heute dran"})  # Moved is not done.

    def test_named_again_in_the_next_review_it_keeps_its_day(self):
        self.pages.add_todo("Koffer packen bis Mi 30.12.")
        self.now += dt.timedelta(days=7)
        with open(self.path, "a", encoding="utf-8") as file:
            file.write(json.dumps({"at": self.now.isoformat(), "subject": "woche", "mode": "review", "score": 1,
                                   "weak": ["Koffer packen bis Mi 30.12."]}) + "\n")
        self.assertEqual(todos.read(self.path, 1)[0]["due"], dt.date(2026, 12, 30))

    def test_no_pattern_and_no_notification_that_is_too_long(self):
        self.pages.add_todo("Sehr lange Aufgabe " * 9 + "bis 27.12.")
        self.assertLessEqual(max(map(len, tray.open_tasks(self.service.status()))), tray.MAX_TITLE_CHARS)
        entry = {"result": "partial", "times": {todos.todo_id("a"): "12:00", "anki": "13:00"}, "open": [todos.todo_id("b")]}
        self.assertEqual(list(history.patterns({"2026-12-26": entry}, self.SINCE, 1)["tasks"]), ["anki"])


class DayRepoTest(unittest.TestCase):
    """The repository planned for a day is shown; which repositories count stays the same."""
    PROJECT = {"id": "projekt", "title": "Projekt", "type": "github", "username": "me", "per_week": 2, "weekdays": ["fr", "sa"],
               "repos": ["me/open", "me/thesis"], "suggestions": ["open: a", "thesis: b", "open: c"], "day_repos": {"sa": "me/thesis"}}
    FRIDAY = MONDAY + dt.timedelta(days=4)

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def status(self, day, **changes):
        now = dt.datetime.combine(day, dt.time(12)).timestamp()
        service = LockService({**CONFIG, "custom_tasks": [{**self.PROJECT, **changes}]}, self.dir, clock=lambda: now,
                              anki_check=lambda now, task: OPEN, leetcode_check=lambda user, start: OPEN)
        service._run_remote = lambda task, today: OPEN
        items = service.status()["checks"]
        return items["projekt"], service.weeks(items)

    def test_the_week_plan_names_it_on_its_day(self):
        _, weeks = self.status(self.FRIDAY)
        titles = [[item["title"] for item in day["items"] if item["id"] == "projekt"] for day in weeks[0]["days"]]
        self.assertEqual(titles[4:6], [["Projekt"], ["Projekt: thesis"]])

    def test_the_task_names_it_with_an_idea_from_it(self):
        saturday, weeks = self.status(self.FRIDAY + dt.timedelta(days=1))
        self.assertEqual((saturday["title"], saturday["hint"]), ("Projekt", "Heute geplant: thesis. Idee: b"))
        self.assertIn("Projekt: thesis", [item["title"] for item in weeks[0]["days"][5]["items"]])

    def test_without_an_idea_or_on_another_day(self):
        saturday, _ = self.status(self.FRIDAY + dt.timedelta(days=1), suggestions=["open: a"])
        self.assertEqual(saturday["hint"], "Heute geplant: thesis")
        self.assertTrue(self.status(self.FRIDAY)[0]["hint"].startswith("Idee für heute: "))

    def test_mistakes_fail_at_start(self):
        for planned in ({"samstag": "me/thesis"}, {"sa": "me/typo"}, {"sa": 1}, ["sa"]):
            with self.assertRaisesRegex(ValueError, "day_repos", msg=str(planned)):
                self.status(self.FRIDAY, day_repos=planned)


class ChosenReposTest(unittest.TestCase):
    def test_only_the_chosen_repos_count(self):
        event = {"type": "PushEvent", "repo": {"name": "me/lock"}, "created_at": "2027-01-18T12:00:00Z"}
        start = dt.datetime(2027, 1, 18, 1)
        self.assertFalse(checks.parse_github([event], start, only=["me/paper"])["done"])
        self.assertTrue(checks.parse_github([event, {**event, "repo": {"name": "me/paper"}}], start, only=["me/paper"])["done"])


if __name__ == "__main__":
    unittest.main()
