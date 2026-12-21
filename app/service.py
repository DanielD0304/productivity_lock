"""Daily state: combines the tasks, runs the timers, remembers what is done."""
import datetime as dt
import json
import os
import re
import threading
import time
from urllib.parse import urlsplit

from . import checks, history
from .chats import CHATS, read_sessions, status as chat_status
from .pomodoro import PomodoroMixin
from .week import WeekMixin
from .study import STUDY_TYPES, StudyMixin, study_task
from .todos import TodoMixin

LEETCODE_TTL_SECONDS = 120
GITHUB_TTL_SECONDS = 300
REMOTE_MIN_REFRESH_SECONDS = 5
REMOTE_ERROR_RETRY_SECONDS = 30
JOKER_MIN_REASON_CHARS = 3
# The extension beats once a minute; a second beat within this time (other tab, other browser) adds nothing.
HEARTBEAT_MIN_SECONDS = 50
TASK_ID = re.compile(r"^[a-z0-9_-]+$")


def _calendar_week(day):
    return dt.date.fromisoformat(day).isocalendar()[:2]


# Types a task in custom_tasks or in a phase may have; the built-in tasks have their own.
CUSTOM_TYPES = ("timer", "check", "github", "anki", "browser_time", *STUDY_TYPES)
ANKI_KEYS = ("profile", "decks", "exclude_decks", "cards", "minutes", "min_answer_ms")
ANKI_HINT = "Auf dem Handy gelernt? Synchronisiere Anki einmal am PC."
PHASE_KEYS = {"from", "name", "disable", "tasks", "override"}
WEEKDAY_NAMES = ("mo", "di", "mi", "do", "fr", "sa", "so")
# Days a task with per_week remembers; more than a week is never needed.
COMPLETED_KEEP_DAYS = 14


def _custom_task(custom):
    base = {"id": custom["id"], "title": custom["title"]}
    kind = custom["type"]
    if kind == "github":
        return {**base, "kind": "remote", "username": custom["username"], "ttl": GITHUB_TTL_SECONDS,
                "ignore_repos": list(custom.get("ignore_repos", [])),
                "link": custom.get("link"), "link_text": custom.get("link_text") or "Öffnen"}
    if kind in STUDY_TYPES:
        return study_task(custom)
    if kind not in ("timer", "check"):
        raise ValueError(f"Unbekannter Aufgabentyp: {kind}")
    return {
        **base,
        "kind": "timer",
        "minutes": custom["minutes"] if kind == "timer" else 0,
        "link": custom.get("link"), "link_text": custom.get("link_text") or "Öffnen",
        "choices": _choices(custom),
        **_note_rules(custom),
    }


def _choices(custom):
    """Subjects of a timer, like [{"id": "robotik", "title": "Robotik"}]: one of them is picked at the start."""
    choices = custom.get("choices") or []
    if choices and custom["type"] != "timer":
        raise ValueError(f"choices von {custom['id']} gehen nur bei einem Timer")
    ids = [choice.get("id") for choice in choices if choice.get("title")]
    if len(ids) != len(choices) or len(set(ids)) != len(ids) or not all(TASK_ID.match(str(i)) for i in ids):
        raise ValueError(f"choices von {custom['id']} brauchen eindeutige id und title")
    return [{"id": choice["id"], "title": choice["title"]} for choice in choices]


def _note_rules(custom):
    """What the note after a timer must hold; note_pattern is a regular expression it has to contain."""
    prompt = custom.get("prompt", "Was hast du gemacht?")
    rules = {"min_note_chars": custom.get("min_note_chars", 3), "prompt": prompt}
    pattern = custom.get("note_pattern")
    if pattern is not None:
        try:
            re.compile(pattern)
        except (re.error, TypeError):
            raise ValueError(f"note_pattern von {custom['id']} ist kein gültiger regulärer Ausdruck") from None
        rules["note_pattern"] = pattern
        rules["note_pattern_error"] = custom.get("note_pattern_error") or f"Die Notiz passt noch nicht. {prompt}"
    return rules


