"""Daily state: combines the tasks, runs the timers, remembers what is done."""
import copy
import datetime as dt
import json
import logging
import math
import os
import re
import threading
import time
from urllib.parse import urlsplit

from . import checks, dayplan, history, rules, todos, weekplan
from .chats import CHATS, read_sessions, status as chat_status
from .note_check import NoteChecker

LEETCODE_TTL_SECONDS = 120
GITHUB_TTL_SECONDS = 300
REMOTE_MIN_REFRESH_SECONDS = 5
REMOTE_ERROR_RETRY_SECONDS = 30
JOKER_MIN_REASON_CHARS = 3
# While Claude cannot be reached, a note is accepted unchecked only after this long, so pulling the plug gains nothing.
NOTE_CHECK_GRACE_SECONDS = 600
# After this many different refused notes the user may insist; the note is then marked for the Wochenreview.
NOTE_REFUSALS_BEFORE_DISPUTE = 2
ONE_DAY = dt.timedelta(days=1)
AWAY_KEEP_DAYS = 60
AWAY_BACK_DAYS = 7
AWAY_AHEAD_DAYS = 365
SUBJECTS_SHOWN = 6
MAX_NUMBER = 100_000
# How far ahead the phone knows the evenings without a night lock; longer than any trip.
NIGHT_SKIP_DAYS = 31
# The extension beats once a minute; a second beat within this time (other tab, other browser) adds nothing.
HEARTBEAT_MIN_SECONDS = 50
TASK_ID = re.compile(r"^[a-z0-9_-]+$")


def _calendar_week(day):
    return dt.date.fromisoformat(day).isocalendar()[:2]


# Types a task in custom_tasks or in a phase may have; the built-in tasks have their own.
CUSTOM_TYPES = ("timer", "check", "github", "anki", "browser_time")
ANKI_KEYS = ("profile", "decks", "cards", "minutes", "min_answer_ms")
ANKI_HINT = "Auf dem Handy gelernt? Synchronisiere Anki einmal am PC."
PHASE_KEYS = {"from", "name", "disable", "tasks", "override"}
WEEKDAY_NAMES = rules.WEEKDAY_NAMES
WEEKDAYS_LONG = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
# Days a task with per_week remembers; more than a week is never needed.
COMPLETED_KEEP_DAYS = 14
# How long the phone may keep what was done without the PC, and how many of its entries are remembered as taken over.
LATE_KEEP_DAYS = 14
SYNCED_KEPT = 500
# How many coming days the phone gets in advance, for the days on which the PC stays off.
FORECAST_DAYS = 14


class RetryLater(ValueError):
    """Nothing is wrong with the request, only the moment: the phone keeps it and asks again."""


def _custom_task(custom):
    base = {"id": custom["id"], "title": custom["title"]}
    kind = custom["type"]
    if kind == "github":
        return {**base, "kind": "remote", "username": custom["username"], "ttl": GITHUB_TTL_SECONDS,
                "ignore_repos": list(custom.get("ignore_repos", [])), "repos": list(custom.get("repos", [])),
                "link": custom.get("link"), "link_text": custom.get("link_text") or "Öffnen"}
    if kind not in ("timer", "check"):
        raise ValueError(f"Unbekannter Aufgabentyp: {kind}")
    return {
        **base,
        "kind": "timer",
        "minutes": custom["minutes"] if kind == "timer" else 0,
        "skip_timer": kind == "timer" and bool(custom.get("skip_timer")),
        "link": custom.get("link"), "link_text": custom.get("link_text") or "Öffnen",
        **_note_rules(custom),
    }


def _note_rules(custom):
    """What the note after a timer must hold; note_pattern is a regular expression it has to contain."""
    prompt = custom.get("prompt", "Was hast du gemacht?")
    note = {"min_note_chars": custom.get("min_note_chars", 3), "prompt": prompt,
            "check_note": bool(custom.get("check_note")), "progress": rules.check_progress(custom)}
    pattern = custom.get("note_pattern")
    if pattern is not None:
        try:
            re.compile(pattern)
        except (re.error, TypeError):
            raise ValueError(f"note_pattern von {custom['id']} ist kein gültiger regulärer Ausdruck") from None
        note["note_pattern"] = pattern
        note["note_pattern_error"] = custom.get("note_pattern_error") or f"Die Notiz passt noch nicht. {prompt}"
    return note


def _anki_task(definition, config):
    """The built-in task takes everything from config["anki"]; others only profile and min_answer_ms."""
    defaults = config["anki"]
    if not definition.get("builtin"):
        defaults = {key: defaults[key] for key in ("profile", "min_answer_ms") if key in defaults}
    settings = {**defaults, **{key: definition[key] for key in ANKI_KEYS if key in definition}}
    if not settings.get("decks"):
        raise ValueError(f"Anki-Aufgabe {definition['id']} braucht mindestens ein Deck in decks")
    if settings.get("cards") is None and settings.get("minutes") is None:
        raise ValueError(f"Anki-Aufgabe {definition['id']} braucht cards oder minutes")
    settings.setdefault("min_answer_ms", 1000)
    return {"id": definition["id"], "title": definition["title"], "kind": "anki",
            "settings": settings, "hint": ANKI_HINT}


def _exclude_shared_decks(tasks):
    """A deck counts for one Anki task only: a deck that sits under another task's deck leaves that task."""
    anki = [task for task in tasks if task["kind"] == "anki"]
    for task in anki:
        own = task["settings"]["decks"]
        exclude = []
        for other in anki:
            if other is task or other["settings"].get("profile") != task["settings"].get("profile"):
                continue
            for deck in other["settings"]["decks"]:
                if deck in own:
                    raise ValueError(f"Das Deck {deck} zählt für zwei Anki-Aufgaben")
                if any(deck.startswith(prefix + "::") for prefix in own):
                    exclude.append(deck)
        task["settings"]["exclude"] = exclude


def _site(entry):
    """A learning site as (host, path prefix); "ntnu.edu/now" also covers www.ntnu.edu/now/... ."""
    entry = str(entry).strip().lower().removeprefix("https://").removeprefix("http://")
    host, slash, path = entry.partition("/")
    if not host:
        raise ValueError(f"Ungültige Domain: {entry}")
    return host, slash + path


def site_matches(sites, url):
    parts = urlsplit(url or "")
    if parts.scheme not in ("http", "https"):
        return False
    host = (parts.hostname or "").lower()
    path = parts.path or "/"
    return any((host == site_host or host.endswith("." + site_host)) and path.startswith(site_path)
               for site_host, site_path in sites)


def _browser_task(definition):
    domains = definition.get("domains") or []
    if not domains or not definition.get("minutes"):
        raise ValueError(f"Aufgabe {definition['id']} braucht domains und minutes")
    sites = [_site(domain) for domain in domains]
    shown = sites[0][0] + sites[0][1].rstrip("/")
    return {
        "id": definition["id"], "title": definition["title"], "kind": "browser_time",
        "minutes": definition["minutes"], "sites": sites,
        "hint": definition.get("hint") or f"Zählt am PC, solange {shown} im Vordergrund offen ist.",
        "link": definition.get("link"), "link_text": definition.get("link_text") or "Öffnen",
        **_note_rules(definition),
    }


def _schedule(definition, task):
    """per_week: due only once the days left just reach the goal. weekdays: only on these days, like ["so"].

    Both together: a weekly task with fixed days. It is due on them, stays free on the others, can be done ahead, and a
    missed day is made up for at the end of the week."""
    per_week = definition.get("per_week")
    if per_week is not None and definition["type"] not in ("leetcode", "chat"):
        if not isinstance(per_week, int) or not 1 <= per_week <= 7:
            raise ValueError(f"per_week von {definition['id']} muss eine Zahl von 1 bis 7 sein")
        task["per_week"] = per_week
    weekdays = definition.get("weekdays")
    if weekdays is not None:
        if not weekdays or not set(weekdays) <= set(WEEKDAY_NAMES):
            raise ValueError(f"weekdays von {definition['id']} sind Tage aus {', '.join(WEEKDAY_NAMES)}")
        days = sorted({WEEKDAY_NAMES.index(name) for name in weekdays})
        if per_week is not None and per_week != len(days):
            raise ValueError(f"{definition['id']}: per_week ist {per_week}, weekdays nennt aber {len(days)} Tage")
        task["weekdays" if per_week is None else "fixed_days"] = days
    if definition.get("skip_holidays"):
        task["skip_holidays"] = True
    if definition.get("suggestions"):
        task["suggestions"] = list(definition["suggestions"])
    if definition.get("day_repos"):
        task["day_repos"] = _day_repos(definition)
    return task


