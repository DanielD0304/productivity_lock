"""The day as a timeline: when each task of the checklist has its place, around the appointments of the day.

The times bind nobody: the lock only asks whether a task is done. An appointment moves the tasks around it, and what was
missed moves to the evening. Times are minutes since midnight of the learning day, so half past midnight is 1470."""
import datetime as dt
import math
import re

from .rules import WEEKDAY_NAMES

DAY = 1440
STEP = 5
# So long after its end a task still counts as being done right now, before it moves to the evening.
GRACE = 10
# What an appointment leaves of a break is still one if it is at least this long.
SHORT_BREAK = 20
NOTE_MINUTES = 5
DEFAULTS = {"start": "09:00", "start_on": {}, "evening": "20:00", "pause_minutes": 10, "termin_minutes": 60, "order": [],
            "minutes": {}, "breaks": []}
KIND_MINUTES = {"anki": 20, "remote": 45, "chat": 20, "todo": 60}
OTHER_MINUTES = 15
TODOS = "vorhaben"
# Without an end these are a moment, not a stretch of time.
MOMENTS = ("frist", "geburtstag", "meilenstein")
TIME_IN_TEXT = re.compile(r"\bum (\d{1,2})(?:[:.](\d{2}))?(?= ?Uhr\b)|\bum (\d{1,2}):(\d{2})\b", re.IGNORECASE)


def minutes_of(text):
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(text))
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        raise ValueError(f"{text} ist keine Uhrzeit wie 09:00")
    return int(match[1]) * 60 + int(match[2])


def clock(minutes):
    return f"{minutes // 60 % 24}:{minutes % 60:02d}"


def settings(config, known=None):
    """day_plan of config.json with its times in minutes, None without it. A typo fails at start."""
    raw = config.get("day_plan")
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - set(DEFAULTS):
        raise ValueError(f"day_plan kennt nur {', '.join(DEFAULTS)}")
    plan = {**DEFAULTS, **raw}
    if set(plan["start_on"]) - set(WEEKDAY_NAMES):
        raise ValueError(f"start_on in day_plan nennt Tage aus {', '.join(WEEKDAY_NAMES)}")
    unknown = (set(plan["order"]) | set(plan["minutes"])) - set(known or ()) - {TODOS} if known is not None else ()
    if unknown:
        raise ValueError(f"Unbekannte Aufgabe {', '.join(sorted(unknown))} in day_plan")
    numbers = [plan["pause_minutes"], plan["termin_minutes"], *plan["minutes"].values()]
    if not all(isinstance(number, int) and 0 <= number <= 600 for number in numbers):
        raise ValueError("Minuten in day_plan sind Zahlen von 0 bis 600")
    try:
        breaks = [{"title": item["title"], "start": minutes_of(item["from"]), "end": minutes_of(item["until"])} for item in plan["breaks"]]
        return {**plan, "breaks": breaks, "start": minutes_of(plan["start"]), "evening": minutes_of(plan["evening"]),
                "start_on": {WEEKDAY_NAMES.index(day): minutes_of(time) for day, time in plan["start_on"].items()}}
    except (KeyError, TypeError):
        raise ValueError("breaks in day_plan brauchen title, from und until") from None
    except ValueError as error:
        raise ValueError(f"day_plan: {error}") from None


# Appointments

def takes_place(event, day, holidays=()):
    """Whether an entry of the Termine is on this day. A weekly one pauses on holidays and on days it was called off."""
    first = dt.date.fromisoformat(event["date"])
    if not event.get("weekly"):
        return first == day
    last = dt.date.fromisoformat(event["end"]) if event.get("end") else day
    return (first <= day <= last and first.weekday() == day.weekday() and day.isoformat() not in event.get("skip", [])
            and day.isoformat() not in holidays)


def appointments(events, day, rollover, plan, holidays=()):
    """The entries with a time on a learning day, which ends at the rollover hour of the next one."""
    found = []
    for event in events:
        try:
            start = minutes_of(event["time"])
            after_midnight = start < rollover * 60
            if not takes_place(event, day + dt.timedelta(days=1) if after_midnight else day, holidays):
                continue
            if event.get("until"):
                length = (minutes_of(event["until"]) - start) % DAY
            else:
                length = 0 if event.get("kind") in MOMENTS else plan["termin_minutes"]
        except (KeyError, TypeError, ValueError):
            continue  # All day, or not readable: the plan goes on without it.
        start += DAY if after_midnight else 0
        found.append({"id": event.get("id"), "title": event["title"], "kind": event.get("kind"), "weekly": bool(event.get("weekly")),
                      "start": start, "end": start + length, "until": bool(event.get("until"))})
    return sorted(found, key=lambda event: (event["start"], event["end"]))


