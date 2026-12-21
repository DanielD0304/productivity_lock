"""The week: focus on the subjects against a weekly goal, one draw for reaching it, and two savings pots.

Only a bonus on top. Nothing here ever counts for the lock, and no money moves: the savings balance changes
only when the user confirms a manual transfer."""
import datetime as dt
import os
import random

ONE_WEEK = dt.timedelta(days=7)
TIERS = 3  # Small, medium, big.
# From this share of the goal on, the chances in percent of a small, medium and big reward.
ODDS = ((1.5, (30, 40, 30)), (1.25, (50, 35, 15)), (0, (70, 25, 5)))
# Mixed, so equal tiers do not sit next to each other.
WHEEL_ORDER = ((0, "gift"), (1, "gift"), (0, "euro"), (2, "gift"), (1, "euro"), (2, "euro"))
DEFAULT_SETTINGS = {"bonus": 5, "cap": 40, "gifts": ["Lieblingskaffee", "Essen bestellen", "Kinoabend"],
                    "euros": [2, 5, 15]}
DEFAULT_GOAL_HOURS = 8
DEFAULT_POTS = {"ziel": {"title": "Kopfhörer", "target": 200, "balance": 0},
                "spass": {"title": "Spaß", "target": None, "balance": 0}}
MAX_TITLE_CHARS = 40


def monday_of(day):
    day = dt.date.fromisoformat(day)
    return (day - dt.timedelta(days=day.weekday())).isoformat()


def odds_for(share):
    return next(odds for least, odds in ODDS if share >= least)


def _whole(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name}: bitte eine ganze Zahl von {low} bis {high}")
    return value


def _title(value, name):
    value = " ".join(value.split()) if isinstance(value, str) else ""
    if not 1 <= len(value) <= MAX_TITLE_CHARS:
        raise ValueError(f"{name}: bitte 1 bis {MAX_TITLE_CHARS} Zeichen")
    return value


