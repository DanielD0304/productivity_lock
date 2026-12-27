// Where the service is (PC, phone or the extension's own copy) comes from shell.js.
const API = PLOCK.api;
const POLL_MS = 3000;
const MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
const SVG_NS = "http://www.w3.org/2000/svg";
const $ = (id) => document.getElementById(id);
const inExtension = Boolean(globalThis.chrome?.runtime?.id);

// Colours and glyphs of the tasks are in shell.js, the sidebar needs them too.
// Unknown tasks fall back by kind, then by position.
const { TASK_STYLE, FALLBACK_TINTS } = PLOCK;
const KIND_ICON = { remote: "branch", timer: "clock", check: "check", chat: "chat", anki: "cards", browser_time: "book" };
const ICONS = {
  cards: '<rect x="4" y="7" width="12" height="13" rx="2.5"/><path d="M8 4h9.5A2.5 2.5 0 0 1 20 6.5V16"/>',
  code: '<path d="M8.5 7.5L4 12l4.5 4.5M15.5 7.5L20 12l-4.5 4.5M13.5 5l-3 14"/>',
  book: '<path d="M12 6.5C10 5 7 4.5 4 5v13c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.5V5c-3-.5-6 0-8 1.5zM12 6.5v13"/>',
  chat: '<path d="M20 11.5c0 4-3.6 7-8 7-1.2 0-2.3-.2-3.3-.6L4.5 19.5l1.3-3.4C4.7 14.8 4 13.2 4 11.5c0-4 3.6-7 8-7s8 3 8 7z"/>',
  globe: '<circle cx="12" cy="12" r="8"/><path d="M4 12h16M12 4c2.2 2.3 3.2 5 3.2 8s-1 5.7-3.2 8c-2.2-2.3-3.2-5-3.2-8s1-5.7 3.2-8z"/>',
  branch: '<circle cx="7" cy="6" r="2"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="8" r="2"/><path d="M7 8v8M17 10c0 3-3 4-10 6"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>',
  route: '<circle cx="7" cy="5.5" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="8" cy="18.5" r="2"/><path d="M8.8 6.6l5.4 4M14.3 13.1l-4.6 4.2"/>',
  keyboard: '<rect x="3.5" y="6.5" width="17" height="11" rx="2.5"/><path d="M7.5 10.5h.01M11 10.5h.01M14.5 10.5h.01M9 14h6"/>',
  repeat: '<path d="M5 12a7 7 0 0 1 12-4.9L19 9M19 5v4h-4M19 12a7 7 0 0 1-12 4.9L5 15M5 19v-4h4"/>',
  pen: '<path d="M5 19.5l1-4L16.5 5a2.1 2.1 0 0 1 3 3L9 18.5zM14.5 7l3 3"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  focus: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><path d="M12 12h.01"/>',
};

const timerEnds = new Map();
let wasUnlocked = false;
let taskAnchor = location.hash.startsWith("#task-") ? location.hash.slice(1) : null;
let shownMonth = null;
let lastHistory = null;
let lastCalendarKey = null;
let ringKey = null;

