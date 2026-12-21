"""The to-do list. It never counts for the lock: it only remembers, so nobody can unlock with made-up items."""
import datetime as dt
import os

MAX_TEXT_CHARS = 200
MAX_OPEN = 200


def _clean_text(text):
    text = " ".join(str(text or "").split())
    if not text:
        raise ValueError("Schreib erst ein To-do rein")
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError(f"Ein To-do hat höchstens {MAX_TEXT_CHARS} Zeichen")
    return text


def _clean_day(day):
    if not day:
        return None
    try:
        return dt.date.fromisoformat(str(day)).isoformat()
    except ValueError:
        raise ValueError("Ungültiges Datum") from None


class TodoMixin:
    """data/todos.json: {"next": running number for the colour, "items": [{id, text, day, tint, done_on}]}.

    Days are learning days like everywhere in the lock, so a to-do ticked off at 1 a.m. still belongs to the evening.
    """

    def _init_todos(self, data_dir):
        self.todos_path = os.path.join(data_dir, "todos.json")
        self.todo_data = {"next": 0, "items": [], **self._load_json(self.todos_path)}

    def _save_todos(self):
        self._save_json(self.todos_path, self.todo_data)

    def _find_todo(self, todo_id):
        for item in self.todo_data["items"]:
            if item["id"] == todo_id:
                return item
        raise ValueError("Unbekanntes To-do")

    def todos(self):
        """Every to-do: open ones by their day (those without one first), then the finished ones."""
        with self.lock:
            items = sorted(self.todo_data["items"], key=lambda item: (item["done_on"] is not None, item["day"] or ""))
            return {"today": self._today()["day"], "items": [dict(item) for item in items]}

    def _todo_status(self):
        """For the checklist: what is open, what got done this week, and this week's deadlines."""
        data = self.todos()
        today = dt.date.fromisoformat(data["today"])
        monday = (today - dt.timedelta(days=today.weekday())).isoformat()
        sunday = (today + dt.timedelta(days=6 - today.weekday())).isoformat()
        data["items"] = [item for item in data["items"] if not item["done_on"] or item["done_on"] >= monday]
        try:
            data["events"] = [event for event in self.termine()["events"]
                              if event["date"] <= sunday and (event.get("end") or event["date"]) >= monday]
        except (OSError, ValueError, KeyError, TypeError):
            data["events"] = []
        return data

    def add_todo(self, text, day=None):
        text, day = _clean_text(text), _clean_day(day)
        with self.lock:
            if sum(not item["done_on"] for item in self.todo_data["items"]) >= MAX_OPEN:
                raise ValueError("Die Liste ist voll. Hak erst etwas ab")
            self.todo_data["items"].append(
                {"id": os.urandom(4).hex(), "text": text, "day": day, "tint": self.todo_data["next"], "done_on": None})
            self.todo_data["next"] += 1
            self._save_todos()
            return self.todos()

    def edit_todo(self, todo_id, text, day=None):
        text, day = _clean_text(text), _clean_day(day)
        with self.lock:
            self._find_todo(todo_id).update(text=text, day=day)
            self._save_todos()
            return self.todos()

    def set_todo_done(self, todo_id, done):
        if not isinstance(done, bool):
            raise ValueError("Ungültige Anfrage")
        with self.lock:
            item = self._find_todo(todo_id)
            if done != bool(item["done_on"]):
                item["done_on"] = self._today()["day"] if done else None
                self._save_todos()
            return self.todos()

    def delete_todo(self, todo_id):
        with self.lock:
            self.todo_data["items"].remove(self._find_todo(todo_id))
            self._save_todos()
            return self.todos()
