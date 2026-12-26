"""Study tasks and pages: reading path, paper review, research log, AI news, deadlines, typing.

Kept apart from service.py, so updates of the shared code merge without conflicts. LockService inherits StudyMixin.
"""
import datetime as dt
import json
import os
import re

from .paper_merge import PaperMerge
from .calendar_sync import CalendarSync, public_event

TYPING_MAX_REPORT_SECONDS = 60
TYPING_LINK = "https://www.edclub.com/"
PAPERS_LINK = "http://127.0.0.1:47615/papers"
LOG_LINK = "http://127.0.0.1:47615/log"
REVIEW_RATINGS = ("sitzt", "teilweise", "vergessen")
LOG_FIELDS = {"done": "Gemacht", "result": "Ergebnis", "next": "Als Nächstes"}
LOG_MARKER = "<!-- productivity-lock:forschungslog -->"
WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
TERMIN_KINDS = {"meilenstein": "Meilenstein", "frist": "Frist", "pruefung": "Prüfung",
                "treffen": "Treffen", "cluster": "Cluster"}
NEWS_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
NEWS_MAX_BYTES = 200_000
STUDY_TYPES = ("typing", "papers", "paper_review", "log")


def study_task(custom):
    base = {"id": custom["id"], "title": custom["title"]}
    kind = custom["type"]
    if kind == "typing":
        return {**base, "kind": "typing", "minutes": custom["minutes"],
                "link": custom.get("link", TYPING_LINK), "link_text": custom.get("link_text", "Zu edclub")}
    if kind == "papers":
        return {**base, "kind": "papers", "file": custom["file"], "path": custom.get("path"),
                "project": custom.get("project"), "merge": custom.get("merge", {}),
                "min_summary_chars": custom.get("min_summary_chars", 150),
                "min_takeaway_chars": custom.get("min_takeaway_chars", 60),
                "link": PAPERS_LINK, "link_text": "Zum Lesepfad"}
    if kind == "paper_review":
        return {**base, "kind": "paper_review", "intervals": custom.get("intervals", [7, 30, 90]),
                "min_recall_chars": custom.get("min_recall_chars", 80),
                "link": PAPERS_LINK, "link_text": "Zum Wiederholen"}
    if kind == "log":
        return {**base, "kind": "log", "file": custom.get("file"), "project": custom.get("project"),
                "min_done_chars": custom.get("min_done_chars", 40),
                "min_other_chars": custom.get("min_other_chars", 10),
                "link": LOG_LINK, "link_text": "Zum Forschungslog"}
    raise ValueError(f"Unbekannter Aufgabentyp: {kind}")


