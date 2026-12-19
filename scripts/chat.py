"""Trägt einen Chat ein oder zeigt den Stand. Wird von /lernchat, /sprachchat und /wochenreview aufgerufen.

    python scripts/chat.py lernchat status
    python scripts/chat.py wochenreview status
    python scripts/chat.py sprachchat log --subject es --mode lernen --topic "Perfekt" --score 0.8 --level A2
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import checks, chats  # noqa: E402
from app.pages import Pages  # noqa: E402
from app.service import chat_settings  # noqa: E402
from scripts.termin import print_upcoming  # noqa: E402


def split(text):
    return [part.strip() for part in text.split(";") if part.strip()]


def print_weak_points(entries, now, subject=None, label="", title="Offene Schwächen"):
    points = chats.open_weak_points(entries, subject)
    if not points:
        print(f"{title}{label}: keine")
        return
    print(f"{title}{label} (älteste zuerst):")
    for point in points[:10]:
        age = (now - point["at"]).days
        print(f"- {point['point']} ({point['topic']}, vor {age} Tagen)")


def print_languages(entries, languages, now):
    levels = chats.latest_levels(entries)
    for code, name in languages.items():
        mine = [entry for entry in entries if entry["subject"] == code]
        if code not in levels and not any(entry["mode"] == "evaluation" for entry in mine):
            print(f"{code} ({name}): noch nicht evaluiert, zuerst die Sprachevaluation machen")
            continue
        last = mine[-1]["at"].date().isoformat() if mine else "nie"
        print(f"{code} ({name}): Niveau {levels.get(code, '?')}, {len(mine)} Chats, zuletzt {last}")
        print_weak_points(entries, now, code, f" {name}")


SELF_STUDY_TASK = "selbststudium"
SELF_STUDY_DAYS = 21


def self_study_notes(notes_path, today, days=SELF_STUDY_DAYS):
    """Notes after the self-study timer of the last weeks, oldest first: what the lernchat may test."""
    oldest = (today - dt.timedelta(days=days)).isoformat()
    notes = []
    try:
        with open(notes_path, encoding="utf-8") as file:
            for line in file:
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("task") == SELF_STUDY_TASK and entry.get("day", "") >= oldest:
                    notes.append(entry)
    except FileNotFoundError:
        pass
    return notes


def print_self_study(notes):
    if not notes:
        print("Selbststudium (letzte 3 Wochen): nichts eingetragen, also noch nichts zum Abfragen")
        return
    print("Selbststudium (letzte 3 Wochen, älteste zuerst):")
    for entry in notes:
        print(f"- {entry['day']}: {entry['note']}")


def print_concepts(entries, today, settings):
    concepts = chats.concept_progress(entries, today)
    if concepts:
        print("Stand je Konzept (fällige zuerst):")
        for concept in concepts:
            due = "jetzt fällig" if concept["due_now"] else f"wieder ab {concept['due'].isoformat()}"
            print(f"- {concept['name']}: {concept['state']}, zuletzt {concept['score']:.2f} am "
                  f"{concept['last'].isoformat()} ({concept['tests']} Tests), {due}")
    else:
        print("Stand je Konzept: noch keins getestet")
    simulation = chats.simulation_status(entries, today)
    print(f"Prüfungssimulation: {simulation['simulations']} bisher, letzte vor {simulation['since_last']} Chats; "
          f"{simulation['wobbly']} Konzepte wackeln, {simulation['weak']} offene Schwächen. Kernvorlesungen "
          f"(core_lectures): 1 bis {settings.get('core_lectures', 6)}")


KONTEXT_TEMPLATE = """# Kontext für das Wochenreview

Schreib hier hinein, was gerade ansteht. Claude liest die Datei bei jedem Wochenreview.

## Gerade los
- 

