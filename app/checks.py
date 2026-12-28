"""Pure checks: how much Anki was done today and whether LeetCode was solved."""
import datetime as dt
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

LEETCODE_URL = "https://leetcode.com/graphql"
LEETCODE_QUERY = (
    "query($username:String!,$limit:Int!)"
    "{recentAcSubmissionList(username:$username,limit:$limit){title timestamp}}"
)


def logical_date(moment, rollover_hour):
    """The learning day a moment belongs to; before the rollover it is still yesterday."""
    return (moment - dt.timedelta(hours=rollover_hour)).date()


def day_start(moment, rollover_hour):
    start = dt.datetime.combine(logical_date(moment, rollover_hour), dt.time(rollover_hour))
    return start


def anki_db_path(profile):
    return os.path.join(os.environ["APPDATA"], "Anki2", profile, "collection.anki2")


def anki_signature(db_path):
    """Changes whenever Anki commits, so unchanged collections need no new copy."""
    parts = []
    for path in (db_path, db_path + "-wal"):
        if os.path.exists(path):
            stat = os.stat(path)
            parts.append((stat.st_mtime_ns, stat.st_size))
    return tuple(parts)


def _snapshot(db_path, target):
    # Anki keeps the database locked while open, so we read a copy of db + WAL.
    # A checkpoint between the two copies would mix states, hence the retry.
    for _ in range(5):
        before = anki_signature(db_path)
        shutil.copy2(db_path, target)
        if os.path.exists(db_path + "-wal"):
            shutil.copy2(db_path + "-wal", target + "-wal")
        if anki_signature(db_path) == before:
            return
        time.sleep(0.2)
    raise OSError("Anki schreibt gerade, bitte gleich nochmal prüfen")


def check_anki(db_path, settings, now, rollover_hour):
    return check_anki_many(db_path, [settings], now, rollover_hour)[0]


