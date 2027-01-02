"""Hands out the briefings on the Pi, in the format of the PC's /news/data. Read-only and only on this machine; Tailscale
forwards the port to Daniel's devices (see pi/README.md).

    python3 -m pi.news_server /var/lib/ki-news/news"""
import argparse
import datetime as dt
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from app.news import NEWS_DAY, News

PORT = 47620


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def log_message(self, *args):
        pass

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path != "/news/data":
            self._send(404, {"error": "Nicht gefunden"})
            return
        try:
            day = parse_qs(url.query).get("day", [None])[0]
            if day is not None and not NEWS_DAY.match(day):
                raise ValueError("Ungültiges Datum")
            self._send(200, {**self.server.news.briefing(day), "today": dt.date.today().isoformat(), "read": False})
        except (OSError, ValueError) as error:
            self._send(404, {"error": str(error)})


def make_server(folder, port=PORT):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.news = News(folder)
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    make_server(args.folder, args.port).serve_forever()
