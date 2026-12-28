"""The rules around the tasks, without any state of their own: night lock, early stages, days away, growing numbers."""
import datetime as dt
import re

ONE_DAY = dt.timedelta(days=1)
WEEKDAY_NAMES = ("mo", "di", "mi", "do", "fr", "sa", "so")
AWAY_KINDS = ("krank", "reise")
# max_days: how far ahead one entry reaches. open_days: on how many days within AWAY_WINDOW_DAYS it also opens the sites;
# after that the tasks stay free, but the sites need them, so "krank" is no free ticket.
AWAY_DEFAULTS = {"krank": {"max_days": 3, "open_days": 5}, "reise": {"max_days": 14, "open_days": 21}}
AWAY_WINDOW_DAYS = 30
STAGE_KEYS = {"name", "after", "sites", "apps"}
PROGRESS_RULES = ("above", "not_below")
PROGRESS_KEYS = {"label", "rule", "per", "max_step", "hint"}


# Night lock

def _clock_minutes(text):
    match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(text))
    if not match:
        raise ValueError("night braucht from und until als Uhrzeit wie 23:30")
    return int(match[1]) * 60 + int(match[2])


def night_settings(config):
    """The night lock as {"from", "until", "skip"} with checked values, or None without one."""
    night = config.get("night")
    if not night:
        return None
    start, end = _clock_minutes(night.get("from")), _clock_minutes(night.get("until"))
    if start == end:
        raise ValueError("night: from und until sind gleich")
    skip = night.get("skip", [])
    for entry in skip:
        if entry not in WEEKDAY_NAMES:
            try:
                dt.date.fromisoformat(entry)
            except (TypeError, ValueError):
                raise ValueError("night.skip sind Daten wie 2026-12-31 oder Tage wie sa") from None
    return {"from": f"{start // 60:02d}:{start % 60:02d}", "until": f"{end // 60:02d}:{end % 60:02d}",
            "skip": list(skip)}


def night_skipped(night, evening):
    return evening.isoformat() in night["skip"] or WEEKDAY_NAMES[evening.weekday()] in night["skip"]


def night_active(night, now):
    """Whether the night lock holds; a night belongs to the evening it begins, also when it begins after midnight."""
    if not night:
        return False
    minute = now.hour * 60 + now.minute
    start, end = _clock_minutes(night["from"]), _clock_minutes(night["until"])
    if start > end:
        inside, began_today = minute >= start or minute < end, minute >= start
    else:
        inside, began_today = start <= minute < end, start >= 12 * 60
    evening = now.date() if began_today else now.date() - ONE_DAY
    return inside and not night_skipped(night, evening)


# Early stages

def check_stages(config, known_ids):
    for stage in config.get("stages", []):
        if set(stage) - STAGE_KEYS or not stage.get("name") or not stage.get("after"):
            raise ValueError("Jede Stufe in stages braucht name und after, dazu sites und apps")
        for task_id in stage["after"]:
            if task_id not in known_ids:
                raise ValueError(f"Unbekannte Aufgabe {task_id} in stages")


def stage_missing(stage, items):
    """The tasks a stage still waits for; None when none of its tasks counts today, so it needs everything.

    A task waived for a day away still holds the stage back: while the mode opens the sites, stages do not matter."""
    listed = [items[task_id] for task_id in stage["after"] if task_id in items]
    counted = [item for item in listed if item["done"] or item.get("waived") or not item.get("optional")]
    return [item["title"] for item in counted if not item["done"]] if counted else None


# Days away (ill or travelling)

def away_settings(config):
    """max_days and open_days per kind, or None when the mode is off."""
    away = config.get("away")
    if away is None:
        return None
    if set(away) - set(AWAY_KINDS):
        raise ValueError(f"away kennt nur {' und '.join(AWAY_KINDS)}")
    limits = {kind: {**AWAY_DEFAULTS[kind], **away.get(kind, {})} for kind in AWAY_KINDS}
    for kind, values in limits.items():
        if set(values) != {"max_days", "open_days"} or not all(isinstance(n, int) and n >= 0 for n in values.values()):
            raise ValueError(f"away.{kind} braucht max_days und open_days als Zahlen")
    return limits


def away_on(periods, day):
    """The period that covers a day, whether it has taken effect yet or not."""
    return next((period for period in periods if period["from"] <= day.isoformat() <= period["until"]), None)


def away_open_until(period, used, open_days, today):
    """The last day of a period on which it also opens the sites, or None; `used` maps past days away to their kind."""
    taken = {dt.date.fromisoformat(day) for day, kind in used.items() if kind == period["kind"]}
    day, last = max(dt.date.fromisoformat(period["from"]), today), None
    while day <= dt.date.fromisoformat(period["until"]):
        if len([other for other in taken if day - dt.timedelta(days=AWAY_WINDOW_DAYS) < other < day]) >= open_days:
            break
        taken.add(day)
        last, day = day, day + ONE_DAY
    return last.isoformat() if last else None


