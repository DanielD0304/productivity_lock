"""Tray icon with today's progress, plus reminders while something is still open."""
import datetime as dt
import logging
import textwrap
import threading
import webbrowser

from .rules import night_active

LOOP_SECONDS = 5
NIGHT_WARNING = dt.timedelta(minutes=10)
ICON_SIZE = 64
# Windows takes 256 characters in a notification; a plan from the Wochenreview alone may have 200.
MAX_TITLE_CHARS = 60
MAX_NOTICE_CHARS = 250
UNLOCKED_COLOR = "#1f6f54"
LOCKED_COLOR = "#a8321f"


def counted(status):
    """Optional tasks (free today) count only once they are done."""
    return [check for check in status["checks"].values() if check["done"] or not check.get("optional")]


def open_tasks(status):
    return [textwrap.shorten(check["title"], MAX_TITLE_CHARS, placeholder=" …") for check in counted(status) if not check["done"]]


def progress_text(status):
    checks = counted(status)
    finished = len(checks) - len(open_tasks(status))
    return f"{finished} von {len(checks)} erledigt"


def tooltip(status):
    night = status.get("night")
    dark = f" · Nachtruhe bis {night['until']}" if night and night["active"] else ""
    return f"Productivity Lock: {progress_text(status)} · Serie {status['history']['streak']}{dark}"


def icon_label(status):
    return str(len(counted(status)) - len(open_tasks(status)))


def reminder_due(now, times, sent):
    """True when a reminder time has newly passed; a late start sends only one reminder."""
    passed = {moment for moment in times if now.strftime("%H:%M") >= moment}
    new = passed - sent
    sent |= passed
    return bool(new)


def draw_icon(status):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGBA", (ICON_SIZE, ICON_SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    color = UNLOCKED_COLOR if status["unlocked"] else LOCKED_COLOR
    draw.ellipse((0, 0, ICON_SIZE - 1, ICON_SIZE - 1), fill=color)
    font = ImageFont.load_default(size=44)
    center = ICON_SIZE / 2
    draw.text((center, center), icon_label(status), fill="white", font=font, anchor="mm")
    return image


def _menu_items(pystray, service, url):
    status = service.status(network=False)
    items = [
        pystray.MenuItem("Checkliste öffnen", lambda: webbrowser.open(url), default=True),
        pystray.MenuItem("Jetzt prüfen", lambda: service.status(refresh=True)),
        pystray.Menu.SEPARATOR,
    ]
    for check in status["checks"].values():
        mark = "✓" if check["done"] else "–" if check.get("optional") else "○"
        items.append(pystray.MenuItem(f"{mark} {textwrap.shorten(check['title'], MAX_TITLE_CHARS, placeholder=' …')}", None, enabled=False))
    return items


def _remind_if_due(icon, status, times, sent_by_day):
    sent = sent_by_day.setdefault(status["day"], set())
    # Nothing may be open although the lock holds: on a day away, or in the night.
    if reminder_due(dt.datetime.now(), times, sent) and open_tasks(status):
        text = "Noch offen: " + ", ".join(open_tasks(status))
        icon.notify(textwrap.shorten(text, MAX_NOTICE_CHARS, placeholder=" …"), "Productivity Lock")


def night_warning_due(now, status, warned):
    """True once an evening, shortly before the night lock takes something away that is open now."""
    night = status.get("night")
    something_open = status["unlocked"] or any(status["open"].values())
    if (not night or not something_open or status["day"] in warned or night_active(night, now)
            or not night_active(night, now + NIGHT_WARNING)):
        return False
    warned.add(status["day"])
    return True


def run_tray(service, url, reminder_times, stop=None):
    try:
        import pystray
    except ImportError:
        logging.warning("Kein Tray-Symbol: pystray fehlt, siehe requirements.txt")
        return
    stop = stop or threading.Event()
    menu = pystray.Menu(lambda: _menu_items(pystray, service, url))
    status = service.status(network=False)
    icon = pystray.Icon("productivity_lock", draw_icon(status), tooltip(status), menu)
    icon.run_detached()
    shown = None
    sent_by_day = {}
    warned = set()
    while not stop.wait(LOOP_SECONDS):
        try:
            # With the network here, LeetCode counts even with no browser open.
            status = service.status()
            current = (icon_label(status), status["unlocked"], tooltip(status), tuple(open_tasks(status)))
            if current != shown:
                shown = current
                icon.icon = draw_icon(status)
                icon.title = tooltip(status)
                icon.update_menu()
            _remind_if_due(icon, status, reminder_times, sent_by_day)
            if night_warning_due(dt.datetime.now(), status, warned):
                icon.notify(f"Ab {status['night']['from']} ist Nachtruhe", "Productivity Lock")
        except Exception:
            logging.exception("Tray-Schleife fehlgeschlagen")
    icon.stop()
