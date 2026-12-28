"""The plans (Vorhaben) from the Wochenreview, kept in its log data/wochenreview.jsonl.

A plan that names a day ("bis Mi 30.12.") is due on it like a task and stays due until it is ticked. One without a day
only reminds."""
import datetime as dt
import hashlib
import json
import os
import re
import threading

from . import checks
from .chats import NOT_A_SESSION, log_entry, read_entries
from .rules import WEEKDAY_NAMES

SUBJECT = "woche"
ID_PREFIX = "vorhaben-"
LONG_NAMES = ("montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag")
# A date counts after "am", "bis" and the like, after a weekday, or at the very start, so "Kapitel 3.1." is none.
DATE = re.compile(rf"(?P<lead>^|\b(?:am|bis|zum|spätestens)\s+)?(?P<weekday>\b(?:{'|'.join(LONG_NAMES + WEEKDAY_NAMES)})\.?,?\s+)?"
                  r"(?<![\d.])(?P<day>\d{1,2})\.\s?(?P<month>\d{1,2})\.(?:\s?(?P<year>\d{4}))?(?!\d)", re.IGNORECASE)
_log_lock = threading.Lock()


def todo_id(text):
    return ID_PREFIX + hashlib.sha1(text.lower().encode()).hexdigest()[:10]


def _named_day(match, since):
    """The day a match stands for; without a year the first such day from `since` on. None if there is no such day."""
    if match["lead"] is None and match["weekday"] is None:
        return None
    for year in [int(match["year"])] if match["year"] else range(since.year, since.year + 5):
        try:
            day = dt.date(year, int(match["month"]), int(match["day"]))
        except ValueError:
            continue
        if day >= since or match["year"]:
            return day
    return None


def _last_date(text, since):
    found = [(match, _named_day(match, since)) for match in DATE.finditer(text)]
    return next(((match, day) for match, day in reversed(found) if day), (None, None))


def due_day(text, since):
    """The day a plan is due, or None: the last date in its text."""
    return _last_date(text, since)[1]


def read(path, rollover_hour):
    """Every plan, oldest first: {"id", "text", "since", "due", "done"}; `done` is the day it was ticked, or None."""
    found = {}
    for entry in read_entries(path):
        if entry.get("subject") != SUBJECT:
            continue
        day = checks.logical_date(entry["at"], rollover_hour)
        for text in entry.get("fixed", []):
            todo = found.get(str(text).strip().lower())
            if todo and entry.get("moved"):
                del found[todo["text"].lower()]
            elif todo and not todo["done"]:
                todo["done"] = day
        for text in entry.get("weak", []):
            text = str(text).strip()
            if text and (text.lower() not in found or found[text.lower()]["done"]):
                found.pop(text.lower(), None)
                found[text.lower()] = {"id": todo_id(text), "text": text, "since": day, "due": due_day(text, day), "done": None}
    return list(found.values())


def open_ones(todos):
    return [todo for todo in todos if not todo["done"]]


def for_day(todos, day):
    """The plans on the checklist of a day: due by then, and still open or ticked on that very day."""
    return [todo for todo in todos if todo["due"] and todo["due"] <= day and todo["done"] in (None, day)]


def log(path, now, new=(), done=(), moved=False):
    entry = log_entry(now, SUBJECT, NOT_A_SESSION, "Checkliste", 1, new, done)
    if moved:
        entry["moved"] = True
    with _log_lock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")


def move(path, now, rollover_hour, text, to):
    """Puts an open plan on another day; returns its new text. Not from today, for that there is the joker."""
    today = checks.logical_date(now, rollover_hour)
    todo = next((todo for todo in open_ones(read(path, rollover_hour)) if todo["text"].lower() == text.strip().lower()), None)
    if not todo:
        raise ValueError("Dieses Vorhaben ist nicht offen. Nimm den Text genau wie in status")
    if todo["due"] == today:
        raise ValueError("Dieses Vorhaben ist heute dran, dafür ist der Joker da")
    if to <= today:
        raise ValueError("Verschieben geht nur auf einen Tag nach heute")
    when = f"{WEEKDAY_NAMES[to.weekday()].capitalize()} {to.day}.{to.month}." + (str(to.year) if to.year > today.year + 1 else "")
    match, _ = _last_date(todo["text"], todo["since"])
    if match:
        text = todo["text"][:match.start()] + (match["lead"] or ("" if match["lead"] == "" else "am ")) + when + todo["text"][match.end():]
    else:
        text = f"{todo['text']} am {when}"
    log(path, now, new=[text], done=[todo["text"]], moved=True)
    return text
