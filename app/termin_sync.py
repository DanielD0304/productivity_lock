"""Daily sync of the Termine with calendars (secret ICS links) and mailboxes (IMAP), read only.

Sources and their access data live in a local file outside git (termine_sync.sources_file, by default
data/termine_quellen.json). The service runs the sync once per lock day, at the rollover hour; a run missed while the
PC was off happens at the next start. Termine from a source carry its UID: a later run moves or removes them, and the
same invitation from calendar and mail stays one entry. Entries made by hand (no UID) are never touched.

Mails are only read: the mailbox is opened read only and messages are fetched with BODY.PEEK, so nothing is marked as
read. Calendar attachments (invitations, changes, cancellations) are taken over; a subject that names a date and sounds
like a deadline or appointment becomes a proposal to check on the Termine page. No mail text and no access data is
stored or logged; a Termin keeps at most the location as its note, a proposal the subject and the sender's name.
"""
import datetime as dt
import email
import email.policy
import email.utils
import hashlib
import imaplib
import json
import logging
import os
import re
import threading
import time
import urllib.request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import checks

STATE_FILE = "termine_sync.json"
CHECK_SECONDS = 300
FIRST_MAIL_DAYS = 14
DAYS_AHEAD = 365
MAX_ICS_BYTES = 5_000_000
MAX_MAILS = 300
TITLE_MAX = 120
NOTE_MAX = 300
ERROR_MAX = 200
IMAP_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
GERMAN_MONTHS = {name: number for number, names in enumerate((
    ("januar", "jan"), ("februar", "feb"), ("märz", "maerz", "mär", "mar"), ("april", "apr"), ("mai",),
    ("juni", "jun"), ("juli", "jul"), ("august", "aug"), ("september", "sep", "sept"), ("oktober", "okt"),
    ("november", "nov"), ("dezember", "dez")), start=1) for name in names}
# Outlook writes Windows zone names into its ICS files.
WINDOWS_ZONES = {
    "W. Europe Standard Time": "Europe/Berlin", "Central Europe Standard Time": "Europe/Budapest",
    "Romance Standard Time": "Europe/Paris", "Central European Standard Time": "Europe/Warsaw",
    "GMT Standard Time": "Europe/London", "Greenwich Standard Time": "Atlantic/Reykjavik",
    "UTC": "UTC", "Coordinated Universal Time": "UTC", "E. Europe Standard Time": "Europe/Chisinau",
    "FLE Standard Time": "Europe/Kiev", "Eastern Standard Time": "America/New_York",
    "Pacific Standard Time": "America/Los_Angeles", "Central Standard Time": "America/Chicago",
    "China Standard Time": "Asia/Shanghai", "Tokyo Standard Time": "Asia/Tokyo",
}
KIND_WORDS = (
    ("pruefung", ("prüfung", "pruefung", "klausur", "exam", "eksamen")),
    ("frist", ("frist", "deadline", "abgabe", "einreichung", "due", "innlevering")),
    ("vorlesung", ("vorlesung", "lecture", "forelesning")),
    ("sport", ("training", "tennis")),
    ("reise", ("flug", "flight", "zug", "train", "reise", "check-in", "fly ")),
    ("geburtstag", ("geburtstag", "birthday", "bursdag")),
)
PROPOSAL_WORDS = re.compile(
    r"frist|deadline|abgabe|einreich|termin|prüfung|klausur|exam|eksamen|einladung|invitation|invite|meeting|"
    r"treffen|interview|gespräch|sprechstunde|appointment|due|innlevering|møte|anmeld", re.IGNORECASE)
NUMERIC_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4}|\d{2})(?!\d))?")
ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
WORD_DATE = re.compile(r"(?<!\d)(\d{1,2})\.?\s+([A-Za-zÄÖÜäöüß]{3,9})\.?(?:\s+(\d{4}))?", re.UNICODE)
CLOCK = re.compile(r"(?<!\d)([01]?\d|2[0-3])[:.]([0-5]\d)(?:\s*Uhr)?(?!\d)")


def _clean(text):
    return " ".join(str(text or "").split())


def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return default


def _save_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temp, path)


def guess_kind(title):
    lowered = f" {title.lower()} "
    for kind, words in KIND_WORDS:
        if any(word in lowered for word in words):
            return kind
    return "treffen"


