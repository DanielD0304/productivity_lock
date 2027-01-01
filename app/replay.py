"""What was done on the phone while the PC was off, handed in later and entered as of the moment it happened.

The phone sends its entries one by one, oldest first, to POST /sync: {"id", "at", "path", "body"}, where path and body are
those of the request it could not send. Each entry counts once, however often it arrives."""
import re

from .rules import ConfirmNeeded
from .service import LATE_KEEP_DAYS, RetryLater

OP_ID = re.compile(r"^[a-f0-9]{16}$")
TASK = re.compile(r"^/tasks/([a-z0-9_-]+)/(start|pause|resume|finish|done)$")
PAPER = re.compile(r"^/papers/([a-z0-9_-]+)/(read|review)$")
TERMIN = re.compile(r"^/termine/([a-f0-9]{8})/(delete|skip)$")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def finish_args(body):
    """The note of a task with its number and subject, as the page sends them."""
    note, number, subject, confirmed = (body.get(key) for key in ("note", "number", "subject", "confirmed"))
    if (not isinstance(note, (str, type(None))) or not isinstance(subject, (str, type(None)))
            or not isinstance(number, (int, str, type(None))) or not isinstance(confirmed or [], list)):
        raise ValueError("Ungültige Anfrage")
    return note, number, subject, confirmed or []


def _run(service, pages, path, body, at):
    """Enters one request. True if a refusal matters to the user, because something they wrote would be lost."""
    task, paper, termin = TASK.match(path), PAPER.match(path), TERMIN.match(path)
    if task and task[2] == "finish":
        return True, lambda: service.finish_task(task[1], *finish_args(body), at=at)
    if task:
        act = {"start": service.start_task, "pause": service.pause_task, "resume": service.resume_task,
               "done": service.finish_todo}[task[2]]
        return False, lambda: act(task[1], at=at)
    if not pages:
        raise ValueError("Unbekannter Eintrag")
    if paper and paper[2] == "read":
        return True, lambda: pages.read_paper(paper[1], body.get("summary"), body.get("takeaway"), body.get("confirmed") or [])
    if paper:
        return True, lambda: pages.review_paper(paper[1], body.get("recall"), body.get("rating"))
    if termin and termin[2] == "delete":
        return False, lambda: pages.delete_termin(termin[1])
    if termin:
        return False, lambda: pages.skip_termin(termin[1], body.get("day"))
    if path == "/termine":
        return True, lambda: pages.add_termin(body)
    if path == "/todos":
        return True, lambda: pages.add_todo(body.get("text"))
    if path == "/todos/done":
        return False, lambda: pages.finish_todo(body.get("text"))
    if path == "/news/read" and DAY.match(str(body.get("day"))):
        return False, lambda: pages.mark_news_read(body["day"])
    raise ValueError("Unbekannter Eintrag")


def replay(service, pages, op):
    """{"result": "ok" | "refused" | "retry", ...}. A refused entry stays on the phone until the user has changed it."""
    op_id, at, path, body = (op.get(key) for key in ("id", "at", "path", "body"))
    if (not isinstance(op_id, str) or not OP_ID.match(op_id) or isinstance(at, bool) or not isinstance(at, (int, float))
            or not isinstance(path, str) or not isinstance(body, dict)):
        raise ValueError("Ungültige Anfrage")
    if service.was_synced(op_id):
        return {"result": "ok"}
    now = service.clock()
    at = min(at, now)  # The phone's clock may be ahead a little; the future has not happened yet.
    if now - at > LATE_KEEP_DAYS * 86400:
        return {"result": "refused", "error": f"Das ist über {LATE_KEEP_DAYS} Tage her und zählt nicht mehr"}
    try:
        matters, act = _run(service, pages, path, body, at)
    except ValueError as error:
        return {"result": "refused", "error": str(error)}
    try:
        if pages:
            with pages.at(at):
                act()
        else:
            act()
    except ConfirmNeeded as error:
        return {"result": "refused", "error": str(error), "confirm": error.reason}
    except RetryLater as error:
        return {"result": "retry", "error": str(error)}
    except ValueError as error:
        if matters:
            return {"result": "refused", "error": str(error)}
        # A tick or a pause the PC already knows better: nothing of it is worth asking about.
    service.remember_synced(op_id)
    return {"result": "ok"}
