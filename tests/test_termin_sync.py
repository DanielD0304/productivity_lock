import datetime as dt
import json
import logging
import os
import shutil
import sys
import tempfile
import unittest
from email.message import EmailMessage
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.pages import Pages  # noqa: E402
from app.termin_sync import TerminSync, date_in_subject, parse_ics, read_message  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")
CONFIG = {"day_rollover_hour": 1, "pages": {}}
SECRET_URL = "https://calendar.example.org/private-abc123/basic.ics"
PASSWORD = "geheim-app-passwort"


def vevent(uid, start, title="Seminar", end=None, sequence=0, status="", extra=""):
    lines = ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTART;TZID=Europe/Berlin:{start}", f"SUMMARY:{title}",
             f"SEQUENCE:{sequence}"]
    if end:
        lines.append(f"DTEND;TZID=Europe/Berlin:{end}")
    if status:
        lines.append(f"STATUS:{status}")
    if extra:
        lines.append(extra)
    return "\r\n".join(lines + ["END:VEVENT"])


def calendar(*events, method=""):
    head = ["BEGIN:VCALENDAR", "VERSION:2.0"] + ([f"METHOD:{method}"] if method else [])
    return "\r\n".join(head + list(events) + ["END:VCALENDAR"]) + "\r\n"


def mail(subject, ics=None, sender="Prof. Muster <muster@uni.example>", message_id="<1@uni.example>"):
    message = EmailMessage()
    message["From"] = sender
    message["Subject"] = subject
    message["Message-ID"] = message_id
    message.set_content("Der vollständige Mailtext, der nirgends landen darf.")
    if ics:
        message.add_attachment(ics.encode(), maintype="text", subtype="calendar", filename="invite.ics")
    return message.as_bytes()


class Clock:
    def __init__(self, moment):
        self.moment = moment

    def __call__(self):
        return self.moment


class TerminSyncTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.data = os.path.join(self.dir, "data")
        os.makedirs(self.data)
        with open(os.path.join(self.data, "termine_quellen.json"), "w", encoding="utf-8") as file:
            json.dump({"calendars": [{"name": "Uni", "url": SECRET_URL}],
                       "mail": [{"name": "Gmail", "user": "ich@example.org", "password": PASSWORD}]}, file)
        self.clock = Clock(dt.datetime(2026, 12, 19, 8, 0))
        self.pages = Pages(CONFIG, self.dir, self.data, now=self.clock)
        self.feed = calendar()
        self.mails = []
        self.fail = {}
        self.sync = TerminSync(CONFIG, self.dir, self.data, self.pages, now=self.clock, fetch=self._fetch,
                               mailbox=self._mailbox, local_zone=BERLIN)
        self.pages.sync = self.sync

    def _fetch(self, url):
        if "Uni" in self.fail:
            raise OSError(f"Verbindung zu {url} abgelehnt")
        return self.feed

    def _mailbox(self, account, since):
        if "Gmail" in self.fail:
            raise OSError(f"LOGIN failed for {account['user']} with {account['password']}")
        return list(self.mails)

    def events(self):
        return self.pages.termine()["events"]

    def test_calendar_event_is_taken_over_with_time_zone_and_end(self):
        self.feed = calendar(vevent("a@uni", "20270106T140000", "Kick-off-Treffen", end="20270106T160000",
                                    extra="LOCATION:Hörsaal\\, Raum 1"),
                             "BEGIN:VEVENT\r\nUID:b@uni\r\nDTSTART:20270110T090000Z\r\nSUMMARY:Call London\r\nEND:VEVENT",
                             "BEGIN:VEVENT\r\nUID:c@uni\r\nDTSTART;VALUE=DATE:20270111\r\nDTEND;VALUE=DATE:20270116\r\n"
                             "SUMMARY:Intensivwoche\r\nEND:VEVENT")
        changes = self.sync.run()
        self.assertEqual(changes["neu"], 3)
        meetup, call, week = self.events()
        self.assertEqual((meetup["date"], meetup["time"], meetup["note"]), ("2027-01-06", "14:00", "Hörsaal, Raum 1"))
        self.assertEqual((call["time"], call["tz"]), ("10:00", "UTC"))
        self.assertEqual((week["date"], week["end"], week.get("time")), ("2027-01-11", "2027-01-15", None))

    def test_rerun_changes_nothing(self):
        self.feed = calendar(vevent("a@uni", "20270106T140000"))
        self.mails = [mail("Einladung", calendar(vevent("a@uni", "20270106T140000"), method="REQUEST"))]
        self.sync.run()
        before = self.events()
        changes = self.sync.run()
        self.assertEqual((changes["neu"], changes["geaendert"], changes["entfernt"]), (0, 0, 0))
        self.assertEqual(self.events(), before)

    def test_moved_event_is_updated_in_place(self):
        self.feed = calendar(vevent("a@uni", "20270106T140000"))
        self.sync.run()
        first = self.events()[0]
        self.feed = calendar(vevent("a@uni", "20270107T100000", sequence=1))
        changes = self.sync.run()
        moved = self.events()
        self.assertEqual(changes["geaendert"], 1)
        self.assertEqual(len(moved), 1)
        self.assertEqual((moved[0]["id"], moved[0]["date"], moved[0]["time"]), (first["id"], "2027-01-07", "10:00"))

    def test_cancellation_by_mail_removes_and_lagging_calendar_does_not_bring_it_back(self):
        self.feed = calendar(vevent("a@uni", "20270106T140000", sequence=1))
        self.sync.run()
        self.mails = [mail("Abgesagt", calendar(vevent("a@uni", "20270106T140000", sequence=1), method="CANCEL"))]
        self.assertEqual(self.sync.run()["entfernt"], 1)
        self.mails = []
        self.sync.run()
        self.assertEqual(self.events(), [])

    def test_event_gone_from_calendar_is_removed_but_past_and_manual_ones_stay(self):
        self.pages.add_termin({"title": "Geburtstag Alex", "date": "2027-02-12", "kind": "geburtstag"})
        self.feed = calendar(vevent("a@uni", "20270106T140000"), vevent("old@uni", "20261218T100000"))
        self.sync.run()
        self.feed = calendar()
        self.sync.run()
        self.assertEqual([event["title"] for event in self.events()], ["Geburtstag Alex"])

    def test_same_invitation_from_calendar_and_mail_is_one_entry(self):
        invite = vevent("a@uni", "20270106T140000", "Prüfung Statistik")
        self.feed = calendar(invite)
        self.mails = [mail("Einladung", calendar(invite, method="REQUEST")),
                      mail("Einladung erneut", calendar(invite, method="REQUEST"), message_id="<2@uni.example>")]
        self.sync.run()
        events = self.events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["kind"], "pruefung")
        self.assertEqual(events[0]["sources"], ["kalender:Uni", "mail:Gmail"])

    def test_manual_entry_is_kept_instead_of_a_synced_twin(self):
        self.pages.add_termin({"title": "Kick-off-Treffen", "date": "2027-01-06", "time": "14:00", "kind": "treffen",
                               "note": "Pflicht"})
        self.feed = calendar(vevent("a@uni", "20270106T140000", "Kick-off-Treffen"))
        self.sync.run()
        events = self.events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["note"], "Pflicht")
        self.assertNotIn("uid", events[0])

    def test_failed_source_keeps_its_entries_and_is_reported(self):
        self.feed = calendar(vevent("a@uni", "20270106T140000"))
        self.sync.run()
        self.fail = {"Uni": True, "Gmail": True}
        self.clock.moment += dt.timedelta(days=1)
        with self.assertLogs(level=logging.WARNING) as logs:
            self.sync.run()
        self.assertEqual(len(self.events()), 1)
        status = self.pages.termine()["sync"]
        failed = {source["name"]: source for source in status["sources"]}
        self.assertIn("error", failed["Uni"])
        self.assertEqual(failed["Uni"]["ok_at"], "2026-12-19T08:00:00")
        self.assertEqual(self.pages.side()["termine_sync"]["errors"], ["Gmail", "Uni"])
        written = json.dumps(status) + "\n".join(logs.output)
        for secret in (SECRET_URL, PASSWORD, "ich@example.org"):
            self.assertNotIn(secret, written)

    def test_unclear_mail_becomes_a_proposal_and_no_mail_text_is_stored(self):
        self.mails = [mail("Abgabefrist Projektbericht 15.01.2027 um 12:00 Uhr"), mail("Newsletter Dezember")]
        self.sync.run()
        proposals = self.pages.termine()["sync"]["proposals"]
        self.assertEqual(len(proposals), 1)
        self.assertEqual((proposals[0]["date"], proposals[0]["time"], proposals[0]["kind"], proposals[0]["sender"]),
                         ("2027-01-15", "12:00", "frist", "Prof. Muster"))
        self.assertEqual(self.events(), [])
        for name in os.listdir(self.data):
            with open(os.path.join(self.data, name), encoding="utf-8") as file:
                self.assertNotIn("vollständige Mailtext", file.read())

        self.sync.accept(proposals[0]["id"], {"kind": "pruefung"})
        self.assertEqual(self.events()[0]["kind"], "pruefung")
        self.sync.run()
        self.assertEqual(self.pages.termine()["sync"]["proposals"], [])

    def test_dismissed_proposal_does_not_return(self):
        self.mails = [mail("Termin Sprechstunde am 20.01.2027")]
        self.sync.run()
        proposal = self.pages.termine()["sync"]["proposals"][0]
        self.sync.dismiss(proposal["id"])
        self.sync.run()
        self.assertEqual(self.pages.termine()["sync"]["proposals"], [])

    def test_deleted_synced_event_stays_deleted(self):
        self.feed = calendar(vevent("a@uni", "20270106T140000"))
        self.sync.run()
        self.pages.delete_termin(self.events()[0]["id"])
        self.sync.run()
        self.assertEqual(self.events(), [])

    def test_runs_once_per_lock_day_and_catches_up(self):
        self.assertTrue(self.sync.due())
        self.sync.run()
        self.assertFalse(self.sync.due())
        self.clock.moment = dt.datetime(2026, 12, 20, 0, 30)  # before the rollover hour: still the same lock day
        self.assertFalse(self.sync.due())
        self.clock.moment = dt.datetime(2026, 12, 20, 1, 0)
        self.assertTrue(self.sync.due())
        self.clock.moment = dt.datetime(2026, 12, 23, 18, 0)  # PC was off for days
        self.assertTrue(self.sync.due())

    def test_not_set_up_without_sources(self):
        os.remove(os.path.join(self.data, "termine_quellen.json"))
        self.assertFalse(self.sync.due())
        self.assertFalse(self.pages.termine()["sync"]["configured"])
        self.assertIsNone(self.pages.side()["termine_sync"])
        with self.assertRaises(ValueError):
            self.sync.run()

    def test_recurring_series_are_left_out(self):
        self.feed = calendar(vevent("r@uni", "20270104T081500", "Vorlesung", extra="RRULE:FREQ=WEEKLY"))
        self.sync.run()
        self.assertEqual(self.events(), [])