# --- ICS ---------------------------------------------------------------------------------------------------------

def _unfold(text):
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        elif line:
            lines.append(line)
    return lines


def _split_line(line):
    """NAME;PARAM=x:VALUE into (NAME, {PARAM: x}, VALUE); a colon inside quotes belongs to the parameter."""
    quoted, cut = False, None
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ":" and not quoted:
            cut = index
            break
    if cut is None:
        return line.upper(), {}, ""
    head, value = line[:cut], line[cut + 1:]
    name, *params = head.split(";")
    parsed = {}
    for param in params:
        key, _, val = param.partition("=")
        parsed[key.upper()] = val.strip('"')
    return name.upper(), parsed, value


def _unescape(value):
    return re.sub(r"\\([\\;,nN])", lambda match: "\n" if match[1] in "nN" else match[1], value)


def _zone(name):
    if not name:
        return None
    try:
        return ZoneInfo(WINDOWS_ZONES.get(name, name))
    except (ZoneInfoNotFoundError, ValueError):
        return None


def _parse_when(value, params, local_zone):
    """(date, time or None, zone name or None) in local time. All-day values have no time."""
    value = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        return dt.datetime.strptime(value[:8], "%Y%m%d").date(), None, None
    moment = dt.datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    zone_name = None
    if value.endswith("Z"):
        moment, zone_name = moment.replace(tzinfo=dt.timezone.utc), "UTC"
    elif params.get("TZID"):
        zone = _zone(params["TZID"])
        if zone is not None:
            moment, zone_name = moment.replace(tzinfo=zone), WINDOWS_ZONES.get(params["TZID"], params["TZID"])
    if moment.tzinfo is not None:
        moment = moment.astimezone(local_zone).replace(tzinfo=None)
    return moment.date(), moment.strftime("%H:%M"), zone_name


def parse_ics(text, local_zone=None):
    """Events of one calendar: dicts with uid, title, date, time, until, end, tz, note, sequence, cancelled, recurring."""
    method, events, current = "", [], None
    for line in _unfold(text):
        name, params, value = _split_line(line)
        if name == "METHOD" and current is None:
            method = value.strip().upper()
        elif name == "BEGIN" and value.strip().upper() == "VEVENT":
            current = {"props": {}}
        elif name == "END" and value.strip().upper() == "VEVENT" and current is not None:
            events.append(current["props"])
            current = None
        elif current is not None and name not in current["props"]:
            current["props"][name] = (params, value)
    result = []
    for props in events:
        try:
            event = _event_from(props, method, local_zone)
        except (KeyError, ValueError):
            continue
        if event:
            result.append(event)
    return result


def _event_from(props, method, local_zone):
    uid = _clean(props["UID"][1])
    start_params, start_value = props["DTSTART"]
    date, clock, zone = _parse_when(start_value, start_params, local_zone)
    end = until = None
    if "DTEND" in props:
        end_date, end_clock, _ = _parse_when(props["DTEND"][1], props["DTEND"][0], local_zone)
        if clock is None:
            end_date -= dt.timedelta(days=1)  # DTEND of an all-day event is the day after
        elif end_clock == "00:00" and end_date > date:
            end_date -= dt.timedelta(days=1)
        end = end_date if end_date > date else None
        if clock and end is None and end_clock and end_clock != clock:
            until = end_clock
    status = props.get("STATUS", ({}, ""))[1].strip().upper()
    try:
        sequence = int(props.get("SEQUENCE", ({}, "0"))[1].strip() or 0)
    except ValueError:
        sequence = 0
    title = _clean(_unescape(props.get("SUMMARY", ({}, ""))[1]))[:TITLE_MAX] or "Termin"
    location = _clean(_unescape(props.get("LOCATION", ({}, ""))[1]))
    return {
        "uid": uid, "title": title, "date": date, "time": clock, "until": until, "end": end, "tz": zone,
        "note": location[:NOTE_MAX] if location else "", "sequence": sequence,
        "cancelled": method == "CANCEL" or status == "CANCELLED",
        "recurring": "RRULE" in props or "RECURRENCE-ID" in props,
    }


# --- Mail ----------------------------------------------------------------------------------------------------------

