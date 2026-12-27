"""Trägt einen Chat ein oder zeigt den Stand. Wird von /lernchat, /sprachchat und /wochenreview aufgerufen.

    python scripts/chat.py lernchat status
    python scripts/chat.py wochenreview status
    python scripts/chat.py sprachchat log --subject es --mode lernen --topic "Perfekt" --score 0.8 --level A2
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import checks, chats, history  # noqa: E402
from app.pages import Pages  # noqa: E402
from app.service import build_tasks, chat_settings  # noqa: E402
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
# "K07", "VL 4", and a range like "K07 bis K09" or "K07-09".
NAMED = re.compile(r"\b(K|VL) ?(\d{1,3})\b(?:\s*(?:-|–|bis)\s*(?:\1 ?)?(\d{1,3})\b)?", re.IGNORECASE)
MAX_RANGE = 20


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


def named_concepts(text):
    """The concepts and lectures a note names, in their usual spelling: "k7 bis K9, VL 4" -> K07, K08, K09, VL04."""
    names = []
    for kind, first, last in NAMED.findall(text):
        first, last = int(first), int(last or first)
        numbers = range(first, last + 1) if first <= last <= first + MAX_RANGE else (first, last)
        names += [f"{kind.upper()}{number:02d}" for number in numbers]
    return list(dict.fromkeys(names))


def to_test(notes, entries, today):
    """What the self-study notes named, as (name, day of the last note, state): never tested first, then by due date."""
    named = {}
    for note in notes:
        for name in named_concepts(note.get("note", "")):
            named[name] = note["day"]
    tested = {}
    for place, concept in enumerate(chats.concept_progress(entries, today)):
        for name in named_concepts(concept["key"]):
            tested[name] = (place, concept["state"])
    order = sorted(named, key=lambda name: (tested.get(name, (-1, ""))[0], named[name], name))
    return [(name, named[name], tested[name][1] if name in tested else None) for name in order]


def note_marks(entry):
    """What the review and the lernchat should know about how a note came about."""
    marks = []
    if entry.get("unchecked"):
        marks.append("ungeprüft, Claude war nicht erreichbar")
    if entry.get("disputed"):
        marks.append(f"trotz Einwand eingetragen: {entry['disputed']}")
    if entry.get("new_subject"):
        marks.append("neues Buch")
    if entry.get("corrected"):
        marks.append("frühere Zahl korrigiert")
    return f" [{'; '.join(marks)}]" if marks else ""


def print_self_study(notes, entries, today):
    if not notes:
        print("Selbststudium (letzte 3 Wochen): nichts eingetragen, also noch nichts zum Abfragen")
        return
    print("Selbststudium (letzte 3 Wochen, älteste zuerst):")
    for entry in notes:
        print(f"- {entry['day']}: {entry['note']}{note_marks(entry)}")
    named = to_test(notes, entries, today)
    concepts = [item for item in named if item[0].startswith("K")]
    lectures = [name for name, _, _ in named if name.startswith("VL")]
    if concepts:
        print("Dort genannte Konzepte (nie getestete zuerst):")
        for name, day, state in concepts:
            print(f"- {name}: {state or 'noch nie getestet'}, zuletzt genannt am {day}")
    if lectures:
        print(f"Dort genannte Vorlesungen: {', '.join(lectures)}")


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


def day_line(iso, entry, titles, reasons):
    """One day of the checklist: what was done when, what stayed open, and why a joker was used."""
    label = f"{history.WEEKDAYS[dt.date.fromisoformat(iso).weekday()]} {iso}"
    name = lambda task_id: titles.get(task_id, task_id)  # noqa: E731
    parts = [f"{entry.get('done', 0)}/{entry.get('total', 0)} erledigt"]
    if entry.get("away"):
        parts.insert(0, {"krank": "krank", "reise": "auf Reise"}.get(entry["away"], entry["away"]))
    if entry.get("times"):
        parts.append(", ".join(f"{name(task_id)} {clock}" for task_id, clock in entry["times"].items()))
    if entry.get("open"):
        parts.append("offen: " + ", ".join(name(task_id) for task_id in entry["open"]))
    if entry.get("joker_ids"):
        parts.append("Joker: " + ", ".join(
            f"{name(task_id)} („{reasons[iso, task_id]}“)" if reasons.get((iso, task_id)) else name(task_id)
            for task_id in entry["joker_ids"]))
    elif entry.get("jokers"):  # A day from before the tasks were recorded.
        parts.append("Joker: " + ", ".join(entry["jokers"]))
    return f"- {label}: " + "; ".join(parts)


def pattern_lines(found, titles):
    """The last weeks per task and per weekday, for the review to read."""
    lines = []
    for task_id, task in found["tasks"].items():
        parts = [f"{task['done']}× gemacht" + (f", meist gegen {task['typical']}" if task["typical"] else "")]
        parts += [f"{task[key]}× {word}" for key, word in (("joker", "Joker"), ("open", "offen geblieben")) if task[key]]
        lines.append(f"- {titles.get(task_id, task_id)}: {', '.join(parts)}")
    weekdays = [f"{name} {found['weekdays'][name]['open'] / found['weekdays'][name]['days']:.1f}".replace(".", ",")
                for name in history.WEEKDAYS if name in found["weekdays"]]
    if weekdays:
        lines.append(f"- Offen oder per Joker erlassen, im Schnitt je Wochentag: {'; '.join(weekdays)}")
    return lines


def review_start(reviews, today, weekday):
    """The Monday of the week to look back on: last week's, while its review is still to be made up for."""
    if not weekday:
        return today - dt.timedelta(days=today.weekday())
    due_day = today - dt.timedelta(days=(today.weekday() - chats.WEEKDAY_NAMES.index(weekday)) % 7)
    made = any(review["at"].date() >= due_day for review in reviews)
    day = today if made else due_day
    return day - dt.timedelta(days=day.weekday())