function svg(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

function formatTime(seconds) {
  const safe = Math.max(0, seconds);
  return `${Math.floor(safe / 60)}:${String(safe % 60).padStart(2, "0")}`;
}

function styleFor(id, kind, index) {
  const known = TASK_STYLE[id];
  if (known) return known;
  return { tint: FALLBACK_TINTS[index % FALLBACK_TINTS.length], icon: KIND_ICON[kind] || "check" };
}

function createRow(id, check, index) {
  const row = $("task-template").content.firstElementChild.cloneNode(true);
  row.id = `task-${id}`;
  const { tint, icon } = styleFor(id, check.kind, index);
  row.style.setProperty("--tint", tint);
  row.querySelector(".icon").innerHTML = `<svg viewBox="0 0 24 24">${ICONS[icon]}</svg>`;

  const noteId = `note-${id}`;
  row.querySelector(".note").id = noteId;
  row.querySelector(".note-label").htmlFor = noteId;
  row.querySelector(".action").addEventListener("click", async () => {
    const error = row.querySelector(".action-error");
    error.hidden = true;
    try {
      await post(row.querySelector(".action").dataset.path);
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    }
  });
  const jokerForm = row.querySelector(".joker-form");
  const setJokerOpen = (open) => {
    row.dataset.jokerOpen = open ? "1" : "";
    row.querySelector(".joker-error").hidden = true;
    row.querySelector(".joker-open").hidden = open;
    jokerForm.hidden = !open;
    row.querySelector(open ? ".joker-reason" : ".joker-open").focus();
  };
  row.querySelector(".joker-open").addEventListener("click", () => setJokerOpen(true));
  row.querySelector(".joker-cancel").addEventListener("click", () => setJokerOpen(false));
  row.querySelector(".joker-reason").id = `joker-reason-${id}`;
  row.querySelector(".joker-label").htmlFor = `joker-reason-${id}`;
  jokerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const error = row.querySelector(".joker-error");
    error.hidden = true;
    try {
      await post(`/tasks/${id}/joker`, { reason: row.querySelector(".joker-reason").value });
      row.dataset.jokerOpen = "";
      await refresh();
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    }
  });
  for (const step of ["start", "pause", "resume"]) {
    row.querySelector(`.${step}`).addEventListener("click", async () => {
      const error = row.querySelector(".action-error");
      error.hidden = true;
      try {
        await post(`/tasks/${id}/${step}`);
      } catch (failure) {
        error.textContent = failure.message;
        error.hidden = false;
      }
      await refresh();
    });
  }
  row.querySelector(".note-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const error = row.querySelector(".note-error");
    error.hidden = true;
    try {
      await post(`/tasks/${id}/finish`, { note: row.querySelector(".note").value });
      await refresh();
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    }
  });
  $("tasks").append(row);
  return row;
}

function renderTask(id, check, index) {
  const row = $(`task-${id}`) || createRow(id, check, index);
  row.classList.toggle("done", check.done);
  row.querySelector(".task-title").textContent = check.title;
  const detail = row.querySelector(".detail");
  detail.textContent = check.detail;
  detail.hidden = check.state === "note"; // The form label already asks the same question.

  const error = row.querySelector(".check-error");
  error.hidden = !check.error;
  error.textContent = check.error || "";

  const hint = row.querySelector(".hint-text");
  // A task that is only free today keeps its idea and link, so it can still be done early in the week.
  const finished = check.done;
  hint.hidden = !check.hint || finished;
  hint.textContent = check.hint || "";

  const link = row.querySelector(".hint-link");
  link.hidden = !check.link || finished;
  link.textContent = check.link_text || "";
  if (check.link) {
    // "/papers" and the like are the service's own pages: same window, on the PC or the phone.
    const own = check.link.startsWith("/");
    link.href = own ? API + check.link : check.link;
    link.target = own ? "" : "_blank";
  }

  const action = row.querySelector(".action");
  action.hidden = !check.action_path;
  action.textContent = check.action_text || "";
  action.dataset.path = check.action_path || "";

  const jokerNote = check.joker.left > 0 ? "Joker frei diese Woche" : "Joker diese Woche verbraucht";
  const canJoker = !check.done && check.joker.left > 0 && check.joker.per_week > 0;
  const jokerOpen = canJoker && row.dataset.jokerOpen === "1";
  row.classList.toggle("excused", Boolean(check.joker_used));
  row.querySelector(".joker-open").hidden = !canJoker || jokerOpen;
  row.querySelector(".joker-form").hidden = !jokerOpen;
  row.querySelector(".joker-open").title = jokerNote;

  row.querySelector(".start").hidden = check.state !== "idle" || Boolean(check.choices);
  PLOCK_TODAY.renderChoices(row, id, check);
  row.querySelector(".note-form").hidden = check.state !== "note";
  row.querySelector(".note-label").textContent = check.prompt || "";
  const timer = row.querySelector(".timer");
  row.querySelector(".pause").hidden = check.state !== "running";
  row.querySelector(".resume").hidden = check.state !== "paused";
  row.classList.toggle("paused", check.state === "paused");
  timer.hidden = check.state !== "running" && check.state !== "paused";
  if (check.state === "running") {
    timerEnds.set(id, Date.now() + check.remaining_seconds * 1000);
  } else {
    timerEnds.delete(id);
    if (check.state === "paused") timer.textContent = formatTime(check.remaining_seconds);
  }
}