class ParsingTest(unittest.TestCase):
    def test_outlook_zone_names_and_folded_lines(self):
        text = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:x\r\nDTSTART;TZID=\"GMT Standard Time\":20270106T130000\r\n"
                "SUMMARY:Ein sehr langer\r\n  Titel\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        event = parse_ics(text, BERLIN)[0]
        self.assertEqual((event["time"], event["tz"], event["title"]), ("14:00", "Europe/London", "Ein sehr langer Titel"))

    def test_dates_in_subjects(self):
        today = dt.date(2026, 12, 19)
        self.assertEqual(date_in_subject("Deadline 2027-03-01", today), (dt.date(2027, 3, 1), None))
        self.assertEqual(date_in_subject("Einladung zum Gespräch am 8. Januar, 10:30", today),
                         (dt.date(2027, 1, 8), "10:30"))
        self.assertEqual(date_in_subject("Prüfung am 5.2.", today), (dt.date(2027, 2, 5), None))
        self.assertIsNone(date_in_subject("Rechnung vom 12.12.2026", today))

    def test_message_keeps_only_subject_sender_and_calendar(self):
        result = read_message(mail("Hallo"))
        self.assertEqual(set(result), {"message_id", "sender", "subject", "calendars"})


if __name__ == "__main__":
    unittest.main()