class StudyMixin:
    def _init_study(self, config, data_dir):
        self.papers_path = os.path.join(data_dir, "papers_progress.json")
        records = self._load_json(self.papers_path)
        self.paper_progress = {k: v for k, v in records.items() if not v.get("unmarked")}
        self.unmarked_papers = {k: v for k, v in records.items() if v.get("unmarked")}
        papers_task = next((task for task in config.get("custom_tasks", []) if task.get("type") == "papers"), {})
        self.paper_merge = PaperMerge(data_dir, papers_task.get("merge"))
        self.research_log_path = os.path.join(data_dir, "research_log.json")
        self.research_log = self._load_json(self.research_log_path)
        self.termine_path = config.get("termine_file")
        self.google_sync = CalendarSync(self)
        self.news_dir = config.get("news_dir")
        self.news_read_path = os.path.join(data_dir, "news_read.json")
        self.news_read = self._load_json(self.news_read_path)

    @staticmethod
    def _load_json(path):
        try:
            with open(path, encoding="utf-8") as file:
                return json.load(file)
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _save_json(path, data):
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
        os.replace(temp, path)

    def _study_status(self, task, today):
        """Status of one of the STUDY_TYPES, or None for every other kind."""
        status = {"typing": self._typing_status, "papers": self._papers_status,
                  "paper_review": self._review_status, "log": self._log_status}.get(task["kind"])
        return status(task, today) if status else None

    def _typing_status(self, task, today):
        seconds = today.get("typing", {}).get(task["id"], {}).get("seconds", 0)
        return {"done": seconds >= task["minutes"] * 60, "error": None,
                "detail": f"{seconds // 60}/{task['minutes']} Min getippt"}

    @staticmethod
    def _reading_plan(task):
        """All reading paths with full paper entries. Read on every call, so edits need no restart.

        The file holds either one path (top-level "papers" list) or several under "paths", whose items
        take title, source and link from the shared "papers" catalogue by id.
        """
        with open(task["file"], encoding="utf-8") as file:
            raw = json.load(file)
        if "paths" not in raw:
            raw = {"paths": [{**raw, "id": "main", "title": raw.get("title", "Lesepfad"), "items": raw["papers"]}]}
        catalogue = raw.get("papers", {}) if isinstance(raw.get("papers"), dict) else {}
        paths = []
        for path in raw["paths"]:
            papers = [{**catalogue.get(item["id"], {}), **item} for item in path["items"]]
            for paper in papers:
                paper.setdefault("short", paper["id"])
                paper.setdefault("related", [])
            paths.append({key: value for key, value in path.items() if key != "items"} | {"papers": papers})
        if not paths:
            raise ValueError("Keine Lesepfade in der Datei")
        wanted = task.get("path")
        default = next((path["id"] for path in paths if path["id"] == wanted), paths[0]["id"])
        return {"paths": paths, "default": default}

    @staticmethod
    def _brain(task):
        """The optional second route in gehirn.json next to the reading plan; None when missing or broken.

        Never raises: the project's reading plan has to keep working without it.
        """
        try:
            with open(os.path.join(os.path.dirname(task["file"]), "gehirn.json"), encoding="utf-8") as file:
                brain = json.load(file)
        except (OSError, ValueError):
            return None
        return brain if isinstance(brain, dict) and isinstance(brain.get("nodes"), dict) else None

    def _known_papers(self, task, plan):
        """Everything that can be ticked off: the reading plan first, then the second route without lecture topics."""
        papers = self._all_papers(plan)
        for pid, node in ((self._brain(task) or {}).get("nodes") or {}).items():
            if node.get("o") != "V":
                url = node.get("u") or (f"https://arxiv.org/abs/{node['a']}" if node.get("a") else "")
                papers.setdefault(pid, {"id": pid, "short": node.get("n", pid), "title": node.get("T"), "url": url})
        return papers

    @staticmethod
    def _all_papers(plan):
        papers = {}
        for path in plan["paths"]:
            for paper in path["papers"]:
                papers.setdefault(paper["id"], paper)
        return papers

    def _papers_status(self, task, today):
        try:
            plan = self._reading_plan(task)
            papers = self._known_papers(task, plan)
            path = next(path for path in plan["paths"] if path["id"] == plan["default"])
        except (OSError, ValueError, KeyError, TypeError, StopIteration) as error:
            return {"done": False, "detail": "Leseliste konnte nicht gelesen werden", "error": str(error)}
        read_today = [pid for pid, entry in self.paper_progress.items()
                      if entry.get("read_on") == today["day"] and pid in papers]
        if read_today:
            return {"done": True, "detail": f"Heute gelesen: {papers[read_today[0]]['short']}", "error": None}
        unread = [paper for paper in path["papers"] if paper["id"] not in self.paper_progress]
        if not unread:
            # Fall back to the other paths before giving up, and never lock forever on a finished list.
            unread = [paper for paper in papers.values() if paper["id"] not in self.paper_progress]
        if not unread:
            return {"done": True, "detail": "Leseliste komplett. Neue Paper in papers.json eintragen", "error": None}
        return {"done": False, "detail": f"Als Nächstes: {unread[0]['short']}", "error": None}

    def _papers_task(self):
        for task in self.tasks:
            if task["kind"] == "papers":
                return task
        raise ValueError("Keine Paper-Aufgabe eingerichtet")

    def papers(self):
        """The reading plan with progress, for the reading path page."""
        task = self._papers_task()
        with self.lock:
            today = self._today()
            review_task = self._find_task("paper_review")
            review = None
            if review_task:
                schedule = {pid: self._next_review(review_task, entry) for pid, entry in self.paper_progress.items()}
                review = {
                    "due": sorted((pid for pid, day in schedule.items() if day and day <= today["day"]),
                                  key=lambda pid: schedule[pid]),
                    "next": schedule,
                    "min_recall_chars": review_task["min_recall_chars"],
                    "ratings": list(REVIEW_RATINGS),
                }
            return {
                "plan": self._reading_plan(task),
                "brain": self._brain(task),
                "progress": self.paper_progress,
                "unmarked": list(self.unmarked_papers),
                "merged": self.paper_merge.merged(),
                "today": today["day"],
                "min_summary_chars": task["min_summary_chars"],
                "min_takeaway_chars": task["min_takeaway_chars"],
                "project": task.get("project"),
                "review": review,
            }

    def set_paper_mark(self, paper_id, marked):
        """Pause or restore an existing record without changing its dates or notes."""
        with self.lock:
            task = self._papers_task()
            if paper_id not in self._known_papers(task, self._reading_plan(task)):
                raise ValueError("Unbekanntes Paper")
            active, paused = self.paper_progress.copy(), self.unmarked_papers.copy()
            source, target = (paused, active) if marked else (active, paused)
            if paper_id not in source:
                raise ValueError("Lesestatus hat sich geändert. Bitte neu laden.")
            entry = source.pop(paper_id).copy()
            if marked:
                entry.pop("unmarked")
            else:
                entry["unmarked"] = True
            target[paper_id] = entry
            self._save_json(self.papers_path, {**paused, **active})
            self.paper_progress, self.unmarked_papers = active, paused
            return self.papers()

    def read_paper(self, paper_id, summary, takeaway):
        """Marks a paper as read with notes in the reader's own words; later calls only edit the notes."""
        task = self._papers_task()
        summary = " ".join((summary or "").split())
        takeaway = " ".join((takeaway or "").split())
        if paper_id not in self._known_papers(task, self._reading_plan(task)):
            raise ValueError("Unbekanntes Paper")
        if len(summary) < task["min_summary_chars"]:
            raise ValueError(f"Die Kernaussage braucht mindestens {task['min_summary_chars']} Zeichen")
        if len(takeaway) < task["min_takeaway_chars"]:
            raise ValueError(f"Der Projektbezug braucht mindestens {task['min_takeaway_chars']} Zeichen")
        with self.lock:
            today = self._today()
            if paper_id in self.unmarked_papers:
                raise ValueError("Stelle zuerst deine gespeicherte Notiz wieder her.")
            entry = self.paper_progress.setdefault(paper_id, {"read_on": today["day"]})
            entry.update({"summary": summary, "takeaway": takeaway})
            self._save_json(self.papers_path, {**self.unmarked_papers, **self.paper_progress})
        return self.papers()

    # --- Comparison with Claude ------------------------------------------------------------------

    def _merge_paper(self, paper_id):
        """Paper and notes, once it is read and no review is due: the comparison would give the answer away."""
        task = self._papers_task()
        paper = self._known_papers(task, self._reading_plan(task)).get(paper_id)
        entry = self.paper_progress.get(paper_id)
        if not paper or not entry:
            raise ValueError("Hak das Paper erst mit deinen eigenen Worten ab")
        review = self._find_task("paper_review")
        due = self._next_review(review, entry) if review else None
        if due and due <= self._today()["day"]:
            raise ValueError("Wiederhole das Paper erst aus dem Kopf, dann kannst du vergleichen")
        return paper, entry

    def paper_comparison(self, paper_id):
        with self.lock:
            paper, entry = self._merge_paper(paper_id)
            return {"id": paper_id, "short": paper["short"], "title": paper.get("title") or paper["short"],
                    "notes": {key: entry.get(key, "") for key in ("summary", "takeaway")},
                    "project": self._papers_task().get("project"), **self.paper_merge.state(paper_id)}

    def start_comparison(self, paper_id):
        with self.lock:
            paper, entry = self._merge_paper(paper_id)
            self.paper_merge.start(paper_id, paper.get("url"), entry)
        return self.paper_comparison(paper_id)

    def save_comparison(self, paper_id, items):
        with self.lock:
            self._merge_paper(paper_id)
            self.paper_merge.save(paper_id, items, self._today()["day"])
        return self.paper_comparison(paper_id)

    def paper_pdf(self, paper_id):
        """Path of the PDF a comparison was made from."""
        task = self._papers_task()
        paper = self._known_papers(task, self._reading_plan(task)).get(paper_id) or {}
        path, _ = self.paper_merge.pdf_path(paper.get("url"))
        if not path or not os.path.isfile(path):
            raise ValueError("Zu diesem Paper liegt kein PDF hier")
        return path

    def _find_task(self, kind):
        return next((task for task in self.tasks if task["kind"] == kind), None)

    @staticmethod
    def _next_review(task, entry):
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
        intervals = task["intervals"]
        if level >= len(intervals):
            return None
        return (dt.date.fromisoformat(base) + dt.timedelta(days=intervals[level])).isoformat()

    def _review_status(self, task, today):
        papers_task = self._find_task("papers")
        try:
            papers = self._known_papers(papers_task, self._reading_plan(papers_task)) if papers_task else {}
        except (OSError, ValueError, KeyError, TypeError) as error:
            return {"done": False, "detail": "Leseliste konnte nicht gelesen werden", "error": str(error)}

        def short(pid):
            return papers.get(pid, {}).get("short", pid)

        day = today["day"]
        reviewed = [pid for pid, entry in self.paper_progress.items()
                    if any(review["on"] == day for review in entry.get("reviews", []))]
        if reviewed:
            return {"done": True, "detail": f"Heute wiederholt: {short(reviewed[0])}", "error": None}
        schedule = {pid: self._next_review(task, entry) for pid, entry in self.paper_progress.items()}
        due = sorted((when, pid) for pid, when in schedule.items() if when and when <= day)
        if due:
            more = f" (+{len(due) - 1} weitere)" if len(due) > 1 else ""
            return {"done": False, "detail": f"Fällig: {short(due[0][1])}{more}",
                    "link": f"{PAPERS_LINK}#{due[0][1]}", "error": None}
        upcoming = sorted(when for when in schedule.values() if when)
        detail = "Nichts fällig"
        if upcoming:
            detail += f" · nächste am {dt.date.fromisoformat(upcoming[0]).strftime('%d.%m.')}"
        return {"done": True, "detail": detail, "error": None}

    def review_paper(self, paper_id, recall, rating):
        """Records a recall from memory and how well it matched the old notes."""
        task = self._find_task("paper_review")
        if not task:
            raise ValueError("Keine Wiederhol-Aufgabe eingerichtet")
        recall = " ".join((recall or "").split())
        if rating not in REVIEW_RATINGS:
            raise ValueError("Ungültige Bewertung")
        with self.lock:
            today = self._today()
            entry = self.paper_progress.get(paper_id)
            if not entry:
                raise ValueError("Dieses Paper ist noch nicht gelesen")
            due = self._next_review(task, entry)
            if not due or due > today["day"]:
                raise ValueError("Dieses Paper ist heute nicht zum Wiederholen fällig")
            if len(recall) < task["min_recall_chars"]:
                raise ValueError(f"Schreib mindestens {task['min_recall_chars']} Zeichen aus dem Kopf")
            entry.setdefault("reviews", []).append({"on": today["day"], "recall": recall, "rating": rating})
            self._save_json(self.papers_path, {**self.unmarked_papers, **self.paper_progress})
        return self.papers()

    # --- Research log ---------------------------------------------------------------------------

    def _log_status(self, task, today):
        entry = self.research_log.get(today["day"])
        if not entry:
            return {"done": False, "detail": "Zwei, drei Sätze: gemacht, Ergebnis, als Nächstes", "error": None}
        text = entry["done"]
        return {"done": True, "detail": text if len(text) <= 90 else text[:88] + " …", "error": None}

    def log_data(self):
        task = self._find_task("log")
        if not task:
            raise ValueError("Kein Forschungslog eingerichtet")
        with self.lock:
            today = self._today()
            entries = [{"day": day, **entry} for day, entry in sorted(self.research_log.items(), reverse=True)]
            return {"today": today["day"], "entries": entries, "fields": LOG_FIELDS, "file": task["file"],
                    "project": task.get("project"),
                    "min_done_chars": task["min_done_chars"], "min_other_chars": task["min_other_chars"]}

    def write_log(self, fields):
        """Saves today's log entry (editable all day) and rewrites the Markdown file."""
        task = self._find_task("log")
        if not task:
            raise ValueError("Kein Forschungslog eingerichtet")
        entry = {key: " ".join(str((fields or {}).get(key) or "").split()) for key in LOG_FIELDS}
        if len(entry["done"]) < task["min_done_chars"]:
            raise ValueError(f"„Gemacht“ braucht mindestens {task['min_done_chars']} Zeichen")
        for key in ("result", "next"):
            if len(entry[key]) < task["min_other_chars"]:
                raise ValueError(f"„{LOG_FIELDS[key]}“ braucht mindestens {task['min_other_chars']} Zeichen")
        with self.lock:
            today = self._today()
            self.research_log[today["day"]] = entry
            self._save_json(self.research_log_path, self.research_log)
            if task["file"]:
                self._write_log_markdown(task["file"], task.get("project"))
        return self.log_data()

    def _write_log_markdown(self, target, project=None):
        # Never overwrite a file someone else wrote.
        if os.path.exists(target):
            with open(target, encoding="utf-8") as file:
                if LOG_MARKER not in file.read(2000):
                    raise ValueError(f"{target} gibt es schon und stammt nicht vom Lock; Eintrag nur im Lock gespeichert")
        lines = [
            f"# Forschungslog {project}" if project else "# Forschungslog", "",
            LOG_MARKER,
            "*Wird vom Productivity Lock geschrieben (http://127.0.0.1:47615/log), neueste Einträge oben. "
            "Änderungen direkt in dieser Datei werden beim nächsten Eintrag überschrieben.*", "",
        ]
        for day, entry in sorted(self.research_log.items(), reverse=True):
            date = dt.date.fromisoformat(day)
            lines += [f"## {WEEKDAYS[date.weekday()]} {date.strftime('%d.%m.%Y')}", ""]
            lines += [f"- **{label}:** {entry[key]}" for key, label in LOG_FIELDS.items()]
            lines.append("")
        temp = target + ".tmp"
        with open(temp, "w", encoding="utf-8") as file:
            file.write("\n".join(lines))
        os.replace(temp, target)

    # --- AI news -------------------------------------------------------------------------------

    def _news_days(self):
        if not self.news_dir or not os.path.isdir(self.news_dir):
            return []
        days = [match[1] for match in map(NEWS_FILE.match, os.listdir(self.news_dir)) if match]
        return sorted(days, reverse=True)

    def _read_news(self, day):
        with open(os.path.join(self.news_dir, f"{day}.md"), encoding="utf-8") as file:
            return file.read(NEWS_MAX_BYTES)

    def news(self, day=None):
        """One briefing as Markdown plus the list of all days, newest first."""
        days = self._news_days()
        if not days:
            raise ValueError("Noch kein Briefing vorhanden")
        if day is None:
            day = days[0]
        if day not in days:
            raise ValueError("Für diesen Tag gibt es kein Briefing")
        return {"day": day, "today": self._calendar_today().isoformat(), "days": days,
                "read": day in self.news_read, "markdown": self._read_news(day)}

    def mark_news_read(self, day):
        """Remembers that a briefing was read to the end. Not a task, only a hint on the checklist."""
        if day not in self._news_days():
            raise ValueError("Für diesen Tag gibt es kein Briefing")
        with self.lock:
            if day not in self.news_read:
                self.news_read[day] = self._now().isoformat(timespec="seconds")
                self._save_json(self.news_read_path, self.news_read)
        return {"day": day, "read": True}

    @staticmethod
    def _plain(text):
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
        return re.sub(r"[*_`]", "", text).strip()

    def _news_teaser(self):
        """The newest briefing's TL;DR for the checklist."""
        try:
            days = self._news_days()
            if not days:
                return None
            lines = self._read_news(days[0]).splitlines()
        except OSError:
            return None
        points, inside = [], False
        for line in lines:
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
        return {"day": days[0], "today": days[0] == self._calendar_today().isoformat(), "points": points[:3],
                "read": days[0] in self.news_read}

    # --- Deadlines ------------------------------------------------------------------------------

    def _load_termine(self):
        if not self.termine_path or not os.path.exists(self.termine_path):
            return []
        with open(self.termine_path, encoding="utf-8") as file:
            events = json.load(file)
        if not isinstance(events, list):
            raise ValueError("termine.json muss eine Liste sein")
        return events

    def _calendar_today(self):
        # Countdowns use the real date, not the 4 o'clock lock day.
        return self._now().date()

    def _with_countdown(self, event, today):
        start = dt.date.fromisoformat(event["date"])
        end = dt.date.fromisoformat(event.get("end") or event["date"])
        if end > start and event.get("end_time") == "00:00":
            end -= dt.timedelta(days=1)
            event = {**event, "last_day": end.isoformat()}
        state = "past" if end < today else ("running" if start <= today else "upcoming")
        return {**event, "days": (start - today).days, "end_days": (end - today).days, "state": state}

    def termine(self):
        with self.lock:
            today = self._calendar_today()
            visible = [public_event(e) for e in self._load_termine()
                       if e.get("_google", {}).get("pending") != "delete"]
            events = sorted(visible, key=lambda event: (
                event["date"], event.get("time") or "", event.get("end") or ""))
            return {"today": today.isoformat(), "kinds": TERMIN_KINDS, "supports_time": True,
                    "events": [self._with_countdown(event, today) for event in events]}

    def termine_page(self):
        """Deadlines and to-dos share one calendar."""
        return {**self.termine(), "todos": self.todos()}

    def _upcoming_termine(self, limit=3):
        try:
            events = self.termine()["events"]
        except (OSError, ValueError, KeyError, TypeError):
            return []
        return [event for event in events if event["state"] != "past"][:limit]

    def calendar_status(self, desktop=False):
        with self.lock:
            return self.google_sync.status(self._load_termine(), desktop)

    def add_termin(self, body, termin_id=None):
        body = body or {}
        title = " ".join(str(body.get("title") or "").split())
        note = " ".join(str(body.get("note") or "").split())
        kind = body.get("kind") or "frist"
        time = body.get("time")
        end_time = body.get("end_time")
        location = " ".join(str(body.get("location") or "").split())
        if len(location) > 500:
            raise ValueError("Der Ort ist zu lang.")
        if end_time and (not time or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", str(end_time))):
            raise ValueError("Bitte Start- und Endzeit überprüfen.")
        if time not in (None, "") and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", str(time)):
            raise ValueError("Ungültige Uhrzeit")
        try:
            start = dt.date.fromisoformat(str(body.get("date")))
            end = dt.date.fromisoformat(str(body["end"])) if body.get("end") else None
        except ValueError:
            raise ValueError("Ungültiges Datum") from None
        if end and end < start:
            raise ValueError("Das Ende liegt vor dem Anfang")
        if end_time and (not end or start == end) and end_time <= time:
            raise ValueError("Die Endzeit muss nach dem Beginn liegen.")
        if not 3 <= len(title) <= 120 and not termin_id:
            raise ValueError("Der Titel braucht 3 bis 120 Zeichen")
        if not isinstance(kind, str) or kind not in TERMIN_KINDS:
            raise ValueError("Unbekannte Art")
        if not self.termine_path:
            raise ValueError("Keine Termin-Datei eingerichtet")
        event = {"id": os.urandom(4).hex(), "date": start.isoformat(), "title": title, "kind": kind}
        if time:
            event["time"] = time
        if end and end != start:
            event["end"] = end.isoformat()
        if end_time:
            event["end_time"] = end_time
        if location:
            event["location"] = location
        if note:
            event["note"] = note[:300]
        with self.lock:
            events = self._load_termine()
            old = None
            if termin_id:
                old = self._editable(events, termin_id, body)
                if not 1 <= len(title) <= 250:
                    raise ValueError("Bitte einen Titel mit maximal 250 Zeichen eintragen.")
                event["id"] = termin_id
                events[events.index(old)] = event
            else:
                events.append(event)
            if body.get("sync") is True or (old and old.get("_google")):
                if body.get("sync") is not True:
                    raise ValueError("Google-Änderung bitte ausdrücklich bestätigen.")
                self.google_sync.queue(event, old, body.get("destination"))
            self._save_json(self.termine_path, events)
            self.google_sync.version += 1
            if event.get("_google"):
                self.google_sync.wake.set()
        return self.termine_page()

    @staticmethod
    def _editable(events, termin_id, body):
        old = next((e for e in events if e.get("id") == termin_id), None)
        if not old or old.get("_google", {}).get("pending") == "delete":
            raise ValueError("Unbekannter Termin")
        if body.get("revision") and body["revision"] != public_event(old)["revision"]:
            raise ValueError("Termin wurde inzwischen geändert. Bitte neu laden.")
        return old

    def delete_termin(self, termin_id, body=None):
        with self.lock:
            events = self._load_termine()
            old = self._editable(events, termin_id, body or {})
            if old.get("_google"):
                if not body or body.get("sync") is not True:
                    raise ValueError("Löschen in Google bitte bestätigen.")
                self.google_sync.queue(old, old)
                old["_google"]["pending"] = "delete"
            else:
                events.remove(old)
            self._save_json(self.termine_path, events)
            self.google_sync.version += 1
            if old.get("_google"):
                self.google_sync.wake.set()
        return self.termine_page()

    def add_typing(self, seconds):
        """Credits seconds of real typing, as counted by the extension, to every typing task."""
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or seconds <= 0:
            raise ValueError("Ungültige Tippzeit")
        with self.lock:
            today = self._today()
            now = self.clock()
            typing = today.setdefault("typing", {})
            for task in self.tasks:
                if task["kind"] != "typing":
                    continue
                entry = typing.setdefault(task["id"], {"seconds": 0})
                # Never more than the time since the last report, so several tabs cannot add up.
                elapsed = now - entry.get("reported_at", now - TYPING_MAX_REPORT_SECONDS)
                entry["seconds"] += int(max(0, min(seconds, elapsed, TYPING_MAX_REPORT_SECONDS)))
                entry["reported_at"] = now
            self._save_state()
            return {task_id: entry["seconds"] for task_id, entry in typing.items()}