def _day_repos(definition):
    """The repository planned for a weekday. Only a plan: a push to any other repository of the task still counts."""
    planned, repos = definition["day_repos"], definition.get("repos")
    if definition["type"] != "github" or not isinstance(planned, dict) or not set(planned) <= set(WEEKDAY_NAMES):
        raise ValueError(f"day_repos von {definition['id']} nennt je Tag aus {', '.join(WEEKDAY_NAMES)} ein Repo und gilt nur bei github")
    unknown = [str(repo) for repo in planned.values() if not isinstance(repo, str) or repos and repo not in repos]
    if unknown:
        raise ValueError(f"day_repos von {definition['id']}: {', '.join(unknown)} steht nicht in repos")
    return {WEEKDAY_NAMES.index(name): repo for name, repo in planned.items()}


def _builtin_task(definition, config):
    task_id, title = definition["id"], definition["title"]
    kind = definition["type"]
    if kind == "anki":
        return _anki_task(definition, config)
    if kind == "browser_time":
        return _browser_task(definition)
    if kind == "leetcode":
        return {"id": task_id, "title": title, "kind": "remote", "ttl": LEETCODE_TTL_SECONDS,
                "link": "https://leetcode.com/problemset/", "link_text": "Aufgabe aussuchen"}
    if kind == "chat":
        skill = CHATS[task_id]["skill"]
        settings = {key: value for key, value in definition.items() if key not in ("id", "title", "type", "builtin")}
        if settings.get("weekday") is not None and settings["weekday"] not in WEEKDAY_NAMES:
            raise ValueError(f"weekday von {task_id} ist einer von {', '.join(WEEKDAY_NAMES)}")
        if settings.get("weekday") is None and not isinstance(settings.get("per_week"), int):
            raise ValueError(f"{title} braucht per_week oder weekday")
        return {"id": task_id, "title": title, "kind": "chat", "settings": settings,
                "hint": f"Der Knopf öffnet Claude Code mit {skill}.",
                "action_path": f"/chats/{task_id}/start", "action_text": f"{title} starten"}
    return _custom_task(definition)


def _base_definitions(config):
    """The tasks without any phase, as definitions a phase can switch off or change."""
    reading = config["reading"]
    definitions = [
        {"id": "anki", "title": "Anki", "type": "anki"},
        {**config["leetcode"], "id": "leetcode", "title": "LeetCode", "type": "leetcode"},
        {"prompt": "Was hast du gelesen?", **reading, "id": "reading", "title": "Lesen", "type": "timer"},
    ]
    for chat_id, chat in CHATS.items():
        # Its settings travel with the task, so a phase can change them; "paused": true switches it off.
        settings = config.get(chat_id)
        if settings and not settings.get("paused"):
            definitions.append({**settings, "id": chat_id, "title": chat["title"], "type": "chat"})
    return [{**definition, "builtin": True} for definition in definitions]


def phase_for(config, day):
    """The phase that holds on a learning day: the last one whose start has been reached, or None."""
    chosen = None
    for phase in sorted(config.get("phases", []), key=lambda phase: phase["from"]):
        if dt.date.fromisoformat(phase["from"]) <= day:
            chosen = phase
    return chosen


def _paused_chats(config):
    """Chats switched off by "paused": true; phases and holiday_tasks may still name them."""
    return {chat_id for chat_id in CHATS if (config.get(chat_id) or {}).get("paused")}


def _apply_phase(definitions, phase, paused):
    where = f"Phase ab {phase['from']}"
    unknown_keys = set(phase) - PHASE_KEYS
    if unknown_keys:
        raise ValueError(f"{where}: unbekannter Schlüssel {', '.join(sorted(unknown_keys))}")
    known = {definition["id"] for definition in definitions}
    disabled = set(phase.get("disable", []))
    for task_id in disabled - known - paused:
        raise ValueError(f"{where}: unbekannte Aufgabe {task_id} in disable")
    definitions = [definition for definition in definitions if definition["id"] not in disabled]
    definitions += [dict(task) for task in phase.get("tasks", [])]
    overrides = phase.get("override", {})
    by_id = {definition["id"]: definition for definition in definitions}
    for task_id, values in overrides.items():
        if task_id in paused:
            continue
        if task_id not in by_id:
            raise ValueError(f"{where}: unbekannte oder abgeschaltete Aufgabe {task_id} in override")
        if {"id", "type", "builtin"} & set(values):
            raise ValueError(f"{where}: override darf id und type nicht ändern")
        by_id[task_id].update(values)
    return definitions


def build_tasks(config, day=None, plan=None):
    """The tasks of a learning day; without a day (or without phases) the tasks without any phase.

    `plan` holds the weeks in which a task with weekdays is due on other days than usual (see weekplan)."""
    definitions = _base_definitions(config) + [dict(custom) for custom in config.get("custom_tasks", [])]
    phase = phase_for(config, day) if day else None
    if phase:
        definitions = _apply_phase(definitions, phase, _paused_chats(config))
    holiday = bool(day) and day in _holidays(config)
    tasks = []
    for definition in definitions:
        if not definition.get("builtin") and definition.get("type") not in CUSTOM_TYPES:
            raise ValueError(f"Unbekannter Aufgabentyp: {definition.get('type')}")
        task = _schedule(definition, _builtin_task(definition, config))
        if day and "weekdays" in task and day.weekday() not in weekplan.due_days(plan or {}, task["id"], task["weekdays"], day):
            continue
        if holiday and task.get("skip_holidays"):
            continue
        if holiday and "holiday_tasks" in config and task["id"] not in config["holiday_tasks"]:
            task["holiday_free"] = True
        tasks.append(task)
    _exclude_shared_decks(tasks)
    ids = [task["id"] for task in tasks]
    if len(ids) != len(set(ids)) or not all(TASK_ID.match(task_id) for task_id in ids):
        raise ValueError("Aufgaben-IDs müssen eindeutig sein und dürfen nur a-z, 0-9, _ und - enthalten")
    return tasks


def chat_settings(config, chat_id, day):
    """The settings a chat has on a learning day, after its phase; None when it is paused or switched off."""
    return next((task["settings"] for task in build_tasks(config, day) if task["id"] == chat_id), None)


def _holidays(config):
    """The days in holidays, on which tasks with skip_holidays are off."""
    try:
        return {dt.date.fromisoformat(day) for day in config.get("holidays", [])}
    except (TypeError, ValueError):
        raise ValueError("holidays sind Daten wie 2026-12-25") from None


def _known_ids(config):
    """Every task ID the config can bring, in any phase, paused chats included."""
    known = {definition["id"] for definition in _base_definitions(config) + config.get("custom_tasks", [])}
    known |= {task["id"] for phase in config.get("phases", []) for task in phase.get("tasks", [])}
    return known | _paused_chats(config)


def _check_holiday_tasks(config):
    """holiday_tasks names the only tasks that block on holidays; a typo would silently free a task."""
    names = config.get("holiday_tasks", [])
    if not isinstance(names, list):
        raise ValueError("holiday_tasks ist eine Liste von Aufgaben-IDs")
    known = _known_ids(config)
    for task_id in names:
        if task_id not in known:
            raise ValueError(f"Unbekannte Aufgabe {task_id} in holiday_tasks")


