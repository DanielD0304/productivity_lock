"""Offline Calendar tests. No OAuth, real calendar files or network calls."""
import os
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

import test_study
from app import calendar_sync, google_calendar
from app.study_routes import StudyRoutes


def meeting(**changes):
    return {"id": "meeting", "summary": "Review", "etag": "v1", "location": "Studio",
            "start": {"date": "2026-10-31"}, "end": {"date": "2026-11-02"}, **changes}


class FakeCalendar:
    def __init__(self):
        self.items = {}
        self.operations = []
        self.after_write = None

    def events(self, calendar, bounds, cursor):
        return deepcopy(list(self.items.values())), "next"

    def get(self, calendar, rid):
        if rid not in self.items:
            raise google_calendar.GoogleError(404)
        return deepcopy(self.items[rid])

    def push(self, calendar, rid, op, etag, body):
        self.operations.append((rid, op, etag, deepcopy(body)))
        if op == "create":
            if rid in self.items:
                raise google_calendar.GoogleError(409)
        elif self.items.get(rid, {}).get("etag") != etag:
            raise google_calendar.GoogleError(412)
        if op == "delete":
            self.items.pop(rid)
            return
        for key in ("start", "end"):
            body[key] = {k: v for k, v in body[key].items() if v is not None}
        self.items[rid] = {**body, "id": rid, "etag": "saved" + str(len(self.operations))}
        if self.after_write:
            self.after_write()
        return deepcopy(self.items[rid])


class FakeAccount:
    """Several calendars, each with its own events; identical event IDs are allowed."""

    def __init__(self):
        self.entries = [
            {"id": "me@example.com", "summary": "me@example.com", "accessRole": "owner", "primary": True},
            {"id": "team", "summary": "Team", "accessRole": "owner"},
            {"id": "shared", "summary": "Lab lead@example.com", "accessRole": "reader"},
        ]
        self.stores = {entry["id"]: FakeCalendar() for entry in self.entries}
        self.broken = set()

    def calendars(self):
        return deepcopy(self.entries)

    def events(self, calendar, bounds, cursor):
        if calendar in self.broken:
            raise google_calendar.GoogleError(403)
        return self.stores[calendar].events(calendar, bounds, cursor)

    def get(self, calendar, rid):
        return self.stores[calendar].get(calendar, rid)

    def push(self, calendar, rid, op, etag, body):
        return self.stores[calendar].push(calendar, rid, op, etag, body)