# Tasks

def entry(item_id, title, kind, plan, minutes=None, item=None, at=None):
    """One task of the day. `item` is its line on the checklist; a coming day has none yet."""
    minutes = plan["minutes"].get(TODOS if kind == "todo" else item_id) or minutes or KIND_MINUTES.get(kind, OTHER_MINUTES)
    item = item or {}
    state = item.get("state")
    left = {"running": item.get("remaining_seconds"), "paused": item.get("remaining_seconds"), "note": NOTE_MINUTES * 60}.get(state)
    return {"ids": [item_id], "title": title, "kind": kind, "minutes": minutes, "left": math.ceil(left / 60) if left else minutes,
            "done": bool(item.get("done")), "joker": bool(item.get("joker_used")), "running": state == "running", "at": at}


def _topic(text):
    """The "paper" of "Paper: eine Session", None without a colon."""
    head, colon, _ = text.partition(":")
    return head.strip().casefold() if colon else None


def _names(title):
    return {title.casefold(), _topic(title)} - {None}


def time_in(text):
    """The time a plan names ("um 18 Uhr"), or None."""
    match = TIME_IN_TEXT.search(text)
    try:
        return minutes_of(f"{match[1] or match[3]}:{match[2] or match[4] or '00'}") if match else None
    except ValueError:
        return None


def _join(entries):
    """A plan about a task ("Paper: eine Session") shares its block instead of asking for the time twice."""
    result = []
    for found in entries:
        host = next((other for other in result if found["kind"] == "todo" and other["kind"] != "todo"
                     and _topic(found["title"]) in _names(other["title"])), None)
        if host is None:
            result.append(dict(found))
            continue
        host["ids"] = host["ids"] + found["ids"]
        host["at"] = found["at"] if host["at"] is None else host["at"]
        if host["done"] and not found["done"]:
            host["minutes"] = host["left"] = NOTE_MINUTES
        host["done"] = host["done"] and found["done"]
        host["joker"] = host["joker"] and found["joker"]
    return result


def _give_times(entries, events):
    """An appointment named like a task is the time for that task, not something beside it. Returns the other ones."""
    rest = []
    for event in events:
        match = next((found for found in entries if not found.get("booked") and _names(found["title"]) & _names(event["title"])), None)
        if match is None:
            rest.append(event)
            continue
        match.update(booked=True, at=event["start"])
        if event["until"]:
            match["minutes"] = max(match["minutes"], event["end"] - event["start"])
    return rest


# The timeline

class _Taken:
    def __init__(self, pause):
        self.pause, self.spans = pause, []

    def take(self, start, end, pause=None):
        pause = self.pause if pause is None else pause
        if end > start:
            self.spans.append((start - pause, end + pause))

    def find(self, minutes, earliest, latest):
        """The first gap that is long enough, or None."""
        for start in [earliest, *sorted(end for _, end in self.spans if end > earliest)]:
            start = math.ceil(start / STEP) * STEP
            if start + minutes <= latest and all(start + minutes <= busy or start >= free for busy, free in self.spans):
                return start
        return None


