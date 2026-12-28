"""The week plan: the fixed days of the tasks, what the Wochenreview changed for one week, and the week as a whole.

Changes are kept in data/wochenplan.json as {task: {monday: ["mo", "di"]}}. Today and past days never change: a hard day is planned
ahead, for today there is the joker."""
import datetime as dt
import json
import os

from .rules import WEEKDAY_NAMES, away_on, fixed_day_state


def monday_of(day):
    return day - dt.timedelta(days=day.weekday())


def read(path):
    """The plan, or nothing if there is none or it is broken: then the usual days hold."""
    try:
        with open(path, encoding="utf-8") as file:
            plan = json.load(file)
        return {task_id: {week: [name for name in names if name in WEEKDAY_NAMES] for week, names in weeks.items()}
                for task_id, weeks in plan.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def due_days(plan, task_id, usual, day):
    """The weekdays (0 is Monday) on which the task is due in the week of `day`."""
    planned = plan.get(task_id, {}).get(monday_of(day).isoformat())
    return list(usual) if planned is None else sorted(WEEKDAY_NAMES.index(name) for name in planned)


def write(path, task_id, usual, week, names, today):
    """Plans the week of the day `week`; returns the weekdays that hold then, today and past days as they were."""
    unknown = [name for name in names if name not in WEEKDAY_NAMES]
    if unknown:
        raise ValueError(f"Unbekannter Tag {', '.join(unknown)}. Möglich sind {', '.join(WEEKDAY_NAMES)}")
    monday = monday_of(week)
    if monday + dt.timedelta(days=6) <= today:
        raise ValueError("Diese Woche ist schon vorbei")
    plan = read(path)
    before = due_days(plan, task_id, usual, monday)
    wanted = {WEEKDAY_NAMES.index(name) for name in names}
    days = [n for n in range(7) if n in (before if monday + dt.timedelta(days=n) <= today else wanted)]
    weeks = plan.setdefault(task_id, {})
    weeks[monday.isoformat()] = [WEEKDAY_NAMES[n] for n in days]
    plan[task_id] = {start: kept for start, kept in weeks.items() if start >= monday_of(today).isoformat()}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(plan, file, ensure_ascii=False, indent=2)
    os.replace(temp, path)
    return days


# The week as a whole, for the page and the Wochenreview

def lost_days(config, task, state, away_counts=True):
    """The days that do not count for a weekly task with fixed days: days away, and holidays that free it.

    A coming day away counts only from the day after it was entered: entering a trip must not make tasks due today."""
    lost = set()
    if task.get("skip_holidays") or ("holiday_tasks" in config and task["id"] not in config["holiday_tasks"]):
        lost |= {dt.date.fromisoformat(day) for day in config.get("holidays", [])}
    if away_counts:
        lost |= {dt.date.fromisoformat(day) for day, entry in state.get("history", {}).items()
                 if entry["result"] == "away" and day < state["day"]}
        for period in state.get("away", []):
            if period["set_on"] < state["day"]:
                lost |= {day for day in _days(period["from"], period["until"]) if day.isoformat() > state["day"]}
    return lost


def _days(start, end):
    first, last = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    return [first + dt.timedelta(days=n) for n in range((last - first).days + 1)]


def is_daily(task):
    return not ("fixed_days" in task or "weekdays" in task or task.get("per_week")
                or task["kind"] == "chat" and (task["settings"].get("weekday") or task["settings"].get("per_week")))


def planned_repo(task, day):
    """The short name of the repository planned for this weekday, or None."""
    repo = task.get("day_repos", {}).get(day.weekday())
    return repo.split("/")[-1] if repo else None


def title_on(task, day):
    repo = planned_repo(task, day)
    return f"{task['title']}: {repo}" if repo else task["title"]


class WeekView:
    """What is on each day of this and the next week, beside the daily tasks.

    `tasks_of(day)` gives the tasks of a day, `made(task)` the days a weekly task was done on, `todos` the plans, `items`
    today's checklist. Coming days follow the same rule as the checklist, as if everything until then gets done."""

    def __init__(self, config, plan, state, todos, tasks_of, made, items=None):
        self.config, self.plan, self.state, self.todos = config, plan, state, todos
        self.tasks_of, self.made, self.items = tasks_of, made, items
        self.today = dt.date.fromisoformat(state["day"])
        self.holidays = config.get("holidays", []) if "holiday_tasks" in config else []

    def weeks(self):
        monday = monday_of(self.today)
        made = {}
        return [self._week(start, made) for start in (monday, monday + dt.timedelta(days=7))]

    def _week(self, monday, made):
        days = [monday + dt.timedelta(days=n) for n in range(7)]
        # A phase may begin during the week: the daily tasks are those of today, or of the end of a coming week.
        daily = [task["title"] for task in self.tasks_of(self.today if self.today in days else days[-1]) if is_daily(task)]
        return {"monday": monday.isoformat(), "daily": daily, "days": [self._day(day, made) for day in days]}

    def _day(self, day, made):
        if day < self.today:
            items = self._past(day)
        elif day == self.today and self.items is not None:
            items = self._now(made)
        else:
            items = self._coming(day, made)
        # A day the PC was off has no record; what was done then is not known.
        known = day >= self.today or day.isoformat() in self.state.get("history", {})
        return {"day": day.isoformat(), "free": self._free(day), "known": known, "items": items}

    def _free(self, day):
        entry = self.state.get("history", {}).get(day.isoformat(), {}) if day < self.today else {}
        period = away_on(self.state.get("away", []), day) if day >= self.today else None
        away = entry.get("away") or (period["kind"] if period else None)
        return away or ("feiertag" if day.isoformat() in self.holidays else None)

    def _past(self, day):
        entry = self.state.get("history", {}).get(day.isoformat(), {})
        titles = {task["id"]: task["title"] for task in self.tasks_of(day) if not is_daily(task)}
        titles.update({todo["id"]: todo["text"] for todo in self.todos})
        return [{"id": task_id, "title": titles[task_id], "state": state}
                for state, ids in (("done", entry.get("times", {})), ("joker", entry.get("joker_ids", [])), ("open", entry.get("open", [])))
                for task_id in ids if task_id in titles]

    def _now(self, made):
        found = []
        for task in self.tasks_of(self.today):
            item = self.items.get(task["id"])
            if is_daily(task) or not item or (item.get("optional") and not item["done"]):
                continue
            found.append({"id": task["id"], "title": title_on(task, self.today), "state": self._state(item)})
            if "fixed_days" in task:
                made[task["id"]] = set(self.made(task)) | {self.today}
        return found + [{"id": item_id, "title": item["title"], "state": self._state(item)}
                        for item_id, item in self.items.items() if item["kind"] == "todo"]

    @staticmethod
    def _state(item):
        return "joker" if item["joker_used"] else "done" if item["done"] else "due"

    def _coming(self, day, made):
        found = []
        away = away_on(self.state.get("away", []), day)
        for task in self.tasks_of(day):
            if is_daily(task) or away or not self._due(task, day, made):
                continue
            found.append({"id": task["id"], "title": title_on(task, day), "state": "planned"})
        for todo in self.todos:
            if todo["due"] == day or (day == self.today and todo["due"] and todo["due"] < day and not todo["done"]):
                found.append({"id": todo["id"], "title": todo["text"], "state": "done" if todo["done"] else "planned"})
        return found

    def _due(self, task, day, made):
        if "fixed_days" in task:
            days = made.setdefault(task["id"], set(self.made(task)))
            state = fixed_day_state(due_days(self.plan, task["id"], task["fixed_days"], day), lost_days(self.config, task, self.state),
                                    days, day)["state"]
            if state in ("due", "late"):
                days.add(day)
            return state in ("due", "late")
        if task["kind"] == "chat":
            return task["settings"].get("weekday") == WEEKDAY_NAMES[day.weekday()]
        return "weekdays" in task and not task.get("holiday_free")