def _anki_task(definition, config):
    """The built-in task takes everything from config["anki"]; others only profile and min_answer_ms."""
    defaults = config["anki"]
    if not definition.get("builtin"):
        defaults = {key: defaults[key] for key in ("profile", "min_answer_ms") if key in defaults}
    settings = {**defaults, **{key: definition[key] for key in ANKI_KEYS if key in definition}}
    # Without decks every deck counts; that has to be meant, so it needs exclude_decks.
    if not settings.get("decks") and "exclude_decks" not in settings:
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
        own = task["settings"].get("decks") or []
        exclude = []
        for other in anki:
            if other is task or other["settings"].get("profile") != task["settings"].get("profile"):
                continue
            for deck in other["settings"].get("decks") or []:
                if deck in own:
                    raise ValueError(f"Das Deck {deck} zählt für zwei Anki-Aufgaben")
                if not own or any(deck.startswith(prefix + "::") for prefix in own):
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
    """per_week: due only once the days left just reach the goal. weekdays: only on these days, like ["so"]."""
    per_week = definition.get("per_week")
    if per_week is not None and definition["type"] not in ("leetcode", "chat"):
        if not isinstance(per_week, int) or not 1 <= per_week <= 7:
            raise ValueError(f"per_week von {definition['id']} muss eine Zahl von 1 bis 7 sein")
        task["per_week"] = per_week
    weekdays = definition.get("weekdays")
    if weekdays is not None:
        if not weekdays or not set(weekdays) <= set(WEEKDAY_NAMES):
            raise ValueError(f"weekdays von {definition['id']} sind Tage aus {', '.join(WEEKDAY_NAMES)}")
        task["weekdays"] = [WEEKDAY_NAMES.index(name) for name in weekdays]
    if definition.get("suggestions"):
        task["suggestions"] = list(definition["suggestions"])
    return task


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
        return {"id": task_id, "title": title, "kind": "chat", "settings": settings,
                "hint": f"Der Knopf öffnet Claude Code mit {skill}.",
                "action_path": f"/chats/{task_id}/start", "action_text": f"{title} starten"}
    return _custom_task(definition)