def plan_day(entries, events, weekday, plan, rollover, now=None):
    """The blocks of a day in order. With `now`, what was missed goes to the evening and the current block is named."""
    entries = _join(entries)
    events = _give_times(entries, events)
    order = {task_id: rank for rank, task_id in enumerate(plan["order"])}
    entries.sort(key=lambda found: order.get(TODOS if found["kind"] == "todo" else found["ids"][0], len(order)))
    start, evening, end = plan["start_on"].get(weekday, plan["start"]), plan["evening"], DAY + rollover * 60
    breaks = [rest for rest in (_rest_of(pause, events) for pause in plan["breaks"]) if rest]

    def taken(kept=(), pause_minutes=plan["pause_minutes"]):
        result = _Taken(pause_minutes)
        for event in events:
            result.take(event["start"], event["end"])
        for pause in breaks:
            result.take(pause["start"], pause["end"], 0)
        for found in kept:
            result.take(found["start"], found["end"])
        return result

    def place(found, minutes, spans, *windows):
        for earliest, latest in windows:
            begin = spans.find(minutes, earliest, latest)
            if begin is not None:
                found.update(start=begin, end=begin + minutes)
                spans.take(begin, begin + minutes)
                return
        found.update(start=None, end=None)

    spans = taken()
    for found in entries:
        if found["at"] is not None:
            found.update(start=found["at"], end=found["at"] + found["minutes"])
            spans.take(found["start"], found["end"])
    for found in entries:
        if found["at"] is None:
            place(found, found["minutes"], spans, (start, evening), (evening, end))
    if now is not None:
        _catch_up(entries, now, taken, place, evening, end)

    blocks = [{"kind": "task", "ids": found["ids"], "title": found["title"], "start": found["start"], "end": found["end"],
               "state": "joker" if found["joker"] else "done" if found["done"] else "late" if found.get("late") else "planned",
               "running": found["running"]} for found in entries if found["start"] is not None]
    blocks += [{"kind": "termin", "id": event["id"], "title": event["title"], "termin_kind": event["kind"], "weekly": event["weekly"],
                "start": event["start"], "end": event["end"],
                "state": "past" if now is not None and max(event["end"], event["start"] + 1) <= now else "planned"} for event in events]
    last = max((block["start"] for block in blocks), default=0)
    blocks += [{"kind": "pause", "title": pause["title"], "start": pause["start"], "end": pause["end"],
                "state": "past" if now is not None and pause["end"] <= now else "planned"} for pause in breaks if pause["start"] < last]
    blocks.sort(key=lambda block: (block["start"], block["end"]))
    current, coming = _now_and_next(blocks, now) if now is not None else (None, None)
    open_ends = [block["end"] for block in blocks if block["kind"] == "task" and block["state"] in ("planned", "late")]
    return {
        "blocks": [{**{key: value for key, value in block.items() if key != "running"}, "start": clock(block["start"]),
                    "end": clock(block["end"]) if block["end"] > block["start"] else None} for block in blocks],
        "now": current, "next": coming, "done_by": clock(max(open_ends)) if open_ends else None,
        "too_late": [{"ids": found["ids"], "title": found["title"]} for found in entries if found["start"] is None and not found["done"]],
        "ends": clock(end),
    }


def _rest_of(pause, events):
    """The longest part of a break beside the appointments, None if too little is left."""
    parts = [(pause["start"], pause["end"])]
    for event in events:
        parts = [part for start, end in parts for part in ((start, min(end, event["start"])), (max(start, event["end"]), end))
                 if part[1] > part[0]] if event["end"] > event["start"] else parts
    start, end = max(parts, key=lambda part: part[1] - part[0], default=(0, 0))
    return {**pause, "start": start, "end": end} if end - start >= min(SHORT_BREAK, pause["end"] - pause["start"]) else None


def _catch_up(entries, now, taken, place, evening, end):
    """Moves what was missed to the evening, or behind this minute if that has begun; a running timer is now.

    When the evening gets too short, the pauses go first. If that is not enough, the short tasks come first."""
    moment = now // STEP * STEP
    for found in entries:
        if found["running"]:
            begin = moment if found["start"] is None else min(found["start"], moment)
            found.update(start=begin, end=now + found["left"])
    late = [found for found in entries if not found["done"] and not found["running"]
            and (found["start"] is None or found["end"] + GRACE <= now)]
    kept = [found for found in entries if found["start"] is not None and found not in late]
    late.sort(key=lambda found: found["start"] if found["start"] is not None else end)
    for found in late:
        found["late"] = True
    for row, pause in ((late, None), (late, 0), (sorted(late, key=lambda found: found["left"]), 0)):
        spans = taken(kept) if pause is None else taken(kept, pause)
        for found in row:
            place(found, found["left"], spans, (max(evening, moment), end))
        if all(found["start"] is not None for found in late):
            break


def _now_and_next(blocks, now):
    """The places in the list of what is on now and what comes after it. An appointment goes before a task."""
    running = [n for n, block in enumerate(blocks) if block.get("running")]
    met = [n for n, block in enumerate(blocks) if block["kind"] == "termin" and block["start"] <= now < block["end"]]
    due = [n for n, block in enumerate(blocks) if block["kind"] == "task" and block["state"] in ("planned", "late")
           and block["start"] <= now < block["end"] + GRACE]
    current = (running or met[::-1] or due[::-1] or [None])[0]
    coming = next((n for n, block in enumerate(blocks) if n != current and block["kind"] != "pause" and block["start"] > now
                   and block["state"] in ("planned", "late")), None)
    return current, coming