def read_message(raw):
    """Only what the sync needs from one mail: id, sender name, subject and its calendar attachments."""
    message = email.message_from_bytes(raw, policy=email.policy.default)
    name, address = email.utils.parseaddr(str(message.get("From", "")))
    calendars = []
    for part in message.walk():
        is_ics = part.get_content_type() in ("text/calendar", "application/ics") or (
            (part.get_filename() or "").lower().endswith(".ics"))
        if is_ics:
            payload = part.get_payload(decode=True) or b""
            calendars.append(payload.decode(part.get_content_charset() or "utf-8", "replace"))
    return {
        "message_id": _clean(message.get("Message-ID")) or hashlib.sha1(raw[:2000]).hexdigest(),
        "sender": _clean(name) or address.split("@")[0],
        "subject": _clean(message.get("Subject"))[:TITLE_MAX],
        "calendars": calendars,
    }


def date_in_subject(subject, today):
    """(date, time) named in a subject that sounds like an appointment or deadline, else None."""
    if not PROPOSAL_WORDS.search(subject):
        return None
    found = None
    match = ISO_DATE.search(subject)
    if match:
        found = (int(match[1]), int(match[2]), int(match[3]))
    if not found:
        match = NUMERIC_DATE.search(subject)
        if match:
            year = match[3]
            found = (int(year) + (2000 if len(year) == 2 else 0) if year else None, int(match[2]), int(match[1]))
    if not found:
        for match in WORD_DATE.finditer(subject):
            month = GERMAN_MONTHS.get(match[2].lower()) or _english_month(match[2])
            if month:
                found = (int(match[3]) if match[3] else None, month, int(match[1]))
                break
    if not found:
        return None
    year, month, day = found
    try:
        date = dt.date(year or today.year, month, day)
        if year is None and date < today:
            date = dt.date(today.year + 1, month, day)
    except ValueError:
        return None
    clock = None
    rest = subject[match.end():] if match else subject
    clock_match = CLOCK.search(rest)
    if clock_match:
        clock = f"{int(clock_match[1]):02d}:{clock_match[2]}"
    return date, clock


def _english_month(word):
    lowered = word.lower()[:3]
    for number, name in enumerate(IMAP_MONTHS, start=1):
        if name.lower() == lowered:
            return number
    return None


def imap_mailbox(account, since):
    """Raw mails received since the given day. The folder is opened read only; BODY.PEEK leaves them unread."""
    connection = imaplib.IMAP4_SSL(account.get("host", "imap.gmail.com"), int(account.get("port", 993)), timeout=60)
    try:
        connection.login(account["user"], account["password"])
        status, _ = connection.select(f'"{account.get("folder", "INBOX")}"', readonly=True)
        if status != "OK":
            raise OSError("Ordner nicht gefunden")
        criteria = f"SINCE {since.day:02d}-{IMAP_MONTHS[since.month - 1]}-{since.year}"
        status, data = connection.uid("SEARCH", None, criteria)
        if status != "OK":
            raise OSError("Suche abgelehnt")
        mails = []
        for uid in (data[0] or b"").split()[-MAX_MAILS:]:
            status, parts = connection.uid("FETCH", uid, "(BODY.PEEK[])")
            raw = next((part[1] for part in parts or [] if isinstance(part, tuple)), None)
            if status == "OK" and raw:
                mails.append(raw)
        return mails
    finally:
        try:
            connection.logout()
        except (OSError, imaplib.IMAP4.error):
            pass


