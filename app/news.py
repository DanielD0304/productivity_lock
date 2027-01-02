"""The AI news briefings: one Markdown file per day, and fetching those a Raspberry Pi has written.

Runs on the PC and on the Pi (see pi/), so it needs nothing but the standard library."""
import datetime as dt
import ipaddress
import json
import logging
import os
import re
import socket
import time
import urllib.request
from urllib.parse import urlparse

NEWS_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
NEWS_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NEWS_MAX_BYTES = 200_000
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
KEEP_DAYS = 30  # Older briefings are not fetched any more.
FETCH_EVERY = 10 * 60
RETRY_AFTER = 30  # Right after the start Tailscale may not be up yet.


def _plain(text):
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[*_`]", "", text).strip()


def headlines(markdown):
    """The TL;DR points for the checklist: the "- " lines right below "**TL;DR**"."""
    points, inside = [], False
    for line in markdown.splitlines():
        if "TL;DR" in line:
            inside = True
            rest = _plain(line.split("TL;DR", 1)[1].lstrip(":*– -"))
            if rest:
                points.append(rest)
            continue
        if inside:
            if line.lstrip().startswith(("- ", "* ")):
                points.append(_plain(line.lstrip()[2:]))
            elif line.strip() or points:
                break
    return points[:3]


class News:
    def __init__(self, folder):
        self.folder = folder

    def days(self):
        """All days with a briefing, newest first."""
        if not os.path.isdir(self.folder):
            return []
        return sorted((match[1] for match in map(NEWS_FILE.match, os.listdir(self.folder)) if match), reverse=True)

    def read(self, day):
        with open(os.path.join(self.folder, f"{day}.md"), encoding="utf-8") as file:
            return file.read(NEWS_MAX_BYTES)

    def briefing(self, day=None):
        """One briefing (the newest without a day) plus the list of all days."""
        days = self.days()
        if not days:
            raise ValueError("Noch kein Briefing vorhanden")
        day = day or days[0]
        if day not in days:
            raise ValueError("Für diesen Tag gibt es kein Briefing")
        markdown = self.read(day)
        return {"day": day, "days": days, "markdown": markdown, "points": headlines(markdown)}

    def add(self, day, markdown):
        """Saves a briefing in one step, so nobody ever reads half of it. One that is already there stays."""
        if not NEWS_DAY.match(day) or not markdown.strip():
            raise ValueError("Ungültiges Briefing")
        os.makedirs(self.folder, exist_ok=True)
        path = os.path.join(self.folder, f"{day}.md")
        if os.path.exists(path):
            return False
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as file:
            file.write(markdown)
        os.replace(path + ".tmp", path)
        return True


class NewsSource:
    """Fetches the briefings the Pi has and this PC has not."""

    def __init__(self, url, news, today=dt.date.today):
        self.url = url.rstrip("/")
        self.news = news
        self.today = today
        self.phone_url = None  # For the phone, with the address instead of the name, which Android may not know.
        self.reached = None

    def _get(self, query=""):
        with urllib.request.urlopen(f"{self.url}/news/data{query}", timeout=10) as answer:
            # JSON escapes make the text longer than the file it came from.
            return json.loads(answer.read(NEWS_MAX_BYTES * 6))

    def _phone_url(self):
        server = urlparse(self.url)
        address = socket.getaddrinfo(server.hostname, server.port or 80, socket.AF_INET)[0][4][0]
        return f"http://{address}:{server.port or 80}" if ipaddress.ip_address(address) in TAILSCALE else None

    def fetch(self):
        """Returns the days that are new."""
        newest = self._get()
        oldest = (self.today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
        have = set(self.news.days())
        added = []
        for day in newest["days"]:
            if not isinstance(day, str) or not NEWS_DAY.match(day) or day < oldest or day in have:
                continue
            briefing = newest if day == newest["day"] else self._get(f"?day={day}")
            if self.news.add(day, briefing["markdown"]):
                added.append(day)
        self.phone_url = self._phone_url()
        return added

    def try_fetch(self):
        """Like fetch, but the Pi may be off: one line in the log when that changes, not one per try."""
        try:
            added = self.fetch()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            if self.reached is not False:
                logging.warning("AI News vom Pi nicht erreichbar: %s", error)
            self.reached = False
            return False
        if added or not self.reached:
            logging.info("AI News vom Pi: %s", ", ".join(added) or "nichts Neues")
        self.reached = True
        return True

    def run(self, sleep=time.sleep):
        while True:
            sleep(FETCH_EVERY if self.try_fetch() else RETRY_AFTER)
