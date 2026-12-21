"""The Pomodoro timer and its focus statistics. It runs in the service, so PC and phone show the same clock
and closing the page never stops it. Only focus on a subject counts for the lock: towards the timer task that
offers this subject (Focused Work), in place of its own timer."""
import csv
import datetime as dt
import io
import os

from . import checks

MODES = ("focus", "short", "long")
SOUNDS = ("glocke", "klang", "digital", "aus")
DEFAULT_SETTINGS = {"focus": 25, "short": 5, "long": 15, "rounds": 4, "auto_breaks": False, "auto_focus": False,
                    "sound": "glocke", "volume": 60}
LIMITS = {"focus": (1, 180), "short": (1, 60), "long": (1, 120), "rounds": (1, 8), "volume": (0, 100)}
MIN_PART_SECONDS = 60  # Less than a minute on something is a wrong click, not focus.
# A phase that ended longer ago than this ended while the PC slept: the next one must not start in the past.
AUTO_START_SECONDS = 90
MAX_ESTIMATE = 20
SESSIONS_SHOWN = 60
NO_TARGET = {"category": "none", "todo": None, "title": "Ohne Aufgabe"}
NOTICES = {"focus": ("Fokus geschafft", "Zeit für eine Pause."),
           "short": ("Pause vorbei", "Weiter mit der nächsten Runde."),
           "long": ("Lange Pause vorbei", "Bereit für eine neue Reihe?")}


def _fresh(mode="focus", round_=0, target=None, day=None):
    return {"mode": mode, "running": False, "started_at": None, "elapsed": 0, "length": None, "logged": 0,
            "part_at": None, "round": round_, "target": dict(target or NO_TARGET), "day": day}


