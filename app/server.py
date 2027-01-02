"""Local HTTP API for the browser extension, plus the lock page itself."""
import datetime as dt
import hashlib
import hmac
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .replay import OP_ID, finish_args, replay
from .rules import ConfirmNeeded

PORT = 47615
BASE_URL = f"http://127.0.0.1:{PORT}"
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
SAME_ORIGINS = {f"http://{host}" for host in ALLOWED_HOSTS}
# The extension's ID is fixed by the "key" in extension/manifest.json; other extensions are refused.
EXTENSION_ORIGIN = "chrome-extension://iffidaehabffcfgopiclobadkcmlkeml"
MAX_BODY_BYTES = 10_000
PHONE_PORT = 47616
TOKEN_COOKIE = "plock_token"
TASK_ROUTE = re.compile(r"^/tasks/([a-z0-9_-]+)/(start|pause|resume|finish|joker|joker-cancel|done)$")
CHAT_ROUTE = re.compile(r"^/chats/([a-z0-9_-]+)/(start|stop)$")
PAPER_ROUTE = re.compile(r"^/papers/([a-z0-9_-]+)/(read|unread|review)$")
TERMIN_DELETE_ROUTE = re.compile(r"^/termine/([a-f0-9]{8})/delete$")
TERMIN_SKIP_ROUTE = re.compile(r"^/termine/([a-f0-9]{8})/skip$")
PROPOSAL_ROUTE = re.compile(r"^/termine/vorschlaege/([a-f0-9]{10})/(accept|dismiss)$")
NEWS_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HTML, SCRIPT, STYLE = "text/html; charset=utf-8", "text/javascript; charset=utf-8", "text/css; charset=utf-8"
STATIC_FILES = {
    "/": ("locked.html", HTML),
    **{f"/{page}": (f"{page}.html", HTML) for page in ("papers", "termine", "news")},
    **{f"/{name}.js": (f"{name}.js", SCRIPT) for name in ("locked", "theme", "shell", "offline", "side", "papers", "termine", "news")},
    **{f"/{name}.css": (f"{name}.css", STYLE)
       for name in ("locked", "tokens", "theme", "shell", "side", "pages", "papers", "news")},
    "/fonts/host-grotesk-latin.woff2": ("fonts/host-grotesk-latin.woff2", "font/woff2"),
    "/fonts/host-grotesk-latin-ext.woff2": ("fonts/host-grotesk-latin-ext.woff2", "font/woff2"),
}