def fetch_url(url):
    request = urllib.request.Request(url, headers={"User-Agent": "productivity-lock"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read(MAX_ICS_BYTES).decode("utf-8", "replace")


# --- Sync ----------------------------------------------------------------------------------------------------------

class TerminSync:
    """Brings data/termine.json in line with the sources. Pages owns the file; the sync writes under its lock."""

    def __init__(self, config, root, data_dir, pages, now=dt.datetime.now, fetch=fetch_url, mailbox=imap_mailbox,
                 local_zone=None):
        settings = config.get("termine_sync", {})
        path = settings.get("sources_file", os.path.join("data", "termine_quellen.json"))
        self.sources_file = path if os.path.isabs(path) else os.path.join(root, path)
        self.days_ahead = settings.get("days_ahead", DAYS_AHEAD)
        self.first_mail_days = settings.get("first_mail_days", FIRST_MAIL_DAYS)
        self.rollover = config["day_rollover_hour"]
        self.state_path = os.path.join(data_dir, STATE_FILE)
        self.pages = pages
        self.now = now
        self.fetch = fetch
        self.mailbox = mailbox
        self.local_zone = local_zone
        self.running = threading.Lock()

    # Sources and state

    def _sources(self):
        """Calendars and mailboxes from the local file; None when the sync is not set up."""
        raw = _load_json(self.sources_file, None)
        if not isinstance(raw, dict):
            return None
        calendars = [dict(item, name=_clean(item.get("name")) or f"Kalender {index}")
                     for index, item in enumerate(raw.get("calendars", []), start=1) if item.get("url")]
        mail = [dict(item, name=_clean(item.get("name")) or item.get("user", f"Postfach {index}"))
                for index, item in enumerate(raw.get("mail", []), start=1) if item.get("user") and item.get("password")]
        return {"calendars": calendars, "mail": mail} if calendars or mail else None

    def _state(self):
        state = _load_json(self.state_path, {})
        if not isinstance(state, dict):
            state = {}
        for key, empty in (("sources", {}), ("proposals", []), ("dismissed", []), ("hidden", []), ("cancelled", {})):
            state.setdefault(key, empty)
        return state

    def _day(self):
        return checks.logical_date(self.now(), self.rollover)

    def due(self):
        """True once per lock day, from the rollover hour on, and after a missed day."""
        if self._sources() is None:
            return False
        last = self._state().get("last_run")
        return not last or checks.logical_date(dt.datetime.fromisoformat(last), self.rollover) < self._day()

    def status(self):
        state = self._state()
        today = self.now().date().isoformat()
        sources = self._sources()
        return {
            "configured": sources is not None,
            "last_run": state.get("last_run"),
            "sources": [{"name": name, **info} for name, info in sorted(state["sources"].items())
                        if sources and name in {item["name"] for item in sources["calendars"] + sources["mail"]}],
            "proposals": [proposal for proposal in state["proposals"] if proposal["date"] >= today],
        }

    def side(self):
        status = self.status()
        if not status["configured"]:
            return None
        return {"proposals": len(status["proposals"]),
                "errors": [source["name"] for source in status["sources"] if source.get("error")],
                "last_run": status["last_run"]}

    @staticmethod
    def _safe_error(error, secrets):
        text = f"{type(error).__name__}: {error}"
        for secret in secrets:
            if secret:
                text = text.replace(str(secret), "***")
        return text[:ERROR_MAX]

    # Running

    def run(self):
        """One sync. Returns a short summary; a run already going is not started twice."""
        if not self.running.acquire(blocking=False):
            raise ValueError("Der Abgleich läuft gerade")
        try:
            return self._run()
        finally:
            self.running.release()

    def _run(self):
        sources = self._sources()
        if sources is None:
            raise ValueError("Keine Quellen eingerichtet, siehe README unter Termine")
        state = self._state()
        now = self.now()
        today = now.date()
        found, authoritative, proposals = [], {}, []
        for calendar in sources["calendars"]:
            name = calendar["name"]
            try:
                events = parse_ics(self.fetch(calendar["url"]), self.local_zone)
            except Exception as error:  # noqa: BLE001 - one broken source must not stop the others
                self._failed(state, name, error, (calendar["url"],), now)
                continue
            usable = [event for event in events if self._in_window(event, today) and not event["recurring"]]
            found += [dict(event, source=f"kalender:{name}") for event in usable]
            authoritative[f"kalender:{name}"] = {event["uid"] for event in usable}
            self._succeeded(state, name, now, len(usable))
        for account in sources["mail"]:
            name = account["name"]
            last_ok = state["sources"].get(name, {}).get("ok_at")
            since = (dt.datetime.fromisoformat(last_ok).date() - dt.timedelta(days=1) if last_ok
                     else today - dt.timedelta(days=self.first_mail_days))
            try:
                mails = [read_message(raw) for raw in self.mailbox(account, since)]
            except Exception as error:  # noqa: BLE001
                self._failed(state, name, error, (account.get("user"), account.get("password")), now)
                continue
            count = 0
            for mail in mails:
                events = [event for text in mail["calendars"] for event in parse_ics(text, self.local_zone)]
                events = [event for event in events if not event["recurring"]
                          and (event["cancelled"] or self._in_window(event, today))]
                found += [dict(event, source=f"mail:{name}") for event in events]
                count += len(events)
                if not mail["calendars"]:
                    proposal = self._proposal(mail, name, today)
                    if proposal:
                        proposals.append(proposal)
            self._succeeded(state, name, now, count)
        changes = self._merge(state, found, authoritative, today)
        changes["vorschlaege"] = self._add_proposals(state, proposals, today)
        state["last_run"] = now.isoformat(timespec="seconds")
        _save_json(self.state_path, state)
        failed = [name for name, info in state["sources"].items() if info.get("error")]
        logging.info("Termin-Abgleich: %s neu, %s geändert, %s entfernt, %s Vorschläge%s", changes["neu"],
                     changes["geaendert"], changes["entfernt"], changes["vorschlaege"],
                     f", fehlgeschlagen: {', '.join(failed)}" if failed else "")
        return changes

    def run_daily(self, sleep=time.sleep):
        """The service's background loop: catches up at start, then checks every few minutes."""
        while True:
            try:
                if self.due():
                    self.run()
            except Exception:  # noqa: BLE001 - the loop must survive anything
                logging.exception("Termin-Abgleich abgebrochen")
            sleep(CHECK_SECONDS)

    def _in_window(self, event, today):
        return (event["end"] or event["date"]) >= today and event["date"] <= today + dt.timedelta(days=self.days_ahead)

    def _failed(self, state, name, error, secrets, now):
        message = self._safe_error(error, secrets)
        logging.warning("Termin-Abgleich: Quelle %s fehlgeschlagen: %s", name, message)
        state["sources"].setdefault(name, {}).update(error=message, error_at=now.isoformat(timespec="seconds"))

    @staticmethod
    def _succeeded(state, name, now, count):
        state["sources"][name] = {"ok_at": now.isoformat(timespec="seconds"), "count": count}

    # Merging

    @staticmethod
    def _same(event, candidate):
        """A manual or other entry that already stands for this one: same day, same title, no clashing time."""
        title = lambda text: re.sub(r"\W+", " ", text.lower()).strip()  # noqa: E731
        return (event["date"] == candidate["date"].isoformat() and title(event["title"]) == title(candidate["title"])
                and (not event.get("time") or not candidate["time"] or event["time"] == candidate["time"]))

    @staticmethod
    def _fields(candidate):
        fields = {"date": candidate["date"].isoformat(), "title": candidate["title"]}
        if candidate["time"]:
            fields["time"] = candidate["time"]
        if candidate["until"]:
            fields["until"] = candidate["until"]
        if candidate["end"]:
            fields["end"] = candidate["end"].isoformat()
        if candidate["tz"]:
            fields["tz"] = candidate["tz"]
        if candidate["note"]:
            fields["note"] = candidate["note"]
        return fields

    def _merge(self, state, found, authoritative, today):
        changes = {"neu": 0, "geaendert": 0, "entfernt": 0}
        newest = {}
        for candidate in found:
            if candidate["uid"] in state["hidden"]:
                continue
            # After a cancellation only a newer version brings the Termin back, not a calendar that lags behind.
            cancelled_at = state["cancelled"].get(candidate["uid"])
            if cancelled_at is not None and not candidate["cancelled"] and candidate["sequence"] <= cancelled_at:
                continue
            best = newest.get(candidate["uid"])
            # A higher SEQUENCE wins; on a tie a cancellation wins, then the calendar over the mail.
            rank = (candidate["sequence"], candidate["cancelled"], candidate["source"].startswith("kalender:"))
            if best is None or rank > best[0]:
                newest[candidate["uid"]] = (rank, candidate)
        sources_of = {}
        for candidate in found:
            sources_of.setdefault(candidate["uid"], set()).add(candidate["source"])

        with self.pages.lock:
            events = self.pages._load_termine()
            by_uid = {event["uid"]: event for event in events if event.get("uid")}
            for uid, (_, candidate) in newest.items():
                existing = by_uid.get(uid)
                if candidate["cancelled"]:
                    state["cancelled"][uid] = candidate["sequence"]
                    if existing:
                        events.remove(existing)
                        del by_uid[uid]
                        changes["entfernt"] += 1
                    continue
                if existing:
                    if candidate["sequence"] < existing.get("seq", 0):
                        continue
                    fields = self._fields(candidate)
                    kept = {key: existing[key] for key in ("id", "kind", "uid")}
                    updated = {**kept, **fields, "sources": sorted(set(existing.get("sources", [])) | sources_of[uid]),
                               "seq": candidate["sequence"]}
                    if {key: existing.get(key) for key in fields} != fields or any(
                            key in existing and key not in fields for key in ("time", "until", "end", "tz", "note")):
                        changes["geaendert"] += 1
                    events[events.index(existing)] = updated
                    by_uid[uid] = updated
                    continue
                twin = next((event for event in events if self._same(event, candidate)), None)
                if twin is not None:
                    if twin.get("uid"):
                        twin["sources"] = sorted(set(twin.get("sources", [])) | sources_of[uid])
                    continue
                event = {"id": os.urandom(4).hex(), "kind": guess_kind(candidate["title"]), "uid": uid,
                         **self._fields(candidate), "sources": sorted(sources_of[uid]), "seq": candidate["sequence"]}
                events.append(event)
                by_uid[uid] = event
                changes["neu"] += 1
            # A calendar that answered is the truth for its own future entries: what it no longer lists is gone.
            for source, uids in authoritative.items():
                for event in list(events):
                    if (event.get("uid") and source in event.get("sources", []) and event["uid"] not in uids
                            and (event.get("end") or event["date"]) >= today.isoformat()):
                        events.remove(event)
                        changes["entfernt"] += 1
            self.pages._save_termine(events)
        return changes

    # Proposals

    def _proposal(self, mail, source, today):
        match = date_in_subject(mail["subject"], today)
        if not match:
            return None
        date, clock = match
        if date < today or date > today + dt.timedelta(days=self.days_ahead):
            return None
        key = hashlib.sha1(f"{source}|{mail['message_id']}".encode()).hexdigest()[:10]
        proposal = {"id": key, "date": date.isoformat(), "title": mail["subject"] or "Ohne Betreff",
                    "sender": mail["sender"][:80], "source": source, "kind": guess_kind(mail["subject"])}
        if clock:
            proposal["time"] = clock
        return proposal

    @staticmethod
    def _add_proposals(state, proposals, today):
        known = {proposal["id"] for proposal in state["proposals"]} | set(state["dismissed"])
        added = [proposal for proposal in proposals if proposal["id"] not in known]
        state["proposals"] = [proposal for proposal in state["proposals"] if proposal["date"] >= today.isoformat()]
        state["proposals"] += added
        return len(added)

    def _take_proposal(self, proposal_id):
        state = self._state()
        proposal = next((item for item in state["proposals"] if item["id"] == proposal_id), None)
        if proposal is None:
            raise ValueError("Unbekannter Vorschlag")
        state["proposals"].remove(proposal)
        state["dismissed"] = (state["dismissed"] + [proposal_id])[-500:]
        return state, proposal

    def accept(self, proposal_id, body):
        """Turns a proposal into a Termin; the form may correct title, date, time and kind first."""
        with self.pages.lock:
            state, proposal = self._take_proposal(proposal_id)
            body = body or {}
            self.pages.add_termin({"title": body.get("title") or proposal["title"],
                                   "date": body.get("date") or proposal["date"],
                                   "time": body.get("time", proposal.get("time", "")),
                                   "kind": body.get("kind") or proposal["kind"],
                                   "note": f"Aus einer Mail von {proposal['sender']}" if proposal.get("sender") else ""})
            _save_json(self.state_path, state)

    def dismiss(self, proposal_id):
        with self.pages.lock:
            state, _ = self._take_proposal(proposal_id)
            _save_json(self.state_path, state)

    def hide(self, uid):
        """A synced Termin deleted by hand stays deleted, even though its source still lists it."""
        with self.pages.lock:
            state = self._state()
            if uid not in state["hidden"]:
                state["hidden"] = (state["hidden"] + [uid])[-1000:]
                _save_json(self.state_path, state)