class PomodoroMixin:
    """data/pomodoro.json: {settings, timer, estimates: {to-do: pomodoros}, subjects: {id: {slot, title}}}.
    data/pomodoro_sessions.json: {"sessions": [{id, day, start, seconds, full, category, todo, title}]}.

    A session is one stretch of focus on one thing; `full` marks the one that completed a pomodoro.
    """

    def _init_pomodoro(self, data_dir):
        self.pomodoro_path = os.path.join(data_dir, "pomodoro.json")
        self.sessions_path = os.path.join(data_dir, "pomodoro_sessions.json")
        stored = self._load_json(self.pomodoro_path)
        self.pomo = {"estimates": {}, "subjects": {}, **stored,
                     "settings": {**DEFAULT_SETTINGS, **stored.get("settings", {})},
                     "timer": {**_fresh(), **stored.get("timer", {})}}
        self.sessions = self._load_json(self.sessions_path).get("sessions", [])
        self.pomo_notice = None

    def _save_pomodoro(self):
        self._save_json(self.pomodoro_path, self.pomo)

    def _save_sessions(self):
        self._save_json(self.sessions_path, {"sessions": self.sessions})

    # The clock

    def _pomo_length(self):
        timer = self.pomo["timer"]
        return timer["length"] or self.pomo["settings"][timer["mode"]] * 60

    def _pomo_elapsed(self, now=None):
        timer = self.pomo["timer"]
        run = max(0, (self.clock() if now is None else now) - timer["started_at"]) if timer["running"] else 0
        return min(self._pomo_length(), timer["elapsed"] + run)

    def _log_part(self, full=False, now=None):
        """Writes down the focus since the last entry. A leftover under a minute stays for the next part."""
        timer = self.pomo["timer"]
        if timer["mode"] != "focus" or timer["part_at"] is None:
            return
        elapsed = self._pomo_elapsed(now)
        seconds = round(elapsed - timer["logged"])
        if seconds < MIN_PART_SECONDS and not full:
            return
        started = dt.datetime.fromtimestamp(timer["part_at"])
        self.sessions.append({
            "id": os.urandom(4).hex(),
            "day": checks.logical_date(started, self.config["day_rollover_hour"]).isoformat(),
            "start": round(timer["part_at"]), "seconds": seconds, "full": full, **timer["target"]})
        timer["logged"] = elapsed
        timer["part_at"] = self.clock() if now is None else now
        self._save_sessions()

    def _enter(self, mode, start_at=None):
        timer = self.pomo["timer"]
        round_ = 0 if timer["mode"] == "long" and mode != "long" else timer["round"]
        self.pomo["timer"] = _fresh(mode, round_, timer["target"], timer["day"])
        if start_at is not None:
            self._run(start_at)

    def _run(self, now):
        timer = self.pomo["timer"]
        timer["length"] = self._pomo_length()
        timer.update(running=True, started_at=now, day=self._today()["day"])
        if timer["part_at"] is None:
            timer["part_at"] = now

    def _next_mode(self):
        timer = self.pomo["timer"]
        if timer["mode"] != "focus":
            return "focus"
        rounds = self.pomo["settings"]["rounds"]
        return "long" if timer["round"] >= rounds else "short"

    def _auto_starts(self, mode):
        return self.pomo["settings"]["auto_focus" if mode == "focus" else "auto_breaks"]

    def _pomo_tick(self):
        """Brings the timer up to date; every read and every loop of the lock comes through here."""
        now = self.clock()
        changed = False
        while self.pomo["timer"]["running"] and self._pomo_elapsed(now) >= self._pomo_length():
            timer = self.pomo["timer"]
            ended = timer["started_at"] + self._pomo_length() - timer["elapsed"]
            finished = timer["mode"]
            if finished == "focus":
                self._log_part(full=True, now=ended)
                timer["round"] += 1
            following = self._next_mode()
            auto = self._auto_starts(following) and now - ended < AUTO_START_SECONDS
            self._enter(following, ended if auto else None)
            self.pomo_notice = NOTICES[finished]
            changed = True
        timer = self.pomo["timer"]
        idle = not timer["running"] and not timer["elapsed"]
        if idle and timer["day"] and timer["day"] != self._today()["day"]:
            self.pomo["timer"] = timer = _fresh(target=timer["target"])
            changed = True
        if idle and timer["target"]["todo"] and not self._open_todo(timer["target"]["todo"]):
            timer["target"] = dict(NO_TARGET)
            changed = True
        if changed:
            self._save_pomodoro()

    def take_pomodoro_notice(self):
        """For the tray: the (title, text) of a phase that just ended, once."""
        with self.lock:
            self._pomo_tick()
            notice, self.pomo_notice = self.pomo_notice, None
            return notice

    def _open_todo(self, todo_id):
        return next((item for item in self.todo_data["items"] if item["id"] == todo_id and not item["done_on"]), None)

    def control_pomodoro(self, action, body):
        with self.lock:
            self._pomo_tick()
            getattr(self, f"_pomo_{action}")(body)
            self._save_pomodoro()
            return self.pomodoro()

    def _pomo_start(self, body):
        if not self.pomo["timer"]["running"]:
            self._run(self.clock())

    def _pomo_pause(self, body):
        timer = self.pomo["timer"]
        if timer["running"]:
            timer.update(elapsed=self._pomo_elapsed(), running=False, started_at=None)

    def _pomo_reset(self, body):
        self._log_part()
        self._enter(self.pomo["timer"]["mode"])

    def _pomo_skip(self, body):
        self._log_part()
        following = self._next_mode()
        self._enter(following, self.clock() if self._auto_starts(following) else None)

    def _pomo_mode(self, body):
        if body.get("mode") not in MODES:
            raise ValueError("Unbekannte Phase")
        self._log_part()
        self._enter(body["mode"])

    def _pomo_target(self, body):
        """What the focus goes to: {"subject": id}, {"todo": id} or neither."""
        if body.get("subject"):
            subject = next((s for s in self._subjects() if s["id"] == body["subject"]), None)
            if not subject:
                raise ValueError("Unbekanntes Thema")
            target = {"category": f"s:{subject['id']}", "todo": None, "title": subject["title"]}
        elif body.get("todo"):
            item = self._open_todo(body["todo"])
            if not item:
                raise ValueError("Dieses To-do ist nicht offen")
            target = {"category": "todo", "todo": item["id"], "title": item["text"]}
        else:
            target = dict(NO_TARGET)
        if target != self.pomo["timer"]["target"]:
            self._log_part()
            self.pomo["timer"]["target"] = target

    def _pomo_estimate(self, body):
        count, todo_id = body.get("count"), body.get("todo")
        if type(count) is not int or not 0 <= count <= MAX_ESTIMATE:
            raise ValueError(f"Die Schätzung geht von 0 bis {MAX_ESTIMATE}")
        self._find_todo(todo_id)
        known = {item["id"] for item in self.todo_data["items"]}
        estimates = {key: value for key, value in self.pomo["estimates"].items() if key in known and key != todo_id}
        self.pomo["estimates"] = {**estimates, todo_id: count} if count else estimates

    def _pomo_settings(self, body):
        settings = dict(self.pomo["settings"])
        for key, value in body.items():
            if key in LIMITS:
                low, high = LIMITS[key]
                if type(value) is not int or not low <= value <= high:
                    raise ValueError(f"Bitte eine Zahl von {low} bis {high} eintragen")
            elif not (key in ("auto_breaks", "auto_focus") and isinstance(value, bool)
                      or key == "sound" and value in SOUNDS):
                raise ValueError("Ungültige Einstellung")
            settings[key] = value
        self.pomo["settings"] = settings

    # What the pages show

    def _subjects(self):
        """The subjects of the timers (Focused Work). Each keeps its colour slot for good, also in old statistics."""
        known = self.pomo["subjects"]
        subjects, changed = [], False
        for task in self._current_tasks():
            for choice in task.get("choices") or []:
                entry = known.get(choice["id"])
                if not entry or entry["title"] != choice["title"]:
                    known[choice["id"]] = {"slot": entry["slot"] if entry else len(known), "title": choice["title"]}
                    changed = True
                subjects.append({"id": choice["id"], **known[choice["id"]]})
        if changed:
            self._save_pomodoro()
        return subjects

    def _pomo_summary(self):
        self._pomo_tick()
        timer, today = self.pomo["timer"], self._today()["day"]
        done = [session for session in self.sessions if session["day"] == today]
        return {"mode": timer["mode"], "running": timer["running"], "started": self._pomo_elapsed() > 0,
                "remaining_seconds": round(self._pomo_length() - self._pomo_elapsed(), 2),
                "title": timer["target"]["title"] if timer["target"]["category"] != "none" else None,
                "today": {"seconds": sum(s["seconds"] for s in done), "full": sum(s["full"] for s in done)}}

    def _pomo_credit(self, category):
        """Show today's subject minutes independently of a direct task timer."""
        if category.startswith("s:"):
            for task in self._current_tasks():
                choices = task.get("choices") or []
                if task["kind"] == "timer" and any(choice["id"] == category[2:] for choice in choices):
                    status = self._timer_status(task, self._today())
                    return {"id": task["id"], "title": task["title"], "minutes": task["minutes"],
                            "seconds": status["focus_seconds"], "state": status["state"]}
        return None

    def pomodoro(self):
        with self.lock:
            summary = self._pomo_summary()
            timer = self.pomo["timer"]
            counts = {}
            for session in self.sessions:
                if session["todo"] and session["full"]:
                    counts[session["todo"]] = counts.get(session["todo"], 0) + 1
            todos = [{**item, "estimate": self.pomo["estimates"].get(item["id"], 0), "full": counts.get(item["id"], 0)}
                     for item in self.todos()["items"] if not item["done_on"]]
            return {**summary, "length_seconds": self._pomo_length(), "round": timer["round"],
                    "credit": self._pomo_credit(timer["target"]["category"]),
                    "target": dict(timer["target"]), "settings": dict(self.pomo["settings"]),
                    "subjects": self._subjects(), "todos": todos, "day": self._today()["day"],
                    "streak": self._focus_streak(), "logged_sessions": len(self.sessions)}

    def _live_focus(self):
        """(day, category, seconds) of the focus phase not written down yet, or None."""
        timer = self.pomo["timer"]
        if timer["mode"] != "focus" or timer["part_at"] is None:
            return None
        started = dt.datetime.fromtimestamp(timer["part_at"])
        day = checks.logical_date(started, self.config["day_rollover_hour"]).isoformat()
        return day, timer["target"]["category"], self._pomo_elapsed() - timer["logged"]

    def _pomo_focus(self, subjects):
        """Seconds of focus today on each of these subjects, the running phase included."""
        focus = {f"s:{subject}": 0 for subject in subjects}
        if not focus:
            return {}
        self._pomo_tick()
        today = self._today()["day"]
        for session in self.sessions:
            if session["day"] == today and session["category"] in focus:
                focus[session["category"]] += session["seconds"]
        live = self._live_focus()
        if live and live[0] == today and live[1] in focus:
            focus[live[1]] += live[2]
        return {subject: focus[f"s:{subject}"] for subject in subjects}

    def _focus_streak(self):
        days = {session["day"] for session in self.sessions}
        day = dt.date.fromisoformat(self._today()["day"])
        if day.isoformat() not in days:
            day -= dt.timedelta(days=1)  # Today can still be added.
        streak = 0
        while day.isoformat() in days:
            streak += 1
            day -= dt.timedelta(days=1)
        return streak

    def pomodoro_stats(self, span="week", day=None):
        """Focus of one week, month or year around a day, by day (a year by month)."""
        if span not in ("week", "month", "year"):
            raise ValueError("Unbekannter Zeitraum")
        with self.lock:
            self._pomo_tick()
            today = self._today()["day"]
            day = dt.date.fromisoformat(day or today)
            if span == "week":
                start = day - dt.timedelta(days=day.weekday())
                end = start + dt.timedelta(days=6)
            elif span == "month":
                start = day.replace(day=1)
                end = (start + dt.timedelta(days=31)).replace(day=1) - dt.timedelta(days=1)
            else:
                start, end = day.replace(month=1, day=1), day.replace(month=12, day=31)
            if span == "year":
                keys = [f"{day.year:04d}-{month:02d}" for month in range(1, 13)]
            else:
                keys = [(start + dt.timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
            inside = [s for s in self.sessions if start.isoformat() <= s["day"] <= end.isoformat()]
            buckets = {key: {} for key in keys}
            targets = {}
            for session in inside:
                bucket = buckets[session["day"][:7] if span == "year" else session["day"]]
                bucket[session["category"]] = bucket.get(session["category"], 0) + session["seconds"]
                key = (session["category"], session["todo"])
                target = targets.setdefault(key, {"category": key[0], "title": session["title"], "seconds": 0, "full": 0})
                target["seconds"] += session["seconds"]
                target["full"] += session["full"]
            self._subjects()
            categories = [{"id": f"s:{key}", **value}
                          for key, value in sorted(self.pomo["subjects"].items(), key=lambda item: item[1]["slot"])]
            categories += [{"id": "todo", "slot": None, "title": "To-dos"},
                           {"id": "none", "slot": None, "title": "Ohne Aufgabe"}]
            used = {session["category"] for session in inside}
            return {
                "span": span, "from": start.isoformat(), "to": end.isoformat(), "today": today,
                "buckets": [{"key": key, "parts": buckets[key]} for key in keys],
                "categories": [category for category in categories if category["id"] in used],
                "targets": sorted(targets.values(), key=lambda target: -target["seconds"]),
                "seconds": sum(s["seconds"] for s in inside), "full": sum(s["full"] for s in inside),
                "days": len({s["day"] for s in inside}),
                "sessions": sorted(inside, key=lambda s: -s["start"])[:SESSIONS_SHOWN], "count": len(inside),
                "first": min((s["day"] for s in self.sessions), default=today),
            }

    def delete_pomodoro_session(self, session_id):
        with self.lock:
            left = [session for session in self.sessions if session["id"] != session_id]
            if len(left) == len(self.sessions):
                raise ValueError("Unbekannter Eintrag")
            self.sessions = left
            self._save_sessions()
            return self.pomodoro()

    def pomodoro_csv(self):
        """Semicolons and a BOM, so a German Excel opens it as a table."""
        out = io.StringIO()
        writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
        writer.writerow(["Tag", "Beginn", "Minuten", "Ganzer Pomodoro", "Bereich", "Woran"])
        with self.lock:
            for session in sorted(self.sessions, key=lambda s: s["start"]):
                area = {"todo": "To-do", "none": ""}.get(session["category"], "Thema")
                start = dt.datetime.fromtimestamp(session["start"]).strftime("%d.%m.%Y %H:%M")
                minutes = f"{session['seconds'] / 60:.1f}".replace(".", ",")
                writer.writerow([session["day"], start, minutes, "ja" if session["full"] else "nein", area,
                                 session["title"]])
        return out.getvalue().encode("utf-8-sig")