def print_week(config, today, monday):
    """What the week held: the checklist per day, the notes, the chats, and the context file."""
    data = os.path.join(ROOT, "data")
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

    print(f"\n== Checkliste (ab {monday.isoformat()})")
    try:
        with open(os.path.join(data, "state.json"), encoding="utf-8") as file:
            state = json.load(file)
    except (OSError, ValueError):
        state = {}
    days = state.get("history", {})
    reasons = {(joker.get("day"), joker.get("task")): joker.get("reason") for joker in state.get("jokers", [])}
    titles = {}
    for back in range(history.PATTERN_DAYS, -1, -1):  # A task may belong to an earlier phase only.
        titles.update({task["id"]: task["title"] for task in build_tasks(config, today - dt.timedelta(days=back))})
    for day, entry in sorted(days.items()):
        if in_week(day):
            print(day_line(day, entry, titles, reasons))
    for task_id, done_days in sorted(state.get("completed", {}).items()):
        print(f"- {titles.get(task_id, task_id)}: an {len([d for d in done_days if in_week(d)])} Tagen gemacht")
    sunday = (monday + dt.timedelta(days=6)).isoformat()
    used = [joker for joker in state.get("jokers", []) if monday.isoformat() <= joker.get("day", "") <= sunday]
    print(f"- Joker in der Woche ab {monday.isoformat()}: {len(used)} von {config['joker']['per_week']} benutzt")

    found = history.patterns(days, today, config["day_rollover_hour"])
    print(f"\n== Muster der letzten 4 Wochen ({found['days']} Tage mit Uhrzeiten, ohne heute und ohne Krank- und Reisetage)")
    for line in pattern_lines(found, titles) or ["Noch keine: Uhrzeiten und offene Aufgaben merkt sich die Sperre erst seit Kurzem."]:
        print(line)

    print("\n== Notizen")
    for entry in read_jsonl(os.path.join(data, "notes_log.jsonl")):
        if in_week(entry.get("day", "")):
            print(f"- {entry['day']} {titles.get(entry['task'], entry['task'])}: {entry['note']}{note_marks(entry)}")

    print("\n== Chats")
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
        print_week(config, today, review_start(reviews, today, settings.get("weekday")))
    elif languages:
        print_languages(entries, languages, now)
    else:
        print_self_study(self_study_notes(os.path.join(ROOT, "data", "notes_log.jsonl"), today), entries, today)
        print_concepts(entries, today, settings)
        print_weak_points(entries, now)


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        sys.exit(str(error))
