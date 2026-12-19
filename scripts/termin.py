"""Zeigt die Termine oder trägt einen ein. Wird vom /wochenreview aufgerufen, geht aber auch von Hand.

    python scripts/termin.py list
    python scripts/termin.py add --date 2027-01-06 --time 14:00 --title "USN Meet-up" --kind treffen --note "Pflicht"
    python scripts/termin.py delete 1a2b3c4d
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.pages import TERMIN_KINDS, Pages  # noqa: E402


def print_upcoming(pages, limit=None):
    events = [event for event in pages.termine()["events"] if event["state"] != "past"]
    if not events:
        print("Keine anstehenden Termine.")
    for event in events[:limit]:
        when = event["date"] + (f" {event['time']}" if event.get("time") else "")
        if event.get("end"):
            when += f" bis {event['end']}"
        note = f" ({event['note']})" if event.get("note") else ""
        print(f"- {when}: {event['title']} [{TERMIN_KINDS[event['kind']]}, in {event['days']} Tagen]{note}"
              f"  id {event['id']}")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    add = commands.add_parser("add")
    add.add_argument("--date", required=True, help="JJJJ-MM-TT")
    add.add_argument("--title", required=True)
    add.add_argument("--kind", default="frist", choices=sorted(TERMIN_KINDS))
    add.add_argument("--time", default="", help="etwa 14:30")
    add.add_argument("--end", default="", help="letzter Tag eines Zeitraums, JJJJ-MM-TT")
    add.add_argument("--note", default="")
    delete = commands.add_parser("delete")
    delete.add_argument("id")
    args = parser.parse_args()

    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as file:
        config = json.load(file)
    pages = Pages(config, ROOT, os.path.join(ROOT, "data"))
    try:
        if args.command == "add":
            pages.add_termin({"date": args.date, "title": args.title, "kind": args.kind, "time": args.time,
                              "end": args.end or None, "note": args.note})
            print("Eingetragen.")
        elif args.command == "delete":
            pages.delete_termin(args.id)
            print("Gelöscht.")
    except ValueError as error:
        sys.exit(str(error))
    print_upcoming(pages)


if __name__ == "__main__":
    main()
