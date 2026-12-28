"""The pages beside the checklist: reading path, deadlines, the week's plans and AI news.

None of it locks anything, except a plan on its day: the service puts it on the checklist (see todos). The checklist shows the next deadlines, the open plans and the news headlines in its
side column; each page lives in extension/ and talks to the routes in server.py.
"""
import datetime as dt
import json
import os
import re
import threading

from . import checks, dayplan, todos

REVIEW_RATINGS = ("sitzt", "teilweise", "vergessen")
TERMIN_KINDS = {"frist": "Frist", "pruefung": "Prüfung", "treffen": "Treffen", "vorlesung": "Vorlesung", "sport": "Sport",
                "arbeit": "Arbeit", "reise": "Reise", "geburtstag": "Geburtstag", "meilenstein": "Meilenstein"}
NEWS_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
NEWS_MAX_BYTES = 200_000
TODO_MIN_CHARS = 3
TODO_MAX_CHARS = 200
SIDE_TERMINE = 4


def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return default


def _save_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temp, path)


def _clean(text):
    return " ".join(str(text or "").split())


class Pages:
    def __init__(self, config, root, data_dir, now=dt.datetime.now):
        settings = config.get("pages", {})
        resolve = lambda path: path if os.path.isabs(path) else os.path.join(root, path)  # noqa: E731
        self.rollover = config["day_rollover_hour"]
        self.now = now
        self.lock = threading.RLock()
        self.papers_file = resolve(settings.get("papers_file", "papers.json"))
        self.review_days = list(settings.get("paper_review_days", [7, 30, 90]))
        self.min_summary_chars = settings.get("min_summary_chars", 60)
        self.min_takeaway_chars = settings.get("min_takeaway_chars", 0)
        self.min_recall_chars = settings.get("min_recall_chars", 60)
        self.news_dir = resolve(settings.get("news_dir", os.path.join(data_dir, "news")))
        self.progress_path = os.path.join(data_dir, "papers_progress.json")
        self.termine_path = os.path.join(data_dir, "termine.json")
        self.news_read_path = os.path.join(data_dir, "news_read.json")
        self.todo_path = os.path.join(data_dir, "wochenreview.jsonl")
        self.holidays = list(config.get("holidays", []))
        self.sync = None  # TerminSync, set by main.py when the Termine are synced with calendars and mail

    def _day(self):
        """The lock day (after the rollover hour), for what counts as read or reviewed today."""
        return checks.logical_date(self.now(), self.rollover).isoformat()

    def side(self):
        """What the checklist shows beside the tasks. A broken file empties its panel instead of the checklist."""
        result = {}
        for key, load in (("termine", self.upcoming_termine), ("todos", self.later_todos), ("news", self.news_teaser),
                          ("papers_due", self.papers_due),
                          ("termine_sync", lambda: self.sync.side() if self.sync else None)):
            try:
                result[key] = load()
            except (OSError, ValueError, KeyError, TypeError):
                result[key] = None
        return result

    # --- Reading path ---------------------------------------------------------------------------

    def _plan(self):
        """All paths with full paper entries. Read on every call, so edits need no restart."""
        with open(self.papers_file, encoding="utf-8") as file:
            raw = json.load(file)
        catalogue = raw.get("papers", {})
        paths = []
        for path in raw["paths"]:
            papers = [{**catalogue.get(item["id"], {}), **item} for item in path["items"]]
            for paper in papers:
                paper.setdefault("short", paper["id"])
                paper.setdefault("related", [])
            paths.append({key: value for key, value in path.items() if key != "items"} | {"papers": papers})
        if not paths:
            raise ValueError("Keine Lesepfade in der Datei")
        default = raw.get("default", paths[0]["id"])
        if not any(path["id"] == default for path in paths):
            default = paths[0]["id"]
        return {"paths": paths, "default": default}

    @staticmethod
    def _known(plan):
        return {paper["id"] for path in plan["paths"] for paper in path["papers"]}

    def _next_review(self, entry):
        """Day the paper is due again, or None once every interval is passed.

        "sitzt" moves to the next interval, "teilweise" repeats it, "vergessen" starts over.
        """
        level, base = 0, entry.get("read_on")
        if not base:
            return None
        for review in entry.get("reviews", []):
            base = review["on"]
            if review["rating"] == "sitzt":
                level += 1
            elif review["rating"] == "vergessen":
                level = 0
        if level >= len(self.review_days):
            return None
        return (dt.date.fromisoformat(base) + dt.timedelta(days=self.review_days[level])).isoformat()

    def papers(self):
        with self.lock:
            progress = _load_json(self.progress_path, {})
            today = self._day()
            schedule = {pid: self._next_review(entry) for pid, entry in progress.items()}
            due = sorted((pid for pid, day in schedule.items() if day and day <= today), key=lambda pid: schedule[pid])
            return {
                "plan": self._plan(),
                "progress": progress,
                "today": today,
                "min_summary_chars": self.min_summary_chars,
                "min_takeaway_chars": self.min_takeaway_chars,
                "review": {"due": due, "next": schedule, "min_recall_chars": self.min_recall_chars,
                           "ratings": list(REVIEW_RATINGS)} if self.review_days else None,
            }

    def papers_due(self):
        """How many read papers are due for a review today; a hint on the checklist, never a task."""
        if not self.review_days:
            return 0
        progress = _load_json(self.progress_path, {})
        today = self._day()
        return sum(1 for entry in progress.values() if (self._next_review(entry) or "9999") <= today)

    def read_paper(self, paper_id, summary, takeaway):
        """Marks a paper as read with notes in one's own words; later calls only edit the notes."""
        summary, takeaway = _clean(summary), _clean(takeaway)
        if paper_id not in self._known(self._plan()):
            raise ValueError("Unbekanntes Paper")
        if len(summary) < self.min_summary_chars:
            raise ValueError(f"Die Kernaussage braucht mindestens {self.min_summary_chars} Zeichen")
        if len(takeaway) < self.min_takeaway_chars:
            raise ValueError(f"Was du mitnimmst, braucht mindestens {self.min_takeaway_chars} Zeichen")
        with self.lock:
            progress = _load_json(self.progress_path, {})
            entry = progress.setdefault(paper_id, {"read_on": self._day()})
            entry.update({"summary": summary, "takeaway": takeaway})
            _save_json(self.progress_path, progress)
        return self.papers()

    def unread_paper(self, paper_id):
        """Takes a tick back, notes and reviews included."""
        with self.lock:
            progress = _load_json(self.progress_path, {})
            if progress.pop(paper_id, None) is None:
                raise ValueError("Dieses Paper ist nicht als gelesen markiert")
            _save_json(self.progress_path, progress)
        return self.papers()

    def review_paper(self, paper_id, recall, rating):
        """Records a recall from memory and how well it matched the old notes."""
        if not self.review_days:
            raise ValueError("Wiederholen ist abgeschaltet")
        recall = _clean(recall)
        if rating not in REVIEW_RATINGS:
            raise ValueError("Ungültige Bewertung")
        with self.lock:
            progress = _load_json(self.progress_path, {})
            entry = progress.get(paper_id)
            if not entry:
                raise ValueError("Dieses Paper ist noch nicht gelesen")
            due = self._next_review(entry)
            if not due or due > self._day():
                raise ValueError("Dieses Paper ist heute nicht zum Wiederholen fällig")
            if len(recall) < self.min_recall_chars:
                raise ValueError(f"Schreib mindestens {self.min_recall_chars} Zeichen aus dem Kopf")
            entry.setdefault("reviews", []).append({"on": self._day(), "recall": recall, "rating": rating})
            _save_json(self.progress_path, progress)
        return self.papers()

    # --- Deadlines ------------------------------------------------------------------------------

    def _load_termine(self):
        events = _load_json(self.termine_path, [])
        if not isinstance(events, list):
            raise ValueError("termine.json muss eine Liste sein")
        return events

    def _save_termine(self, events):
        _save_json(self.termine_path, events)

    @staticmethod
    def _with_countdown(event, today):
        start = dt.date.fromisoformat(event["date"])
        end = dt.date.fromisoformat(event.get("end") or event["date"])
        state = "past" if end < today else ("running" if start <= today else "upcoming")
        return {**event, "days": (start - today).days, "end_days": (end - today).days, "state": state}

    def termine(self):
        # Countdowns use the real date, not the lock day.
        with self.lock:
            today = self.now().date()
            events = sorted(self._load_termine(), key=lambda event: (event["date"], event.get("time", ""), event.get("end", "")))
            weekly = [event for event in events if event.get("weekly") and event.get("end", today.isoformat()) >= today.isoformat()]
            weekly.sort(key=lambda event: (dt.date.fromisoformat(event["date"]).weekday(), event["time"]))
            return {"today": today.isoformat(), "kinds": TERMIN_KINDS,
                    "events": [self._with_countdown(event, today) for event in events if not event.get("weekly")],
                    # Lectures, training, work: they fill the day, but nobody counts down to them.
                    "weekly": weekly, "holidays": self.holidays,
                    "sync": self.sync.status() if self.sync else None}

    def all_termine(self):
        """Every entry as it is stored, for the plan of the day; none if the file is broken."""
        try:
            with self.lock:
                return self._load_termine()
        except ValueError:
            return []

    def upcoming_termine(self, limit=SIDE_TERMINE):
        return [event for event in self.termine()["events"] if event["state"] != "past"][:limit]

    def add_termin(self, body):
        body = body or {}
        title, note = _clean(body.get("title")), _clean(body.get("note"))
        time, until = _clean(body.get("time")), _clean(body.get("until"))
        weekly = bool(body.get("weekly"))
        kind = body.get("kind") or "frist"
        try:
            start = dt.date.fromisoformat(str(body.get("date")))
            end = dt.date.fromisoformat(str(body["end"])) if body.get("end") else None
        except ValueError:
            raise ValueError("Ungültiges Datum") from None
        if end and end < start:
            raise ValueError("Das Ende liegt vor dem Anfang")
        if not 3 <= len(title) <= 120:
            raise ValueError("Der Titel braucht 3 bis 120 Zeichen")
        if kind not in TERMIN_KINDS:
            raise ValueError("Unbekannte Art")
        try:
            begin, finish = (dayplan.minutes_of(clock) if clock else None for clock in (time, until))
        except ValueError:
            raise ValueError("Uhrzeit bitte als 14:30") from None
        if begin is None and (until or weekly):
            raise ValueError("Ab wann? Dazu fehlt die Uhrzeit")
        # Only an evening may end after midnight, within the same learning day.
        if finish is not None and finish <= begin and finish > self.rollover * 60:
            raise ValueError("Das Ende liegt vor dem Anfang")
        event = {"id": os.urandom(4).hex(), "date": start.isoformat(), "title": title, "kind": kind}
        if time:
            event["time"] = time.zfill(5)
        if until:
            event["until"] = until.zfill(5)
        if weekly:
            event["weekly"] = True
        if end and (weekly or end != start):
            event["end"] = end.isoformat()
        if note:
            event["note"] = note[:300]
        with self.lock:
            events = self._load_termine()
            events.append(event)
            self._save_termine(events)
        return self.termine()

    def delete_termin(self, termin_id):
        with self.lock:
            events = self._load_termine()
            kept = [event for event in events if event.get("id") != termin_id]
            if len(kept) == len(events):
                raise ValueError("Unbekannter Termin")
            removed = next(event for event in events if event.get("id") == termin_id)
            if removed.get("uid") and self.sync:
                self.sync.hide(removed["uid"])
            self._save_termine(kept)
        return self.termine()

    def skip_termin(self, termin_id, day):
        """A weekly entry falls out on one day; asked again, it takes place after all."""
        try:
            day = dt.date.fromisoformat(str(day))
        except ValueError:
            raise ValueError("Ungültiges Datum") from None
        with self.lock:
            events = self._load_termine()
            event = next((event for event in events if event.get("id") == termin_id and event.get("weekly")), None)
            if event is None or not dayplan.takes_place({**event, "skip": []}, day):
                raise ValueError("An diesem Tag ist der Termin nicht")
            skipped = set(event.get("skip", [])) ^ {day.isoformat()}
            recent = (self.now().date() - dt.timedelta(days=30)).isoformat()
            event["skip"] = sorted(iso for iso in skipped if iso >= recent)
            self._save_termine(events)
        return self.termine()

    # --- The week's plans -----------------------------------------------------------------------

    def todos(self):
        """Plans from the Wochenreview that no later entry marked as done, oldest first."""
        return [{"text": todo["text"], "since": todo["since"].isoformat(), "due": todo["due"].isoformat() if todo["due"] else None}
                for todo in todos.open_ones(todos.read(self.todo_path, self.rollover))]

    def later_todos(self):
        """The plans beside the checklist: those due by today are on it."""
        today = self._day()
        return [todo for todo in self.todos() if not todo["due"] or todo["due"] > today]

    def _log_todo(self, **plans):
        todos.log(self.todo_path, self.now(), **plans)
        return {"todos": self.todos()}

    def add_todo(self, text):
        # The Wochenreview separates plans with ";" on the command line, so one plan never holds one.
        text = _clean(text).replace(";", ",")
        if not TODO_MIN_CHARS <= len(text) <= TODO_MAX_CHARS:
            raise ValueError(f"Ein Vorhaben braucht {TODO_MIN_CHARS} bis {TODO_MAX_CHARS} Zeichen")
        if any(todo["text"].lower() == text.lower() for todo in self.todos()):
            raise ValueError("Das steht schon auf der Liste")
        return self._log_todo(new=[text])

    def finish_todo(self, text):
        text = _clean(text)
        if not any(todo["text"].lower() == text.lower() for todo in self.todos()):
            raise ValueError("Dieses Vorhaben ist nicht mehr offen")
        return self._log_todo(done=[text])

    # --- AI news --------------------------------------------------------------------------------

    def _news_days(self):
        if not os.path.isdir(self.news_dir):
            return []
        return sorted((match[1] for match in map(NEWS_FILE.match, os.listdir(self.news_dir)) if match), reverse=True)

    def _read_news(self, day):
        with open(os.path.join(self.news_dir, f"{day}.md"), encoding="utf-8") as file:
            return file.read(NEWS_MAX_BYTES)

    def news(self, day=None):
        """One briefing as Markdown plus the list of all days, newest first."""
        days = self._news_days()
        if not days:
            raise ValueError("Noch kein Briefing vorhanden")
        day = day or days[0]
        if day not in days:
            raise ValueError("Für diesen Tag gibt es kein Briefing")
        return {"day": day, "today": self.now().date().isoformat(), "days": days,
                "read": day in _load_json(self.news_read_path, {}), "markdown": self._read_news(day)}

    def mark_news_read(self, day):
        """Remembers that a briefing was read to the end. Not a task, only a hint on the checklist."""
        if day not in self._news_days():
            raise ValueError("Für diesen Tag gibt es kein Briefing")
        with self.lock:
            read = _load_json(self.news_read_path, {})
            if day not in read:
                read[day] = self.now().isoformat(timespec="seconds")
                _save_json(self.news_read_path, read)
        return {"day": day, "read": True}

    @staticmethod
    def _plain(text):
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
        return re.sub(r"[*_`]", "", text).strip()

    def news_teaser(self):
        """The newest briefing's TL;DR points for the checklist: the "- " lines right below "**TL;DR**"."""
        days = self._news_days()
        if not days:
            return None
        points, inside = [], False
        for line in self._read_news(days[0]).splitlines():
            if "TL;DR" in line:
                inside = True
                rest = self._plain(line.split("TL;DR", 1)[1].lstrip(":*– -"))
                if rest:
                    points.append(rest)
                continue
            if inside:
                if line.lstrip().startswith(("- ", "* ")):
                    points.append(self._plain(line.lstrip()[2:]))
                elif line.strip() or points:
                    break
        return {"day": days[0], "today": days[0] == self.now().date().isoformat(), "points": points[:3],
                "read": days[0] in _load_json(self.news_read_path, {})}
