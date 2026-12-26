"""Desktop OAuth and the Calendar v3 transport. No credentials in the repo, API responses or logs."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://www.googleapis.com/calendar/v3"
SCOPES = " ".join("https://www.googleapis.com/auth/calendar." + s
                  for s in ("calendarlist.readonly", "events.owned", "events.readonly"))
CLIENT = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".config")) / "ProductivityLock" / "google-desktop.json"
FIELDS = "id,etag,summary,location,start,end,status,recurringEventId,recurrence,eventType,locked,attendees(responseStatus),attendeesOmitted,organizer(self)"


class SetupError(ValueError):
    """Fixed user-facing errors, safe to display in the UI."""


class GoogleError(Exception):
    def __init__(self, status=0):
        self.status = status
        super().__init__("Google Calendar request failed")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_json(url, method="GET", body=None, headers=None):
    req = Request(url, method=method, data=body, headers=headers or {})
    try:
        with build_opener(NoRedirect).open(req, timeout=15) as response:
            return json.loads(response.read() or b"{}")
    except HTTPError as exc:
        exc.close()
        raise GoogleError(exc.code) from None
    except (URLError, OSError, ValueError):
        raise GoogleError() from None


def client_info():
    try:
        client = json.loads(CLIENT.read_text(encoding="utf-8-sig"))["installed"]
        return {key: client[key] for key in ("client_id", "client_secret")}
    except (KeyError, TypeError, ValueError, OSError):
        raise SetupError("Desktop-Client fehlt oder ist ungültig. Bitte die Einrichtung prüfen.") from None


def exchange(**params):
    return request_json("https://oauth2.googleapis.com/token", "POST",
                        urlencode({**client_info(), **params}).encode(),
                        {"Content-Type": "application/x-www-form-urlencoded"})


def authorize(cancelled):
    """Use a short-lived loopback listener. The main and phone servers never see the redirect."""
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    answer = []

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(4)

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            valid = (url.path == "/" and self.headers.get("Host") == host
                     and hmac.compare_digest(query.get("state", [""])[0].encode(), state.encode()))
            if not valid:
                self.send_error(400)
                return
            answer.append(query.get("code", [None])[0])
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.end_headers()
            self.wfile.write("<title>Prod Lock</title>Zurück zu Prod Lock. Du kannst diesen Tab schließen.".encode())

    with HTTPServer(("127.0.0.1", 0), Callback) as callback:
        host = "127.0.0.1:" + str(callback.server_port)
        redirect = "http://" + host + "/"
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": client_info()["client_id"], "redirect_uri": redirect, "response_type": "code",
            "scope": SCOPES, "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
            "access_type": "offline", "prompt": "select_account consent",
        })
        if not webbrowser.open(url):
            raise SetupError("Der Systembrowser konnte nicht geöffnet werden.")
        deadline = time.monotonic() + 180
        callback.timeout = .5
        while not answer and time.monotonic() < deadline and not cancelled.is_set():
            callback.handle_request()
    if not answer or not answer[0] or cancelled.is_set():
        raise SetupError("Google-Anmeldung abgebrochen oder abgelaufen.")
    return CalendarAPI(exchange(grant_type="authorization_code", code=answer[0],
                                code_verifier=verifier, redirect_uri=redirect))


class CalendarAPI:
    def __init__(self, grant):
        # Only the running desktop process holds the session. Reconnect after restart.
        self._refresh = grant.get("refresh_token")
        self._accept(grant)

    def _accept(self, grant):
        self._access = grant["access_token"]
        self._until = time.monotonic() + int(grant["expires_in"]) - 60

    def _call(self, path, method="GET", params=None, event=None, etag=None):
        if time.monotonic() >= self._until:
            if not self._refresh:
                raise GoogleError(401)
            self._accept(exchange(grant_type="refresh_token", refresh_token=self._refresh))
        url = API + path + ("?" + urlencode(params) if params else "")
        headers = {"Authorization": "Bearer " + self._access}
        if etag:
            headers["If-Match"] = etag
        if event is not None:
            headers["Content-Type"] = "application/json"
        return request_json(url, method, json.dumps(event).encode() if event is not None else None, headers)

    def pages(self, path, **params):
        rows = []
        while True:
            result = self._call(path, params=params)
            rows.extend(result.get("items", []))
            if not result.get("nextPageToken"):
                return rows, result.get("nextSyncToken")
            params["pageToken"] = result["nextPageToken"]

    def calendars(self):
        rows, _ = self.pages("/users/me/calendarList", minAccessRole="reader", showHidden="true", maxResults=250,
                             fields="nextPageToken,items(id,summary,summaryOverride,accessRole,primary,deleted)")
        # freeBusyReader calendars carry no event details and are left out.
        return list({r["id"]: r for r in rows
                     if r.get("accessRole") in ("reader", "writer", "owner") and not r.get("deleted")}.values())

    @staticmethod
    def path(calendar, remote_id=None):
        path = "/calendars/" + quote(calendar, safe="") + "/events"
        return path if remote_id is None else path + "/" + quote(remote_id, safe="")

    def events(self, calendar, bounds, cursor):
        params = {"singleEvents": "true", "showDeleted": "true", "maxResults": 1000,
                  "fields": f"nextPageToken,nextSyncToken,items({FIELDS})"}
        if cursor:
            params["syncToken"] = cursor
        else:
            params.update(timeMin=bounds[0], timeMax=bounds[1])
        return self.pages(self.path(calendar), **params)

    def get(self, calendar, remote_id):
        return self._call(self.path(calendar, remote_id), params={"fields": FIELDS})

    def push(self, calendar, remote_id, operation, etag, body):
        creating = operation == "create"
        if not creating and not etag:
            raise GoogleError(412)
        params = {"sendUpdates": "none"}
        if operation != "delete":
            params["fields"] = FIELDS
        return self._call(self.path(calendar, None if creating else remote_id),
                          {"create": "POST", "update": "PATCH", "delete": "DELETE"}[operation],
                          params, body, etag)