## Ziele für die nächsten Monate
- 
"""


def read_jsonl(path):
    try:
        with open(path, encoding="utf-8") as file:
            lines = file.read().splitlines()
    except OSError:
        return []
    entries = []
    for line in lines:
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return entries


def print_week(config, today):
    """What the week held: the checklist per day, the notes, the chats, and the context file."""
    data = os.path.join(ROOT, "data")
    monday = today - dt.timedelta(days=today.weekday())
    in_week = lambda day: monday.isoformat() <= day <= today.isoformat()  # noqa: E731

    kontext = os.path.join(data, "kontext.md")
    if not os.path.exists(kontext):
        os.makedirs(data, exist_ok=True)
        with open(kontext, "w", encoding="utf-8") as file:
            file.write(KONTEXT_TEMPLATE)
    print(f"== Kontext ({kontext})")
    with open(kontext, encoding="utf-8") as file:
        print(file.read().strip())

    print("\n== Termine (data/termine.json, neue mit scripts/termin.py add)")
    try:
        print_upcoming(Pages(config, ROOT, data), limit=10)
    except (OSError, ValueError) as error:
        print(f"Termine konnten nicht gelesen werden: {error}")

    print(f"\n== Checkliste diese Woche (ab {monday.isoformat()})")
    try:
        with open(os.path.join(data, "state.json"), encoding="utf-8") as file:
            state = json.load(file)
    except (OSError, ValueError):
        state = {}
    for day, entry in sorted(state.get("history", {}).items()):
        if in_week(day):
            jokers = f", Joker: {', '.join(entry['jokers'])}" if entry.get("jokers") else ""
            print(f"- {day}: {entry['done']}/{entry['total']} erledigt{jokers}")
    for task_id, days in sorted(state.get("completed", {}).items()):
        print(f"- {task_id}: an {len([d for d in days if in_week(d)])} Tagen gemacht")

    print("\n== Notizen diese Woche")
    for entry in read_jsonl(os.path.join(data, "notes_log.jsonl")):
        if in_week(entry.get("day", "")):
            print(f"- {entry['day']} {entry['task']}: {entry['note']}")

    print("\n== Chats diese Woche")
    for chat_id in ("lernchat", "sprachchat"):
        sessions = [e for e in read_jsonl(os.path.join(data, f"{chat_id}.jsonl")) if in_week(e.get("at", "")[:10])]
        topics = "; ".join(f"{e.get('subject')}: {e.get('topic')}" for e in sessions)
        print(f"- {chat_id}: {len(sessions)}" + (f" ({topics})" if topics else ""))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("chat", choices=sorted(chats.CHATS))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    log = commands.add_parser("log")
    log.add_argument("--subject", required=True, help="Fach, bei sprachchat der Sprachcode")
    log.add_argument("--mode", required=True)
    log.add_argument("--topic", required=True)
    log.add_argument("--score", required=True, type=float, help="0 bis 1")
    log.add_argument("--weak", default="", help="Schwächen, getrennt mit ;")
    log.add_argument("--fixed", default="", help="früher schwache Punkte, jetzt richtig, getrennt mit ;")
    log.add_argument("--level", default="", help="Sprachniveau, nur sprachchat (z. B. B1 oder HSK3)")
    log.add_argument("--concepts", default="",
                     help="nur lernchat: Score je getestetem Konzept, etwa \"K07 Box-Muller=1;K08 CVT=0.5\"")
    args = parser.parse_args()

    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as file:
        config = json.load(file)
    spec = chats.CHATS[args.chat]
    rollover = config["day_rollover_hour"]
    # The phase of today decides the weekly goal and the languages, the same as on the checklist.
    settings = chat_settings(config, args.chat, checks.logical_date(dt.datetime.now(), rollover))
    if settings is None:
        sys.exit(f"Der {spec['title']} ist gerade pausiert oder in dieser Phase abgeschaltet.")
    path = os.path.join(ROOT, "data", f"{args.chat}.jsonl")
    languages = settings.get("languages", {})

    if args.command == "log":
        if languages and args.subject not in languages:
            sys.exit(f"Sprache muss eine von {', '.join(languages)} sein")
        try:
            concepts = chats.parse_concepts(args.concepts)
        except ValueError as error:
            sys.exit(str(error))
        entry = chats.log_entry(dt.datetime.now(), args.subject, args.mode, args.topic, args.score,
                                split(args.weak), split(args.fixed), args.level, spec["modes"], concepts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        if args.score >= settings["min_score"]:
            print("Eingetragen, zählt für heute.")
        else:
            print(f"Eingetragen, zählt nicht (unter {settings['min_score']:.0%}).")

    now = dt.datetime.now()
    today = checks.logical_date(now, rollover)
    sessions = chats.read_sessions(path, rollover)
    if settings.get("weekday"):
        print(f"{spec['title']}: {chats.status(sessions, today, settings, spec['title'])['detail']}.")
    else:
        progress = chats.week_progress(sessions, today, settings)
        print(f"Diese Woche: {progress['total']}/{settings['per_week']} {spec['title']}s.")
        if progress["attempted_today"] and not progress["today"]:
            print("Heute war noch kein Chat gut genug: nochmal machen, mit den Schwächen.")
    entries = chats.read_entries(path)
    if args.chat == "wochenreview":
        reviews = [entry for entry in entries if entry["mode"] == "review"]
        if reviews:
            print(f"Letztes Review: {reviews[-1]['at'].date().isoformat()}, {reviews[-1]['topic']}")
        print_weak_points(entries, now, title="Offene Vorhaben aus früheren Reviews")
        print()
        print_week(config, today)
    elif languages:
        print_languages(entries, languages, now)
    else:
        print_self_study(self_study_notes(os.path.join(ROOT, "data", "notes_log.jsonl"), today))
        print_concepts(entries, today, settings)
        print_weak_points(entries, now)


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        sys.exit(str(error))
