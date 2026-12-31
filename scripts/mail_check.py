"""Trägt ein, was der tägliche Mail-Check gefunden hat. Wird von der geplanten Claude-Aufgabe "mail-check" aufgerufen.

    python -X utf8 scripts/mail_check.py status
    python -X utf8 scripts/mail_check.py apply data/mail_check_neu.json

Die Datei für apply:

    {"seen": ["<Nachrichten-ID>"],
     "termine": [{"date": "2027-01-06", "time": "14:00", "until": "", "end": "", "title": "…", "kind": "treffen", "note": ""}],
     "vorhaben": ["Miete an SSN überweisen bis Mo 4.1."]}

Was es schon gibt, auch abgehakt, kommt nicht noch einmal dazu. data/mail_check.json merkt sich nur die IDs der gelesenen
Mails und die Einträge selbst, nie den Mailtext.
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import checks, todos  # noqa: E402
from app.pages import TODO_MAX_CHARS, TODO_MIN_CHARS, Pages  # noqa: E402
from scripts.termin import print_upcoming  # noqa: E402

STATE_FILE = "mail_check.json"
FIRST_DAYS = 7
MAX_DAYS = 30
MAX_NEW = 5  # Per kind and run: a wrong reading must not flood the checklist.
KEEP_SEEN = 2000


def read_state(data_dir):
    try:
        with open(os.path.join(data_dir, STATE_FILE), encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return {"last_run": None, "seen": [], "added": []}


def search_days(state, today):
    """How many days back to search: since the last run plus one day of overlap."""
    if not state["last_run"]:
        return FIRST_DAYS
    return min(max((today - dt.date.fromisoformat(state["last_run"])).days + 1, 2), MAX_DAYS)


def apply(found, pages, data_dir, rollover, now):
    """Adds what is new and remembers the mails as read. Returns one line per entry: added, skipped or refused."""
    state = read_state(data_dir)
    today = checks.logical_date(now, rollover)
    added = {key.lower() for key in state["added"]}  # Also what was deleted by hand since: it stays deleted.
    lines = []

    events = {f"{event['date']} {event['title']}".lower() for event in pages.termine()["events"]}
    for event in found.get("termine", [])[:MAX_NEW]:
        name = f"{event.get('date')} {str(event.get('title', '')).strip()}"
        if name.lower() in events | added:
            lines.append(f"Schon da: {name}")
            continue
        try:
            if dt.date.fromisoformat(str(event.get("date"))) < today:
                raise ValueError("Der Tag ist vorbei")
            pages.add_termin({**event, "end": event.get("end") or None, "weekly": False})
        except ValueError as error:
            lines.append(f"Nicht eingetragen: {name} ({error})")
            continue
        added.add(name.lower())
        state["added"].append(name)
        lines.append(f"Neuer Termin: {name}")

    log_path = os.path.join(data_dir, "wochenreview.jsonl")
    known = {todo["text"].lower() for todo in todos.read(log_path, rollover)}
    for text in found.get("vorhaben", [])[:MAX_NEW]:
        text = " ".join(str(text).replace(";", ",").split())  # ";" separates plans in the Wochenreview.
        if text.lower() in known | added:
            lines.append(f"Schon da: {text}")
        elif not TODO_MIN_CHARS <= len(text) <= TODO_MAX_CHARS:
            lines.append(f"Nicht eingetragen: {text} ({TODO_MIN_CHARS} bis {TODO_MAX_CHARS} Zeichen)")
        else:
            todos.log(log_path, now, new=[text])
            added.add(text.lower())
            state["added"].append(text)
            due = todos.due_day(text, today)
            lines.append(f"Neues Vorhaben: {text} ({'Pflicht am ' + due.isoformat() if due else 'ohne Tag, nur Erinnerung'})")

    for kind in ("termine", "vorhaben"):
        if len(found.get(kind, [])) > MAX_NEW:
            lines.append(f"Nur die ersten {MAX_NEW} {kind} genommen, {len(found[kind]) - MAX_NEW} weggelassen")
    state["seen"] = list(dict.fromkeys(state["seen"] + [str(mail) for mail in found.get("seen", [])]))[-KEEP_SEEN:]
    state["last_run"] = today.isoformat()
    path = os.path.join(data_dir, STATE_FILE)
    with open(path + ".tmp", "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)
    os.replace(path + ".tmp", path)
    return lines


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    commands.add_parser("apply").add_argument("file")
    args = parser.parse_args()

    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as file:
        config = json.load(file)
    data_dir = os.path.join(ROOT, "data")
    rollover = config["day_rollover_hour"]
    pages = Pages(config, ROOT, data_dir)
    now = dt.datetime.now()
    if args.command == "apply":
        with open(args.file, encoding="utf-8") as file:
            found = json.load(file)
        print("\n".join(apply(found, pages, data_dir, rollover, now)) or "Nichts Neues.")
        return

    state = read_state(data_dir)
    today = checks.logical_date(now, rollover)
    print(f"Heute: {today.isoformat()}. Gmail-Suche: newer_than:{search_days(state, today)}d")
    print("Schon gelesene Nachrichten-IDs: " + (" ".join(state["seen"][-300:]) or "keine"))
    print("\nTermine:")
    print_upcoming(pages)
    print("\nOffene Vorhaben:")
    for todo in todos.open_ones(todos.read(os.path.join(data_dir, "wochenreview.jsonl"), rollover)):
        print(f"- {todo['text']}")


if __name__ == "__main__":
    main()
