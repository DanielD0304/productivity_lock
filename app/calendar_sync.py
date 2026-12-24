"""Two-way reconciliation. Pending writes and links live with their event in one atomic save."""
import datetime as dt
import hashlib
import json
import threading
import uuid

from . import google_calendar as google


def local_stamp(day, clock):
    wall = dt.datetime.fromisoformat(day + "T" + clock)
    local = wall.astimezone()
    if local.replace(tzinfo=None) != wall:
        raise ValueError("Diese Ortszeit existiert wegen der Zeitumstellung nicht.")
    return local.isoformat()


def outgoing(row):
    fields = {"summary": row["title"], "location": row.get("location", "")}
    last = row.get("end") or row["date"]
    if row.get("time"):
        if not row.get("end_time"):
            raise ValueError("Für Google bitte eine Endzeit eintragen.")
        fields.update(start={"dateTime": local_stamp(row["date"], row["time"])},
                      end={"dateTime": local_stamp(last, row["end_time"])})
    else:
        exclusive = dt.date.fromisoformat(last) + dt.timedelta(days=1)
        fields.update(start={"date": row["date"]}, end={"date": exclusive.isoformat()})
    return fields


def incoming(remote, old, calendar):
    meta = {"calendar": calendar, "id": remote["id"], "etag": remote["etag"]}
    title = remote.get("summary") or "Ohne Titel"
    location = remote.get("location", "")
    if (remote.get("recurringEventId") or remote.get("recurrence") or remote.get("locked")
            or remote.get("attendees") or remote.get("attendeesOmitted")
            or remote.get("organizer", {}).get("self") is False
            or remote.get("eventType", "default") != "default" or len(title) > 250 or len(location) > 500):
        meta["readonly"] = True
    event = {"id": old.get("id") or uuid.uuid4().hex[:8], "title": title,
             "kind": old.get("kind", "treffen"), "_google": meta}
    if old.get("note"):
        event["note"] = old["note"]
    if location:
        event["location"] = location
    if "date" in remote["start"]:
        start = dt.date.fromisoformat(remote["start"]["date"])
        end = dt.date.fromisoformat(remote["end"]["date"]) - dt.timedelta(days=1)
    else:
        def clock(which):
            value = dt.datetime.fromisoformat(remote[which]["dateTime"].replace("Z", "+00:00"))
            if value.tzinfo is None:
                raise ValueError("Google hat keine Zeitzone geliefert.")
            return value.astimezone()

        a, b = clock("start"), clock("end")
        start, end = a.date(), b.date()
        event.update(time=a.strftime("%H:%M"), end_time=b.strftime("%H:%M"))
        if a.second or b.second or a.microsecond or b.microsecond or (start == end and event["end_time"] <= event["time"]):
            meta["readonly"] = True
    event["date"] = start.isoformat()
    if end > start:
        event["end"] = end.isoformat()
    return event


def digest(calendar_id):
    return hashlib.sha256(calendar_id.encode()).hexdigest()


def public_event(row):
    data = {k: v for k, v in row.items() if k != "_google"}
    data["revision"] = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()[:20]
    meta = row.get("_google")
    if meta:
        data.update(google=True, readonly=bool(meta.get("readonly")), pending=bool(meta.get("pending")),
                    conflict="conflict" in meta)
    return data


def apply_remote(events, remote, channel):
    """Match by provider ID, never by title. A changed ETag on a pending edit requires review."""
    remote_id = remote["id"]
    local = next((e for e in events if e.get("_google", {}).get("calendar") == channel
                  and e["_google"]["id"] == remote_id), None)
    deleted = remote.get("status") == "cancelled"
    meta = local["_google"] if local else {}
    if not deleted and local and meta.get("etag") == remote.get("etag") and "conflict" not in meta:
        return
    if deleted and not local:
        return
    replacement = None if deleted else incoming(remote, local or {}, channel)
    if deleted and local.get("note") and not meta.get("pending"):
        # A Google deletion must not silently erase a private local note.
        meta["pending"] = "review"
    if meta.get("pending"):
        if deleted and meta["pending"] == "delete":
            events.remove(local)
            return
        if (not deleted and meta["pending"] != "delete" and
                all(local.get(key) == replacement.get(key)
                    for key in ("title", "location", "date", "end", "time", "end_time"))):
            # A previous request may have succeeded even though its response was lost.
            local["_google"] = replacement["_google"]
            return
        meta["conflict"] = replacement
    elif deleted:
        events.remove(local)
    elif local:
        events[events.index(local)] = replacement
    else:
        events.append(replacement)