def check_anki_many(db_path, settings_list, now, rollover_hour):
    """Several Anki tasks on one collection: one copy, one result per settings."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = os.path.join(tmp, "collection.anki2")
        _snapshot(db_path, copy)
        db = sqlite3.connect(copy)
        try:
            return [evaluate_anki(db, settings, now, rollover_hour) for settings in settings_list]
        finally:
            db.close()


def _deck_matches(name, prefixes):
    return any(name == p or name.startswith(p + "::") for p in prefixes)


def evaluate_anki(db, settings, now, rollover_hour):
    start_ms = int(day_start(now, rollover_hour).timestamp() * 1000)

    decks = {
        deck_id: name.replace("\x1f", "::")
        for deck_id, name in db.execute("select id, name from decks")
    }
    cards = {
        card
        for card, did, odid in db.execute("select id, did, odid from cards")
        if _deck_matches(decks.get(odid or did, ""), settings["decks"])
        and not _deck_matches(decks.get(odid or did, ""), settings.get("exclude", []))
    }

    answers = 0
    spent_ms = 0
    # ease 0 marks manual reschedules, which are not learning.
    query = "select cid, time from revlog where ease > 0 and id >= ?"
    for card, taken_ms in db.execute(query, (start_ms,)):
        if card not in cards:
            continue
        spent_ms += taken_ms
        if taken_ms >= settings["min_answer_ms"]:
            answers += 1

    minutes = spent_ms / 60000
    # A task may set only cards or only minutes; whichever is set and reached first counts.
    goal_cards, goal_minutes = settings.get("cards"), settings.get("minutes")
    parts = []
    if goal_cards is not None:
        parts.append(f"{answers}/{goal_cards} Karten")
    if goal_minutes is not None:
        parts.append(f"{minutes:.0f}/{goal_minutes} Min")
    return {
        "done": (goal_cards is not None and answers >= goal_cards)
        or (goal_minutes is not None and minutes >= goal_minutes),
        "detail": " oder ".join(parts),
        "error": None,
    }


def parse_leetcode(payload, start, per_week=None, days_left=None):
    """Without per_week a solution is due every day; with it, only once the days left just reach the goal.

    On the other days it is optional: not ticked, but not blocking. `days_left` counts today; days away do not count."""
    submissions = (payload.get("data") or {}).get("recentAcSubmissionList")
    if submissions is None:
        raise ValueError("LeetCode kennt diesen Benutzernamen nicht")
    today = [s["title"] for s in submissions if int(s["timestamp"]) >= start.timestamp()]
    # The week starts on Monday at the rollover hour, like the joker week.
    day = start.date()
    monday = start - dt.timedelta(days=day.weekday())
    days = {logical_date(dt.datetime.fromtimestamp(int(s["timestamp"])), start.hour)
            for s in submissions if int(s["timestamp"]) >= monday.timestamp()}
    if per_week is None:
        detail = f"Gelöst: {today[0]}" if today else "Heute noch keine akzeptierte Lösung"
        return {"done": bool(today), "detail": detail, "error": None, "made": sorted(day.isoformat() for day in days)}
    count = f"{len(days)}/{per_week} diese Woche"
    if today:
        return {"done": True, "detail": f"Gelöst: {today[0]} ({count})", "error": None}
    needed = max(0, per_week - len(days))
    if needed == 0:
        return {"done": False, "optional": True, "detail": f"Wochenziel geschafft ({count})", "error": None}
    if needed < (7 - day.weekday() if days_left is None else days_left):
        return {"done": False, "optional": True, "detail": f"Heute frei ({count})", "error": None}
    return {"done": False, "detail": f"{count}: heute ist eine Aufgabe dran", "error": None}


def parse_github(events, start, ignore=(), only=()):
    """A push, or a pull request opened or merged, since the day start; repos in `ignore` (owner/name) do not count.
    With `only`, no other repo does.

    Branches pushed by an app (a Claude cloud session) and merges on github.com leave no PushEvent of the user,
    so their pull requests count as well."""
    for event in events:
        if event["repo"]["name"] in ignore or (only and event["repo"]["name"] not in only):
            continue
        created = dt.datetime.fromisoformat(event["created_at"].replace("Z", "+00:00"))
        if created.timestamp() < start.timestamp():
            continue
        if event["type"] == "PushEvent":
            return {"done": True, "detail": f"Push in {event['repo']['name']}", "error": None}
        if event["type"] == "PullRequestEvent" and _pr_opened_or_merged(event.get("payload") or {}):
            return {"done": True, "detail": f"Pull Request in {event['repo']['name']}", "error": None}
    return {"done": False, "detail": "Heute noch kein Push und kein Pull Request", "error": None}


def _pr_opened_or_merged(payload):
    # Older events say "closed" with merged true, newer ones "merged".
    action = payload.get("action")
    merged = (payload.get("pull_request") or {}).get("merged")
    return action in ("opened", "reopened", "merged") or (action == "closed" and merged is True)


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_github_token = {"value": None, "read": False}


def github_token(refresh=False):
    """GITHUB_TOKEN, or the login of the GitHub CLI (gh auth token); None without either."""
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    if refresh or not _github_token["read"]:
        _github_token["read"] = True
        try:
            done = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10,
                                  creationflags=NO_WINDOW, check=False)
            _github_token["value"] = done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None
        except (OSError, subprocess.SubprocessError):
            _github_token["value"] = None
    return _github_token["value"]


def check_github(username, start, ignore=(), only=(), token_source=github_token):
    """With a login of this user GitHub also lists pushes to private repositories, otherwise only public ones."""
    token = token_source()
    for attempt in range(2):
        path = "events" if token else "events/public"
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "productivity-lock"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(f"https://api.github.com/users/{username}/{path}?per_page=100",
                                         headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return parse_github(json.load(response), start, ignore, only)
        except urllib.error.HTTPError as error:
            # A login that expired or was revoked: read it once more, then fall back to public pushes.
            if error.code != 401 or attempt:
                raise
            fresh = token_source(refresh=True)
            token = fresh if fresh != token else None


def check_leetcode(username, start, per_week=None, days_left=None):
    body = {"query": LEETCODE_QUERY, "variables": {"username": username, "limit": 20}}
    request = urllib.request.Request(
        LEETCODE_URL,
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "Referer": "https://leetcode.com",
            "User-Agent": "Mozilla/5.0",
        },
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return parse_leetcode(json.load(response), start, per_week, days_left)