function tickTimers() {
  for (const [id, endsAt] of timerEnds) {
    const left = Math.ceil((endsAt - Date.now()) / 1000);
    $(`task-${id}`).querySelector(".timer").textContent = formatTime(left);
  }
}

// Segments count toward the current unlock threshold, independent of which tasks were chosen.
function renderRing({ rule, joker }) {
  const ring = $("ring");
  const goal = rule.required;
  const free = joker.active || goal === 0;
  const count = free ? 1 : goal;
  $("count-done").textContent = free ? "Frei" : Math.min(rule.finished, goal);
  $("count-total").textContent = free ? (joker.active ? "Tages-Joker" : "Heute") : `von ${goal}`;
  if (ringKey !== count) {
    ringKey = count;
    ring.replaceChildren();
    const radius = 90, circumference = 2 * Math.PI * radius;
    const gap = count === 1 ? 0 : Math.min(20, circumference / count / 2);
    const length = circumference / count - gap;
    for (let i = 0; i < count; i++) {
      const rotate = -90 + 360 * i / count + gap * 180 / circumference;
      const group = svg("g", { transform: `rotate(${rotate} 100 100)` });
      const arc = { cx: 100, cy: 100, r: radius, "stroke-dasharray": `${length} ${circumference}` };
      group.append(svg("circle", { ...arc, class: "seg-track" }),
        svg("circle", { ...arc, class: "seg-fill", "data-length": length }));
      ring.append(group);
    }
  }
  ring.querySelectorAll(".seg-fill").forEach((seg, i) => {
    const filled = !free && i < rule.finished;
    seg.setAttribute("stroke-dashoffset", filled ? 0 : seg.dataset.length);
    seg.classList.toggle("empty", !filled);
  });
}

function clearRing() {
  for (const seg of document.querySelectorAll(".seg-fill")) {
    seg.setAttribute("stroke-dashoffset", seg.dataset.length);
    seg.classList.add("empty");
  }
}

function days(count) {
  return `${count}<small>${count === 1 ? "Tag" : "Tage"}</small>`;
}

