"""The week: goal, bonus, the one draw, pots, the month's limit and routes."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from app import week as week_module  # noqa: E402
import test_lock  # noqa: E402
import test_pomodoro  # noqa: E402
import test_study  # noqa: E402

MONDAY = "2026-10-26"  # The clock starts on Saturday, 2026-10-31, 12:00.
HOUR = 3600


class Fixed:
    def __init__(self, value):
        self.value = value

    def random(self):
        return self.value


class WeekTest(test_study.ServiceBase):
    def make_service(self):
        return test_study.study_service(self, test_pomodoro.CONFIG)

    def focus(self, hours, day="2026-10-31", category="s:ml"):
        self.service.sessions.append({"id": os.urandom(4).hex(), "day": day, "start": 0, "seconds": round(hours * HOUR),
                                      "full": True, "category": category, "todo": None, "title": "ML"})
        self.service._save_sessions()

    def settings(self, **changes):
        return self.service.set_week_settings({
            "goal": 8, "bonus": 5, "cap": 40, "gifts": ["Kaffee", "Essen", "Kino"], "euros": [2, 5, 15],
            "pot": "Kopfhörer", "target": 200, "saved": 0, "fun": 0, **changes})

    def test_only_focus_on_subjects_counts(self):
        self.focus(3)
        self.focus(4, category="todo")
        self.focus(4, category="none")
        self.focus(2, day="2026-10-25")
        data = self.service.week()
        self.assertEqual((data["seconds"], data["week"], data["reached"]), (3 * HOUR, MONDAY, False))
        self.assertEqual(data["before_seconds"], 0)  # Last Sunday is after last Saturday.
        self.assertEqual(data["parts"][5], {"ml": 3 * HOUR})
        self.assertEqual(self.service.week("2026-10-25")["seconds"], 2 * HOUR)

    def test_the_running_phase_counts(self):
        self.service.control_pomodoro("target", {"subject": "robotik"})
        self.service.control_pomodoro("start", {})
        self.clock.advance(600)
        self.assertEqual(self.service.week()["seconds"], 600)
        self.assertEqual(self.service.status(network=False)["week"]["seconds"], 600)

    def test_no_draw_before_the_goal(self):
        self.focus(7.9)
        for monday in (MONDAY, "2026-10-19", None, 5):
            with self.assertRaises(ValueError):
                self.service.draw_week(monday)
        self.assertEqual(self.service.week()["open"], [])

    def test_goal_gives_the_bonus_once_and_the_pot_grows_when_ticked_off(self):
        self.focus(8)
        self.service.week()
        data = self.service.week()
        self.assertEqual([(item["euro"], item["pot"]) for item in data["open"]], [(5, "ziel")])
        self.assertEqual((data["month"]["given"], data["pots"]["ziel"]["balance"]), (5, 0))
        data = self.service.finish_week_item(data["open"][0]["id"])
        self.assertEqual((data["open"], data["pots"]["ziel"]["balance"], data["month"]["given"]), ([], 5, 5))
        with self.assertRaises(ValueError):
            self.service.finish_week_item("00000000")

    def test_one_draw_per_week_that_survives_a_restart(self):
        self.focus(8)
        self.service.week_random = Fixed(0.1)
        first = self.service.draw_week(MONDAY)
        self.assertEqual(first["draw"]["won"]["gift"], "Lieblingskaffee")
        self.service = self.make_service()
        self.service.week_random = Fixed(0.99)
        again = self.service.draw_week(MONDAY)
        self.assertEqual(again["draw"], first["draw"])
        self.assertEqual(sum("gift" in item for item in again["open"]), 1)
        self.assertIsNone(again["pending"])

    def test_money_waits_for_its_pot(self):
        self.focus(8)
        self.service.week_random = Fixed(0.99)
        data = self.service.draw_week(MONDAY)
        self.assertEqual((data["draw"]["won"]["euro"], data["pending"], data["month"]["given"]), (15, MONDAY, 20))
        with self.assertRaises(ValueError):
            self.service.choose_pot(MONDAY, "konto")
        data = self.service.choose_pot(MONDAY, "spass")
        self.assertEqual((data["open"][-1]["euro"], data["open"][-1]["pot"], data["pending"]), (15, "spass", None))
        with self.assertRaises(ValueError):
            self.service.choose_pot(MONDAY, "ziel")

    def test_more_focus_gives_better_odds_up_to_the_top(self):
        for hours, odds in ((8, [70, 25, 5]), (2, [50, 35, 15]), (2, [30, 40, 30]), (9, [30, 40, 30])):
            self.focus(hours)
            data = self.service.week()
            self.assertEqual(data["odds"], odds)
            shares = [0, 0, 0]
            for part in data["wheel"]:
                shares[part["tier"]] += part["to"] - part["from"]
            self.assertEqual([round(share * 100) for share in shares], odds)
            self.assertAlmostEqual(data["wheel"][-1]["to"], 1)

    def test_past_the_months_limit_only_treats_are_left(self):
        self.settings(cap=7)
        self.focus(8)
        data = self.service.week()
        self.assertEqual([part["euro"] for part in data["wheel"] if "euro" in part], [2])
        self.settings(cap=3)
        data = self.service.week()
        self.assertFalse([part for part in data["wheel"] if "euro" in part])
        self.assertAlmostEqual(data["wheel"][-1]["to"], 1)

    def test_bonus_stops_at_the_limit(self):
        self.settings(cap=3)
        self.focus(8)
        self.assertEqual(self.service.week()["open"][0]["euro"], 3)

    def test_last_weeks_draw_waits_and_opens_first(self):
        self.focus(8)
        self.clock.advance(3 * 86400)  # Tuesday.
        data = self.service.week()
        self.assertEqual((data["week"], data["current"], data["reached"]), (MONDAY, False, True))
        self.assertTrue(self.service.status(network=False)["week"]["draw"])
        self.service.week_random = Fixed(0.1)
        self.service.draw_week(MONDAY)
        self.assertEqual(self.service.week()["week"], "2026-11-02")

    def test_weeks_before_the_start_are_shown_but_give_nothing(self):
        self.focus(12, day="2026-10-20")
        data = self.service.week("2026-10-20")
        self.assertEqual((data["seconds"], data["counts"], data["reached"]), (12 * HOUR, False, False))
        with self.assertRaises(ValueError):
            self.service.draw_week("2026-10-19")
        with self.assertRaises(ValueError):
            self.service.week("2026-11-09")

    def test_a_new_goal_holds_from_next_monday(self):
        self.focus(4)
        data = self.settings(goal=4)
        self.assertEqual((data["goal_seconds"], data["settings"]["goal"], data["reached"]), (8 * HOUR, 4, False))
        self.clock.advance(2 * 86400)
        self.assertEqual(self.service.week()["goal_seconds"], 4 * HOUR)
        self.assertEqual(self.service.week(MONDAY)["goal_seconds"], 8 * HOUR)

    def test_bad_settings_are_refused_and_change_nothing(self):
        before = self.service.week()
        for bad in ({"goal": 0}, {"goal": "8"}, {"bonus": -1}, {"cap": True}, {"gifts": ["a", "", "c"]}, {"euros": [1, 2]},
                    {"saved": -1}, {"fun": "viel"}, {"saved": float("nan")}, {"pot": ""}, {"target": 0}):
            with self.assertRaises(ValueError):
                self.settings(**bad)
        self.assertEqual(self.service.week(), before)

    def test_never_changes_the_lock(self):
        before = self.service.status(network=False)
        self.focus(8, category="s:andere")
        self.service.draw_week(MONDAY)
        after = self.service.status(network=False)
        for key in ("unlocked", "rule", "checks", "history"):
            self.assertEqual(after[key], before[key])

    def test_odds_add_up(self):
        for _, odds in week_module.ODDS:
            self.assertEqual(sum(odds), 100)


class WeekServerTest(test_lock.ServerTest):
    """Only the new routes; the inherited tests run in test_lock."""
    PORT = 47694

    def test_routes(self):
        for path in ("/woche", "/woche.js", "/woche.css", "/woche/data"):
            self.assertEqual(self.request(path)[0], 200)
        data = json.loads(self.request("/woche/data")[1])
        self.assertFalse(data["reached"])
        self.assertEqual(self.request("/woche/data?week=morgen")[0], 404)
        self.assertEqual(self.request("/woche/draw", method="POST", body={"week": data["week"]})[0], 400)
        self.assertEqual(self.request("/woche/pot", method="POST", body={"week": data["week"], "pot": "ziel"})[0], 400)
        self.assertEqual(self.request("/woche/items/00000000/done", method="POST", body={})[0], 400)
        good = {"goal": 8, "bonus": 5, "cap": 40, "gifts": ["a", "b", "c"], "euros": [2, 5, 15], "pot": "Rad",
                "target": 300, "saved": 12.5, "fun": 0}
        code, body, _ = self.request("/woche/settings", method="POST", body=good)
        self.assertEqual((code, json.loads(body)["pots"]["ziel"]["balance"]), (200, 12.5))
        self.assertEqual(self.request("/woche/settings", method="POST", body=good, origin="https://evil.example")[0], 403)


for name in [name for name in dir(test_lock.ServerTest) if name.startswith("test_")]:
    setattr(WeekServerTest, name, None)


if __name__ == "__main__":
    unittest.main()