def _base_definitions(config):
    """The tasks without any phase, as definitions a phase can switch off or change."""
    reading = config["reading"]
    definitions = [
        {"id": "anki", "title": "Anki", "type": "anki"},
        {"id": "leetcode", "title": "LeetCode", "type": "leetcode"},
        {"id": "reading", "title": "Lesen", "type": "timer", "minutes": reading["minutes"],
         "min_note_chars": reading["min_note_chars"], "prompt": "Was hast du gelesen?"},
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


def _apply_phase(definitions, phase):
    where = f"Phase ab {phase['from']}"
    unknown_keys = set(phase) - PHASE_KEYS
    if unknown_keys:
        raise ValueError(f"{where}: unbekannter Schlüssel {', '.join(sorted(unknown_keys))}")
    known = {definition["id"] for definition in definitions}
    disabled = set(phase.get("disable", []))
    for task_id in disabled - known:
        raise ValueError(f"{where}: unbekannte Aufgabe {task_id} in disable")
    definitions = [definition for definition in definitions if definition["id"] not in disabled]
    definitions += [dict(task) for task in phase.get("tasks", [])]
    overrides = phase.get("override", {})
    by_id = {definition["id"]: definition for definition in definitions}
    for task_id, values in overrides.items():
        if task_id not in by_id:
            raise ValueError(f"{where}: unbekannte oder abgeschaltete Aufgabe {task_id} in override")
        if {"id", "type", "builtin"} & set(values):
            raise ValueError(f"{where}: override darf id und type nicht ändern")
        by_id[task_id].update(values)
    return definitions


def build_tasks(config, day=None):
    """The tasks of a learning day; without a day (or without phases) the tasks without any phase."""
    definitions = _base_definitions(config) + [dict(custom) for custom in config.get("custom_tasks", [])]
    phase = phase_for(config, day) if day else None
    if phase:
        definitions = _apply_phase(definitions, phase)
    tasks = []
    for definition in definitions:
        if not definition.get("builtin") and definition.get("type") not in CUSTOM_TYPES:
            raise ValueError(f"Unbekannter Aufgabentyp: {definition.get('type')}")
        task = _schedule(definition, _builtin_task(definition, config))
        if day and "weekdays" in task and day.weekday() not in task["weekdays"]:
            continue
        tasks.append(task)
    _exclude_shared_decks(tasks)
    ids = [task["id"] for task in tasks]
    if len(ids) != len(set(ids)) or not all(TASK_ID.match(task_id) for task_id in ids):
        raise ValueError("Aufgaben-IDs müssen eindeutig sein und dürfen nur a-z, 0-9, _ und - enthalten")
    return tasks


def chat_settings(config, chat_id, day):
    """The settings a chat has on a learning day, after its phase; None when it is paused or switched off."""
    return next((task["settings"] for task in build_tasks(config, day) if task["id"] == chat_id), None)


def validate_config(config):
    """Builds every phase once, so a broken phase fails at start and not weeks later at 4 a.m."""
    if config["joker"].get("scope", "task") not in ("task", "day"):
        raise ValueError("joker.scope ist task (ein Joker je Aufgabe) oder day (ein Joker für den ganzen Tag)")
    build_tasks(config)
    for phase in config.get("phases", []):
        try:
            start = dt.date.fromisoformat(phase["from"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Jede Phase braucht ein Startdatum in from, etwa 2026-12-07") from None
        build_tasks(config, start)


class LockService(StudyMixin, TodoMixin, PomodoroMixin, WeekMixin):
    def __init__(self, config, data_dir, clock=time.time, anki_check=None, leetcode_check=None):
        self.config = config
        self.clock = clock
        self.state_path = os.path.join(data_dir, "state.json")
        self.log_path = os.path.join(data_dir, "notes_log.jsonl")
        self.chat_paths = {chat_id: os.path.join(data_dir, f"{chat_id}.jsonl") for chat_id in CHATS}
        self.anki_check = anki_check or self._read_anki
        per_week = config["leetcode"].get("per_week")
        self.leetcode_check = leetcode_check or (
            lambda username, start: checks.check_leetcode(username, start, per_week))
        validate_config(config)
        self.tasks_day = checks.logical_date(self._now(), config["day_rollover_hour"]).isoformat()
        self.tasks = build_tasks(config, dt.date.fromisoformat(self.tasks_day))
        self.lock = threading.RLock()
        self.anki_cache = {}
        self.remote_cache = {}
        self.remote_checked_at = {}
        os.makedirs(data_dir, exist_ok=True)
        self.state = self._load_state()
        self._init_study(config, data_dir)
        self._init_todos(data_dir)
        self._init_pomodoro(data_dir)
        self._init_week(data_dir)
        self.choice_days = self._read_choice_days()

    def _now(self):
        return dt.datetime.fromtimestamp(self.clock())

    def _load_state(self):
        return self._load_json(self.state_path)

    def _save_state(self):
        self._save_json(self.state_path, self.state)

    def _today(self):
        """Today's record; starting a new day resets everything but the long-term records."""
        day = checks.logical_date(self._now(), self.config["day_rollover_hour"]).isoformat()
        if self.state.get("day") != day:
            self._remember_completed(self.state)
            self.state = {
                "day": day,
                "done": {},
                "timers": {},
                "browser": {},
                "jokers": self.state.get("jokers", []),
                "completed": self.state.get("completed", {}),
                "history": self.state.get("history", {}),
                "task_jokers": self.state.get("task_jokers", {"earned": {}, "spent": {}}),
            }
            self.anki_cache = {}
            self.remote_cache = {}
            self.remote_checked_at = {}
            self._save_state()
        if self.tasks_day != day:
            # A phase may start today: the tasks hold per learning day, without a restart.
            self.tasks = build_tasks(self.config, dt.date.fromisoformat(day))
            self.tasks_day = day
        return self.state

    def _remember_completed(self, state):
        """A weekly task done on the day now ending counts, even if no status was asked after it."""
        if "day" not in state:
            return
        completed = state.setdefault("completed", {})
        for task in self.tasks:
            if not task.get("per_week"):
                continue
            done = task["id"] in state.get("done", {}) or state.get("timers", {}).get(task["id"], {}).get("note")
            days = completed.setdefault(task["id"], [])
            if done and state["day"] not in days:
                days.append(state["day"])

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
        result = chat_status(sessions, dt.date.fromisoformat(today["day"]), task["settings"], task["title"])
        if result.get("keep"):
            today["done"][chat_id] = result["detail"]
            self._save_state()
        return {"done": result["done"], "detail": result["detail"], "error": None}

    def _run_remote(self, task, start):
        if task["id"] == "leetcode":
            return self.leetcode_check(self.config["leetcode"]["username"], start)
        return checks.check_github(task["username"], start, task.get("ignore_repos", ()))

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

    def _timer_status(self, task, today):
        minutes = task["minutes"]
        timer = today.setdefault("timers", {}).get(task["id"], {})
        base = {"error": None, "minutes": minutes, "prompt": task["prompt"]}
        choices = task.get("choices") or []
        focus = self._pomo_focus([choice["id"] for choice in choices])
        focused = sum(focus.values())
        by_focus = bool(choices) and focused >= minutes * 60
        choice_id = self._timer_choice(timer, focus) if by_focus else timer.get("choice")
        chosen = next((choice["title"] for choice in choices if choice["id"] == choice_id), None)
        if choices:
            base["focus_seconds"] = focused
            base["choice"] = choice_id
            base["choices"] = [{**choice, "last": self.choice_days.get((task["id"], choice["id"]))}
                               for choice in choices]
        if timer.get("note"):
            detail = f"{chosen}: {timer['note']}" if chosen else timer["note"]
            return {**base, "done": True, "detail": detail, "state": "done", "remaining_seconds": 0}
        if by_focus:
            return {**base, "done": False, "remaining_seconds": 0, "state": "note", "detail": task["prompt"]}
        started = timer.get("started_at")
        if minutes and started is None:
            detail = f"{minutes} Minuten, dann ein Satz dazu"
            if focused >= 60:
                detail = f"{int(focused // 60)} von {minutes} Min per Pomodoro"
            return {**base, "done": False, "detail": detail,
                    "state": "idle", "remaining_seconds": minutes * 60}
        # A pause pushes the end back by its length; while paused, time stands still at paused_at.
        now = timer.get("paused_at", self.clock())
        remaining = max(0, round(started + minutes * 60 + timer.get("paused_seconds", 0) - now)) if minutes else 0
        if remaining and "paused_at" in timer:
            return {**base, "done": False, "remaining_seconds": remaining, "state": "paused",
                    "detail": f"{chosen} angehalten" if chosen else "Timer angehalten"}
        return {**base, "done": False, "remaining_seconds": remaining,
                "state": "running" if remaining else "note",
                "detail": (f"{chosen} läuft" if chosen else "Timer läuft") if remaining else task["prompt"]}

    @staticmethod
    def _timer_choice(timer, focus):
        """The subject picked by hand, else the one the Pomodoro focus of today mostly went to."""
        return timer.get("choice") or (max(focus, key=focus.get) if any(focus.values()) else None)

    def _read_choice_days(self):
        """(task, choice) -> last day it was done, from the notes log."""
        days = {}
        try:
            with open(self.log_path, encoding="utf-8") as file:
                for line in file:
                    try:
                        entry = json.loads(line)
                        if entry.get("choice"):
                            days[entry["task"], entry["choice"]] = entry["day"]
                    except (ValueError, KeyError, AttributeError):
                        continue
        except OSError:
            pass
        return days

    def _browser_status(self, task, today):
        """Minutes the extension saw the site in front; then a sentence, like after a timer."""
        minutes = task["minutes"]
        counted = today.get("browser", {}).get(task["id"], {}).get("minutes", 0)
        note = today.get("timers", {}).get(task["id"], {}).get("note")
        base = {"error": None, "minutes": minutes, "counted_minutes": counted, "prompt": task["prompt"],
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
            result = self._study_status(task, today) or self._timer_status(task, today)
        credit = today.get("credited", {}).get(task["id"])
        if credit and not result["done"]:
            # Manual one-day credit written into state.json; it disappears with the next day.
            result = {"done": True, "detail": f"Gutgeschrieben: {credit}", "error": None}
        if task.get("per_week"):
            result = self._weekly_status(task, today, result)
        joker = self._joker_status(task["id"], today)
        excused = not result["done"] and joker["active"]
        if excused:
            result = {**result, "done": True, "detail": f"Joker: {joker['reason']}"}
        return {
            **result,
            "title": task["title"],
            "kind": task["kind"],
            "link": result.get("link", task.get("link")),
            "link_text": task.get("link_text"),
            "action_path": task.get("action_path"),
            "action_text": task.get("action_text"),
            "hint": self._hint(task, today),
            "joker": joker,
            "joker_used": excused,
        }

    def _hint(self, task, today):
        """A task with suggestions shows one a day, in turn, so there is always an idea to start from."""
        suggestions = task.get("suggestions")
        if not suggestions:
            return task.get("hint")
        pick = suggestions[dt.date.fromisoformat(today["day"]).toordinal() % len(suggestions)]
        return f"Idee für heute: {pick}"

    def _weekly_status(self, task, today, result):
        """Like the chats: free on the early days of the week, required once the days left just reach the goal."""
        day = dt.date.fromisoformat(today["day"])
        completed = today.setdefault("completed", {})
        days = completed.get(task["id"], [])
        if result["done"] and today["day"] not in days:
            oldest = (day - dt.timedelta(days=COMPLETED_KEEP_DAYS)).isoformat()
            days = completed[task["id"]] = [d for d in days if d >= oldest] + [today["day"]]
            self._save_state()
        monday = (day - dt.timedelta(days=day.weekday())).isoformat()
        count = len([d for d in days if monday <= d <= today["day"]])
        per_week = task["per_week"]
        progress = f"{count}/{per_week} diese Woche"
        if result["done"]:
            return {**result, "detail": f"{result['detail']} ({progress})"}
        needed = per_week - count
        if needed <= 0:
            return {**result, "done": True, "optional": True, "detail": f"Wochenziel geschafft ({progress})"}
        if needed < 7 - day.weekday():
            return {**result, "done": True, "optional": True, "detail": f"Heute frei ({progress})"}
        return {**result, "detail": f"{progress}: heute dran. {result['detail']}"}

    def _joker_status(self, task_id, today):
        """One joker per task and calendar week; it excuses that task for the day it is set."""
        allowed = 0 if self._joker_for_day() else self.config["joker"]["per_week"]
        week = _calendar_week(today["day"])
        used = [j for j in today.get("jokers", []) if j.get("task") == task_id and _calendar_week(j["day"]) == week]
        current = next((j for j in used if j["day"] == today["day"]), None)
        return {
            "active": current is not None,
            "reason": current["reason"] if current else None,
            "left": max(0, allowed - len(used)),
            "per_week": allowed,
        }

    def _joker_for_day(self):
        return self.config["joker"].get("scope", "task") == "day"

    def _day_joker_status(self, today):
        """joker.scope "day": one joker a week that frees the whole day, instead of one per task."""
        allowed = self.config["joker"]["per_week"] if self._joker_for_day() else 0
        week = _calendar_week(today["day"])
        used = [j for j in today.get("jokers", []) if not j.get("task") and _calendar_week(j["day"]) == week]
        current = next((j for j in used if j["day"] == today["day"]), None) if allowed else None
        return {
            "active": current is not None,
            "reason": current["reason"] if current else None,
            "left": max(0, allowed - len(used)),
            "per_week": allowed,
        }

    def _rule_status(self, today, items):
        """Skip rule: all tasks but `skippable` unlock the day. Every task done beyond that earns a
        single-task joker, which lowers the requirement by one on another day."""
        total = len(items)
        finished = sum(item["done"] for item in items.values())
        base = max(0, total - self.config.get("skippable", 0))
        record = today.setdefault("task_jokers", {"earned": {}, "spent": {}})
        earned_today = max(0, finished - base)
        if record["earned"].get(today["day"], 0) != earned_today:
            if earned_today:
                record["earned"][today["day"]] = earned_today
            else:
                record["earned"].pop(today["day"], None)
            self._save_state()
        spent_today = record["spent"].get(today["day"], 0)
        balance = sum(record["earned"].values()) - sum(record["spent"].values())
        return {
            "required": max(0, base - spent_today),
            "base": base,
            "finished": finished,
            "total": total,
            "spent_today": spent_today,
            "earned_today": earned_today,
            "left": max(0, balance),
        }

    def _record_history(self, today, items, joker, rule):
        finished = rule["finished"]
        jokers = [item["title"] for item in items.values() if item["joker_used"]]
        if finished >= rule["required"]:
            result = "joker" if jokers and len(jokers) == len(items) else "done"
        elif joker["active"]:
            result = "joker"
            jokers = ["ganzer Tag"]
        elif finished:
            result = "partial"
        else:
            return
        entry = {"result": result, "done": finished, "total": len(items), "jokers": jokers}
        if rule["required"] < len(items):
            entry["required"] = rule["required"]
        days = today.setdefault("history", {})
        if days.get(today["day"]) != entry:
            days[today["day"]] = entry
            self._save_state()

    def status(self, refresh=False, network=True):
        if network:
            for task in self._current_tasks():
                if task["kind"] == "remote":
                    self._refresh_remote(task, refresh)
        with self.lock:
            today = self._today()
            items = {task["id"]: self._task_status(task, today) for task in self.tasks}
            joker = self._day_joker_status(today)
            rule = self._rule_status(today, items)
            self._record_history(today, items, joker, rule)
            return {
                "day": today["day"],
                "unlocked": joker["active"] or rule["finished"] >= rule["required"],
                "checks": items,
                "joker": joker,
                "rule": rule,
                "history": history.summarize(today.get("history", {}), today["day"]),
                "termine": self._upcoming_termine(),
                "todos": self._todo_status(),
                "pomodoro": self._pomo_summary(),
                "week": self._week_summary(),
                "news": self._news_teaser(),
            }

    def use_day_joker(self, reason):
        reason = " ".join((reason or "").split())
        with self.lock:
            if not self._joker_for_day():
                raise ValueError("Hier gilt ein Joker je Aufgabe")
            status = self.status(network=False)
            joker = status["joker"]
            if joker["active"]:
                return joker
            if status["unlocked"]:
                raise ValueError("Heute ist schon alles erledigt")
            if joker["left"] == 0:
                raise ValueError("Der Joker für diese Woche ist schon verbraucht")
            if len(reason) < JOKER_MIN_REASON_CHARS:
                raise ValueError("Schreib bitte kurz dazu, warum du den Joker brauchst")
            today = self._today()
            today.setdefault("jokers", []).append({"day": today["day"], "reason": reason})
            self._save_state()
            return self._day_joker_status(today)

    def use_task_joker(self):
        """Spends one earned single-task joker: today one task fewer is needed."""
        with self.lock:
            status = self.status(network=False)
            if status["unlocked"]:
                raise ValueError("Heute ist schon freigeschaltet")
            if status["rule"]["left"] == 0:
                raise ValueError("Du hast gerade keinen Einzel-Joker")
            spent = self._today()["task_jokers"]["spent"]
            spent[status["day"]] = spent.get(status["day"], 0) + 1
            self._save_state()
            return self.status(network=False)

    def use_joker(self, task_id, reason):
        reason = " ".join((reason or "").split())
        with self.lock:
            status = self.status(network=False)
            item = status["checks"].get(task_id)
            if item is None:
                raise ValueError("Unbekannte Aufgabe")
            joker = item["joker"]
            if joker["active"]:
                return joker
            if item["done"]:
                raise ValueError("Diese Aufgabe ist heute schon erledigt")
            if joker["left"] == 0:
                raise ValueError("Der Joker dieser Aufgabe ist für diese Woche schon verbraucht")
            if len(reason) < JOKER_MIN_REASON_CHARS:
                raise ValueError("Schreib bitte kurz dazu, warum du den Joker brauchst")
            today = self._today()
            today.setdefault("jokers", []).append({"day": today["day"], "task": task_id, "reason": reason})
            self._save_state()
            return self._joker_status(task_id, today)

    def _timer_task(self, task_id, kinds=("timer",)):
        for task in self._current_tasks():
            if task["id"] == task_id and task["kind"] in kinds:
                return task
        raise ValueError("Unbekannte Aufgabe")

    def task_kind(self, task_id):
        return next((task["kind"] for task in self._current_tasks() if task["id"] == task_id), None)

    def _note_status(self, task, today):
        if task["kind"] == "browser_time":
            return self._browser_status(task, today)
        return self._timer_status(task, today)

    def start_task(self, task_id, choice=None):
        """With choices, a second start only changes the subject; the timer keeps running. A paused one goes on."""
        task = self._timer_task(task_id)
        choices = [known["id"] for known in task.get("choices") or []]
        if choices and choice not in choices:
            raise ValueError("Wähl zuerst ein Fach")
        with self.lock:
            today = self._today()
            timer = today.setdefault("timers", {}).setdefault(task_id, {})
            timer.setdefault("started_at", self.clock())
            if choices and not timer.get("note"):
                timer["choice"] = choice
            self._end_pause(timer)
            self._save_state()
            return self._timer_status(task, today)

    def _end_pause(self, timer):
        if "paused_at" in timer:
            timer["paused_seconds"] = timer.get("paused_seconds", 0) + self.clock() - timer.pop("paused_at")

    def pause_task(self, task_id):
        task = self._timer_task(task_id)
        with self.lock:
            today = self._today()
            if self._timer_status(task, today)["state"] != "running":
                raise ValueError("Der Timer läuft gerade nicht")
            today["timers"][task_id]["paused_at"] = self.clock()
            self._save_state()
            return self._timer_status(task, today)

    def resume_task(self, task_id):
        task = self._timer_task(task_id)
        with self.lock:
            today = self._today()
            if self._timer_status(task, today)["state"] != "paused":
                raise ValueError("Der Timer ist nicht angehalten")
            self._end_pause(today["timers"][task_id])
            self._save_state()
            return self._timer_status(task, today)

    def finish_task(self, task_id, note):
        task = self._timer_task(task_id, kinds=("timer", "browser_time"))
        note = " ".join((note or "").split())
        with self.lock:
            today = self._today()
            state = self._note_status(task, today)["state"]
            if state == "done":
                return self._note_status(task, today)
            if state == "counting":
                raise ValueError(f"Die {task['minutes']} Minuten sind noch nicht erreicht")
            if state != "note":
                raise ValueError("Der Timer ist noch nicht abgelaufen")
            required = task["min_note_chars"]
            if len(note) < required:
                raise ValueError(f"Schreib bitte mindestens {required} Zeichen dazu")
            if task.get("note_pattern") and not re.search(task["note_pattern"], note):
                raise ValueError(task["note_pattern_error"])
            today.setdefault("timers", {}).setdefault(task_id, {})["note"] = note
            self._save_state()
            entry = {"day": today["day"], "task": task_id, "note": note}
            # Reached by Pomodoro alone, the timer never got a subject: it is the one the focus went to.
            focus = self._pomo_focus([known["id"] for known in task.get("choices") or []])
            choice = self._timer_choice(today["timers"][task_id], focus)
            if choice:
                today["timers"][task_id]["choice"] = choice
                self._save_state()
                entry["choice"] = choice
                self.choice_days[task_id, choice] = today["day"]
            with open(self.log_path, "a", encoding="utf-8") as file:
                file.write(json.dumps(entry, ensure_ascii=False) + "\n")
            return self._note_status(task, today)
