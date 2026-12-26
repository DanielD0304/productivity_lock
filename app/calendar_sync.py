"""Two-way reconciliation. Pending writes and links live with their event in one atomic save."""
import datetime as dt
import hashlib
import json
import re
import threading
import uuid

from . import google_calendar as google

SOURCE_ERRORS = (google.GoogleError, google.SetupError, ValueError, KeyError, TypeError, OverflowError)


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
    if old.get("_google", {}).get("label"):
        meta["label"] = old["_google"]["label"]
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


def destination_key(calendar_id):
    """Stable, opaque choice for the browser. The calendar ID itself never leaves the process."""
    return digest("destination:" + calendar_id)[:24]


def writable(calendar):
    return calendar.get("accessRole", "owner") == "owner"


def label(calendar):
    """Display name without e-mail addresses; the primary calendar is usually named after one."""
    if calendar.get("primary"):
        return "Hauptkalender"
    name = calendar.get("summaryOverride") or calendar.get("summary") or ""
    return " ".join(re.sub(r"\S*@\S*", "", name).split())[:100] or "Kalender"


def error_text(status):
    return {401: "Anmeldung abgelaufen. Bitte trennen und erneut verbinden.",
            403: "Zugriff verweigert. Calendar API und Freigabe prüfen.",
            400: "Google hat die Anfrage abgelehnt. Client und Termindaten prüfen.",
            429: "Google-Limit erreicht. Später erneut versuchen."}.get(
                status, "Google nicht erreichbar. Lokale Änderungen bleiben erhalten.")


def describe(error):
    if isinstance(error, google.GoogleError):
        return error_text(error.status)
    if isinstance(error, google.SetupError):
        return str(error)
    return "Kalender konnte nicht verarbeitet werden. Einrichtung und Daten prüfen."


def public_event(row):
    data = {k: v for k, v in row.items() if k != "_google"}
    data["revision"] = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()[:20]
    meta = row.get("_google")
    if meta:
        data.update(google=True, readonly=bool(meta.get("readonly") or meta.get("blocked")),
                    pending=bool(meta.get("pending")), conflict="conflict" in meta)
        if meta.get("label"):
            data["calendar"] = meta["label"]
    return data


def index_events(events, channel):
    """Positions of one calendar's linked events by provider ID."""
    positions = {}
    for at, event in enumerate(events):
        if event and event.get("_google", {}).get("calendar") == channel:
            positions.setdefault(event["_google"]["id"], at)
    return positions


def apply_remote(events, remote, channel, positions):
    """Match by calendar and provider ID, never by title. A changed ETag on a pending edit requires review.

    Removed events become None, so positions stay valid; the caller drops them before saving.
    """
    remote_id = remote["id"]
    at = positions.get(remote_id)
    local = None if at is None else events[at]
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
            events[at] = None
            del positions[remote_id]
            return
        if (not deleted and meta["pending"] != "delete" and
                all(local.get(key) == replacement.get(key)
                    for key in ("title", "location", "date", "end", "time", "end_time"))):
            # A previous request may have succeeded even though its response was lost.
            local["_google"] = replacement["_google"]
            return
        meta["conflict"] = replacement
    elif deleted:
        events[at] = None
        del positions[remote_id]
    elif local:
        events[at] = replacement
    else:
        positions[remote_id] = len(events)
        events.append(replacement)