class MultiCalendarTests(test_study.ServiceBase):
    def setUp(self):
        super().setUp()
        config = {**test_study.CONFIG, "termine_file": os.path.join(self.dir, "termine.json")}
        self.service = test_study.study_service(self, config)
        self.api = FakeAccount()
        self.sync = self.service.google_sync
        self.sync.api = self.api
        self.sync.options = self.api.calendars()
        self.sync.selected = self.sync.options[0]
        self.sync.all = True

    def events(self):
        return self.service.termine()["events"]

    def seed(self):
        for calendar, store in self.api.stores.items():
            store.items["meeting"] = meeting(summary="From " + calendar.split("@")[0])

    def key(self, calendar):
        return calendar_sync.destination_key(calendar)

    def export(self, **fields):
        self.service.add_termin({"title": "Trip", "date": "2026-10-31", "sync": True, **fields})

    def test_combined_preview(self):
        self.seed()
        self.sync.selected = None
        self.sync._job("preview", None)
        self.assertEqual((self.sync.preview["count"], self.sync.preview["calendars"]), (3, 3))
        self.assertEqual(self.sync.preview["names"], ["Hauptkalender", "Team", "Lab"])
        self.assertEqual(self.events(), [])

    def test_identical_ids_stay_separate_and_shared_is_readonly(self):
        self.seed()
        self.sync.sync()
        self.sync.sync()
        rows = {row["calendar"]: row for row in self.events()}
        self.assertEqual(set(rows), {"Hauptkalender", "Team", "Lab"})
        self.assertTrue(rows["Lab"]["readonly"])
        self.assertNotIn("example.com", str(rows["Lab"]["calendar"]))
        with self.assertRaises(ValueError):
            self.service.delete_termin(rows["Lab"]["id"], {"sync": True})
        self.service.add_termin({**rows["Team"], "title": "Edited", "sync": True}, rows["Team"]["id"])
        self.sync.sync()
        self.assertEqual(self.api.stores["team"].items["meeting"]["summary"], "Edited")
        self.assertFalse(self.api.stores["me@example.com"].operations)
        self.assertFalse(self.api.stores["shared"].operations)

    def test_destination_is_checked_and_links_never_move(self):
        self.export()
        self.export(title="Team trip", destination=self.key("team"))
        for bad in (self.key("shared"), "team", "unknown"):
            with self.assertRaises(ValueError):
                self.export(destination=bad)
        self.sync.sync()
        self.assertEqual(len(self.api.stores["me@example.com"].operations), 1)
        self.assertEqual(len(self.api.stores["team"].operations), 1)
        row = next(r for r in self.events() if r["title"] == "Team trip")
        with self.assertRaises(ValueError):
            self.service.add_termin({**row, "sync": True, "destination": self.key("me@example.com")}, row["id"])
        desktop = self.service.calendar_status(True)
        self.assertEqual([d["primary"] for d in desktop["destinations"]], [True, False])
        self.assertNotIn("example.com", str(desktop))
        self.assertNotIn("destinations", self.service.calendar_status())

    def test_partial_failure_continues_and_retries(self):
        self.seed()
        self.api.broken.add("team")
        self.sync.sync()
        self.assertEqual(len(self.events()), 2)
        self.assertEqual(self.service.calendar_status(True)["failed"], ["Team"])
        self.assertTrue(self.sync.error)
        self.assertNotIn("failed", self.service.calendar_status())
        self.api.broken.clear()
        self.sync.sync()
        self.assertEqual(len(self.events()), 3)
        self.assertEqual((self.sync.error, self.sync.failed), ("", []))

    def test_new_and_revoked_calendars(self):
        self.export(destination=self.key("team"))
        self.api.entries[1]["accessRole"] = "reader"
        self.sync.sync()
        self.assertFalse(self.api.stores["team"].operations)
        self.assertTrue(self.events()[0]["pending"])
        self.assertTrue(self.events()[0]["readonly"])
        del self.api.entries[1]
        self.api.entries.append({"id": "new", "summary": "New", "accessRole": "reader"})
        self.api.stores["new"] = FakeCalendar()
        self.api.stores["new"].items["meeting"] = meeting()
        self.sync.sync()
        self.assertEqual(len(self.events()), 2)
        self.assertFalse(self.api.stores["team"].operations)

    def test_calendar_list_and_scopes(self):
        api = object.__new__(google_calendar.CalendarAPI)
        api._call = Mock(return_value={"items": [
            {"id": "a", "accessRole": "owner"}, {"id": "b", "accessRole": "writer"},
            {"id": "c", "accessRole": "reader"}, {"id": "d", "accessRole": "freeBusyReader"},
            {"id": "e", "accessRole": "owner", "deleted": True}]})
        self.assertEqual([c["id"] for c in api.calendars()], ["a", "b", "c"])
        self.assertEqual(api._call.call_args.kwargs["params"]["showHidden"], "true")
        for scope in ("calendarlist.readonly", "events.owned", "events.readonly"):
            self.assertIn("calendar." + scope, google_calendar.SCOPES)


