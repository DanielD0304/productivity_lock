"""Streak, weekly summary and patterns from the per-day history."""
import datetime as dt

from .todos import ID_PREFIX

ONE_DAY = dt.timedelta(days=1)
# Results that neither extend nor break a streak: everything excused by joker, or a day ill or travelling.
NEUTRAL = ("joker", "away")
PATTERN_DAYS = 28
WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def _result(days, day):
    return days.get(day.isoformat(), {}).get("result")


def current_streak(days, today):
    # An open today does not break the streak yet.
    streak = 0
    day = today
    while True:
        result = _result(days, day)
        if result == "done":
            streak += 1
        elif result not in NEUTRAL and day != today:
            return streak
        day -= ONE_DAY


def best_streak(days, today):
    if not days:
        return 0
    best = run = 0
    day = dt.date.fromisoformat(min(days))
    while day <= today:
        result = _result(days, day)
        if result == "done":
            run += 1
        elif result not in NEUTRAL and day != today:
            run = 0
        best = max(best, run)
        day += ONE_DAY
    return best


def week_summary(days, today):
    summary = {"done": 0, "joker": 0, "away": 0, "missed": 0}
    if not days:
        return summary
    first_tracked = dt.date.fromisoformat(min(days))
    day = max(today - dt.timedelta(days=today.weekday()), first_tracked)
    while day <= today:
        result = _result(days, day)
        if result in ("done", *NEUTRAL):
            summary[result] += 1
        elif day != today:
            summary["missed"] += 1
        day += ONE_DAY
    return summary


def summarize(days, today_iso):
    today = dt.date.fromisoformat(today_iso)
    return {
        "streak": current_streak(days, today),
        "best": best_streak(days, today),
        "week": week_summary(days, today),
        "days": {day: entry["result"] for day, entry in days.items()},
        # What the calendar colours by: how many tasks were done, which of them only by joker, and days ill or travelling.
        "details": {day: {"done": entry.get("done", 0), "total": entry.get("total", 0),
                          "jokers": entry.get("jokers", []), **({"away": entry["away"]} if "away" in entry else {})}
                    for day, entry in days.items()},
        "first": min(days) if days else None,
    }


def _minutes(clock, rollover_hour):
    """Minutes since the learning day began, so 00:20 sorts after 23:50."""
    hour, minute = map(int, clock.split(":"))
    return ((hour - rollover_hour) % 24) * 60 + minute


def patterns(days, today, rollover_hour, span=PATTERN_DAYS):
    """What the last weeks show per task and per weekday; only days that recorded their tasks count, today does not.

    {"days": n, "tasks": {id: {"done", "joker", "open", "typical"}}, "weekdays": {"Mo": {"days", "open"}}}"""
    tasks, weekdays, counted = {}, {}, 0
    for iso, entry in sorted(days.items()):
        day = dt.date.fromisoformat(iso)
        if "times" not in entry or entry["result"] == "away" or not today - dt.timedelta(days=span) <= day < today:
            continue
        counted += 1
        jokers = entry.get("joker_ids", [])
        for outcome, ids in (("done", entry["times"]), ("joker", jokers), ("open", entry.get("open", []))):
            for task_id in ids:
                if task_id.startswith(ID_PREFIX):
                    continue  # A plan happens once, so it shows no pattern.
                task = tasks.setdefault(task_id, {"done": 0, "joker": 0, "open": 0, "clocks": []})
                task[outcome] += 1
        for task_id, clock in entry["times"].items():
            if task_id in tasks:
                tasks[task_id]["clocks"].append(clock)
        weekday = weekdays.setdefault(WEEKDAYS[day.weekday()], {"days": 0, "open": 0})
        weekday["days"] += 1
        weekday["open"] += len(entry.get("open", [])) + len(jokers)
    for task in tasks.values():
        clocks = sorted(task.pop("clocks"), key=lambda clock: _minutes(clock, rollover_hour))
        task["typical"] = clocks[len(clocks) // 2] if clocks else None
    return {"days": counted, "tasks": tasks, "weekdays": weekdays}