function isoDay(year, month, day) {
  return `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

// 0 = nothing up to 4 = everything; null for untracked days.
function dayLevel(share) {
  if (share === null) return null;
  if (share >= 1) return 4;
  return share === 0 ? 0 : Math.min(3, Math.max(1, Math.round(share * 4)));
}

// Share of the day's tasks that got done; 0 for a tracked day with nothing, null for untracked days.
function dayShare(data, iso, detail) {
  // A day counts as full once it unlocked, even when the rule lets you skip tasks.
  const needed = detail && (detail.required ?? detail.total);
  if (detail) return needed ? Math.min(1, detail.done / needed) : 0;
  return data.first && iso >= data.first && iso < data.today ? 0 : null;
}

function appendDay(year, month, day, data) {
  const iso = isoDay(year, month, day);
  const detail = data.details[iso];
  const share = dayShare(data, iso, detail);
  const dayJoker = data.days[iso] === "joker";
  const used = dayJoker || detail?.jokers.length > 0;
  const cell = document.createElement("button");
  cell.type = "button";
  cell.className = "day";
  cell.classList.toggle("tracked", share !== null);
  cell.classList.toggle("today", iso === data.today);
  const level = dayLevel(share);
  if (level !== null && iso !== data.today) cell.classList.add(`lv${level}`);
  cell.classList.toggle("joker", used && share < 1);
  cell.textContent = day;

  registerDay(cell, iso, year, month, day, describeDay(detail, share, dayJoker, used));
  $("calendar").append(cell);
}

// Everything below belongs to the day selection of the history calendar.
const dayCells = new Map();
let selectedDay = null;

// Unknown, joker and measured zero each get their own wording.
function describeDay(detail, share, dayJoker, used) {
  if (detail) {
    const counted = detail.done === 0 ? `Gemessene Null: 0 von ${detail.total} geschafft` : `${detail.done} von ${detail.total} geschafft`;
    const jokers = detail.jokers ?? [];
    return `${counted}${dayJoker ? " · Tages-Joker" : used ? ` · Joker: ${jokers.join(", ")}` : ""}`;
  }
  if (dayJoker) return "Tages-Joker";
  if (share === 0) return "Gemessene Null: nichts geschafft";
  return "Unbekannt: für diesen Tag gibt es keine Daten";
}

function longDate(entry) {
  return new Date(entry.year, entry.month, entry.day).toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

function registerDay(cell, iso, year, month, day, text) {
  const entry = { cell, year, month, day, text };
  dayCells.set(iso, entry);
  cell.dataset.iso = iso;
  cell.tabIndex = -1;
  cell.setAttribute("aria-pressed", "false");
  cell.setAttribute("aria-label", `${longDate(entry)}: ${text}`);
  cell.addEventListener("click", () => selectDay(iso, false));
}

// One cell is reachable with Tab; the arrow keys move between the days.
function syncDays() {
  const info = $("day-info");
  const chosen = dayCells.get(selectedDay);
  if (!chosen) selectedDay = null;
  const stop = chosen || dayCells.get(lastHistory?.today) || dayCells.values().next().value;
  for (const [iso, entry] of dayCells) {
    entry.cell.setAttribute("aria-pressed", iso === selectedDay ? "true" : "false");
    entry.cell.tabIndex = entry === stop ? 0 : -1;
  }
  info.textContent = chosen ? `${longDate(chosen)}: ${chosen.text}` : "Tag auswählen, um Details zu sehen.";
}

function selectDay(iso, focus) {
  if (!dayCells.has(iso)) return;
  selectedDay = iso;
  syncDays();
  if (focus) dayCells.get(iso).cell.focus();
}

$("calendar").addEventListener("keydown", (event) => {
  const iso = event.target?.dataset?.iso;
  const entry = iso && dayCells.get(iso);
  if (!entry) return;
  const steps = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
  let target = null;
  if (event.key in steps) target = isoDay(entry.year, entry.month, entry.day + steps[event.key]);
  else if (event.key === "Home") target = isoDay(entry.year, entry.month, 1);
  else if (event.key === "End") target = isoDay(entry.year, entry.month, new Date(entry.year, entry.month + 1, 0).getDate());
  else return;
  event.preventDefault();
  // Days outside the shown month do not exist as cells, so the move stops at the edge.
  selectDay(target, true);
}, false);

function renderCalendar(data) {
  const key = JSON.stringify([data, shownMonth]);
  if (key === lastCalendarKey) return;
  lastCalendarKey = key;

  const { year, month } = shownMonth;
  const [todayYear, todayMonth] = data.today.split("-").map(Number);
  $("month-label").textContent = `${MONTHS[month]} ${year}`;
  const inCurrent = year === todayYear && month === todayMonth - 1;
  $("month-next").disabled = inCurrent;
  $("month-today").disabled = inCurrent;

  $("calendar").replaceChildren();
  dayCells.clear();
  for (const weekday of WEEKDAYS) {
    const head = document.createElement("div");
    head.className = "weekday";
    head.textContent = weekday;
    $("calendar").append(head);
  }
  const leadingBlanks = (new Date(year, month, 1).getDay() + 6) % 7;
  for (let blank = 0; blank < leadingBlanks; blank++) $("calendar").append(document.createElement("div"));
  const length = new Date(year, month + 1, 0).getDate();
  for (let day = 1; day <= length; day++) appendDay(year, month, day, data);
  syncDays();
}

function renderHistory(history, today) {
  if (!shownMonth) {
    const [year, month] = today.split("-").map(Number);
    shownMonth = { year, month: month - 1 };
  }
  lastHistory = { ...history, today };
  $("history").hidden = false;
  $("streak").innerHTML = days(history.streak);
  $("best").innerHTML = days(history.best);
  const { done, joker, missed } = history.week;
  $("week-done").innerHTML = `${done}<small>/7</small>`;
  $("week").textContent = `Diese Woche ${done} geschafft · ${joker} Joker · ${missed} verpasst`;
  renderCalendar(lastHistory);
}

function moveMonth(step) {
  const moved = new Date(shownMonth.year, shownMonth.month + step, 1);
  shownMonth = { year: moved.getFullYear(), month: moved.getMonth() };
  selectedDay = null; // A new month starts without a selection.
  renderCalendar(lastHistory);
}

// Jumps to the month of the app's own "today" (respects its rollover), not the device clock.
function moveToToday() {
  if (!lastHistory) return;
  const [year, month] = lastHistory.today.split("-").map(Number);
  shownMonth = { year, month: month - 1 };
  selectedDay = null;
  renderCalendar(lastHistory);
}

$("month-today").addEventListener("click", moveToToday);

function renderDate(day) {
  $("date").textContent = (day ? PLOCK_TODO.parse(day) : new Date()).toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
}

async function render(status) {
  PLOCK_TODAY.prepare(status);
  const ids = Object.keys(status.checks);
  $("offline").hidden = true;
  $("progress").textContent = PLOCK_TODAY.lede(status);
  $("state").textContent = status.unlocked ? "Frei" : "Gesperrt";
  $("title").textContent = PLOCK_TODAY.title(status);
  document.body.classList.toggle("unlocked", status.unlocked);
  ids.forEach((id, index) => renderTask(id, status.checks[id], index));
  renderRing(status);
  PLOCK_TODAY.render(status);
  if (taskAnchor) {
    const target = $(taskAnchor);
    if (target && !target.closest("details")) target.scrollIntoView({ block: "center" });
    taskAnchor = null;
  }
  PLOCK.showStatus(status);
  renderHistory(status.history, status.day);
  renderDate(status.day);
  tickTimers();
  if (status.unlocked && !wasUnlocked && inExtension) {
    // Lift the block before offering the links.
    await chrome.runtime.sendMessage({ type: "sync" });
  }
  wasUnlocked = status.unlocked;
  $("links").hidden = !status.unlocked;
}

async function refresh(force = false) {
  try {
    const response = await fetch(`${API}/status${force ? "?refresh=1" : ""}`, { cache: "no-store" });
    await render(await response.json());
  } catch {
    $("offline").hidden = false;
    $("count-done").textContent = "–";
    $("count-total").textContent = "";
    $("progress").textContent = "Keine Verbindung zum Lock-Dienst.";
    $("state").textContent = "Gesperrt";
    $("title").textContent = "Dienst nicht erreichbar";
    document.body.classList.remove("unlocked");
    clearRing();
    PLOCK.showStatus(null);
    $("links").hidden = true;
    wasUnlocked = false;
  }
}

async function post(path, body = {}) {
  const response = await fetch(`${API}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error);
  return payload;
}

$("refresh").addEventListener("click", async () => {
  const button = $("refresh");
  button.classList.remove("spin");
  void button.offsetWidth; // Restart the turn on every click.
  button.classList.add("spin");
  await refresh(true);
  setTimeout(() => button.classList.remove("spin"), 500);
});
$("month-prev").addEventListener("click", () => moveMonth(-1));

$("month-next").addEventListener("click", () => moveMonth(1));

PLOCK_TODAY.wire(post, refresh);
renderDate();
setInterval(tickTimers, 1000);
setInterval(refresh, POLL_MS);
refresh();
