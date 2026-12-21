"""The Pomodoro timer: phases, what counts as focus, statistics and routes."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import test_lock  # noqa: E402
import test_study  # noqa: E402

# The clock starts on Saturday, 2026-10-31, 12:00.
CONFIG = {**test_lock.CONFIG, "custom_tasks": [
    {"id": "fokus", "title": "Focused Work", "type": "timer", "minutes": 30,
     "choices": [{"id": "robotik", "title": "Robotik"}, {"id": "ml", "title": "ML"}]}]}


class PomodoroTest(test_study.ServiceBase):
    def make_service(self):
        return test_study.study_service(self, CONFIG)

    def do(self, action, **body):
        return self.service.control_pomodoro(action, body)

    def run_focus(self, minutes=25):
        self.do("start")
        self.clock.advance(minutes * 60)
        return self.service.pomodoro()

    def test_credit_tracks_subject_focus_and_note(self):
        self.assertIsNone(self.service.pomodoro()["credit"])
        self.do("target", subject="robotik")
        credit = self.run_focus(10)["credit"]
        self.assertEqual((credit["seconds"], credit["minutes"], credit["state"]), (600, 30, "idle"))
        self.clock.advance(15 * 60)
        self.service.pomodoro()
        self.run_focus(5)
        self.do("target", subject="ml")
        credit = self.run_focus(5)["credit"]
        self.assertEqual((credit["seconds"], credit["state"]), (1800, "note"))

    def test_focus_then_break_then_focus(self):
        data = self.do("start")
        self.assertEqual((data["mode"], data["running"], data["remaining_seconds"]), ("focus", True, 1500))
        self.clock.advance(1499)
        self.assertTrue(self.service.pomodoro()["running"])
        self.clock.advance(1)
        data = self.service.pomodoro()
        self.assertEqual((data["mode"], data["running"], data["round"]), ("short", False, 1))
        self.assertEqual(data["today"], {"seconds": 1500, "full": 1})
        self.assertEqual(self.service.take_pomodoro_notice()[0], "Fokus geschafft")
        self.assertIsNone(self.service.take_pomodoro_notice())
        self.assertEqual(self.run_focus(5)["mode"], "focus")

    def test_long_break_after_the_rounds_and_then_from_the_start(self):
        self.do("settings", rounds=2)
        self.run_focus()
        self.run_focus(5)
        data = self.run_focus()
        self.assertEqual((data["mode"], data["round"]), ("long", 2))
        data = self.run_focus(15)
        self.assertEqual((data["mode"], data["round"]), ("focus", 0))

    def test_pause_stops_the_clock_and_a_restart_of_the_service_keeps_it(self):
        self.do("start")
        self.clock.advance(600)
        self.do("pause")
        self.clock.advance(3600)
        self.service = self.make_service()
        self.assertEqual(self.service.pomodoro()["remaining_seconds"], 900)
        self.do("start")
        self.clock.advance(300)
        self.service = self.make_service()
        self.assertEqual(self.service.pomodoro()["remaining_seconds"], 600)

    def test_auto_start_runs_on_but_not_through_a_sleeping_pc(self):
        self.do("settings", auto_breaks=True, auto_focus=True)
        self.do("start")
        self.clock.advance(1510)
        data = self.service.pomodoro()
        self.assertEqual((data["mode"], data["running"], data["remaining_seconds"]), ("short", True, 290))
        self.clock.advance(8 * 3600)
        data = self.service.pomodoro()
        self.assertEqual((data["mode"], data["running"], data["today"]["full"]), ("focus", False, 1))

    def test_skip_and_reset_keep_the_focus_so_far_but_no_pomodoro(self):
        self.do("start")
        self.clock.advance(600)
        data = self.do("skip")
        self.assertEqual((data["mode"], data["round"], data["today"]), ("short", 0, {"seconds": 600, "full": 0}))
        self.do("mode", mode="focus")
        self.do("start")
        self.clock.advance(30)
        self.assertEqual(self.do("reset")["today"]["seconds"], 600)

    def test_breaks_are_no_focus(self):
        self.do("mode", mode="long")
        self.assertEqual(self.run_focus(15)["today"]["seconds"], 0)

    def test_switching_the_target_splits_the_time(self):
        self.do("target", subject="robotik")
        self.do("start")
        self.clock.advance(600)
        self.do("target", subject="ml")
        self.clock.advance(900)
        stats = self.service.pomodoro_stats()
        self.assertEqual({t["title"]: (t["seconds"], t["full"]) for t in stats["targets"]},
                         {"Robotik": (600, 0), "ML": (900, 1)})
        self.assertEqual((stats["seconds"], stats["full"], stats["days"]), (1500, 1, 1))
        self.assertEqual([c["id"] for c in stats["categories"]], ["s:robotik", "s:ml"])

    def test_todo_with_estimate(self):
        todo = self.service.add_todo("Blatt 8")["items"][0]["id"]
        self.do("estimate", todo=todo, count=3)
        self.do("target", todo=todo)
        item = self.run_focus()["todos"][0]
        self.assertEqual((item["estimate"], item["full"]), (3, 1))
        self.service.set_todo_done(todo, True)
        data = self.service.pomodoro()
        self.assertEqual((data["todos"], data["target"]["category"]), ([], "none"))
        self.service.delete_todo(todo)
        self.assertEqual(self.service.pomodoro_stats()["targets"][0]["title"], "Blatt 8")

    def test_settings_do_not_touch_a_running_phase(self):
        self.do("start")
        self.assertEqual(self.do("settings", focus=50)["remaining_seconds"], 1500)
        self.assertEqual(self.do("reset")["remaining_seconds"], 3000)

    def test_bad_input_is_refused(self):
        for action, body in (("settings", {"focus": 0}), ("settings", {"focus": True}), ("settings", {"x": 1}),
                             ("settings", {"sound": "laut"}), ("settings", {"auto_focus": 1}), ("mode", {}),
                             ("target", {"subject": "kunst"}), ("target", {"todo": "00000000"}),
                             ("estimate", {"todo": "00000000", "count": 1}), ("estimate", {"count": -1})):
            with self.assertRaises(ValueError, msg=(action, body)):
                self.do(action, **body)
        for span, day in (("decade", None), ("week", "gestern")):
            with self.assertRaises(ValueError):
                self.service.pomodoro_stats(span, day)

    def test_streak_stats_delete_and_export(self):
        self.run_focus()
        self.clock.advance(24 * 3600)
        self.do("mode", mode="focus")
        data = self.run_focus()
        self.assertEqual((data["streak"], data["round"]), (2, 1))
        week = self.service.pomodoro_stats("week", "2026-10-31")
        self.assertEqual([len(week["buckets"]), week["from"], week["full"]], [7, "2026-10-26", 2])
        self.assertEqual(self.service.pomodoro_stats("month", "2026-10-05")["full"], 1)
        year = self.service.pomodoro_stats("year", "2026-12-31")
        self.assertEqual([b["parts"].get("none", 0) for b in year["buckets"]][9:], [1500, 1500, 0])
        self.assertIn("31.10.2026 12:00;25,0;ja", self.service.pomodoro_csv().decode("utf-8-sig"))
        self.assertEqual(self.service.delete_pomodoro_session(week["sessions"][0]["id"])["streak"], 1)

    def task(self):
        return self.service.status(network=False)["checks"]["fokus"]

    def test_focus_on_the_subjects_replaces_the_timer_of_the_task(self):
        self.do("target", subject="robotik")
        self.run_focus()
        self.assertEqual((self.task()["state"], self.task()["detail"]), ("idle", "25 von 30 Min per Pomodoro"))
        with self.assertRaises(ValueError):
            self.service.finish_task("fokus", "Kinematik")
        self.do("mode", mode="focus")
        self.do("target", subject="ml")
        self.do("start")
        self.clock.advance(5 * 60)  # Counts while the second pomodoro still runs.
        self.assertEqual((self.task()["state"], self.task()["choice"], self.task()["done"]), ("note", "robotik", False))
        self.service.finish_task("fokus", "Kinematik")
        self.assertEqual((self.task()["done"], self.task()["detail"]), (True, "Robotik: Kinematik"))
        self.assertEqual(self.make_service().choice_days, {("fokus", "robotik"): "2026-10-31"})

    def test_only_the_subjects_count_and_only_today(self):
        todo = self.service.add_todo("Blatt 8")["items"][0]["id"]
        for target in ({"todo": todo}, {}):
            self.do("target", **target)
            for _ in range(2):
                self.run_focus()
                self.do("mode", mode="focus")
        self.assertEqual(self.task()["detail"], "30 Minuten, dann ein Satz dazu")
        self.do("target", subject="ml")
        self.run_focus()
        self.do("start")
        self.clock.advance(300)  # A break adds nothing.
        self.assertEqual(self.task()["detail"], "25 von 30 Min per Pomodoro")
        self.clock.advance(24 * 3600)
        self.assertEqual(self.task()["detail"], "30 Minuten, dann ein Satz dazu")

    def test_the_own_timer_works_as_before(self):
        self.do("target", subject="ml")
        self.run_focus(10)
        self.service.start_task("fokus", "robotik")
        self.assertEqual((self.task()["state"], self.task()["detail"]), ("running", "Robotik läuft"))
        self.do("pause")
        self.clock.advance(1800)
        self.service.finish_task("fokus", "Kinematik")
        self.assertEqual(self.task()["detail"], "Robotik: Kinematik")

    def test_focus_without_a_subject_never_changes_the_lock(self):
        before = self.service.status(network=False)
        self.run_focus()
        after = self.service.status(network=False)
        for key in ("unlocked", "rule", "checks", "history"):
            self.assertEqual(after[key], before[key])
        self.assertEqual(after["pomodoro"]["today"]["full"], 1)


if __name__ == "__main__":
    unittest.main()