class CalendarSync:
    def __init__(self, service):
        self.service = service
        self.api = None
        self.options = []
        self.selected = None
        self.cursor = self.day = self.last = self.preview = None
        self.busy = False
        self.error = ""
        self.cancel = threading.Event()
        self.wake = threading.Event()
        self.version = 0

    @property
    def channel(self):
        return digest(self.selected["id"]) if self.selected else None

    def status(self, rows, desktop=False):
        result = {"connected": bool(self.selected), "busy": self.busy, "last": self.last,
                  "error": self.error, "version": self.version, "desktop": desktop}
        queue = [r for r in rows if r.get("_google", {}).get("pending")]
        result["pending"] = len(queue)
        if desktop:
            result.update(configured=google.CLIENT.is_file(), authorized=bool(self.api),
                          calendars=[c.get("summary") or "Kalender" for c in self.options],
                          name=self.selected.get("summary") if self.selected else None,
                          preview=self.preview, conflicts=[])
            for row in queue:
                meta = row["_google"]
                if meta["calendar"] == self.channel and "conflict" in meta:
                    remote = meta["conflict"]
                    result["conflicts"].append({"local": public_event(row), "deleting": meta["pending"] == "delete",
                                                "remote": public_event(remote) if remote else None})
        return result

    def queue(self, event, old=None):
        meta = (old or {}).get("_google")
        if not self.channel or (meta and meta["calendar"] != self.channel):
            raise ValueError("Zuerst den zugehörigen Google-Kalender am PC verbinden.")
        if meta and ("conflict" in meta or meta.get("readonly")):
            raise ValueError("Dieser Termin ist schreibgeschützt oder hat einen Konflikt.")
        outgoing(event)
        if (meta and not meta.get("pending") and
                all(event.get(k) == old.get(k) for k in ("title", "location", "date", "end", "time", "end_time"))):
            # Private note and category changes alone never need a write to Google.
            event["_google"] = dict(meta)
            return
        event["_google"] = dict(meta or {"calendar": self.channel, "id": "pl" + uuid.uuid4().hex},
                                pending="update" if meta and meta.get("etag") else "create")

    def resolve(self, rows, body):
        row = next((r for r in rows if r["id"] == body.get("id")), None)
        meta = (row or {}).get("_google", {})
        if "conflict" not in meta or meta.get("calendar") != self.channel:
            raise ValueError("Der Konflikt ist nicht mehr aktuell.")
        remote = meta["conflict"]
        choice = body.get("choice")
        if choice == "both":
            # Preserve local work as an independent, private copy.
            row.pop("_google")
            if remote:
                remote["id"] = uuid.uuid4().hex[:8]
                rows.append(remote)
        elif choice == "google":
            if remote:
                rows[rows.index(row)] = remote
            else:
                rows.remove(row)
        elif choice == "local" and remote and not remote["_google"].get("readonly"):
            meta.pop("conflict")
            meta["etag"] = remote["_google"]["etag"]
            if meta["pending"] == "create":
                meta["pending"] = "update"
        else:
            raise ValueError("Bitte eine gültige Konfliktlösung wählen.")
        self._write(rows)
        self.wake.set()

    def _write(self, rows):
        self.service._save_json(self.service.termine_path, rows)
        self.version += 1

    def bounds(self):
        today = self.service._calendar_today()
        return [local_stamp((today + dt.timedelta(days=offset)).isoformat(), "00:00") for offset in (-90, 366)]

    def _pull(self):
        service = self.service
        calendar = self.selected["id"]
        day = service._calendar_today()
        cursor = self.cursor if self.day == day else None
        bounds = self.bounds()
        try:
            rows, next_cursor = self.api.events(calendar, bounds, cursor)
        except google.GoogleError as error:
            if error.status != 410 or not cursor:
                raise
            cursor = None
            rows, next_cursor = self.api.events(calendar, bounds, None)
        # Never infer removal from a partial response. Recheck missing in-window links by ID.
        if not cursor:
            returned = {r["id"] for r in rows}
            with service.lock:
                missing = [e["_google"]["id"] for e in service._load_termine()
                           if e.get("_google", {}).get("calendar") == self.channel
                           and e["_google"].get("etag") and e["_google"]["id"] not in returned
                           and e["date"] < bounds[1][:10] and (e.get("end") or e["date"]) >= bounds[0][:10]]
            for rid in missing:
                if self.cancel.is_set():
                    return
                rows.append(self._get(calendar, rid))
        with service.lock:
            if self.cancel.is_set():
                return
            events = service._load_termine()
            for remote in rows:
                apply_remote(events, remote, self.channel)
            if rows:
                self._write(events)
            self.day, self.cursor = day, next_cursor

    def _get(self, calendar, rid):
        try:
            return self.api.get(calendar, rid)
        except google.GoogleError as exc:
            if exc.status not in (404, 410):
                raise
            return {"id": rid, "status": "cancelled"}

    def _push(self, row):
        meta = row["_google"]
        rid, op = meta["id"], meta["pending"]
        calendar = self.selected["id"]
        body = None if op == "delete" else outgoing(row)
        if op == "create":
            body["id"] = rid
        elif op == "update":
            # Explicitly clear mutually exclusive fields on an all-day/timed transition.
            for field in ("start", "end"):
                if "dateTime" in body[field]:
                    body[field]["date"] = None
                else:
                    body[field].update(dateTime=None, timeZone=None)
        response_ok = False
        try:
            response = self.api.push(calendar, rid, op, meta.get("etag"), body)
            response_ok = True
            remote = response if op != "delete" else {"id": rid, "status": "cancelled"}
        except google.GoogleError as exc:
            if exc.status not in (404, 409, 410, 412):
                raise
            remote = self._get(calendar, rid)
        with self.service.lock:
            events = self.service._load_termine()
            current = next((r for r in events if r.get("id") == row["id"]), None)
            if not current:
                return
            if op != "delete" and remote.get("status") != "cancelled" and remote.get("etag") and response_ok:
                if current == row:
                    current["_google"] = incoming(remote, current, self.channel)["_google"]
                else:
                    # An edit arrived while the request was in flight. Preserve it for the next run.
                    current["_google"]["etag"] = remote["etag"]
                    if current["_google"].get("pending") == "create":
                        current["_google"]["pending"] = "update"
            else:
                apply_remote(events, remote, self.channel)
            self._write(events)

    def sync(self):
        self._pull()
        with self.service.lock:
            pending = [row for row in self.service._load_termine()
                       if row.get("_google", {}).get("calendar") == self.channel
                       and row["_google"].get("pending") and "conflict" not in row["_google"]]
        for row in pending:
            if self.cancel.is_set():
                return
            self._push(row)
        self.last = dt.datetime.now().astimezone().isoformat()

    def command(self, action, body):
        with self.service.lock:
            if self.cancel.is_set():
                raise ValueError("Die Google-Verbindung wurde beendet.")
            if not self.service.termine_path:
                raise ValueError("Keine Termin-Datei eingerichtet.")
            if action == "disconnect":
                if self.busy and self.selected:
                    raise ValueError("Bitte den laufenden Abgleich abwarten.")
                self.cancel.set()
                self.wake.set()
                self.service.google_sync = CalendarSync(self.service)
                return
            if self.busy:
                raise ValueError("Der Kalender wird gerade aktualisiert.")
            if action == "resolve":
                if body.get("version") != self.version:
                    raise ValueError("Bitte die Konflikte neu laden.")
                self.resolve(self.service._load_termine(), body)
                return
            if action == "connect" and not self.api:
                if not google.CLIENT.is_file():
                    raise ValueError("Bitte zuerst den Desktop-Client einrichten.")
            elif action == "preview" and self.api and not self.selected:
                index = body.get("index")
                if type(index) is not int or not 0 <= index < len(self.options):
                    raise ValueError("Unbekannter Kalender.")
                self.preview = None
            elif action == "activate" and self.preview and not self.selected:
                if body.get("index") != self.preview["index"]:
                    raise ValueError("Bitte die Vorschau für diesen Kalender neu laden.")
                self.selected = self.options[self.preview["index"]]
                self.preview = None
            elif action != "sync" or not self.selected:
                raise ValueError("Bitte zuerst einen Kalender auswählen.")
            self.busy = True
            self.error = ""
            threading.Thread(target=self._job, args=(action, body.get("index")), daemon=True).start()

    def _job(self, action, index):
        try:
            if action == "connect":
                client = google.authorize(self.cancel)
                choices = client.calendars()
                if not choices:
                    raise google.SetupError("Kein eigener Kalender verfügbar.")
                with self.service.lock:
                    if not self.cancel.is_set():
                        self.options, self.api = choices, client
            elif action == "preview":
                bounds = self.bounds()
                rows, _ = self.api.events(self.options[index]["id"], bounds, None)
                count = sum(r.get("status") != "cancelled" for r in rows)
                self.preview = {"index": index, "count": count, "from": bounds[0][:10], "until": bounds[1][:10]}
            else:
                self.sync()
                self.error = ""
        except google.GoogleError as error:
            self.error = {401: "Anmeldung abgelaufen. Bitte trennen und erneut verbinden.",
                          403: "Zugriff verweigert. Calendar API und Freigabe prüfen.",
                          400: "Google hat die Anfrage abgelehnt. Client und Termindaten prüfen.",
                          429: "Google-Limit erreicht. Später erneut versuchen."}.get(
                              error.status, "Google nicht erreichbar. Lokale Änderungen bleiben erhalten.")
        except google.SetupError as error:
            self.error = str(error)
        except (ValueError, KeyError, TypeError, OSError, OverflowError):
            self.error = "Kalender konnte nicht verarbeitet werden. Einrichtung und Daten prüfen."
        finally:
            with self.service.lock:
                self.busy = False
                if action == "activate":
                    threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while not self.cancel.is_set():
            self.wake.wait(300)
            self.wake.clear()
            with self.service.lock:
                if self.cancel.is_set():
                    return
                if self.busy:
                    continue
                self.busy = True
            self._job("sync", None)