def _balance(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100000:
        raise ValueError(f"{name}: bitte einen Betrag ab 0 €")
    return round(value, 2)


class WeekMixin:
    """data/week.json: {since, settings, goals: {monday it holds from: hours}, pots: {id: {title, target, balance}},
    weeks: {monday: {bonus, draw}}, given: {month: euros}, open: [{id, gift} or {id, euro, pot, why}]}.

    A draw is {at, parts, won, pot}: settled once and stored, `at` is where on the wheel (0 to 1) it landed.
    """

    def _init_week(self, data_dir):
        self.week_path = os.path.join(data_dir, "week.json")
        stored = self._load_json(self.week_path)
        self.week_random = random.SystemRandom()
        since = stored.get("since") or monday_of(self._today()["day"])
        self.week_data = {"since": since, "goals": {since: DEFAULT_GOAL_HOURS}, "weeks": {}, "given": {}, "open": [],
                          **stored, "settings": {**DEFAULT_SETTINGS, **stored.get("settings", {})},
                          "pots": stored.get("pots") or {key: dict(pot) for key, pot in DEFAULT_POTS.items()}}
        if not stored and not os.path.exists(self.week_path):
            self._save_week()

    def _save_week(self):
        self._save_json(self.week_path, self.week_data)

    def _goal_seconds(self, monday):
        goals = self.week_data["goals"]
        known = [start for start in goals if start <= monday]
        return goals[max(known) if known else min(goals)] * 3600

    def _week_focus(self):
        """{day: {subject: seconds}} of all focus on subjects, the running phase included."""
        self._pomo_tick()
        days = {}
        parts = [(s["day"], s["category"], s["seconds"]) for s in self.sessions]
        live = self._live_focus()
        for day, category, seconds in parts + ([live] if live else []):
            if category.startswith("s:"):
                subjects = days.setdefault(day, {})
                subjects[category[2:]] = subjects.get(category[2:], 0) + seconds
        return days

    def _week_total(self, focus, monday, last=None):
        """Seconds from this Monday up to and including `last`, the Sunday unless told otherwise."""
        last = last or (dt.date.fromisoformat(monday) + dt.timedelta(days=6)).isoformat()
        return sum(sum(subjects.values()) for day, subjects in focus.items() if monday <= day <= last)

    def _money_left(self):
        month = self._today()["day"][:7]
        return max(0, self.week_data["settings"]["cap"] - self.week_data["given"].get(month, 0))

    def _give(self, euro):
        month = self._today()["day"][:7]
        self.week_data["given"][month] = self.week_data["given"].get(month, 0) + euro

    def _add_open(self, **entry):
        self.week_data["open"].append({"id": os.urandom(4).hex(), **entry})

    def _settle_weeks(self, focus):
        """Writes down each week that reached its goal, with its fixed bonus. Afterwards it stays reached."""
        monday = self.week_data["since"]
        current = monday_of(self._today()["day"])
        changed = False
        while monday <= current:
            if monday not in self.week_data["weeks"] and self._week_total(focus, monday) >= self._goal_seconds(monday):
                bonus = min(self.week_data["settings"]["bonus"], self._money_left())
                self.week_data["weeks"][monday] = {"bonus": bonus, "draw": None}
                if bonus:
                    self._give(bonus)
                    self._add_open(euro=bonus, pot="ziel", why="Wochenziel")
                changed = True
            monday = (dt.date.fromisoformat(monday) + ONE_WEEK).isoformat()
        if changed:
            self._save_week()

    def _wheel(self, share):
        """The reward ring: each tier's share in two halves, a treat and money. Past the month's limit only treats."""
        settings, left = self.week_data["settings"], self._money_left()
        odds = odds_for(share)
        parts, start = [], 0
        for tier, kind in WHEEL_ORDER:
            money = 0 < settings["euros"][tier] <= left
            if kind == "euro" and not money:
                continue
            end = start + odds[tier] / (2 if money else 1)
            parts.append({"tier": tier, kind: settings[f"{kind}s"][tier], "from": start / 100, "to": end / 100})
            start = end
        return parts

    def _pending_week(self):
        """The oldest week that reached its goal and still waits for its draw, or for the pot of what it won."""
        waiting = [monday for monday, week in self.week_data["weeks"].items()
                   if not week["draw"] or self._needs_pot(week["draw"])]
        return min(waiting, default=None)

    @staticmethod
    def _needs_pot(draw):
        return "euro" in draw["won"] and not draw["pot"]

    def _week_summary(self):
        """For the checklist and the sidebar."""
        focus = self._week_focus()
        self._settle_weeks(focus)
        monday = monday_of(self._today()["day"])
        return {"seconds": self._week_total(focus, monday), "goal_seconds": self._goal_seconds(monday),
                "draw": self._pending_week() is not None}

    def week(self, day=None):
        """One week as the page shows it; without a day the one waiting for its draw, else this week."""
        with self.lock:
            focus = self._week_focus()
            self._settle_weeks(focus)
            today = self._today()
            current = monday_of(today["day"])
            monday = monday_of(day) if day else self._pending_week() or current
            if monday > current:
                raise ValueError("Diese Woche kommt erst noch")
            start = dt.date.fromisoformat(monday)
            days = [(start + dt.timedelta(days=i)).isoformat() for i in range(7)]
            total, goal = self._week_total(focus, monday), self._goal_seconds(monday)
            until = min(today["day"], days[-1])
            before = (start - ONE_WEEK).isoformat()
            same_day = (dt.date.fromisoformat(until) - ONE_WEEK).isoformat()
            names = {subject["id"]: subject for subject in self._subjects()}
            for used in {subject for day_ in days for subject in focus.get(day_, {})}:
                names.setdefault(used, {"id": used, **self.pomo["subjects"].get(used, {"slot": 0, "title": used})})
            entries = [entry for day_, entry in today.get("history", {}).items() if day_ in days]
            week = self.week_data["weeks"].get(monday)
            return {
                "week": monday, "days": days, "today": today["day"], "current": monday == current,
                "first": min([*focus, current]), "pending": self._pending_week(),
                "seconds": total, "goal_seconds": goal, "before_seconds": self._week_total(focus, before, same_day),
                "parts": [focus.get(day_, {}) for day_ in days],
                "subjects": sorted(names.values(), key=lambda subject: subject["slot"]),
                "tasks": {"done": sum(entry.get("done", 0) for entry in entries),
                          "total": sum(entry.get("total", 0) for entry in entries)},
                "papers": sum(entry.get("read_on") in days for entry in self.paper_progress.values()),
                "counts": monday >= self.week_data["since"], "reached": week is not None,
                "draw": week["draw"] if week else None,
                "odds": list(odds_for(total / goal)), "wheel": self._wheel(total / goal),
                "steps": [goal * least for least, _ in reversed(ODDS[:-1])],
                "pots": self.week_data["pots"], "open": self.week_data["open"],
                "month": {"key": today["day"][:7], "given": self.week_data["given"].get(today["day"][:7], 0)},
                "settings": {**self.week_data["settings"], "goal": self._newest_goal()},
            }

    def _newest_goal(self):
        goals = self.week_data["goals"]
        return goals[max(goals)]

    def _reached_week(self, monday):
        self._settle_weeks(self._week_focus())
        week = self.week_data["weeks"].get(monday) if isinstance(monday, str) else None
        if not week:
            raise ValueError("Für diese Woche ist das Ziel noch nicht erreicht")
        return week

    def draw_week(self, monday):
        """One draw per week. A second call only returns the first result."""
        with self.lock:
            week = self._reached_week(monday)
            if not week["draw"]:
                parts = self._wheel(self._week_total(self._week_focus(), monday) / self._goal_seconds(monday))
                at = self.week_random.random()
                won = next((part for part in parts if at < part["to"]), parts[-1])
                week["draw"] = {"at": at, "parts": parts, "won": won, "pot": None}
                if "euro" in won:
                    self._give(won["euro"])
                else:
                    self._add_open(gift=won["gift"])
                self._save_week()
            return self.week(monday)

    def choose_pot(self, monday, pot):
        with self.lock:
            draw = self._reached_week(monday)["draw"]
            if pot not in self.week_data["pots"]:
                raise ValueError("Unbekannter Topf")
            if not draw or not self._needs_pot(draw):
                raise ValueError("Hier gibt es nichts zu verteilen")
            draw["pot"] = pot
            self._add_open(euro=draw["won"]["euro"], pot=pot, why="Gewinn")
            self._save_week()
            return self.week(monday)

    def finish_week_item(self, item_id, monday=None):
        """A reward was enjoyed, or money was transferred by hand: then the pot grows."""
        with self.lock:
            item = next((item for item in self.week_data["open"] if item["id"] == item_id), None)
            if not item:
                raise ValueError("Unbekannter Eintrag")
            self.week_data["open"].remove(item)
            if "euro" in item:
                pot = self.week_data["pots"][item["pot"]]
                pot["balance"] = round(pot["balance"] + item["euro"], 2)
            self._save_week()
            return self.week(monday)

    def set_week_settings(self, body, monday=None):
        """A new goal holds from next Monday, so a week can't be made easier while it runs."""
        gifts, euros = body.get("gifts"), body.get("euros")
        if not isinstance(gifts, list) or not isinstance(euros, list) or len(gifts) != TIERS or len(euros) != TIERS:
            raise ValueError("Es braucht drei Belohnungen")
        goal = _whole(body.get("goal"), 1, 60, "Wochenziel")
        settings = {"bonus": _whole(body.get("bonus"), 0, 100, "Fester Betrag"),
                    "cap": _whole(body.get("cap"), 0, 1000, "Höchstens im Monat"),
                    "gifts": [_title(gift, "Belohnung") for gift in gifts],
                    "euros": [_whole(euro, 0, 500, "Belohnung in Euro") for euro in euros]}
        title = _title(body.get("pot"), "Name des Topfs")
        target = _whole(body.get("target"), 1, 100000, "Sparziel")
        balances = {"ziel": _balance(body.get("saved"), "Stand"), "spass": _balance(body.get("fun"), "Stand")}
        with self.lock:
            self.week_data["settings"] = settings
            if goal != self._newest_goal():
                following = dt.date.fromisoformat(monday_of(self._today()["day"])) + ONE_WEEK
                self.week_data["goals"][following.isoformat()] = goal
            pots = self.week_data["pots"]
            pots["ziel"].update(title=title, target=target)
            for key, balance in balances.items():
                pots[key]["balance"] = balance
            self._save_week()
            return self.week(monday)
