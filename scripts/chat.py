"""Trägt einen Chat ein oder zeigt den Stand. Wird von /lernchat, /sprachchat und /wochenreview aufgerufen.

    python scripts/chat.py lernchat status
    python scripts/chat.py wochenreview status
    python scripts/chat.py wochenreview plan --task selbststudium --days di,fr
    python scripts/chat.py wochenreview plan --todo "Keller aufräumen am Sa 9.1." --to 2027-01-10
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

from app import checks, chats, history, todos, weekplan  # noqa: E402
from app.pages import Pages  # noqa: E402
from app.private import add_private  # noqa: E402
from app.service import build_tasks, chat_settings  # noqa: E402
from scripts.termin import print_upcoming  # noqa: E402


def split(text):
    return [part.strip() for part in text.split(";") if part.strip()]


def print_weak_points(entries, now, subject=None, label=""):
    points = chats.open_weak_points(entries, subject)
    if not points:
        print(f"Offene Schwächen{label}: keine")
        return
    print(f"Offene Schwächen{label} (älteste zuerst):")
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


def week_view(config, data_dir, today):
    """This and the next week, day by day, from the same rules as the checklist (see weekplan.WeekView)."""
    try:
        with open(os.path.join(data_dir, "state.json"), encoding="utf-8") as file:
            state = json.load(file)
    except (OSError, ValueError):
        state = {}
    rollover = config["day_rollover_hour"]
    state = {**state, "day": today.isoformat()}
    plan = weekplan.read(os.path.join(data_dir, "wochenplan.json"))

    def made(task):
        if task["kind"] == "chat":
            sessions = chats.read_sessions(os.path.join(data_dir, f"{task['id']}.jsonl"), rollover)
            return {session["day"] for session in sessions if session["score"] >= task["settings"]["min_score"]}
        return {dt.date.fromisoformat(day) for day in state.get("completed", {}).get(task["id"], [])}

    plans = todos.read(os.path.join(data_dir, "wochenreview.jsonl"), rollover)
    return weekplan.WeekView(config, plan, state, plans, lambda day: build_tasks(config, day, plan), made).weeks()


ITEM_STATE = {"done": " (erledigt)", "joker": " (Joker)", "open": " (offen geblieben)"}


def print_plan(config, data_dir, today):
    for label, week in zip(("diese Woche", "nächste Woche"), week_view(config, data_dir, today)):
        print(f"== Wochenplan, {label}")
        for day in week["days"]:
            date = dt.date.fromisoformat(day["day"])
            items = [item["title"] + ITEM_STATE.get(item["state"], "") for item in day["items"]]
            parts = ([day["free"].capitalize()] if day["free"] else []) + (["; ".join(items)] if items else [])
            print(f"- {history.WEEKDAYS[date.weekday()]} {day['day']}: {', '.join(parts) or ('nur Tägliches' if day['known'] else 'keine Aufzeichnung')}")
        print(f"- jeden Tag: {', '.join(week['daily'])}")
    ids = {task["id"]: task["title"] for n in range(14)
           for task in build_tasks(config, weekplan.monday_of(today) + dt.timedelta(days=n))
           if "weekdays" in task or "fixed_days" in task}
    print("Umplanen (nur auf Wunsch): wochenreview plan --task <ID> --days di,fr. IDs: "
          + ", ".join(f"{task_id} ({title})" for task_id, title in ids.items()))


def print_todos(plans):
    open_plans = todos.open_ones(plans)
    if not open_plans:
        print("Offene Vorhaben aus früheren Reviews: keine")
        return
    print("Offene Vorhaben aus früheren Reviews (älteste zuerst, Text in Anführungszeichen):")
    for todo in open_plans:
        due = f"Pflicht am {history.WEEKDAYS[todo['due'].weekday()]} {todo['due'].isoformat()}" if todo["due"] else "ohne Tag, nur Erinnerung"
        print(f"- „{todo['text']}“ ({due}, eingetragen am {todo['since'].isoformat()})")


def plan_week(config, path, task_id, names, week, today):
    """Plans the days of one week for a task with fixed days: next week on a Sunday, else this one, or the week given."""
    if week is None:
        week = today + dt.timedelta(days=1) if today.weekday() == 6 else today
    task = next((task for n in range(7) for task in build_tasks(config, weekplan.monday_of(week) + dt.timedelta(days=n))
                 if task["id"] == task_id and ("weekdays" in task or "fixed_days" in task)), None)
    if not task:
        raise ValueError(f"{task_id} hat in der Woche ab {weekplan.monday_of(week).isoformat()} keine festen Tage")
    usual = task.get("fixed_days", task.get("weekdays"))
    holidays = weekplan.lost_days(config, task, {"day": today.isoformat()})
    for n, name in enumerate(chats.WEEKDAY_NAMES):
        if name in names and n not in usual and weekplan.monday_of(week) + dt.timedelta(days=n) in holidays:
            raise ValueError(f"{history.WEEKDAYS[n]} ist ein Feiertag, dort ist {task['title']} frei. Nimm einen anderen Tag")
    return weekplan.write(path, task_id, usual, week, names, today)


def change_plan(config, data_dir, args, now):
    """The command plan: a task on other days for one week, or one plan from the Wochenreview on another day."""
    today = checks.logical_date(now, config["day_rollover_hour"])
    if args.todo:
        if not args.to:
            raise ValueError("Auf welchen Tag? --to JJJJ-MM-TT")
        text = todos.move(os.path.join(data_dir, "wochenreview.jsonl"), now, config["day_rollover_hour"], args.todo, args.to)
        print(f"Verschoben: {text}")
    elif args.task and args.days is not None:
        names = [name.strip().lower() for name in args.days.split(",") if name.strip()]
        days = plan_week(config, os.path.join(data_dir, "wochenplan.json"), args.task, names, args.week, today)
        print(f"Eingetragen: {args.task} an {', '.join(history.WEEKDAYS[n] for n in days) or 'keinem Tag'}. "
              "Heute und vergangene Tage bleiben, wie sie waren.")
    else:
        raise ValueError("Gib --task und --days an, oder --todo und --to")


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
    titles.update({todo["id"]: f"Vorhaben „{todo['text']}“"
                   for todo in todos.read(os.path.join(data, "wochenreview.jsonl"), config["day_rollover_hour"])})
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
    plan = commands.add_parser("plan", help="nur wochenreview: eine Aufgabe für eine Woche auf andere Tage legen")
    plan.add_argument("--task", help="ID der Aufgabe, etwa paper")
    plan.add_argument("--days", help="etwa di,fr; leer (\"\") für keinen Tag")
    plan.add_argument("--week", type=dt.date.fromisoformat,
                      help="ein Tag der Woche, etwa 2027-01-25; sonntags sonst die nächste, sonst die laufende")
    plan.add_argument("--todo", help="statt --task: ein offenes Vorhaben, wortgleich wie in status")
    plan.add_argument("--to", type=dt.date.fromisoformat, help="der neue Tag des Vorhabens, etwa 2027-01-10")
    args = parser.parse_args()

    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as file:
        config = add_private(json.load(file), os.path.join(ROOT, "data"))
    spec = chats.CHATS[args.chat]
    rollover = config["day_rollover_hour"]
    # The phase of today decides the weekly goal and the languages, the same as on the checklist.
    settings = chat_settings(config, args.chat, checks.logical_date(dt.datetime.now(), rollover))
    if settings is None:
        sys.exit(f"Der {spec['title']} ist gerade pausiert oder in dieser Phase abgeschaltet.")
    path = os.path.join(ROOT, "data", f"{args.chat}.jsonl")
    languages = settings.get("languages", {})

    data = os.path.join(ROOT, "data")
    if args.command == "plan":
        if args.chat != "wochenreview":
            sys.exit("Den Wochenplan änderst du im Wochenreview: wochenreview plan")
        change_plan(config, data, args, dt.datetime.now())
        print_plan(config, data, checks.logical_date(dt.datetime.now(), rollover))
        return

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
        print_todos(todos.read(path, rollover))
        print()
        print_plan(config, data, today)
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