def week_goal(per_week, lost, today):
    """The weekly goal without the days lost to being away, and the days left for it: (goal, days left with today)."""
    monday = today - dt.timedelta(days=today.weekday())
    week = [monday + dt.timedelta(days=n) for n in range(7)]
    here = [day for day in week if day == today or day not in lost]
    return int(per_week * len(here) / 7 + 0.5), len([day for day in here if day >= today])


# Weekly tasks with fixed days

def fixed_day_state(days, lost, made, today):
    """Where a weekly task with fixed days stands today: {"state", "count", "goal"}.

    `days` are its weekdays (0 is Monday), `lost` the dates that do not count, `made` the dates it was done on. The state is
    "done" today, "reached" for this week, "due", "late" or "free". A task done ahead frees its next fixed day. A missed day
    is made up for once the days left only just suffice, so at the end of the week and not right on the next day."""
    monday = today - dt.timedelta(days=today.weekday())
    fixed = [day for day in (monday + dt.timedelta(days=n) for n in sorted(days)) if day not in lost]
    left = [day for day in (today + dt.timedelta(days=n) for n in range(7 - today.weekday())) if day not in lost]
    count = len({day for day in made if monday <= day <= today})
    needed = len(fixed) - count
    if today in made:
        state = "done"
    elif needed <= 0:
        state = "reached"
    elif today in fixed and count < len([day for day in fixed if day <= today]):
        state = "due"
    elif today in left and count < len([day for day in fixed if day < today]) and needed >= len(left):
        state = "late"
    else:
        state = "free"
    return {"state": state, "count": count, "goal": len(fixed)}


def next_fixed_day(days, lost, made, today):
    """The next day of this week the task is due on if nothing is done until then, or None."""
    coming = (today + dt.timedelta(days=n) for n in range(1, 7 - today.weekday()))
    return next((day for day in coming if fixed_day_state(days, lost, made, day)["state"] in ("due", "late")), None)


# Numbers that have to grow (page, lesson)

class ConfirmNeeded(ValueError):
    """Probably a slip; the same request with `reason` among its confirmations goes through."""

    def __init__(self, message, reason):
        super().__init__(message)
        self.reason = reason


def check_progress(definition):
    progress = definition.get("progress")
    if progress is None:
        return None
    if (set(progress) - PROGRESS_KEYS or not progress.get("label") or progress.get("rule") not in PROGRESS_RULES
            or not isinstance(progress.get("max_step", 1), int)):
        raise ValueError(f"progress von {definition['id']} braucht label und rule ({' oder '.join(PROGRESS_RULES)})")
    return dict(progress)


def subject_key(subject):
    """The same book despite capitals, spaces or punctuation."""
    return " ".join(re.findall(r"\w+", (subject or "").casefold()))


def next_record(progress, records, number, subject, confirmed):
    """The record after today's number, or a ValueError with what is wrong.

    `records` maps subject_key to {"name", "number", "previous", "day"}. The number before the last one is kept, so a
    typo can be taken back: a lower number is fine once confirmed, as long as it moves on from the one before."""
    label, per = progress["label"], progress.get("per")
    grows = (lambda new, old: new > old) if progress["rule"] == "above" else (lambda new, old: new >= old)
    record = records.get(subject_key(subject))
    if record is None:
        latest = max(records.values(), key=lambda other: other["day"], default=None)
        if per and latest and "subject" not in confirmed:
            raise ConfirmNeeded(f"Neues {per}? In „{latest['name']}“ warst du auf {label} {latest['number']}.", "subject")
        return {"name": subject, "number": number, "previous": None}
    last, previous = record["number"], record["previous"]
    if grows(number, last):
        step = progress.get("max_step")
        if step and number - last > step and "step" not in confirmed:
            raise ConfirmNeeded(f"Von {label} {last} auf {number}, stimmt das?", "step")
        return {"name": record["name"], "number": number, "previous": last}
    if number < last and (previous is None or grows(number, previous)):
        if "typo" not in confirmed:
            raise ConfirmNeeded(f"Zuletzt hast du {label} {last} eingetragen. War das ein Tippfehler?", "typo")
        return {"name": record["name"], "number": number, "previous": previous}
    if per:
        raise ValueError(f"In „{record['name']}“ warst du schon auf {label} {last}. Nochmal von vorn oder eine andere "
                         f"Ausgabe? Schreib es in den Titel, etwa „{record['name']} (2)“.")
    raise ValueError(" ".join(filter(None, [f"Zuletzt war es {label} {last}, zurück geht es nicht.",
                                            progress.get("hint")])))
