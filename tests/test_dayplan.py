"""The plan of the day: tasks around appointments, what was missed in the evening, weekly appointments."""
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest

from app import dayplan
from app.pages import Pages
from app.service import LockService, validate_config

OPEN = {"done": False, "detail": "offen", "error": None}
DONE = {"done": True, "detail": "fertig", "error": None}
PLAN = {"start": "09:00", "start_on": {"so": "10:00"}, "evening": "20:00", "pause_minutes": 10,
        "order": ["anki", "study", "paper", "reading"], "breaks": [{"title": "Mittag", "from": "12:30", "until": "13:15"}]}
STUDY = {"id": "study", "title": "Selbststudium", "type": "timer", "minutes": 120}
PAPER = {"id": "paper", "title": "Paper", "type": "timer", "minutes": 30, "per_week": 1, "weekdays": ["di"]}
CONFIG = {"day_rollover_hour": 1, "anki": {"profile": "x", "decks": ["A"], "minutes": 15}, "leetcode": {"username": "x", "per_week": 1, "weekdays": ["so"]},
          "reading": {"minutes": 20, "min_note_chars": 5}, "joker": {"per_week": 3, "delay_minutes": 0}, "day_plan": PLAN,
          "holidays": ["2027-01-20"], "away": {"krank": {"max_days": 3, "open_days": 5}, "reise": {"max_days": 14, "open_days": 21}},
          "custom_tasks": [STUDY, PAPER]}
TUESDAY = dt.date(2027, 1, 19)


class DayPlanTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.anki = OPEN
        self.now = 0
        self.at("07:00")
        self.service = LockService(CONFIG, self.dir, clock=lambda: self.now, anki_check=lambda now, task: self.anki,
                                   leetcode_check=lambda user, start: OPEN)
        self.service._run_remote = lambda task, start: OPEN
        self.pages = Pages(CONFIG, self.dir, self.dir, now=lambda: dt.datetime.fromtimestamp(self.now))

    def at(self, time, day=TUESDAY):
        self.now = dt.datetime.combine(day, dt.time.fromisoformat(time)).timestamp()

    def plan(self, which="today"):
        status = self.service.status()
        return self.service.day_plan(status["checks"], self.service.weeks(status["checks"]), self.pages.all_termine())[which]

    def times(self, plan=None, kinds=("task", "termin")):
        return {block["title"]: block["start"] for block in (plan or self.plan())["blocks"] if block["kind"] in kinds}

    def add(self, title, time, until="", **more):
        self.pages.add_termin({"title": title, "date": TUESDAY.isoformat(), "time": time, "until": until, "kind": "treffen", **more})

    def note(self, *texts):
        entry = {"at": "2027-01-17T12:00:00", "subject": "woche", "mode": "review", "topic": "KW 2", "score": 1, "fixed": [], "weak": list(texts)}
        with open(os.path.join(self.dir, "wochenreview.jsonl"), "w", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")

    def finish(self, task_id):
        self.service.start_task(task_id)
        self.now += 3 * 3600
        self.service.finish_task(task_id, "Kapitel zwei gelesen")

    def test_tasks_stand_one_after_the_other_and_leave_out_lunch(self):
        plan = self.plan()
        self.assertEqual(self.times(plan), {"Anki": "9:00", "Selbststudium": "9:25", "Paper": "11:35", "Lesen": "13:15"})
        self.assertEqual(self.times(plan, ("pause",)), {"Mittag": "12:30"})
        self.assertEqual((plan["now"], plan["blocks"][plan["next"]]["title"], plan["done_by"]), (None, "Anki", "13:35"))

    def test_an_appointment_moves_the_tasks_around_it(self):
        self.add("Vorlesung CS4030", "09:15", "12:00")
        self.assertEqual(self.times(), {"Vorlesung CS4030": "9:15", "Anki": "12:10", "Selbststudium": "13:15", "Paper": "15:25", "Lesen": "16:05"})

    def test_nothing_overlaps_on_a_full_day(self):
        for title, time, until in (("Vorlesung", "10:00", "12:00"), ("Labor", "14:00", "16:30"), ("Training", "18:00", "20:15")):
            self.add(title, time, until)
        for time in ("07:00", "13:00", "19:00", "21:00"):
            self.at(time)
            spans = [tuple(dayplan.minutes_of(block[key]) + (1440 if dayplan.minutes_of(block[key]) < 60 else 0) for key in ("start", "end"))
                     for block in self.plan()["blocks"]]
            self.assertTrue(all(first[1] <= second[0] for first, second in zip(spans, spans[1:])), spans)

    def test_what_was_missed_moves_to_the_evening(self):
        self.at("14:00")
        plan = self.plan()
        self.assertEqual(self.times(plan), {"Anki": "20:00", "Selbststudium": "20:25", "Paper": "22:35", "Lesen": "23:15"})
        self.assertEqual({block["state"] for block in plan["blocks"] if block["kind"] == "task"}, {"late"})
        self.assertEqual((plan["now"], plan["blocks"][plan["next"]]["title"]), (None, "Anki"))

    def test_in_the_evening_it_starts_right_away(self):
        self.anki = DONE
        self.at("21:32")
        plan = self.plan()
        self.assertEqual(self.times(plan), {"Anki": "9:00", "Selbststudium": "21:30", "Paper": "23:40", "Lesen": "0:20"})
        self.assertEqual(plan["blocks"][plan["now"]]["title"], "Selbststudium")

    def test_it_says_what_no_longer_fits_before_the_day_ends(self):
        self.at("23:00")
        self.assertEqual(self.plan()["too_late"], [{"ids": ["study"], "title": "Selbststudium"}])
        self.assertIn("Paper", self.times())
        self.at("00:50", TUESDAY + dt.timedelta(days=1))
        self.assertEqual(sorted(left["title"] for left in self.plan()["too_late"]), ["Anki", "Lesen", "Paper", "Selbststudium"])

    def test_a_short_evening_drops_the_pauses_first_then_the_long_task(self):
        self.at("21:50")
        self.assertEqual(self.times(), {"Anki": "21:50", "Selbststudium": "22:05", "Paper": "0:05", "Lesen": "0:35"})
        self.at("22:00")
        plan = self.plan()
        self.assertEqual(self.times(plan), {"Anki": "22:00", "Lesen": "22:15", "Paper": "22:35"})
        self.assertEqual([left["title"] for left in plan["too_late"]], ["Selbststudium"])

    def test_an_appointment_shortens_lunch_or_takes_it(self):
        self.add("Vorlesung", "13:00", "15:00")
        self.assertEqual([(block["start"], block["end"]) for block in self.plan()["blocks"] if block["kind"] == "pause"], [("12:30", "13:00")])
        self.add("Labor", "12:40", "13:00")
        self.assertEqual([block for block in self.plan()["blocks"] if block["kind"] == "pause"], [])

    def test_a_block_just_over_is_still_now(self):
        self.at("09:20")
        plan = self.plan()
        self.assertEqual((plan["blocks"][plan["now"]]["title"], self.times(plan)["Anki"]), ("Anki", "9:00"))
        self.at("09:25")
        plan = self.plan()
        self.assertEqual((plan["blocks"][plan["now"]]["title"], self.times(plan)["Anki"]), ("Selbststudium", "20:00"))

    def test_a_running_timer_is_now_wherever_it_stood(self):
        self.at("16:10")
        self.service.start_task("study")
        self.at("16:40")
        plan = self.plan()
        block = plan["blocks"][plan["now"]]
        self.assertEqual((block["title"], block["end"]), ("Selbststudium", "18:10"))

    def test_a_task_done_keeps_its_place(self):
        self.finish("reading")
        self.at("15:00")
        block = next(block for block in self.plan()["blocks"] if block["title"] == "Lesen")
        self.assertEqual((block["start"], block["state"]), ("13:15", "done"))

    def test_an_appointment_named_like_a_task_sets_its_time(self):
        self.add("Paper: eine Session (30 Min)", "18:00")
        plan = self.plan()
        self.assertEqual(self.times(plan)["Paper"], "18:00")
        self.assertEqual([(block["kind"], block["end"]) for block in plan["blocks"] if block["title"].startswith("Paper")], [("task", "18:30")])

    def test_a_plan_about_a_task_shares_its_block(self):
        self.note("Paper: eine Session am Di 19.1. um 18 Uhr", "Bank anrufen am 19.1. um 14:30")
        plan = self.plan()
        block = next(block for block in plan["blocks"] if block["title"] == "Paper")
        self.assertEqual((len(block["ids"]), block["start"]), (2, "18:00"))
        self.assertEqual(self.times(plan)["Bank anrufen am 19.1. um 14:30"], "14:30")

    def test_free_tasks_and_days_away_leave_the_day_open(self):
        self.assertNotIn("LeetCode", self.times())
        self.service.set_away("krank")
        self.now += 3600
        self.assertEqual(self.times(), {})

    def test_tomorrow_shows_the_usual_times(self):
        self.at("22:00", dt.date(2027, 1, 16))
        self.assertEqual(self.times(self.plan("tomorrow")), {"Anki": "10:00", "Selbststudium": "10:25", "Paper": "13:15", "Lesen": "13:55",
                                                             "LeetCode": "14:25"})
        self.at("22:00", TUESDAY - dt.timedelta(days=1))
        self.assertIn("Paper", self.times(self.plan("tomorrow")))

    def test_deadlines_are_a_moment(self):
        self.add("Abgabe CS4120", "09:30", kind="frist")
        block = next(block for block in self.plan()["blocks"] if block["title"] == "Abgabe CS4120")
        self.assertEqual((block["end"], self.times()["Selbststudium"]), (None, "9:25"))

    def test_after_midnight_belongs_to_the_evening_before(self):
        self.pages.add_termin({"title": "Nachtzug", "date": "2027-01-20", "time": "00:30", "kind": "treffen"})
        self.add("Feier", "21:00", "00:15")
        times = self.plan()["blocks"][-2:]
        self.assertEqual([(block["start"], block["end"]) for block in times], [("21:00", "0:15"), ("0:30", "1:30")])

    def test_a_broken_entry_does_not_stop_the_checklist(self):
        for broken in ([{"title": "Ohne Datum", "time": "10:00"}, {"date": "2027-01-19", "time": "25:00", "title": "x"}], {"kein": "Array"}):
            with open(self.pages.termine_path, "w", encoding="utf-8") as file:
                json.dump(broken, file)
            self.assertEqual(len(self.times()), 4)

    def test_without_day_plan_there_is_none(self):
        service = LockService({key: value for key, value in CONFIG.items() if key != "day_plan"}, self.dir, clock=lambda: self.now,
                              anki_check=lambda now, task: OPEN, leetcode_check=lambda user, start: OPEN)
        self.assertIsNone(service.day_plan({}, [], []))

    def test_mistakes_fail_at_start(self):
        for wrong in ({"beginn": "09:00"}, {"start": "9 Uhr"}, {"start_on": {"samstag": "10:00"}}, {"order": ["ankii"]}, {"minutes": {"anki": "20"}},
                      {"breaks": [{"title": "Mittag"}]}, {"evening": "24:00"}):
            with self.assertRaisesRegex(ValueError, "day_plan", msg=str(wrong)):
                validate_config({**CONFIG, "day_plan": wrong})


class WeeklyTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.pages = Pages(CONFIG, self.dir, self.dir, now=lambda: dt.datetime(2027, 1, 10, 12))
        self.pages.add_termin({"title": "Training", "date": "2027-01-13", "time": "18:00", "until": "20:00", "weekly": True, "kind": "sport",
                               "end": "2027-02-10"})
        self.event = self.pages.all_termine()[0]

    def days(self):
        event = self.pages.all_termine()[0]
        first = dt.date(2027, 1, 6)
        return [day.isoformat()[5:] for day in (first + dt.timedelta(days=n) for n in range(50)) if dayplan.takes_place(event, day, CONFIG["holidays"])]

    def test_every_week_until_the_last_time_but_not_on_holidays(self):
        self.assertEqual(self.days(), ["01-13", "01-27", "02-03", "02-10"])

    def test_one_day_can_fall_out_and_come_back(self):
        self.pages.skip_termin(self.event["id"], "2027-01-27")
        self.assertEqual(self.days(), ["01-13", "02-03", "02-10"])
        self.pages.skip_termin(self.event["id"], "2027-01-27")
        self.assertIn("01-27", self.days())
        with self.assertRaises(ValueError):
            self.pages.skip_termin(self.event["id"], "2027-01-28")

    def test_it_stays_out_of_the_countdowns(self):
        data = self.pages.termine()
        self.assertEqual((data["events"], [event["title"] for event in data["weekly"]]), ([], ["Training"]))
        self.assertEqual(self.pages.upcoming_termine(), [])

    def test_times_are_checked(self):
        for body in ({"until": "20:00"}, {"weekly": True}, {"time": "18:00", "until": "17:00"}, {"time": "24:10"}):
            with self.assertRaises(ValueError, msg=str(body)):
                self.pages.add_termin({"title": "Kaputt", "date": "2027-01-13", **body})


if __name__ == "__main__":
    unittest.main()