class LockServer(ThreadingHTTPServer):
    # Without reuse, a second instance fails to bind instead of sharing the port.
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, service, static_dir, port=PORT, launchers=None, host="127.0.0.1", token=None,
                 phone=None, apk_dir=None, pages=None):
        """With a token the server is the phone's access: any host, but every request needs the token."""
        super().__init__((host, port), Handler)
        self.service = service
        self.launchers = {} if token else (launchers or {})
        self.static_dir = static_dir
        self.token = token
        self.phone = phone or {}
        self.apk_dir = apk_dir if token else None
        self.pages = pages


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _origin_allowed(self):
        origin = self.headers.get("Origin")
        return origin is None or origin in SAME_ORIGINS or origin == EXTENSION_ORIGIN

    def _token_ok(self):
        sent = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == TOKEN_COOKIE:
                sent = sent or value
        return bool(sent) and hmac.compare_digest(sent.encode(), self.server.token.encode())

    def _request_allowed(self):
        if self.server.token:
            # Phone access: the token proves the caller; pages from other origins must not ride along.
            origin = self.headers.get("Origin")
            if not self._token_ok() or (origin and origin != f"http://{self.headers.get('Host')}"):
                self._send_json(403, {"error": "Nicht erlaubt"})
                return False
            return True
        # Websites must not be able to drive the timer, directly or via DNS rebinding.
        if self.headers.get("Host") not in ALLOWED_HOSTS or not self._origin_allowed():
            self._send_json(403, {"error": "Nicht erlaubt"})
            return False
        return True

    def _cors_headers(self):
        origin = self.headers.get("Origin")
        if origin and self._origin_allowed() and not self.server.token:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    op_id = None

    def _send_json(self, code, payload):
        if code == 200 and self.op_id and OP_ID.match(self.op_id):
            self.server.service.remember_synced(self.op_id)
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204 if self._origin_allowed() else 403)
        self._cors_headers()
        self.send_header("Access-Control-Allow-Methods", "GET, POST")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.end_headers()

    def do_GET(self):
        if not self._request_allowed():
            return
        url = urlparse(self.path)
        if url.path == "/status":
            query = parse_qs(url.query)
            # network=0: the extension asks every 30 seconds and must not wait for LeetCode or GitHub.
            status = self.server.service.status(refresh=query.get("refresh") == ["1"],
                                                network=query.get("network") != ["0"])
            for chat_id, launcher in self.server.launchers.items():
                check = status["checks"].get(chat_id)
                if check and launcher.running():
                    check.update(action_path=f"/chats/{chat_id}/stop", action_text=f"{check['title']} beenden")
            status["weeks"] = self.server.service.weeks(status["checks"])
            status["plan"] = self.server.service.day_plan(status["checks"], status["weeks"],
                                                          self.server.pages.all_termine() if self.server.pages else [])
            if self.server.pages:
                status["side"] = self.server.pages.side()
            if self.server.token:
                self._phone_status(status)
            self._send_json(200, status)
        elif url.path in ("/papers/data", "/termine/data", "/news/data") and self.server.pages:
            self._pages_get(url)
        elif url.path == "/offline/files" and self.server.token:
            self._send_json(200, {"files": self._file_hashes()})
        elif url.path == "/offline/days" and self.server.token:
            self._send_json(200, {"days": self._coming_days()})
        elif url.path in ("/app/version", "/app/latest.apk") and self.server.apk_dir:
            self._send_app(url.path)
        elif url.path in STATIC_FILES:
            content_type = STATIC_FILES[url.path][1]
            body = self._static(url.path)
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        else:
            self._send_json(404, {"error": "Nicht gefunden"})

    def _static(self, path):
        with open(os.path.join(self.server.static_dir, STATIC_FILES[path][0]), "rb") as file:
            return file.read()

    def _file_hashes(self):
        """What the phone keeps to open the pages without the PC; the hash says which of it has changed."""
        return {path: {"hash": hashlib.sha256(self._static(path)).hexdigest(), "type": content_type}
                for path, (_, content_type) in STATIC_FILES.items()}

    def _coming_days(self):
        service, pages = self.server.service, self.server.pages
        days = service.forecast(pages.all_termine() if pages else [])
        for day, status in days.items():
            if pages:
                with pages.at(dt.datetime.combine(dt.date.fromisoformat(day), dt.time(12)).timestamp()):
                    status["side"] = pages.side()
            self._phone_status(status)
        return days

    def _pages_get(self, url):
        pages = self.server.pages
        try:
            if url.path == "/news/data":
                day = parse_qs(url.query).get("day", [None])[0]
                if day is not None and not NEWS_DAY.match(day):
                    raise ValueError("Ungültiges Datum")
                payload = pages.news(day)
            else:
                payload = pages.papers() if url.path == "/papers/data" else pages.termine()
            self._send_json(200, payload)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self._send_json(404, {"error": str(error)})

    def _finish(self, task_id, body):
        return self.server.service.finish_task(task_id, *finish_args(body))

    def _pages_post(self, body):
        """Answers the pages' routes; False for every other path."""
        pages = self.server.pages
        if not pages:
            return False
        paper_route = PAPER_ROUTE.match(self.path)
        delete_route = TERMIN_DELETE_ROUTE.match(self.path)
        skip_route = TERMIN_SKIP_ROUTE.match(self.path)
        proposal_route = PROPOSAL_ROUTE.match(self.path)
        if paper_route and paper_route[2] == "read":
            confirmed = body.get("confirmed") or []
            if not isinstance(confirmed, list):
                raise ValueError("Ungültige Anfrage")
            result = pages.read_paper(paper_route[1], body.get("summary"), body.get("takeaway"), confirmed)
        elif paper_route and paper_route[2] == "unread":
            result = pages.unread_paper(paper_route[1])
        elif paper_route:
            result = pages.review_paper(paper_route[1], body.get("recall"), body.get("rating"))
        elif delete_route:
            result = pages.delete_termin(delete_route[1])
        elif skip_route:
            result = pages.skip_termin(skip_route[1], body.get("day"))
        elif self.path == "/termine":
            result = pages.add_termin(body)
        elif (proposal_route or self.path == "/termine/sync") and not pages.sync:
            raise ValueError("Der Abgleich ist nicht eingerichtet")
        elif self.path == "/termine/sync":
            pages.sync.run()
            result = pages.termine()
        elif proposal_route and proposal_route[2] == "accept":
            pages.sync.accept(proposal_route[1], body)
            result = pages.termine()
        elif proposal_route:
            pages.sync.dismiss(proposal_route[1])
            result = pages.termine()
        elif self.path == "/todos":
            result = pages.add_todo(body.get("text"))
        elif self.path == "/todos/done":
            result = pages.finish_todo(body.get("text"))
        elif self.path == "/news/read":
            day = body.get("day")
            if not isinstance(day, str) or not NEWS_DAY.match(day):
                raise ValueError("Ungültiges Datum")
            result = pages.mark_news_read(day)
        else:
            return False
        self._send_json(200, result)
        return True

    def _latest_apk(self):
        """The APK Gradle built last, with the version it carries; None when there is none."""
        try:
            with open(os.path.join(self.server.apk_dir, "output-metadata.json"), encoding="utf-8") as file:
                element = json.load(file)["elements"][0]
            path = os.path.join(self.server.apk_dir, os.path.basename(element["outputFile"]))
            if os.path.isfile(path):
                return {"versionCode": element["versionCode"], "versionName": element["versionName"]}, path
        except (OSError, ValueError, KeyError, IndexError):
            pass
        return None, None

    def _send_app(self, path):
        # Phone access only: the app updates itself from the PC instead of a file sent around by hand.
        info, apk = self._latest_apk()
        if info is None:
            self._send_json(404, {"error": "Keine App gebaut"})
        elif path == "/app/version":
            self._send_json(200, info)
        else:
            with open(apk, "rb") as file:
                body = file.read()
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    def _phone_status(self, status):
        # Chats open on the PC, so the phone shows them without a button.
        for check in status["checks"].values():
            if (check.get("action_path") or "").startswith("/chats/"):
                check.pop("action_path")
                check.pop("action_text", None)
                check["hint"] = "Den Chat startest du am PC."
            if check.get("kind") == "browser_time" and not check["done"]:
                # The extension counts the minutes; the phone only shows how far it got.
                check["hint"] = "Zählt nur am PC im Browser."
                if check.get("state") == "note":
                    check["state"] = "counting"
                    check["detail"] = f"{check['counted_minutes']}/{check['minutes']} Min, den Satz schreibst du am PC"
        status["rollover_hour"] = self.server.service.config["day_rollover_hour"]
        source = self.server.pages.news_source if self.server.pages else None
        # Where the app finds the AI news while this PC is off.
        status["phone"] = {**self.server.phone, **({"news_url": source.phone_url} if source and source.phone_url else {})}

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            self._send_json(400, {"error": "Ungültige Länge"})
            return
        # Read the body even before refusing: unread data makes Windows reset the connection.
        raw = self.rfile.read(length) if length <= MAX_BODY_BYTES else b""
        if not self._request_allowed():
            return
        if length > MAX_BODY_BYTES:
            self._send_json(413, {"error": "Zu lang"})
            return
        service = self.server.service
        # The phone names its requests: one whose answer got lost comes again with /sync and must not count twice.
        self.op_id = self.headers.get("X-Plock-Op") if self.server.token else None
        task_route = TASK_ROUTE.match(self.path)
        chat_route = CHAT_ROUTE.match(self.path)
        try:
            body = json.loads(raw or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Ungültige Anfrage")
            if self.path == "/sync" and self.server.token:
                self._send_json(200, replay(service, self.server.pages, body))
            elif task_route and task_route[2] == "start":
                self._send_json(200, service.start_task(task_route[1]))
            elif task_route and task_route[2] == "pause":
                self._send_json(200, service.pause_task(task_route[1]))
            elif task_route and task_route[2] == "resume":
                self._send_json(200, service.resume_task(task_route[1]))
            elif (task_route and task_route[2] == "finish" and self.server.token
                  and service.task_kind(task_route[1]) == "browser_time"):
                raise ValueError("Diese Aufgabe zählt nur am PC")
            elif task_route and task_route[2] == "joker":
                self._send_json(200, service.use_joker(task_route[1], body.get("reason")))
            elif task_route and task_route[2] == "done":
                self._send_json(200, service.finish_todo(task_route[1]))
            elif task_route and task_route[2] == "joker-cancel":
                self._send_json(200, service.cancel_joker(task_route[1]))
            elif task_route:
                self._send_json(200, self._finish(task_route[1], body))
            elif self.path == "/away":
                self._send_json(200, service.set_away(body.get("kind"), body.get("from"), body.get("until")))
            elif self.path == "/away/end":
                self._send_json(200, service.end_away(planned=body.get("planned") is True))
            elif self.path == "/heartbeat" and not self.server.token:
                url = body.get("url")
                if not isinstance(url, str):
                    raise ValueError("Ungültige Anfrage")
                self._send_json(200, service.heartbeat(url))
            elif chat_route and chat_route[1] in self.server.launchers:
                launcher = self.server.launchers[chat_route[1]]
                if chat_route[2] == "start":
                    launcher.start()
                else:
                    launcher.stop()
                self._send_json(200, {"ok": True})
            elif not self._pages_post(body):
                self._send_json(404, {"error": "Nicht gefunden"})
        except ConfirmNeeded as error:
            # The page asks the user and sends the same again with this among "confirmed".
            self._send_json(400, {"error": str(error), "confirm": error.reason})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        except OSError as error:
            self._send_json(500, {"error": f"Datei konnte nicht geschrieben werden: {error}"})