class SyncTests(test_study.ServiceBase):
    def setUp(self):
        super().setUp()
        self.api = FakeCalendar()
        self.config = {**test_study.CONFIG, "termine_file": os.path.join(self.dir, "termine.json")}
        self.restart()

    def restart(self):
        self.service = test_study.study_service(self, self.config)
        self.sync = self.service.google_sync
        self.sync.api = self.api
        self.sync.selected = {"id": "owner", "summary": "Demo"}

    def events(self):
        return self.service.termine()["events"]

    def import_one(self, **fields):
        self.api.items["meeting"] = meeting(**fields)
        self.sync.sync()
        return self.events()[0]

    def test_explicit_export_only_and_private_fields(self):
        self.service.add_termin({"title": "Private", "date": "2026-11-10"})
        self.service.add_termin({"title": "Trip", "date": "2026-10-31", "end": "2026-11-02",
                                 "location": "Station", "note": "local", "kind": "frist", "sync": True})
        self.sync.sync()
        [(rid, operation, _, fields)] = self.api.operations
        self.assertEqual(operation, "create")
        self.assertEqual(set(fields), {"id", "summary", "location", "start", "end"})
        self.assertEqual(fields["end"], {"date": "2026-11-03"})
        self.restart()
        self.sync.sync()
        row, private = self.events()
        self.assertNotIn("google", private)
        self.assertNotIn("_google", row)
        self.assertEqual(row["note"], "local")
        self.service.add_termin({**row, "title": "Changed", "sync": True}, row["id"])
        self.sync.sync()
        self.assertEqual(self.api.operations[-1][:3], (rid, "update", "saved1"))
        self.assertEqual(self.api.items[rid]["summary"], "Changed")
        with self.assertRaises(ValueError):
            self.service.delete_termin(row["id"])
        self.service.delete_termin(row["id"], {"sync": True})
        self.assertEqual(self.events(), [private])
        self.sync.sync()
        self.assertFalse(self.api.items)
        self.assertEqual(self.service.calendar_status()["pending"], 0)

    def test_remote_move_delete_and_stale_editor(self):
        row = self.import_one()
        self.assertEqual(row["end"], "2026-11-01")
        moved = self.import_one(summary="Moved", etag="v2", start={"date": "2026-11-01"})
        self.assertEqual((row["id"], moved["title"]), (moved["id"], "Moved"))
        self.assertNotIn("end", moved)
        with self.assertRaises(ValueError):
            self.service.add_termin({**row, "sync": True}, row["id"])
        self.api.items["meeting"] = {"id": "meeting", "status": "cancelled"}
        self.sync.sync()
        self.assertEqual(self.events(), [])

    def test_local_note_survives_remote_deletion(self):
        row = self.import_one()
        self.service.add_termin({**row, "note": "private", "sync": True}, row["id"])
        self.sync.sync()
        self.assertFalse(self.api.operations)
        self.api.items.clear()
        self.restart()
        self.sync.sync()
        self.assertTrue(self.events()[0]["conflict"])
        self.resolve(row, "both")
        self.assertNotIn("google", self.events()[0])
        self.assertEqual(self.events()[0]["note"], "private")

    def resolve(self, row, choice):
        self.sync.command("resolve", {"id": row["id"], "choice": choice, "version": self.sync.version})

    def test_parallel_edit_rebase(self):
        row = self.import_one()
        self.service.add_termin({**row, "title": "Local", "sync": True}, row["id"])
        self.import_one(summary="Remote", etag="v2")
        self.assertFalse(self.api.operations)
        [conflict] = self.service.calendar_status(True)["conflicts"]
        self.assertEqual(conflict["remote"]["title"], "Remote")
        self.assertNotIn("conflicts", self.service.calendar_status())
        self.resolve(row, "local")
        self.sync.sync()
        self.assertEqual(self.api.operations[0][2], "v2")
        self.assertEqual(self.api.items["meeting"]["summary"], "Local")

    def test_precondition_failure_at_delete_keeps_remote(self):
        row = self.import_one()
        self.service.delete_termin(row["id"], {"sync": True})
        self.api.items["meeting"] = meeting(etag="v3")
        with patch.object(self.api, "events", return_value=([], "next")):
            self.sync.sync()
        self.assertTrue(self.service.calendar_status(True)["conflicts"][0]["deleting"])
        self.resolve(row, "google")
        self.assertEqual(self.events()[0]["title"], "Review")
        self.assertTrue(self.api.items)

    def test_retry_after_lost_reply_is_idempotent(self):
        self.service.add_termin({"title": "Trip", "date": "2026-10-31", "sync": True})
        self.api.after_write = Mock(side_effect=google_calendar.GoogleError())
        self.sync._job("sync", None)
        self.assertTrue(self.sync.error)
        self.assertTrue(self.events()[0]["pending"])
        self.restart()
        self.sync.sync()
        self.assertEqual(len(self.api.operations), 1)
        self.assertFalse(self.events()[0]["pending"])

    def test_change_during_insert_and_calendar_switch(self):
        self.service.add_termin({"title": "First", "date": "2026-10-31", "sync": True})
        row = self.events()[0]
        self.api.after_write = lambda: self.service.add_termin({**row, "sync": True, "title": "Local"}, row["id"])
        self.sync.sync()
        self.api.after_write = None
        self.assertTrue(self.events()[0]["pending"])
        self.sync.selected = {"id": "different"}
        with patch.object(self.api, "events", return_value=([], "next")):
            self.sync.sync()
        self.assertEqual(len(self.api.operations), 1)
        self.restart()
        self.sync.sync()
        self.assertEqual(self.api.operations[1][1], "update")
        self.assertEqual(self.events()[0]["title"], "Local")

    def test_expired_cursor_requires_complete_listing(self):
        self.import_one()
        with patch.object(self.api, "events", side_effect=[google_calendar.GoogleError(410), ([], "renewed")]) as pages:
            self.sync.sync()
        self.assertIsNone(pages.call_args.args[2])
        self.assertEqual(self.sync.cursor, "renewed")
        self.assertEqual(len(self.events()), 1)

    def test_protected_events_are_never_written(self):
        for i, changes in enumerate([{"attendees": [{"responseStatus": "accepted"}]}, {"locked": True},
                                     {"recurringEventId": "parent"}, {"eventType": "focusTime"}]):
            row = self.import_one(etag=str(i), **changes)
            self.assertTrue(row["readonly"])
            with self.assertRaises(ValueError):
                self.service.delete_termin(row["id"], {"sync": True})
            with self.assertRaises(ValueError):
                self.service.add_termin({**row, "sync": True}, row["id"])
        self.assertFalse(self.api.operations)

    def test_timed_event_roundtrip_and_midnight(self):
        data = {"date": "2026-10-30", "end": "2026-10-31", "time": "20:00", "end_time": "00:00",
                "title": "Evening", "sync": True}
        self.service.add_termin(data)
        self.sync.sync()
        event = calendar_sync.incoming(next(iter(self.api.items.values())), {}, "cal")
        for field in ("date", "end", "time", "end_time"):
            self.assertEqual(event[field], data[field])
        self.assertEqual(self.events()[0]["state"], "past")
        for invalid in [{"end_time": None}, {"end": None}, {"time": None}]:
            with self.assertRaises(ValueError):
                self.service.add_termin({**data, **invalid})

    def test_preview_and_disconnect_never_change_local_events(self):
        self.sync.options = [self.sync.selected]
        self.sync.selected = None
        self.api.items["meeting"] = meeting()
        self.sync._job("preview", 0)
        self.assertEqual(self.sync.preview["count"], 1)
        self.assertEqual(self.events(), [])
        with self.assertRaises(ValueError):
            self.sync.command("activate", {"index": 1})
        self.sync.command("disconnect", {})
        self.assertFalse(self.service.calendar_status(True)["authorized"])
        self.assertTrue(self.sync.cancel.is_set())

    def test_phone_cannot_manage_google_session(self):
        handler = SimpleNamespace(server=SimpleNamespace(service=self.service, token=True), _send_json=Mock())
        self.assertFalse(StudyRoutes._study_post(handler, "/calendar/google", {"action": "disconnect"}))
        StudyRoutes._study_get(handler, SimpleNamespace(path="/calendar/status"))
        result = handler._send_json.call_args.args[1]
        self.assertFalse(result["desktop"])
        self.assertNotIn("calendars", result)
        self.assertNotIn("name", result)

    def test_transport_pages_and_conditional_writes(self):
        api = object.__new__(google_calendar.CalendarAPI)
        api._call = Mock(side_effect=[{"nextPageToken": "more", "items": [1]}, {"items": [2], "nextSyncToken": "end"}])
        self.assertEqual(api.events("local/example", ["a", "b"], "prev"), ([1, 2], "end"))
        params = api._call.call_args.kwargs["params"]
        self.assertEqual(params["pageToken"], "more")
        self.assertNotIn("timeMin", params)
        self.assertNotIn("timeMax", params)
        api._call = Mock()
        api.push("local/example", "id", "update", "v2", {"summary": "Edited"})
        args = api._call.call_args.args
        self.assertEqual(args[:2], ("/calendars/local%2Fexample/events/id", "PATCH"))
        self.assertEqual(args[-1], "v2")
        with self.assertRaises(google_calendar.GoogleError):
            api.push("local", "id", "delete", None, None)
