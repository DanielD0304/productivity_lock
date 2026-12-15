"""Routes for Livien's pages and for iPhone and iPad. server.py only hooks them in, so shared updates merge easily."""
import hmac
import os
import re
from urllib.parse import parse_qs

NEWS_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PAPER_ROUTE = re.compile(r"^/papers/([a-z0-9_-]+)/(read|review)$")
TERMIN_DELETE_ROUTE = re.compile(r"^/termine/([a-f0-9]{8})/delete$")
DATA_ROUTES = {"/papers/data": "papers", "/log/data": "log_data", "/termine/data": "termine"}
HTML, SCRIPT, STYLE = "text/html; charset=utf-8", "text/javascript; charset=utf-8", "text/css; charset=utf-8"
STUDY_FILES = {
    **{f"/{page}": (f"{page}.html", HTML) for page in ("papers", "log", "termine", "news")},
    **{f"/{name}.js": (f"{name}.js", SCRIPT) for name in ("papers", "log", "termine", "news", "shell", "today")},
    **{f"/{name}.css": (f"{name}.css", STYLE)
       for name in ("papers", "news", "pages", "theme", "tokens", "shell", "today")},
}
# What iOS fetches without our cookie: the icon for the home screen and the profile. Neither holds anything private.
PUBLIC_PHONE_FILES = {
    "/apple-touch-icon.png": ("icons/apple-touch-icon.png", "image/png"),
    "/pair.js": ("pair.js", SCRIPT),
    "/pair.css": ("pair.css", STYLE),
    "/tokens.css": ("tokens.css", STYLE),
    "/fonts/host-grotesk-latin.woff2": ("fonts/host-grotesk-latin.woff2", "font/woff2"),
    "/fonts/host-grotesk-latin-ext.woff2": ("fonts/host-grotesk-latin-ext.woff2", "font/woff2"),
}
COOKIE_SECONDS = 400 * 24 * 3600  # The longest a browser keeps a cookie; every app start renews it.
DOH_URL = "https://doh.cleanbrowsing.org/doh/family-filter/"


def safesearch_profile():
    """iOS configuration profile: system-wide encrypted DNS through CleanBrowsing's family filter,
    which forces SafeSearch on Google, Bing and DuckDuckGo and the restricted mode on YouTube."""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>PayloadContent</key>
  <array>
    <dict>
      <key>DNSSettings</key>
      <dict>
        <key>DNSProtocol</key><string>HTTPS</string>
        <key>ServerURL</key><string>{DOH_URL}</string>
        <key>ServerAddresses</key>
        <array><string>185.228.168.168</string><string>185.228.169.168</string></array>
      </dict>
      <key>ProhibitDisablement</key><true/>
      <key>PayloadDisplayName</key><string>SafeSearch-DNS</string>
      <key>PayloadIdentifier</key><string>local.productivity-lock.safesearch.dns</string>
      <key>PayloadType</key><string>com.apple.dnsSettings.managed</string>
      <key>PayloadUUID</key><string>6C4E2B8A-1F3D-4A7E-9B21-5D8C3F0A7E14</string>
      <key>PayloadVersion</key><integer>1</integer>
    </dict>
  </array>
  <key>PayloadDescription</key><string>Erzwingt SafeSearch (Google, Bing, DuckDuckGo) und den eingeschränkten Modus von YouTube in allen Apps, im WLAN und mobil.</string>
  <key>PayloadDisplayName</key><string>Productivity Lock – SafeSearch</string>
  <key>PayloadIdentifier</key><string>local.productivity-lock.safesearch</string>
  <key>PayloadRemovalDisallowed</key><false/>
  <key>PayloadType</key><string>Configuration</string>
  <key>PayloadUUID</key><string>0F9B6D3E-8A2C-4E51-B7F4-2C6A9D1E3B85</string>
  <key>PayloadVersion</key><integer>1</integer>
</dict>
</plist>
""".encode()


class StudyRoutes:
    """Mixin for the request handler. Each method returns True once it has answered the request."""

    def _send_bytes(self, body, content_type, headers=()):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _read_static(self, name):
        with open(os.path.join(self.server.static_dir, name), "rb") as file:
            return file.read()

    def _query_token_ok(self, url):
        sent = parse_qs(url.query).get("token", [""])[0]
        return bool(sent) and hmac.compare_digest(sent.encode(), self.server.token.encode())

    def _phone_get(self, url, cookie_name):
        """iPhone and iPad have no app that sends a header: pairing and Shortcuts carry the token in the address."""
        if url.path in PUBLIC_PHONE_FILES:
            name, content_type = PUBLIC_PHONE_FILES[url.path]
            self._send_bytes(self._read_static(name), content_type)
            return True
        if url.path == "/safesearch.mobileconfig":
            self._send_bytes(safesearch_profile(), "application/x-apple-aspen-config")
            return True
        if not self._query_token_ok(url):
            return False
        if url.path == "/pair":
            cookie = f"{cookie_name}={self.server.token}; Path=/; Max-Age={COOKIE_SECONDS}; HttpOnly; SameSite=Lax"
            self._send_bytes(self._read_static("pair.html"), HTML,
                             [("Set-Cookie", cookie), ("Referrer-Policy", "no-referrer")])
            return True
        if url.path == "/status":
            # For the Shortcuts automation: only the answer it needs, and nothing it could change.
            status = self.server.service.status(network=False)
            self._send_json(200, {
                "unlocked": status["unlocked"],
                "state": "frei" if status["unlocked"] else "gesperrt",
                "finished": status["rule"]["finished"],
                "required": status["rule"]["required"],
            })
            return True
        return False

    def _study_get(self, url):
        service = self.server.service
        if url.path == "/news/data":
            day = parse_qs(url.query).get("day", [None])[0]
            if day is not None and not NEWS_DAY.match(day):
                self._send_json(400, {"error": "Ungültiges Datum"})
                return True
            load = lambda: service.news(day)  # noqa: E731
        elif url.path in DATA_ROUTES:
            load = getattr(service, DATA_ROUTES[url.path])
        else:
            return False
        try:
            self._send_json(200, load())
        except (OSError, ValueError) as error:
            self._send_json(404, {"error": str(error)})
        return True

    def _study_post(self, path, body):
        """Raises ValueError like the other routes; do_POST turns it into a 400."""
        service = self.server.service
        paper_route = PAPER_ROUTE.match(path)
        delete_route = TERMIN_DELETE_ROUTE.match(path)
        if paper_route and paper_route[2] == "read":
            result = service.read_paper(paper_route[1], body.get("summary"), body.get("takeaway"))
        elif paper_route:
            result = service.review_paper(paper_route[1], body.get("recall"), body.get("rating"))
        elif delete_route:
            result = service.delete_termin(delete_route[1])
        elif path == "/termine":
            result = service.add_termin(body)
        elif path == "/log":
            result = service.write_log(body)
        elif path == "/news/read":
            day = body.get("day")
            if not isinstance(day, str) or not NEWS_DAY.match(day):
                raise ValueError("Ungültiges Datum")
            result = service.mark_news_read(day)
        elif path == "/joker":
            result = service.use_day_joker(body.get("reason"))
        elif path == "/task-joker":
            result = service.use_task_joker()
        elif path == "/typing" and not self.server.token:
            result = service.add_typing(body.get("seconds"))
        else:
            return False
        self._send_json(200, result)
        return True
