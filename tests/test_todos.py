"""The to-do list, the subjects of a timer and the calendar's data."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from app.service import build_tasks  # noqa: E402
import test_lock  # noqa: E402
import test_study  # noqa: E402

CONFIG = test_lock.CONFIG  # The clock starts on Saturday, 2026-10-31, 12:00.


class TodoTest(test_study.ServiceBase):
    def add(self, text, day=None):
        before = {item["id"] for item in self.service.todos()["items"]}
        return next(item for item in self.service.add_todo(text, day)["items"] if item["id"] not in before)

    def texts(self):
        return [item["text"] for item in self.service.todos()["items"]]

    def test_add_edit_finish_reopen_delete(self):
        item = self.add("  Wäsche   waschen ")
        self.assertEqual((item["text"], item["day"], item["done_on"]), ("Wäsche waschen", None, None))
        self.service.edit_todo(item["id"], "Wäsche", "2026-11-02")
        self.assertEqual(self.service.todos()["items"][0]["day"], "2026-11-02")
        self.assertEqual(self.service.set_todo_done(item["id"], True)["items"][0]["done_on"], "2026-10-31")
        self.assertIsNone(self.service.set_todo_done(item["id"], False)["items"][0]["done_on"])
        self.assertEqual(self.service.delete_todo(item["id"])["items"], [])

    def test_bad_input_is_refused(self):
        item = self.add("x")
        for call in (lambda: self.service.add_todo("  "), lambda: self.service.add_todo("a" * 201),
                     lambda: self.service.add_todo("a", "morgen"), lambda: self.service.edit_todo(item["id"], ""),
                     lambda: self.service.set_todo_done(item["id"], "ja"), lambda: self.service.delete_todo("00000000")):
            with self.assertRaises(ValueError):
                call()
        self.assertEqual(self.texts(), ["x"])

    def test_survives_restart_and_each_gets_its_own_colour(self):
        self.add("a")
        self.add("b")
        self.service = self.make_service()
        self.add("c")
        self.assertEqual([item["tint"] for item in self.service.todos()["items"]], [0, 1, 2])

    def test_never_changes_the_lock(self):
        before = self.service.status(network=False)
        self.service.set_todo_done(self.add("a")["id"], True)
        after = self.service.status(network=False)
        for key in ("unlocked", "rule", "checks", "history"):
            self.assertEqual(after[key], before[key])

    def test_status_drops_what_was_finished_before_this_week(self):
        self.service.set_todo_done(self.add("alt")["id"], True)
        self.add("offen")
        self.clock.advance(2 * 86400)  # Monday.
        status = self.service.status(network=False)["todos"]
        self.assertEqual([item["text"] for item in status["items"]], ["offen"])
        self.assertEqual(self.texts(), ["offen", "alt"])


class ChoiceTest(test_study.ServiceBase):
    TASK = {"id": "focus", "title": "Focused Work", "type": "timer", "minutes": 30,
            "choices": [{"id": "robotik", "title": "Robotik"}, {"id": "ml", "title": "ML"}]}

    def make_service(self):
        return test_study.study_service(self, {**CONFIG, "custom_tasks": [self.TASK]})

    def check(self):
        return self.service.status(network=False)["checks"]["focus"]

    def test_needs_a_known_subject(self):
        for choice in (None, "kochen"):
            with self.assertRaisesRegex(ValueError, "Fach"):
                self.service.start_task("focus", choice)
        self.assertEqual(self.check()["state"], "idle")

    def test_switching_keeps_the_timer_and_the_note_names_the_subject(self):
        self.service.start_task("focus", "robotik")
        self.clock.advance(600)
        self.service.start_task("focus", "ml")
        self.assertEqual((self.check()["remaining_seconds"], self.check()["choice"]), (1200, "ml"))
        self.clock.advance(1200)
        self.service.finish_task("focus", "Kapitel 3")
        self.assertEqual(self.check()["detail"], "ML: Kapitel 3")
        self.service = self.make_service()  # The day is read back from the log.
        self.assertEqual([choice["last"] for choice in self.check()["choices"]], [None, "2026-10-31"])

    def test_picking_a_subject_ends_the_pause(self):
        self.service.start_task("focus", "robotik")
        self.clock.advance(60)
        self.service.pause_task("focus")
        self.clock.advance(600)
        self.assertEqual(self.check()["detail"], "Robotik angehalten")
        check = self.service.start_task("focus", "ml")
        self.assertEqual((check["state"], check["choice"], check["remaining_seconds"]),
                         ("running", "ml", check["minutes"] * 60 - 60))

    def test_bad_choices_fail_at_start(self):
        for choices, kind in (([{"id": "a"}], "timer"), ([{"id": "a", "title": "A"}] * 2, "timer"),
                              ([{"id": "a", "title": "A"}], "check")):
            with self.assertRaises(ValueError):
                build_tasks({**CONFIG, "custom_tasks": [{**self.TASK, "type": kind, "choices": choices}]})


class TodoServerTest(test_lock.ServerTest):
    """Only the new routes; the inherited tests run in test_lock."""
    PORT = 47697

    def test_routes(self):
        code, body, _ = self.request("/todos", method="POST", body={"text": "Übungsblatt", "day": "2030-01-02"})
        self.assertEqual(code, 200)
        todo = json.loads(body)["items"][0]
        self.assertEqual(self.request(f"/todos/{todo['id']}/done", method="POST", body={"done": True})[0], 200)
        self.assertEqual(self.request(f"/todos/{todo['id']}/edit", method="POST", body={"text": "Blatt 8"})[0], 200)
        page = json.loads(self.request("/termine/data")[1])
        self.assertEqual(page["todos"]["items"][0]["text"], "Blatt 8")
        self.assertEqual(self.request(f"/todos/{todo['id']}/delete", method="POST", body={})[0], 200)
        self.assertEqual(self.request("/todos", method="POST", body={"text": ""})[0], 400)
        self.assertEqual(self.request("/todos", method="POST", body={"text": "x"}, origin="https://evil.example")[0], 403)
        for path in ("/todo.js", "/todo.css"):
            self.assertEqual(self.request(path)[0], 200)


for name in [name for name in dir(test_lock.ServerTest) if name.startswith("test_")]:
    setattr(TodoServerTest, name, None)


if __name__ == "__main__":
    unittest.main()