class CalendarSync:
    def __init__(self, service):
        self.service = service
        self.api = None
        self.options = []
        # "selected" marks an activated connection; "all" includes every calendar of the account.
        self.selected = None
        self.all = False
        self.cursors = {}
        self.last = self.preview = None
        self.busy = False
        self.error = ""
        self.failed = []
        self.cancel = threading.Event()
        self.wake = threading.Event()
        self.version = 0

    @property
    def channel(self):
        return digest(self.selected["id"]) if self.selected else None

    @property
    def cursor(self):
        return self.cursors.get(self.channel, (None, None))[0]

    def sources(self):
        if not self.selected:
            return []
        return list(self.options) if self.all else [self.selected]

    def source(self, channel):
        return next((c for c in self.sources() if digest(c["id"]) == channel), None)

    def default(self):
        owned = [c for c in self.sources() if writable(c)]
        return next((c for c in owned if c.get("primary")), owned[0] if owned else None)

    def status(self, rows, desktop=False):
        result = {"connected": bool(self.selected), "busy": self.busy, "last": self.last,
                  "error": self.error, "version": self.version, "desktop": desktop}
        queue = [r for r in rows if r.get("_google", {}).get("pending")]
        result["pending"] = len(queue)
        if desktop:
            name = None
            if self.selected:
                name = f"Alle Kalender ({len(self.options)})" if self.all else label(self.selected)
            default = self.default()
            result.update(configured=google.CLIENT.is_file(), authorized=bool(self.api),
                          calendars=[label(c) for c in self.options], name=name,
                          failed=list(self.failed), preview=self.preview, conflicts=[],
                          destinations=[{"key": destination_key(c["id"]), "name": label(c), "primary": c is default}
                                        for c in self.sources() if writable(c)])
            channels = {digest(c["id"]) for c in self.sources()}
            for row in queue:
                meta = row["_google"]
                if meta["calendar"] in channels and "conflict" in meta:
                    remote = meta["conflict"]
                    calendar = self.source(meta["calendar"])
                    local = public_event(row)
                    other = public_event(remote) if remote else None
                    if other and not writable(calendar):
                        other["readonly"] = True
                    result["conflicts"].append({"local": local, "deleting": meta["pending"] == "delete",
                                                "writable": writable(calendar), "remote": other})
        return result

    def queue(self, event, old=None, destination=None):
        meta = (old or {}).get("_google")
        if meta:
            calendar = self.source(meta["calendar"])
            if calendar and destination and destination != destination_key(calendar["id"]):
                raise ValueError("Verknüpfte Termine bleiben in ihrem ursprünglichen Kalender.")
        elif destination:
            calendar = next((c for c in self.sources()
                             if writable(c) and destination_key(c["id"]) == destination), None)
            if not calendar:
                raise ValueError("Unbekannter Zielkalender. Bitte neu auswählen.")
        else:
            calendar = self.default()
        if not calendar:
            raise ValueError("Zuerst den zugehörigen Google-Kalender am PC verbinden.")
        if not writable(calendar) or (meta and ("conflict" in meta or meta.get("readonly") or meta.get("blocked"))):
            raise ValueError("Dieser Termin ist schreibgeschützt oder hat einen Konflikt.")
        outgoing(event)
        if (meta and not meta.get("pending") and
                all(event.get(k) == old.get(k) for k in ("title", "location", "date", "end", "time", "end_time"))):
            # Private note and category changes alone never need a write to Google.
            event["_google"] = dict(meta)
            return
        link = meta or {"calendar": digest(calendar["id"]), "id": "pl" + uuid.uuid4().hex, "label": label(calendar)}
        event["_google"] = dict(link, pending="update" if meta and meta.get("etag") else "create")

    def resolve(self, rows, body):
        row = next((r for r in rows if r["id"] == body.get("id")), None)
        meta = (row or {}).get("_google", {})
        calendar = self.source(meta.get("calendar"))
        if "conflict" not in meta or not calendar:
            raise ValueError("Der Konflikt ist nicht mehr aktuell.")
        remote = meta["conflict"]
        choice = body.get("choice")
        if remote and meta.get("blocked"):
            remote["_google"]["blocked"] = True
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
        elif choice == "local" and remote and writable(calendar) and not remote["_google"].get("readonly"):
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

    def _pull(self, source):
        service = self.service
        calendar, channel = source["id"], digest(source["id"])
        day = service._calendar_today()
        cursor, cursor_day = self.cursors.get(channel, (None, None))
        if cursor_day != day:
            cursor = None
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
                           if e.get("_google", {}).get("calendar") == channel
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
            positions = index_events(events, channel)
            for remote in rows:
                apply_remote(events, remote, channel, positions)
            events = [e for e in events if e is not None]
            if self._stamp(events, {channel: source}) or rows:
                self._write(events)
            self.cursors[channel] = (next_cursor, day)

    @staticmethod
    def _stamp(events, sources):
        """Refresh label and write access of linked events. A source of None means access was revoked."""
        changed = False
        for event in events:
            meta = event.get("_google")
            if not meta or meta["calendar"] not in sources:
                continue
            source = sources[meta["calendar"]]
            before = dict(meta)
            if source:
                meta["label"] = label(source)
            if source and writable(source):
                meta.pop("blocked", None)
            else:
                meta["blocked"] = True
            changed = changed or meta != before
        return changed

    def _refresh(self):
        """Pick up new, removed and re-shared calendars. Events of removed ones stay untouched locally."""
        fresh = self.api.calendars()
        with self.service.lock:
            if self.cancel.is_set():
                return
            gone = {digest(c["id"]): None for c in self.options}
            for calendar in fresh:
                gone.pop(digest(calendar["id"]), None)
            self.options = fresh
            for channel in gone:
                self.cursors.pop(channel, None)
            if gone:
                events = self.service._load_termine()
                if self._stamp(events, gone):
                    self._write(events)

    def _get(self, calendar, rid):
        try:
            return self.api.get(calendar, rid)
        except google.GoogleError as exc:
            if exc.status not in (404, 410):
                raise
            return {"id": rid, "status": "cancelled"}

    def _push(self, row, calendar):
        meta = row["_google"]
        rid, op, channel = meta["id"], meta["pending"], meta["calendar"]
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
                    current["_google"] = incoming(remote, current, channel)["_google"]
                else:
                    # An edit arrived while the request was in flight. Preserve it for the next run.
                    current["_google"]["etag"] = remote["etag"]
                    if current["_google"].get("pending") == "create":
                        current["_google"]["pending"] = "update"
            else:
                apply_remote(events, remote, channel, index_events(events, channel))
            self._write([e for e in events if e is not None])

    def sync(self):
        """One source failing never stops the others; its cursor and queue stay for the next run."""
        errors, stale = [], None
        if self.all:
            try:
                self._refresh()
            except SOURCE_ERRORS as error:
                if getattr(error, "status", None) == 401:
                    raise
                stale = error
        sources = self.sources()
        succeeded = 0
        blocked = False
        for source in sources:
            if self.cancel.is_set():
                return
            try:
                self._pull(source)
                channel = digest(source["id"])
                with self.service.lock:
                    pending = [row for row in self.service._load_termine()
                               if row.get("_google", {}).get("calendar") == channel
                               and row["_google"].get("pending") and "conflict" not in row["_google"]]
                # Without a current calendar list, ownership is unknown: keep writes queued.
                if stale or not writable(source):
                    blocked = blocked or bool(pending)
                    pending = []
                for row in pending:
                    if self.cancel.is_set():
                        return
                    self._push(row, source["id"])
                succeeded += 1
            except SOURCE_ERRORS as error:
                if getattr(error, "status", None) == 401:
                    raise
                errors.append((label(source), error))
        self.failed = [name for name, _ in errors]
        if errors and succeeded:
            self.error = (f"Teilweise abgeglichen: {len(errors)} von {len(sources)} Kalendern fehlgeschlagen. "
                          "Neuer Versuch folgt automatisch.")
        elif errors:
            self.error = describe(errors[0][1])
        elif stale:
            self.error = "Kalenderliste nicht aktualisiert. Änderungen warten auf den nächsten Versuch."
        elif blocked:
            self.error = "Änderungen warten: Für den Kalender fehlen Schreibrechte."
        else:
            self.error = ""
        if succeeded:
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
                # No index means all calendars.
                if index is not None and (type(index) is not int or not 0 <= index < len(self.options)):
                    raise ValueError("Unbekannter Kalender.")
                self.preview = None
            elif action == "activate" and self.preview and not self.selected:
                index = self.preview["index"]
                if body.get("index") != index:
                    raise ValueError("Bitte die Vorschau für diesen Kalender neu laden.")
                self.all = index is None
                self.selected = self.options[0 if self.all else index]
                if self.all:
                    self.selected = self.default() or self.selected
                self.preview = None
            elif action != "sync" or not self.selected:
                raise ValueError("Bitte zuerst die Kalender verbinden.")
            self.busy = True
            self.error = ""
            threading.Thread(target=self._job, args=(action, body.get("index")), daemon=True).start()

    def _preview(self, index):
        bounds = self.bounds()
        chosen = self.options if index is None else [self.options[index]]
        count, errors = 0, []
        for calendar in chosen:
            if self.cancel.is_set():
                return
            try:
                rows, _ = self.api.events(calendar["id"], bounds, None)
                count += sum(r.get("status") != "cancelled" for r in rows)
            except SOURCE_ERRORS as error:
                if getattr(error, "status", None) == 401:
                    raise
                errors.append((label(calendar), error))
        if len(errors) == len(chosen):
            raise errors[0][1]
        self.preview = {"index": index, "count": count, "calendars": len(chosen),
                        "names": [label(c) for c in chosen], "failed": [name for name, _ in errors],
                        "from": bounds[0][:10], "until": bounds[1][:10]}

    def _job(self, action, index):
        try:
            self.failed = []
            if action == "connect":
                client = google.authorize(self.cancel)
                choices = client.calendars()
                if not choices:
                    raise google.SetupError("Kein lesbarer Kalender verfügbar.")
                with self.service.lock:
                    if not self.cancel.is_set():
                        self.options, self.api = choices, client
            elif action == "preview":
                self._preview(index)
            else:
                self.sync()
        except (google.GoogleError, ValueError, KeyError, TypeError, OSError, OverflowError) as error:
            self.error = describe(error)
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