def validate_config(config):
    """Builds every phase once, so a broken phase fails at start and not weeks later at 4 a.m."""
    _holidays(config)
    _check_holiday_tasks(config)
    rules.check_stages(config, _known_ids(config))
    rules.night_settings(config)
    rules.away_settings(config)
    dayplan.settings(config, _known_ids(config))
    build_tasks(config)
    for phase in config.get("phases", []):
        try:
            start = dt.date.fromisoformat(phase["from"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Jede Phase braucht ein Startdatum in from, etwa 2026-12-07") from None
        build_tasks(config, start)


class LockService:
    def __init__(self, config, data_dir, clock=time.time, anki_check=None, leetcode_check=None, note_check=None):
        self.config = config
        self.clock = clock
        self.state_path = os.path.join(data_dir, "state.json")
        self.log_path = os.path.join(data_dir, "notes_log.jsonl")
        self.plan_path = os.path.join(data_dir, "wochenplan.json")
        self.chat_paths = {chat_id: os.path.join(data_dir, f"{chat_id}.jsonl") for chat_id in CHATS}
        self.anki_check = anki_check or self._read_anki
        self.leetcode_check = leetcode_check or self._read_leetcode
        validate_config(config)
        if note_check is None and config.get("note_check"):
            note_check = NoteChecker(config["note_check"], config.get("claude_path"))
        self.note_check = note_check
        self.refused_notes = {}
        self.note_check_down_since = {}
        self.night = rules.night_settings(config)
        self.away_limits = rules.away_settings(config)
        self.stages = config.get("stages", [])
        self.day_settings = dayplan.settings(config)
        self._day_plan_error = None
        self.tasks_day = checks.logical_date(self._now(), config["day_rollover_hour"]).isoformat()
        self.tasks = self._tasks_of(self.tasks_day)
        self.lock = threading.RLock()
        self.anki_cache = {}
        self.remote_cache = {}
        self.remote_checked_at = {}
        os.makedirs(data_dir, exist_ok=True)
        self.state = self._load_state()

    def _now(self):
        return dt.datetime.fromtimestamp(self.clock())

    def _tasks_of(self, day):
        return build_tasks(self.config, dt.date.fromisoformat(day), weekplan.read(self.plan_path))

    def _load_state(self):
        try:
            with open(self.state_path, encoding="utf-8") as file:
                return json.load(file)
        except (OSError, ValueError):
            return {}

    def _save_state(self):
        temp = self.state_path + ".tmp"
        with open(temp, "w", encoding="utf-8") as file:
            json.dump(self.state, file, ensure_ascii=False, indent=2)
        os.replace(temp, self.state_path)

    def _today(self):
        """Today's record; starting a new day resets everything but the long-term records."""
        day = checks.logical_date(self._now(), self.config["day_rollover_hour"]).isoformat()
        if self.state.get("day") != day:
            self._remember_completed(self.state)
            self._settle_days(self.state, day)
            self.state = {
                "day": day,
                "done": {},
                "timers": {},
                "browser": {},
                "jokers": self.state.get("jokers", []),
                "away": self.state.get("away", []),
                "away_days": self.state.get("away_days", {}),
                "progress": self.state.get("progress", {}),
                "completed": self.state.get("completed", {}),
                "history": self.state.get("history", {}),
                "late": self._late_timers(self.state, day),
                "synced": self.state.get("synced", []),
            }
            self.anki_cache = {}
            self.remote_cache = {}
            self.remote_checked_at = {}
            self.refused_notes = {}
            self.note_check_down_since = {}
            self._save_state()
        if self.tasks_day != day:
            # A phase may start today: the tasks hold per learning day, without a restart.
            self.tasks = self._tasks_of(day)
            self.tasks_day = day
        return self.state

    @staticmethod
    def _late_timers(state, new_day):
        """The timers of the last days: the phone may still hand in what was done then while the PC was off."""
        oldest = (dt.date.fromisoformat(new_day) - dt.timedelta(days=LATE_KEEP_DAYS)).isoformat()
        late = {**state.get("late", {}), **({state["day"]: state.get("timers", {})} if "day" in state else {})}
        return {day: timers for day, timers in late.items() if oldest <= day < new_day and timers}

    def _record_at(self, at):
        """The record and the tasks of the learning day a moment belongs to; None is now."""
        today = self._today()
        day = self._day_of(at) if at is not None else today["day"]
        if day >= today["day"]:
            return today, self.tasks
        timers = today.setdefault("late", {}).setdefault(day, {})
        return {"day": day, "timers": timers, "progress": today.setdefault("progress", {})}, self._tasks_of(day)

    def _day_of(self, at):
        return checks.logical_date(dt.datetime.fromtimestamp(at), self.config["day_rollover_hour"]).isoformat()

    def _credit(self, day, item_id, at, task=None):
        """Something done on a day that is over reaches the PC only now: the history and the weekly goal still count it."""
        state = self.state
        if task and (task.get("per_week") or "fixed_days" in task):
            days = state.setdefault("completed", {}).setdefault(task["id"], [])
            if day not in days:
                days[:] = sorted([*days, day])
        entry = state.setdefault("history", {}).get(day)
        if entry is None or "times" not in entry:
            due = [other["id"] for other in self._tasks_of(day) if self._was_due(other, day)]
            entry = {"result": "open", "done": 0, "total": len(due), "jokers": [], "joker_ids": [], "times": {}, "open": due,
                     **({key: entry[key] for key in ("result", "away") if key in entry} if entry else {})}
            state["history"][day] = entry
        if item_id in entry["times"]:
            return
        if item_id in entry.get("open", []):
            entry["open"] = [other for other in entry["open"] if other != item_id]
            entry["done"] += 1
        elif item_id not in entry.get("joker_ids", []):  # Free on that day and done all the same.
            entry["done"] += 1
            entry["total"] += 1
        entry["times"][item_id] = dt.datetime.fromtimestamp(at).strftime("%H:%M")
        if entry["result"] != "away":
            entry["result"] = self._day_result(entry["done"], entry["total"], len(entry["jokers"]))

    def _was_due(self, task, day):
        if task.get("holiday_free"):
            return False
        if "fixed_days" in task:
            date = dt.date.fromisoformat(day)
            return date.weekday() in weekplan.due_days(weekplan.read(self.plan_path), task["id"], task["fixed_days"], date)
        return "weekdays" in task or weekplan.is_daily(task)

    # What the phone did without the PC

    def was_synced(self, op_id):
        with self.lock:
            return op_id in self._today().get("synced", [])

    def remember_synced(self, op_id):
        with self.lock:
            today = self._today()
            today["synced"] = [*today.get("synced", []), op_id][-SYNCED_KEPT:]
            self._save_state()

    def forecast(self, events=(), days=FORECAST_DAYS):
        """The checklist of each coming day as it will start, so the phone has one while the PC stays off.

        A copy of this service lives through these days; it saves nothing and asks neither Anki nor the network."""
        with self.lock:
            ahead = copy.copy(self)
            ahead.state = copy.deepcopy(self._today())
            first = dt.date.fromisoformat(ahead.state["day"])
        ahead.lock = threading.RLock()
        ahead._save_state = lambda: None
        unknown = {"done": False, "detail": "Prüft der PC, sobald er wieder an ist", "error": None}
        ahead.anki_check = lambda now, task: dict(unknown)
        found = {}
        for n in range(1, days + 1):
            day = first + dt.timedelta(days=n)
            start = dt.datetime.combine(day, dt.time(self.config["day_rollover_hour"])).timestamp() + 60
            ahead.clock = lambda start=start: start
            ahead._today()
            ahead.remote_cache = {task["id"]: dict(unknown) for task in ahead.tasks}
            status = ahead.status(network=False)
            status["weeks"] = ahead.weeks(status["checks"])
            status["plan"] = ahead.day_plan(status["checks"], status["weeks"], events)
            found[day.isoformat()] = status
        return found

    def _remember_completed(self, state):
        """A weekly task done on the day now ending counts, even if no status was asked after it."""
        if "day" not in state:
            return
        completed = state.setdefault("completed", {})
        for task in self.tasks:
            if not task.get("per_week") and ("fixed_days" not in task or task["kind"] == "chat"):
                continue
            done = task["id"] in state.get("done", {}) or state.get("timers", {}).get(task["id"], {}).get("note")
            days = completed.setdefault(task["id"], [])
            if done and state["day"] not in days:
                days.append(state["day"])

    def _day_end(self, day):
        """The moment a learning day (ISO date) ends."""
        after = dt.date.fromisoformat(day) + ONE_DAY
        return dt.datetime.combine(after, dt.time(self.config["day_rollover_hour"])).timestamp()

    def _settle_days(self, state, new_day):
        """Closes the day now ending and the days the PC was off, before the new day starts.

        A joker or a day away may have taken effect after the last status, so the day is counted once more here. What
        would have taken effect only after its day ended never happened, and costs nothing."""
        day = state.get("day")
        if not day or day > new_day:
            return
        end = self._day_end(day)
        state["jokers"] = [joker for joker in state.get("jokers", [])
                           if joker["day"] != day or joker.get("active_from", 0) < end]
        entry = state.setdefault("history", {}).get(day)
        if entry and entry.get("open"):
            self._settle_jokers(entry, [j["task"] for j in state["jokers"] if j["day"] == day and "task" in j], day)
        periods = state.setdefault("away", [])
        for period in periods:
            if period["from"] == day and period["active_from"] >= end:
                period["from"] = (dt.date.fromisoformat(day) + ONE_DAY).isoformat()
        oldest = (dt.date.fromisoformat(new_day) - dt.timedelta(days=AWAY_KEEP_DAYS)).isoformat()
        state["away"] = periods = [p for p in periods if p["from"] <= p["until"] and p["until"] >= oldest]
        away_days = state["away_days"] = {d: kind for d, kind in state.get("away_days", {}).items() if d >= oldest}
        current = dt.date.fromisoformat(day)
        while current.isoformat() < new_day:
            period = rules.away_on(periods, current)
            if period and period["active_from"] < self._day_end(current.isoformat()):
                self._mark_away(state["history"], away_days, current.isoformat(), period["kind"])
            current += ONE_DAY

    @staticmethod
    def _mark_away(days, away_days, day, kind):
        away_days[day] = kind
        entry = days.setdefault(day, {"done": 0, "total": 0, "jokers": []})
        if entry.get("result") != "done":
            entry.update(result="away", away=kind)

    def _settle_jokers(self, entry, joker_ids, day):
        titles = {task["id"]: task["title"] for task in self._tasks_of(day)}
        titles.update({todo["id"]: todo["text"] for todo in self._todos()})
        late = [task_id for task_id in entry["open"] if task_id in joker_ids]
        entry["open"] = [task_id for task_id in entry["open"] if task_id not in late]
        entry["joker_ids"] = entry.get("joker_ids", []) + late
        entry["jokers"] = entry["jokers"] + [titles.get(task_id, task_id) for task_id in late]
        entry["done"] += len(late)
        entry["result"] = self._day_result(entry["done"], entry["total"], len(entry["jokers"]))

    @staticmethod
    def _day_result(done, total, jokers):
        if done == total:
            return "joker" if jokers == total else "done"
        return "partial" if done else "open"

    def _current_tasks(self):
        with self.lock:
            self._today()
            return list(self.tasks)

    def _read_anki(self, now, task):
        # All Anki tasks on one collection are read from the same copy, and only when Anki has written since.
        profile = task["settings"]["profile"]
        path = checks.anki_db_path(profile)
        signature = checks.anki_signature(path)
        cached_signature, results = self.anki_cache.get(path, (None, {}))
        if signature and cached_signature == signature and task["id"] in results:
            return results[task["id"]]
        group = [other for other in self.tasks
                 if other["kind"] == "anki" and other["settings"]["profile"] == profile]
        found = checks.check_anki_many(path, [other["settings"] for other in group], now,
                                       self.config["day_rollover_hour"])
        results = {other["id"]: result for other, result in zip(group, found)}
        self.anki_cache[path] = (signature, results)
        return results[task["id"]]

    def _anki_status(self, task, today):
        task_id = task["id"]
        if task_id in today["done"]:
            return {"done": True, "detail": today["done"][task_id], "error": None}
        try:
            result = self.anki_check(self._now(), task)
        except Exception as error:
            return {"done": False, "detail": "Anki konnte nicht gelesen werden", "error": str(error)}
        if result["done"]:
            today["done"][task_id] = result["detail"]
            self._save_state()
        return result

    def _chat_status(self, task, today):
        chat_id = task["id"]
        if chat_id in today["done"]:
            return {"done": True, "detail": today["done"][chat_id], "error": None}
        sessions = read_sessions(self.chat_paths[chat_id], self.config["day_rollover_hour"])
        settings, days_left = task["settings"], None
        if "fixed_days" in task:
            return self._fixed_chat_status(task, today, sessions)
        if settings.get("per_week"):
            goal, days_left = self._week_goal(settings["per_week"], today)
            settings = {**settings, "per_week": goal}
        past = [dt.date.fromisoformat(day) for day, entry in today.get("history", {}).items()
                if entry["result"] == "away" and day < today["day"]]
        result = chat_status(sessions, dt.date.fromisoformat(today["day"]), settings, task["title"], days_left, past)
        if result.get("keep"):
            today["done"][chat_id] = result["detail"]
            self._save_state()
        return {"done": result["done"], "optional": result.get("optional", False),
                "hidden": result.get("hidden", False), "detail": result["detail"], "error": None}

    def _fixed_chat_status(self, task, today, sessions):
        """Only whether today's chat was good enough; when one is due, _fixed_day_status decides."""
        if any(day.isoformat() == today["day"] for day in self._made_chats(task, sessions)):
            today["done"][task["id"]] = "Heute erledigt"
            self._save_state()
            return {"done": True, "detail": "Heute erledigt", "error": None}
        if any(session["day"].isoformat() == today["day"] for session in sessions):
            return {"done": False, "retry": True, "error": None,
                    "detail": f"Der {task['title']} heute war zu schwach (unter {task['settings']['min_score']:.0%}), "
                              "bitte nochmal mit den Schwächen"}
        return {"done": False, "detail": "", "error": None}

    @staticmethod
    def _made_chats(task, sessions):
        return {session["day"] for session in sessions if session["score"] >= task["settings"]["min_score"]}

    def _read_leetcode(self, username, start):
        per_week = self.config["leetcode"].get("per_week")
        if per_week is None or any(task["id"] == "leetcode" and "fixed_days" in task for task in self.tasks):
            return checks.check_leetcode(username, start)
        with self.lock:
            goal, days_left = self._week_goal(per_week, self._today())
        return checks.check_leetcode(username, start, goal, days_left)

    def _run_remote(self, task, start):
        if task["id"] == "leetcode":
            return self.leetcode_check(self.config["leetcode"]["username"], start)
        return checks.check_github(task["username"], start, task.get("ignore_repos", ()), task.get("repos", ()))

    def _refresh_remote(self, task, refresh):
        # Runs outside the state lock so a slow network never stalls the enforcer.
        task_id = task["id"]
        with self.lock:
            today = self._today()
            if task_id in today["done"]:
                return
            age = self.clock() - self.remote_checked_at.get(task_id, 0)
            start = checks.day_start(self._now(), self.config["day_rollover_hour"])
        if age < (REMOTE_MIN_REFRESH_SECONDS if refresh else task["ttl"]):
            return
        self.remote_checked_at[task_id] = self.clock()
        try:
            result = self._run_remote(task, start)
        except Exception as error:
            result = {"done": False, "detail": f"{task['title']} nicht erreichbar", "error": str(error)}
            # Mostly a network that is not up yet (after waking the PC): ask again soon, not after the full ttl.
            self.remote_checked_at[task_id] -= max(0, task["ttl"] - REMOTE_ERROR_RETRY_SECONDS)
        with self.lock:
            self.remote_cache[task_id] = result
            today = self._today()
            if result["done"]:
                today["done"][task_id] = result["detail"]
                self._save_state()

    def _remote_status(self, task, today):
        if task["id"] in today["done"]:
            return {"done": True, "detail": today["done"][task["id"]], "error": None}
        return self.remote_cache.get(task["id"]) or {"done": False, "detail": "Wird geprüft …", "error": None}

    def _timer_status(self, task, today, at=None):
        minutes = task["minutes"]
        timer = today.setdefault("timers", {}).get(task["id"], {})
        base = {"error": None, "minutes": minutes, **self._note_form(task, today)}
        if timer.get("note"):
            return {**base, "done": True, "detail": timer["note"], "state": "done", "remaining_seconds": 0}
        base["can_skip"] = task["skip_timer"]
        started = timer.get("started_at")
        if minutes and started is None:
            then = "ein Satz dazu" if base["note_required"] else f"die {task['progress']['label']}"
            return {**base, "done": False, "detail": f"{minutes} Minuten, dann {then}",
                    "state": "idle", "remaining_seconds": minutes * 60}
        # A pause pushes the end back by its length; while paused, time stands still at paused_at.
        remaining = 0
        if minutes:
            now = timer.get("paused_at", self.clock() if at is None else at)
            remaining = max(0, round(started + minutes * 60 + timer.get("paused_seconds", 0) - now))
        if remaining and "paused_at" in timer:
            return {**base, "done": False, "remaining_seconds": remaining, "state": "paused",
                    "detail": "Pausiert"}
        return {**base, "done": False, "remaining_seconds": remaining,
                "state": "running" if remaining else "note",
                "detail": "Timer läuft" if remaining else task["prompt"]}

    def _note_form(self, task, today):
        """What the page needs to ask for the note: the question, and the number with where it stood last."""
        form = {"prompt": task["prompt"], "note_required": task["min_note_chars"] > 0 or not task["progress"],
                "min_note_chars": task["min_note_chars"], "checks_note": bool(task["check_note"] and self.note_check)}
        if task["progress"]:
            records = sorted(self._progress_records(task, today).values(), key=lambda record: record["day"], reverse=True)
            form["progress"] = {"label": task["progress"]["label"], "per": task["progress"].get("per"),
                                "rule": task["progress"]["rule"], "max_step": task["progress"].get("max_step"),
                                "last": [{"name": record["name"], "number": record["number"]}
                                         for record in records[:SUBJECTS_SHOWN]]}
        return form

    def _progress_records(self, task, today):
        """The last numbers of a task; a task without subject takes over the numbers from its earlier notes."""
        stored = today.setdefault("progress", {})
        if task["id"] not in stored:
            stored[task["id"]] = {}
            if not task["progress"].get("per"):
                numbers = self._logged_numbers(task["id"])
                if numbers:
                    stored[task["id"]][""] = {"name": None, "number": numbers[-1][1], "day": numbers[-1][0],
                                              "previous": numbers[-2][1] if len(numbers) > 1 else None}
        return stored[task["id"]]

    def _logged_numbers(self, task_id):
        numbers = []
        try:
            with open(self.log_path, encoding="utf-8") as file:
                for line in file:
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    number = re.search(r"\d+", str(entry.get("note", ""))) if entry.get("task") == task_id else None
                    if number:
                        numbers.append((entry.get("day", ""), int(number[0])))
        except OSError:
            pass
        return numbers

    def _browser_status(self, task, today):
        """Minutes the extension saw the site in front; then a sentence, like after a timer."""
        minutes = task["minutes"]
        counted = today.get("browser", {}).get(task["id"], {}).get("minutes", 0)
        note = today.get("timers", {}).get(task["id"], {}).get("note")
        base = {"error": None, "minutes": minutes, "counted_minutes": counted, **self._note_form(task, today),
                "remaining_seconds": max(0, minutes - counted) * 60}
        if note:
            return {**base, "done": True, "detail": note, "state": "done"}
        if counted >= minutes:
            return {**base, "done": False, "detail": task["prompt"], "state": "note"}
        return {**base, "done": False, "detail": f"{counted}/{minutes} Min im Browser", "state": "counting"}

    def heartbeat(self, url):
        """One beat from the extension: at most one minute per task, however many tabs or browsers beat."""
        counted = []
        with self.lock:
            today = self._today()
            for task in self.tasks:
                if task["kind"] != "browser_time" or not site_matches(task["sites"], url):
                    continue
                if today.get("timers", {}).get(task["id"], {}).get("note"):
                    continue
                entry = today.setdefault("browser", {}).setdefault(task["id"], {"minutes": 0, "last": None})
                if entry["last"] is not None and self.clock() - entry["last"] < HEARTBEAT_MIN_SECONDS:
                    continue
                entry["minutes"] += 1
                entry["last"] = self.clock()
                counted.append(task["id"])
            if counted:
                self._save_state()
        return {"counted": counted}

    def _task_status(self, task, today):
        if task["kind"] == "anki":
            result = self._anki_status(task, today)
        elif task["kind"] == "remote":
            result = self._remote_status(task, today)
        elif task["kind"] == "chat":
            result = self._chat_status(task, today)
        elif task["kind"] == "browser_time":
            result = self._browser_status(task, today)
        else:
            result = self._timer_status(task, today)
        if "fixed_days" in task:
            result = self._fixed_day_status(task, today, result)
        elif task.get("per_week"):
            result = self._weekly_status(task, today, result)
        if task.get("holiday_free") and not result["done"] and not result.get("optional"):
            result = {**result, "optional": True, "detail": "Heute frei (Feiertag)"}
        return self._with_joker(task, today, result)

    def _with_joker(self, task, today, result):
        """What a joker or a day away makes of a task, and everything else the page shows of it."""
        due = not result["done"] and not result.get("optional")
        away = self._away_active(today)
        if away or not due:
            self._give_back_pending_joker(task["id"], today)
        joker = self._joker_status(task["id"], today)
        excused = due and joker["active"]
        # Waived: due today, but free because of a day away. Games still wait for it.
        waived = due and not excused and away is not None
        if excused:
            result = {**result, "done": True, "detail": f"Joker: {joker['reason']}"}
        elif waived:
            result = {**result, "optional": True, "detail": f"Heute frei ({away['kind'].capitalize()})"}
        elif joker["pending_minutes"]:
            result = {**result, "detail": f"Joker wirkt in {joker['pending_minutes']} Min"}
        return {
            **result,
            "title": task["title"],
            "kind": task["kind"],
            "link": task.get("link"),
            "link_text": task.get("link_text"),
            "action_path": task.get("action_path"),
            "action_text": task.get("action_text"),
            "hint": self._hint(task, today),
            "joker": joker,
            "joker_used": excused,
            "waived": waived,
        }

    def _hint(self, task, today):
        """A task with suggestions shows one a day, in turn, so there is always an idea to start from."""
        day = dt.date.fromisoformat(today["day"])
        suggestions = task.get("suggestions") or []
        repo = weekplan.planned_repo(task, day)
        if repo:
            suggestions = [text[len(repo) + 1:].strip() for text in suggestions if text.startswith(f"{repo}:")]
        pick = suggestions[day.toordinal() % len(suggestions)] if suggestions else None
        if repo:
            return f"Heute geplant: {repo}" + (f". Idee: {pick}" if pick else "")
        return f"Idee für heute: {pick}" if pick else task.get("hint")

    def _weekly_status(self, task, today, result):
        """Like the chats: optional on the early days of the week, required once the days left just reach the goal."""
        day = dt.date.fromisoformat(today["day"])
        days = self._completed(task, today, result)
        monday = (day - dt.timedelta(days=day.weekday())).isoformat()
        count = len([d for d in days if monday <= d <= today["day"]])
        per_week, days_left = self._week_goal(task["per_week"], today)
        progress = f"{count}/{per_week} diese Woche"
        if result["done"]:
            return {**result, "detail": f"{result['detail']} ({progress})"}
        needed = per_week - count
        if needed <= 0:
            return {**result, "optional": True, "detail": f"Wochenziel geschafft ({progress})"}
        if needed < days_left:
            return {**result, "optional": True, "detail": f"Heute frei ({progress})"}
        return {**result, "detail": f"{progress}: heute dran. {result['detail']}"}

    def _completed(self, task, today, result):
        """The days a weekly task was done on, with today and with what its check found (LeetCode knows the week)."""
        completed = today.setdefault("completed", {})
        days = completed.get(task["id"], [])
        new = set(result.get("made", [])) | ({today["day"]} if result["done"] else set())
        if not new <= set(days):
            oldest = (dt.date.fromisoformat(today["day"]) - dt.timedelta(days=COMPLETED_KEEP_DAYS)).isoformat()
            days = completed[task["id"]] = sorted(d for d in new | set(days) if d >= oldest)
            self._save_state()
        return days

    def _made(self, task, today, result=None):
        """The days a weekly task with fixed days was done on, as dates."""
        if task["kind"] == "chat":
            return self._made_chats(task, read_sessions(self.chat_paths[task["id"]], self.config["day_rollover_hour"]))
        return {dt.date.fromisoformat(day) for day in self._completed(task, today, result or {"done": False})}

    def _fixed_day_status(self, task, today, result):
        """Due on its fixed days, free on the others; see rules.fixed_day_state."""
        day = dt.date.fromisoformat(today["day"])
        days = weekplan.due_days(weekplan.read(self.plan_path), task["id"], task["fixed_days"], day)
        # On a day away the full goal holds, because it decides about the games.
        lost = weekplan.lost_days(self.config, task, today, away_counts=not self._away_active(today))
        made = self._made(task, today, result)
        week = rules.fixed_day_state(days, lost, made, day)
        progress = f"{week['count']}/{week['goal']} diese Woche"
        result = {key: value for key, value in result.items() if key != "made"}
        if result["done"]:
            return {**result, "detail": f"{result['detail']} ({progress})"}
        if result.pop("retry", False):
            return result
        if week["state"] == "reached":
            return {**result, "optional": True, "detail": f"Wochenziel geschafft ({progress})" if week["goal"] else "Diese Woche frei"}
        if week["state"] == "free":
            coming = rules.next_fixed_day(days, lost, made, day)
            when = f", am {WEEKDAYS_LONG[coming.weekday()]} dran" if coming else ""
            return {**result, "optional": True, "detail": f"Heute frei{when} ({progress})"}
        call = "heute dran" if week["state"] == "due" else "heute nachholen"
        return {**result, "detail": f"{progress}: {call}. {result['detail']}".strip()}

    # Plans with a day

    def _todos(self):
        return todos.read(self.chat_paths["wochenreview"], self.config["day_rollover_hour"])

    def _todo_status(self, todo, today):
        """A plan from the Wochenreview on its day, and after it until it is ticked."""
        due, day = todo["due"], dt.date.fromisoformat(today["day"])
        if todo["done"]:
            detail = "Erledigt"
        elif due == day:
            detail = "Vorhaben, heute dran"
        else:
            detail = f"Vorhaben, offen seit {WEEKDAYS_LONG[due.weekday()]}, {self._short_date(due.isoformat())}"
        task = {"id": todo["id"], "title": todo["text"], "kind": "todo"}
        if not todo["done"]:
            task.update(action_path=f"/tasks/{todo['id']}/done", action_text="Erledigt")
        return self._with_joker(task, today, {"done": bool(todo["done"]), "detail": detail, "error": None})

    def finish_todo(self, task_id, at=None):
        with self.lock:
            today = self._today()
            day = dt.date.fromisoformat(self._record_at(at)[0]["day"])
            todo = next((todo for todo in todos.for_day(self._todos(), day) if todo["id"] == task_id), None)
            if not todo:
                raise ValueError("Dieses Vorhaben ist nicht mehr offen")
            if not todo["done"]:
                moment = self._now() if at is None else dt.datetime.fromtimestamp(at)
                todos.log(self.chat_paths["wochenreview"], moment, done=[todo["text"]])
                if day.isoformat() < today["day"]:
                    self._credit(day.isoformat(), task_id, at)
                    self._save_state()
            return {"done": True}

    def weeks(self, items):
        """This and the next week for the page; `items` are the checks of the status just asked for."""
        with self.lock:
            today = self._today()
            plan = weekplan.read(self.plan_path)
            return weekplan.WeekView(self.config, plan, today, self._todos(), lambda day: build_tasks(self.config, day, plan),
                                     lambda task: self._made(task, today), items).weeks()

    def day_plan(self, items, weeks, events):
        """Today and tomorrow as a timeline, None without day_plan. `items` and `weeks` are those of the same status,
        `events` the Termine. It only advises: whatever goes wrong here must not keep the checklist from answering."""
        if not self.day_settings:
            return None
        try:
            with self.lock:
                plans = self._plan_today(items, events), self._plan_tomorrow(weeks, events)
            self._day_plan_error = None
            return dict(zip(("today", "tomorrow"), plans))
        except (KeyError, TypeError, ValueError, StopIteration) as error:
            if repr(error) != self._day_plan_error:
                logging.exception("Tagesplan nicht berechnet")
            self._day_plan_error = repr(error)
            return None

    def _plan_day(self, entries, events, day, now=None):
        settings, rollover = self.day_settings, self.config["day_rollover_hour"]
        found = dayplan.appointments(events, day, rollover, settings, self.config.get("holidays", []))
        return {"day": day.isoformat(), **dayplan.plan_day(entries, found, day.weekday(), settings, rollover, now)}

    def _plan_today(self, items, events):
        day = dt.date.fromisoformat(self._today()["day"])
        tasks = {task["id"]: task for task in self.tasks}
        dues = {todo["id"]: todo["due"] for todo in self._todos()}
        entries = []
        # A plan for today comes before one left over: an appointment about it belongs to the first.
        for item_id, item in sorted(items.items(), key=lambda pair: dues.get(pair[0]) not in (None, day)):
            if item.get("optional"):
                continue
            task = tasks.get(item_id)
            at = dayplan.time_in(item["title"]) if task is None and dues.get(item_id) == day else None
            entries.append(dayplan.entry(item_id, weekplan.title_on(task, day) if task else item["title"], item["kind"],
                                         self.day_settings, self._usual_minutes(task), item, at))
        now = self._now() - dt.datetime.combine(day, dt.time())
        return self._plan_day(entries, events, day, int(now.total_seconds() // 60))

    def _plan_tomorrow(self, weeks, events):
        """As if everything of today gets done: the daily tasks, and what the week plan has for tomorrow."""
        day = dt.date.fromisoformat(self._today()["day"]) + ONE_DAY
        planned = next(entry for week in weeks for entry in week["days"] if entry["day"] == day.isoformat())
        titles = {item["id"]: item["title"] for item in planned["items"]}
        entries = []
        for task in self._tasks_of(day.isoformat()):
            daily = weekplan.is_daily(task) and not task.get("holiday_free") and planned["free"] not in ("krank", "reise")
            if daily or task["id"] in titles:
                titles.pop(task["id"], None)
                entries.append(dayplan.entry(task["id"], weekplan.title_on(task, day), task["kind"], self.day_settings,
                                             self._usual_minutes(task)))
        entries += [dayplan.entry(item_id, title, "todo", self.day_settings, at=dayplan.time_in(title)) for item_id, title in titles.items()]
        return self._plan_day(entries, events, day)

    @staticmethod
    def _usual_minutes(task):
        return (task or {}).get("minutes") or (task or {}).get("settings", {}).get("minutes")

    def _week_goal(self, per_week, today):
        """The weekly goal and the days left for it, without the days lost to being away.

        A past day is lost only if it ended as away, a coming one only from the day after it was entered: entering a trip
        must not make tasks due today. On a day away the full goal holds, because it decides about the games."""
        day = dt.date.fromisoformat(today["day"])
        if self._away_active(today):
            return rules.week_goal(per_week, set(), day)
        lost = {dt.date.fromisoformat(iso) for iso, entry in today.get("history", {}).items()
                if entry["result"] == "away" and iso < today["day"]}
        for period in today.get("away", []):
            if period["set_on"] < today["day"]:
                lost |= {day + dt.timedelta(days=n) for n in range(1, 7)
                         if period["from"] <= (day + dt.timedelta(days=n)).isoformat() <= period["until"]}
        return rules.week_goal(per_week, lost, day)

    # Jokers

    def _joker_delay(self):
        return self.config["joker"].get("delay_minutes", 0) * 60

    def _joker_budget(self, today):
        """One budget a calendar week for all tasks together; a joker still waiting is already taken from it."""
        allowed = self.config["joker"]["per_week"]
        week = _calendar_week(today["day"])
        used = [joker for joker in today.get("jokers", []) if _calendar_week(joker["day"]) == week]
        return {"left": max(0, allowed - len(used)), "per_week": allowed,
                "delay_minutes": self.config["joker"].get("delay_minutes", 0)}

    def _joker_today(self, task_id, today):
        return next((joker for joker in today.get("jokers", [])
                     if joker.get("task") == task_id and joker["day"] == today["day"]), None)

    def _joker_status(self, task_id, today):
        """A joker excuses one task for the day it is set, once its waiting time is over."""
        joker = self._joker_today(task_id, today)
        waiting = max(0, joker.get("active_from", 0) - self.clock()) if joker else 0
        return {**self._joker_budget(today), "active": joker is not None and not waiting,
                "reason": joker["reason"] if joker else None, "pending_minutes": math.ceil(waiting / 60)}

    def _give_back_pending_joker(self, task_id, today):
        joker = self._joker_today(task_id, today)
        if joker and joker.get("active_from", 0) > self.clock():
            today["jokers"].remove(joker)
            self._save_state()

    # Days away

    def _away_period(self, today):
        """The period today lies in, whether it has taken effect or not."""
        return rules.away_on(today.get("away", []), dt.date.fromisoformat(today["day"]))

    def _away_active(self, today):
        period = self._away_period(today)
        return period if period and period["active_from"] <= self.clock() else None

    def _away_back_to(self, today):
        """The earliest day an illness may be entered for: back over the days just before on which the PC was off."""
        day = dt.date.fromisoformat(today["day"])
        days = today.get("history", {})
        for _ in range(AWAY_BACK_DAYS):
            if not days or (day - ONE_DAY).isoformat() in days or (day - ONE_DAY).isoformat() < min(days):
                break
            day -= ONE_DAY
        return day.isoformat()

    def _away_view(self, today):
        """For the page and the phone: the limits, today's period and the planned one."""
        if self.away_limits is None:
            return None
        day = dt.date.fromisoformat(today["day"])

        used = dict(today.get("away_days", {}))

        def open_until_of(period):
            return rules.away_open_until(period, used, self.away_limits[period["kind"]]["open_days"], day)

        def view(period):
            if period is None:
                return None
            active = period["from"] <= today["day"] and period["active_from"] <= self.clock()
            open_until = open_until_of(period)
            return {**{key: period[key] for key in ("kind", "from", "until", "active_from")}, "active": active,
                    "pending_minutes": math.ceil(max(0, period["active_from"] - self.clock()) / 60),
                    "open_until": open_until, "open": active and open_until is not None}

        used_up = [kind for kind in rules.AWAY_KINDS
                   if open_until_of({"kind": kind, "from": today["day"], "until": today["day"]}) is None]
        period = self._away_period(today)
        current = view(period)
        if period:  # Its coming days are gone by the time a planned trip begins.
            days = (dt.date.fromisoformat(period["until"]) - day).days
            used.update({(day + dt.timedelta(days=n)).isoformat(): period["kind"] for n in range(days + 1)})
        planned = next((p for p in today.get("away", []) if p["from"] > today["day"]), None)
        return {"limits": self.away_limits, "back_to": self._away_back_to(today), "used_up": used_up,
                "current": current, "planned": view(planned)}

    def set_away(self, kind, start=None, until=None):
        """Enters or changes the days ill or travelling: one period for now and one planned for later."""
        with self.lock:
            today = self._today()
            limits = self.away_limits
            if not limits or kind not in rules.AWAY_KINDS:
                raise ValueError("Bist du krank oder auf Reise?")
            day = today["day"]
            try:
                start = dt.date.fromisoformat(start or day).isoformat()
                until = dt.date.fromisoformat(until or max(start, day)).isoformat()
            except (TypeError, ValueError):
                raise ValueError("Bitte ein Datum wählen") from None
            if start > (dt.date.fromisoformat(day) + dt.timedelta(days=AWAY_AHEAD_DAYS)).isoformat():
                raise ValueError("Eine Reise trägst du höchstens ein Jahr im Voraus ein")
            if kind == "krank" and start > day:
                raise ValueError("Krank gilt ab heute. Für später gibt es die Reise")
            if start < day and (kind != "krank" or start < self._away_back_to(today)):
                raise ValueError("Zurück geht es nur für Tage, an denen du krank warst und der PC aus war")
            if until < max(start, day):
                raise ValueError("Das Ende liegt vor dem Anfang")
            ahead = (dt.date.fromisoformat(until) - dt.date.fromisoformat(max(start, day))).days + 1
            if ahead > limits[kind]["max_days"]:
                raise ValueError(f"Höchstens {limits[kind]['max_days']} Tage auf einmal. Danach trägst du es neu ein")
            periods = today.setdefault("away", [])
            current = self._away_period(today)
            planned = next((period for period in periods if period["from"] > day), None)
            if start > day:
                if current and start <= current["until"]:
                    raise ValueError("In der Zeit bist du schon weg. Beende das zuerst oder wähle einen späteren Anfang")
                replaced, active_from = planned, self.clock() + self._joker_delay()
            else:
                if planned and until >= planned["from"]:
                    raise ValueError(f"Ab {self._short_date(planned['from'])} ist schon eine Reise eingetragen")
                replaced = current
                # Going on longer needs no new wait; starting today, or being ill after all, waits like a joker.
                goes_on = current and (current["kind"] == kind or current["active_from"] > self.clock())
                active_from = current["active_from"] if goes_on else self.clock() + self._joker_delay()
                start = min(start, current["from"]) if current else start
            if replaced:
                periods.remove(replaced)
            periods.append({"kind": kind, "from": start, "until": until, "active_from": active_from, "set_on": day})
            if start < day:
                self._enter_past_days(today, start, kind)
            self._away_changed()
            return self._away_view(today)

    @staticmethod
    def _short_date(iso):
        day = dt.date.fromisoformat(iso)
        return f"{day.day}. {day.month}."

    def _enter_past_days(self, today, start, kind):
        """Days ill with the PC off: they only count as away in the history, nothing was open on them."""
        current = dt.date.fromisoformat(start)
        while current.isoformat() < today["day"]:
            if current.isoformat() not in today["history"]:
                today["history"][current.isoformat()] = {"result": "away", "away": kind, "done": 0, "total": 0, "jokers": []}
            current += ONE_DAY

    def end_away(self, planned=False):
        """Back to normal: today counts again. With planned, drops the trip entered for later."""
        with self.lock:
            today = self._today()
            periods = today.get("away", [])
            period = next((p for p in periods if p["from"] > today["day"]), None) if planned else self._away_period(today)
            if period is None:
                raise ValueError("Es ist nichts eingetragen")
            yesterday = (dt.date.fromisoformat(today["day"]) - ONE_DAY).isoformat()
            if planned or period["from"] > yesterday:
                periods.remove(period)
            else:
                period["until"] = yesterday
            self._away_changed()
            return self._away_view(today)

    def _away_changed(self):
        # LeetCode's answer depends on the weekly goal.
        self.remote_checked_at = {}
        self._save_state()

    def _record_history(self, today, items, complete):
        """Today's entry: how much is done, when the lock first saw each task done, and what is still open."""
        days = today.setdefault("history", {})
        before = days.get(today["day"], {})
        away = self._away_active(today)
        finished = sum(item["done"] for item in items.values())
        if not finished and not days and not away:
            return  # The history begins with the first day something was done.
        jokers = [task_id for task_id, item in items.items() if item["joker_used"]]
        now = self._now().strftime("%H:%M")
        entry = {
            "result": self._day_result(finished, len(items), len(jokers)),
            "done": finished,
            "total": len(items),
            "jokers": [items[task_id]["title"] for task_id in jokers],
            "joker_ids": jokers,
            "times": {task_id: before.get("times", {}).get(task_id, now)
                      for task_id, item in items.items() if item["done"] and not item["joker_used"]},
            "open": [task_id for task_id, item in items.items() if not item["done"]],
        }
        changed = False
        if away:
            if today.setdefault("away_days", {}).get(today["day"]) != away["kind"]:
                today["away_days"][today["day"]] = away["kind"]
                changed = True
            if not (complete and finished):
                entry.update(result="away", away=away["kind"])
        if before != entry or changed:
            days[today["day"]] = entry
            self._save_state()

    def _openings(self, today, items, complete):
        """What the day has earned so far, before the night lock: everything, everything but games, or early stages."""
        away = self._away_view(today)
        rest = complete or bool(away and away["current"] and away["current"]["open"])
        stages = []
        for stage in self.stages:
            missing = rules.stage_missing(stage, items)
            stages.append({"name": stage["name"], "open": rest or missing == [], "missing": missing or [],
                           "sites": stage.get("sites", []), "apps": stage.get("apps", [])})
        early = [stage for stage in stages if stage["open"]]
        return {"all": complete, "rest": rest, "sites": sorted({site for stage in early for site in stage["sites"]}),
                "apps": sorted({app for stage in early for app in stage["apps"]})}, stages, away

    def _night_view(self):
        """The night lock with the next skipped evenings as dates, so the phone can judge without the PC."""
        if not self.night:
            return None
        evening = self._now().date()
        near = [evening + dt.timedelta(days=n) for n in range(-1, NIGHT_SKIP_DAYS)]
        return {"active": rules.night_active(self.night, self._now()), "from": self.night["from"],
                "until": self.night["until"], "skip": [day.isoformat() for day in near if rules.night_skipped(self.night, day)]}

    def status(self, refresh=False, network=True):
        if network:
            for task in self._current_tasks():
                if task["kind"] == "remote":
                    self._refresh_remote(task, refresh)
        with self.lock:
            today = self._today()
            items = {task["id"]: self._task_status(task, today) for task in self.tasks}
            items = {task_id: item for task_id, item in items.items() if not item.get("hidden")}
            items.update({todo["id"]: self._todo_status(todo, today)
                          for todo in todos.for_day(self._todos(), dt.date.fromisoformat(today["day"]))})
            # An optional task counts only once it is done: it never blocks, and it is never ticked by itself.
            counted = {task_id: item for task_id, item in items.items() if item["done"] or not item.get("optional")}
            complete = all(item["done"] for item in counted.values()) and not any(
                item["waived"] for item in items.values())
            self._record_history(today, counted, complete)
            earned, stages, away = self._openings(today, items, complete)
            night = self._night_view()
            dark = bool(night and night["active"])
            return {
                "day": today["day"],
                # Everything done and no night lock: this alone opens the games.
                "unlocked": complete and not dark,
                "open": {"rest": False, "sites": [], "apps": []} if dark else {
                    key: earned[key] for key in ("rest", "sites", "apps")},
                "earned": earned,
                "stages": stages,
                "night": night,
                "away": away,
                "joker": self._joker_budget(today),
                "checks": items,
                "history": history.summarize(today.get("history", {}), today["day"]),
            }

    def use_joker(self, task_id, reason):
        reason = " ".join((reason or "").split())
        with self.lock:
            status = self.status(network=False)
            item = status["checks"].get(task_id)
            if item is None:
                raise ValueError("Unbekannte Aufgabe")
            joker = item["joker"]
            if joker["active"] or joker["pending_minutes"]:
                return joker
            if item["done"]:
                raise ValueError("Diese Aufgabe ist heute schon erledigt")
            if item.get("optional"):
                raise ValueError("Diese Aufgabe ist heute frei, dafür brauchst du keinen Joker")
            if joker["left"] == 0:
                raise ValueError(f"Deine {joker['per_week']} Joker dieser Woche sind verbraucht. Am Montag gibt es neue")
            if len(reason) < JOKER_MIN_REASON_CHARS:
                raise ValueError("Schreib bitte kurz dazu, warum du den Joker brauchst")
            today = self._today()
            today.setdefault("jokers", []).append({"day": today["day"], "task": task_id, "reason": reason,
                                                   "active_from": self.clock() + self._joker_delay()})
            self._save_state()
            return self._joker_status(task_id, today)

    def cancel_joker(self, task_id):
        """Takes back a joker that has not taken effect yet; it costs nothing then."""
        with self.lock:
            today = self._today()
            joker = self._joker_status(task_id, today)
            if joker["active"]:
                raise ValueError("Der Joker wirkt schon")
            self._give_back_pending_joker(task_id, today)
            return self._joker_status(task_id, today)

    def _timer_task(self, task_id, kinds=("timer",), at=None):
        with self.lock:
            tasks = list(self._record_at(at)[1])
        for task in tasks:
            if task["id"] == task_id and task["kind"] in kinds:
                return task
        raise ValueError("Unbekannte Aufgabe")

    def task_kind(self, task_id):
        return next((task["kind"] for task in self._current_tasks() if task["id"] == task_id), None)

    def _note_status(self, task, today, at=None):
        if task["kind"] == "browser_time":
            return self._browser_status(task, today)
        return self._timer_status(task, today, at)

    # `at` is the moment something happened on the phone while the PC was off; without it, it happens now.

    def start_task(self, task_id, at=None):
        task = self._timer_task(task_id, at=at)
        with self.lock:
            today = self._record_at(at)[0]
            timer = today.setdefault("timers", {}).setdefault(task_id, {})
            if at is not None and at < timer.get("started_at", at) and not timer.get("note"):
                timer.clear()  # The phone began earlier than the PC; its timer is the one that goes on.
            timer.setdefault("started_at", self.clock() if at is None else at)
            self._save_state()
            return self._timer_status(task, today, at)

    def pause_task(self, task_id, at=None):
        task = self._timer_task(task_id, at=at)
        with self.lock:
            today = self._record_at(at)[0]
            if self._timer_status(task, today, at)["state"] != "running":
                raise ValueError("Der Timer läuft gerade nicht")
            today["timers"][task_id]["paused_at"] = self.clock() if at is None else at
            self._save_state()
            return self._timer_status(task, today, at)

    def resume_task(self, task_id, at=None):
        task = self._timer_task(task_id, at=at)
        with self.lock:
            today = self._record_at(at)[0]
            if self._timer_status(task, today, at)["state"] != "paused":
                raise ValueError("Der Timer ist nicht pausiert")
            timer = today["timers"][task_id]
            now = self.clock() if at is None else at
            timer["paused_seconds"] = timer.get("paused_seconds", 0) + max(0, now - timer.pop("paused_at"))
            self._save_state()
            return self._timer_status(task, today, at)

    def _checked_note(self, task, today, note, number, subject, confirmed):
        """The note with what the task demands of it, or a ValueError with what is missing."""
        note = " ".join((note or "").split())
        progress, record = task["progress"], None
        if progress:
            number, subject = self._read_number(progress, note, number), " ".join((subject or "").split())
            if progress.get("per") and not subject:
                raise ValueError(f"Schreib bitte das {progress['per']} dazu")
            subject = subject if progress.get("per") else None
            # A note from a day that is over goes by what was known then.
            records = {key: known for key, known in self._progress_records(task, today).items()
                       if known["day"] <= today["day"]}
            record = rules.next_record(progress, records, number, subject, confirmed)
        required = task["min_note_chars"]
        if len(note) < required:
            raise ValueError(f"Schreib bitte mindestens {required} Zeichen dazu")
        if task.get("note_pattern") and not re.search(task["note_pattern"], note):
            raise ValueError(task["note_pattern_error"])
        entry = {"day": today["day"], "task": task["id"], "note": note}
        if record:
            where = ", ".join(filter(None, [record["name"], f"{progress['label']} {number}"]))
            entry["note"] = f"{where}: {note}" if note and required else where
            entry.update(number=number, **({"subject": record["name"]} if record["name"] else {}))
            if "typo" in confirmed:
                entry["corrected"] = True
            if progress.get("per") and records and rules.subject_key(subject) not in records:
                entry["new_subject"] = True
        return entry, record

    @staticmethod
    def _read_number(progress, note, number):
        # A page still open from before the update sends no number at all; its note says "Lektion 7". An empty field is
        # only a missing number: digits in the note may be a year or the title of the book.
        found = re.search(r"(\d+)", note) if number is None else re.fullmatch(r"\s*(\d+)\s*", str(number))
        if not found or not 0 < int(found[1]) < MAX_NUMBER:
            raise ValueError(f"Welche {progress['label']}? Schreib bitte die Zahl dazu")
        return int(found[1])

    def _ask_claude(self, task, day, note, confirmed, at=None):
        """Marks for the log line when Claude accepts the note; a ValueError with the reason when not.

        Runs outside the state lock: an answer takes a few seconds, and the enforcer must not wait for it."""
        key = (day, task["id"])
        refused = self.refused_notes.setdefault(key, {})
        reason = refused.get(note.casefold())
        if reason is None:
            timeout = self.config.get("note_check", {}).get("timeout_seconds", 30)
            if at is None and self._day_end(day) - self.clock() < timeout + 5:
                return {"unchecked": True}  # The day would be over before the answer.
            try:
                accepted, reason = self.note_check(task["title"], task["prompt"], note)
            except Exception as error:
                logging.warning("Notiz nicht geprüft (%s): %s", task["id"], error)
                return self._unreachable(key)
            self.note_check_down_since.pop(key, None)
            if accepted:
                return {}
            reason = refused[note.casefold()] = reason or "Die Notiz zeigt noch nicht, was du gemacht hast."
        if len(refused) < NOTE_REFUSALS_BEFORE_DISPUTE:
            raise ValueError(reason)
        if "dispute" in confirmed:
            return {"disputed": reason}
        raise rules.ConfirmNeeded(f"{reason} Stimmt sie trotzdem, kannst du sie so abschließen. Sie steht dann im "
                                  "Wochenreview.", "dispute")

    def _unreachable(self, key):
        since = self.note_check_down_since.setdefault(key, self.clock())
        if self.clock() - since >= NOTE_CHECK_GRACE_SECONDS:
            return {"unchecked": True}
        at = dt.datetime.fromtimestamp(since + NOTE_CHECK_GRACE_SECONDS).strftime("%H:%M")
        raise RetryLater(f"Claude ist gerade nicht erreichbar. Versuch es gleich noch einmal; ab {at} zählt die Notiz "
                         "auch ungeprüft")

    def finish_task(self, task_id, note, number=None, subject=None, confirmed=(), at=None):
        """Ends a task with its note. `confirmed` names the doubts the user has already answered (see ConfirmNeeded)."""
        task = self._timer_task(task_id, kinds=("timer",) if at is not None else ("timer", "browser_time"), at=at)
        with self.lock:
            today = self._record_at(at)[0]
            status = self._note_status(task, today, at)
            if status["state"] == "done":
                if at is not None:
                    self._keep_second_note(task, today, note, status["detail"])
                return status
            if status["state"] == "counting":
                raise ValueError(f"Die {task['minutes']} Minuten sind noch nicht erreicht")
            if status["state"] != "note" and not task.get("skip_timer"):
                raise ValueError("Der Timer ist noch nicht abgelaufen")
            entry, record = self._checked_note(task, today, note, number, subject, confirmed)
        if task["check_note"] and self.note_check:
            entry.update(self._ask_claude(task, entry["day"], entry["note"], confirmed, at))
        with self.lock:
            today = self._record_at(at)[0]
            if today["day"] != entry["day"]:
                raise ValueError("Der Tag ist gerade zu Ende gegangen")
            if self._note_status(task, today, at)["state"] == "done":
                return self._note_status(task, today, at)
            today.setdefault("timers", {}).setdefault(task_id, {})["note"] = entry["note"]
            if record:
                records, key = self._progress_records(task, today), rules.subject_key(record["name"])
                if key not in records or records[key]["day"] <= today["day"]:
                    records[key] = {**record, "day": today["day"]}
            if today["day"] < self.state["day"]:
                self._credit(today["day"], task_id, at, task)
            self._save_state()
            self._log_note(entry)
            return self._note_status(task, today, at)

    def _log_note(self, entry):
        with open(self.log_path, "a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _keep_second_note(self, task, today, note, kept):
        """Done on the PC and on the phone: the first note counts, the other one is not lost."""
        note = " ".join((note or "").split())
        if note and note not in kept:
            self._log_note({"day": today["day"], "task": task["id"], "note": note, "extra": True})
