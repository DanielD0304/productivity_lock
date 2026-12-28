// Where the service is (PC, phone or the extension's own copy) comes from shell.js.
const API = PLOCK.api;
const POLL_MS = 3000;
const MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
const SVG_NS = "http://www.w3.org/2000/svg";
const $ = (id) => document.getElementById(id);
const inExtension = Boolean(globalThis.chrome?.runtime?.id);

// Each task gets a colour and glyph; the colours are theme tokens, so light and dark each get their own shade.
// Unknown tasks fall back by kind, then by position.
const TASK_STYLE = {
  anki: { tint: "var(--t-indigo)", icon: "cards" },
  leetcode: { tint: "var(--t-amber)", icon: "code" },
  reading: { tint: "var(--t-green)", icon: "book" },
  lernchat: { tint: "var(--t-violet)", icon: "chat" },
  sprachchat: { tint: "var(--t-rose)", icon: "globe" },
  wochenreview: { tint: "var(--t-blue)", icon: "check" },
  projekt: { tint: "var(--t-graphite)", icon: "branch" },
  paper: { tint: "var(--t-sand)", icon: "book" },
};
const KIND_ICON = { todo: "flag", remote: "branch", timer: "clock", check: "check", chat: "chat", anki: "cards", browser_time: "book" };
const FALLBACK_TINTS = ["var(--t-blue)", "var(--t-sand)", "var(--t-green)", "var(--t-amber)", "var(--t-violet)", "var(--t-graphite)"];
const ICONS = {
  cards: '<rect x="4" y="7" width="12" height="13" rx="2.5"/><path d="M8 4h9.5A2.5 2.5 0 0 1 20 6.5V16"/>',
  code: '<path d="M8.5 7.5L4 12l4.5 4.5M15.5 7.5L20 12l-4.5 4.5M13.5 5l-3 14"/>',
  book: '<path d="M12 6.5C10 5 7 4.5 4 5v13c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.5V5c-3-.5-6 0-8 1.5zM12 6.5v13"/>',
  chat: '<path d="M20 11.5c0 4-3.6 7-8 7-1.2 0-2.3-.2-3.3-.6L4.5 19.5l1.3-3.4C4.7 14.8 4 13.2 4 11.5c0-4 3.6-7 8-7s8 3 8 7z"/>',
  globe: '<circle cx="12" cy="12" r="8"/><path d="M4 12h16M12 4c2.2 2.3 3.2 5 3.2 8s-1 5.7-3.2 8c-2.2-2.3-3.2-5-3.2-8s1-5.7 3.2-8z"/>',
  branch: '<circle cx="7" cy="6" r="2"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="8" r="2"/><path d="M7 8v8M17 10c0 3-3 4-10 6"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  flag: '<path d="M6.5 20V4.5M6.5 5.5h10.5l-2.3 3.75L17 13H6.5"/>',
};

// The button that answers a doubt of the service about a note (rules.ConfirmNeeded).
const CONFIRM_TEXT = {
  step: "Ja, stimmt", typo: "Ja, korrigieren", subject: "Ja, neues Buch", dispute: "Trotzdem abschließen",
};
const AWAY_TITLE = { krank: "Gute Besserung.", reise: "Gute Reise." };
const AWAY_NAME = { krank: "Krank", reise: "Auf Reise" };

const timerEnds = new Map();
let shownOpen = null; // What the extension was last told to open.
let confirmedOpen = null; // What it answered; null outside the extension.
let sendingAway = false; // A second click must not end or enter the same again.
let away = null;
let jokerDelay = 0;
let editing = null; // The away form: null, "new", "current" or "planned".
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
  if (kind === "todo") return { tint: "var(--t-graphite)", icon: KIND_ICON.todo };
  return { tint: FALLBACK_TINTS[index % FALLBACK_TINTS.length], icon: KIND_ICON[kind] || "check" };
}

function createRow(id, check, index) {
  const row = $("task-template").content.firstElementChild.cloneNode(true);
  row.id = `task-${id}`;
  const { tint, icon } = styleFor(id, check.kind, index);
  row.style.setProperty("--tint", tint);
  row.dataset.tint = tint;
  row.querySelector(".icon").innerHTML = `<svg viewBox="0 0 24 24">${ICONS[icon]}</svg>`;

  const noteId = `note-${id}`;
  row.querySelector(".note").id = noteId;
  row.querySelector(".note-label").htmlFor = noteId;
  row.querySelector(".action").addEventListener("click", async () => {
    const error = row.querySelector(".action-error");
    error.hidden = true;
    try {
      await post(row.querySelector(".action").dataset.path);
      await refresh();
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    }
  });
  wireNote(row, id);
  row.querySelector(".joker-back").addEventListener("click", async () => {
    const error = row.querySelector(".action-error");
    error.hidden = true;
    try {
      await post(`/tasks/${id}/joker-cancel`);
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    }
    await refresh();
  });
  // Done without the timer: straight to the note. The timer, if one runs, goes on until the note is sent.
  const setSkipOpen = (open) => {
    row.dataset.skipOpen = open ? "1" : "";
    renderSkip(row);
    row.querySelector(open ? ".number-field:not([hidden]) .number, .note:not([hidden])" : ".skip").focus();
  };
  row.querySelector(".skip").addEventListener("click", () => setSkipOpen(true));
  row.querySelector(".note-cancel").addEventListener("click", () => {
    row.querySelector(".note-error").hidden = true;
    setSkipOpen(false);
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
  return row;
}

// The note with its book and page. A doubt of the service becomes a question; its answer is a button of its own, so
// pressing "Abschließen" twice confirms nothing.
function wireNote(row, id) {
  const form = row.querySelector(".note-form");
  const [error, question, send, confirm, change] =
    ["error", "question", "send", "confirm", "change"].map((name) => form.querySelector(`.note-${name}`));
  let confirmed = [];

  function ask(text = "", reason = null) {
    question.hidden = confirm.hidden = change.hidden = !reason;
    send.hidden = Boolean(reason);
    question.textContent = text;
    confirm.dataset.reason = reason || "";
    confirm.textContent = CONFIRM_TEXT[reason] || "Ja, stimmt";
  }

  async function submit() {
    if (form.dataset.busy) return;
    form.dataset.busy = "1";
    error.hidden = true;
    ask();
    send.disabled = true;
    if (row.dataset.checksNote) send.textContent = "Claude liest die Notiz …";
    try {
      await post(`/tasks/${id}/finish`, {
        note: form.querySelector(".note").value,
        number: form.querySelector(".number").value.trim(),
        subject: form.querySelector(".subject").value,
        confirmed,
      });
      await refresh();
    } catch (failure) {
      if (failure.confirm) {
        ask(failure.message, failure.confirm);
        confirm.focus();
      } else {
        error.textContent = failure.message;
        error.hidden = false;
      }
    } finally {
      delete form.dataset.busy;
      send.disabled = false;
      send.textContent = "Abschließen";
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!send.hidden) submit();
  });
  form.addEventListener("input", () => {
    confirmed = []; // An answer holds only for what it was given to.
    ask();
  });
  form.querySelector(".subject").addEventListener("input", () => renderNumberLabel(row));
  confirm.addEventListener("click", () => {
    confirmed.push(confirm.dataset.reason);
    submit();
  });
  change.addEventListener("click", () => {
    confirmed = [];
    ask();
    form.querySelector(row.dataset.per ? ".subject" : ".number").focus();
  });
}

const plainName = (name) => (name || "").toLowerCase().match(/[\p{L}\p{N}_]+/gu)?.join(" ") || "";

// "Seite (zuletzt 64)", for the book that is typed in.
function renderNumberLabel(row) {
  const { label = "", last = "[]", per = "" } = row.dataset;
  const typed = plainName(row.querySelector(".subject").value);
  const known = JSON.parse(last).find((entry) => !per || plainName(entry.name) === typed);
  row.querySelector(".number-label").textContent = known ? `${label} (zuletzt ${known.number})` : label;
}

function renderNoteForm(row, check) {
  row.dataset.checksNote = check.checks_note ? "1" : "";
  // Before the update the service sends neither: then the note is all there is.
  const needsNote = check.note_required !== false;
  row.querySelector(".note").hidden = row.querySelector(".note-label").hidden = !needsNote;
  row.querySelector(".note-label").textContent = check.prompt || "";
  const { progress } = check;
  row.querySelector(".note-where").hidden = !progress;
  if (!progress) return;
  Object.assign(row.dataset, { label: progress.label, per: progress.per || "", last: JSON.stringify(progress.last) });
  row.querySelector(".subject-field").hidden = !progress.per;
  row.querySelector(".subject-label").textContent = progress.per || "";
  const subject = row.querySelector(".subject");
  if (progress.per && !row.dataset.prefilled) {
    row.dataset.prefilled = "1";
    subject.value = progress.last[0]?.name || "";
  }
  renderNumberLabel(row);
}

// The way past the timer, for a task that allows it (skip_timer).
function renderSkip(row) {
  const { state, canSkip } = row.dataset;
  const open = canSkip === "1" && row.dataset.skipOpen === "1" && state !== "note";
  row.querySelector(".skip").hidden = canSkip !== "1" || open || state === "note";
  row.querySelector(".note-cancel").hidden = !open;
  row.querySelector(".note-form").hidden = state !== "note" && !open;
  row.querySelector(".start").hidden = state !== "idle" || open;
}

function renderTask(id, check, index) {
  let row = $(`task-${id}`);
  if (!row) {
    row = createRow(id, check, index);
    $(check.optional ? "tasks-free" : "tasks").append(row);
  }
  row.classList.toggle("done", check.done);
  row.classList.toggle("optional", !check.done && Boolean(check.optional));
  row.querySelector(".task-title").textContent = check.title;
  const detail = row.querySelector(".detail");
  detail.textContent = check.detail;
  detail.hidden = check.state === "note"; // The form label already asks the same question.

  const error = row.querySelector(".check-error");
  error.hidden = !check.error;
  error.textContent = check.error || "";

  const hint = row.querySelector(".hint-text");
  // A task that is only free today keeps its idea and link, so it can still be done early in the week.
  const finished = check.done && !check.optional;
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

  const { left, per_week: perWeek, pending_minutes: pending = 0, delay_minutes: delay = 0 } = check.joker;
  const canJoker = !check.done && !check.optional && left > 0 && !pending;
  const jokerOpen = canJoker && row.dataset.jokerOpen === "1";
  row.classList.toggle("excused", check.joker_used);
  row.querySelector(".joker-open").hidden = !canJoker || jokerOpen;
  row.querySelector(".joker-form").hidden = !jokerOpen;
  row.querySelector(".joker-back").hidden = !pending;
  row.querySelector(".joker-info").textContent =
    `Noch ${left} von ${perWeek} diese Woche.${delay ? ` Er wirkt nach ${delay} Minuten, bis dahin kannst du ihn zurücknehmen.` : ""}`;

  Object.assign(row.dataset, { state: check.state || "", canSkip: check.can_skip && !check.done ? "1" : "" });
  renderSkip(row);
  renderNoteForm(row, check);
  row.querySelector(".pause").hidden = check.state !== "running";
  row.querySelector(".resume").hidden = check.state !== "paused";
  row.classList.toggle("paused", check.state === "paused");
  const timer = row.querySelector(".timer");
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

// One ring segment per task, in the task's colour, like the activity rings.
function renderRing(ids, checks) {
  const ring = $("ring");
  const key = ids.join("|");
  if (key !== ringKey) {
    ringKey = key;
    ring.replaceChildren();
    const radius = 90;
    const circumference = 2 * Math.PI * radius;
    const gap = ids.length > 1 ? 20 : 0; // Covers the round caps plus a visible gap.
    const length = Math.max(1, circumference / ids.length - gap);
    ids.forEach((id, index) => {
      const tint = $(`task-${id}`).dataset.tint;
      const rotate = -90 + (360 * index) / ids.length + (gap / 2 / circumference) * 360;
      const group = svg("g", { transform: `rotate(${rotate} 100 100)`, style: `--seg: ${tint}` });
      group.append(
        svg("circle", { class: "seg-track", cx: 100, cy: 100, r: radius, "stroke-dasharray": `${length} ${circumference}` }),
        svg("circle", { class: "seg-fill", id: `seg-${id}`, cx: 100, cy: 100, r: radius,
                        "stroke-dasharray": `${length} ${circumference}`, "stroke-dashoffset": length,
                        "data-length": length }),
      );
      ring.append(group);
    });
  }
  for (const id of ids) {
    const seg = $(`seg-${id}`);
    seg.setAttribute("stroke-dashoffset", checks[id].done ? 0 : seg.dataset.length);
    seg.classList.toggle("empty", !checks[id].done); // An empty dash would still draw its round caps.
  }
}

function clearRing() {
  for (const seg of document.querySelectorAll(".seg-fill")) {
    seg.setAttribute("stroke-dashoffset", seg.dataset.length);
    seg.classList.add("empty");
  }
}

function title(allDone, status = {}) {
  if (status.night?.active) return `Nachtruhe bis ${status.night.until}.`;
  if (allDone) return "Geschafft. Viel Spaß!";
  const gone = status.away?.current;
  return gone?.active ? AWAY_TITLE[gone.kind] : "Erst lernen, dann der Rest.";
}

const tasksText = (count) => (count === 1 ? "eine Aufgabe" : `${count} Aufgaben`);

// The sentence under the title: what is left, and what opens when.
function lede(open, status = {}) {
  const night = status.night;
  if (night?.active) return open ? `Noch ${tasksText(open)} offen, sie zählen weiter.` : "Alles erledigt für heute.";
  if (open === 0) {
    const tonight = night && !night.skip.includes(status.day);
    return `Alles erledigt für heute.${tonight ? ` Offen bis ${night.from}.` : ""}`;
  }
  const gone = status.away?.current;
  if (gone?.active) {
    const what = gone.open ? "Spiele" : "Seiten und Spiele"; // The sites need the tasks again once the free days are used up.
    return `Heute ist nichts Pflicht. ${what} öffnen sich nach ${open === 1 ? "einer Aufgabe" : `${open} Aufgaben`}.`;
  }
  const early = (status.stages || []).filter((stage) => !stage.open && stage.missing.length && stage.missing.length < open);
  const sooner = early.map((stage) => ` ${stage.name} schon nach ${joinNames(stage.missing)}.`).join("");
  return `Noch ${tasksText(open)}, dann ist alles offen.${sooner}`;
}

function joinNames(names) {
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} und ${names.at(-1)}`;
}

function stateText(status, open) {
  if (status.unlocked) return "Frei";
  if (status.night?.active) return "Nachtruhe";
  if (open.rest) return "Spiele gesperrt";
  const early = (status.stages || []).filter((stage) => stage.open).map((stage) => stage.name);
  return open.sites.length && early.length ? `${joinNames(early)} frei` : "Gesperrt";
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
  if (detail) return detail.total ? detail.done / detail.total : 0;
  return data.first && iso >= data.first && iso < data.today ? 0 : null;
}

function appendDay(year, month, day, data) {
  const iso = isoDay(year, month, day);
  const detail = data.details[iso];
  const share = dayShare(data, iso, detail);
  const used = detail?.jokers.length > 0;
  const gone = detail?.away; // Ill or travelling: free, whatever was done.
  const cell = document.createElement("div");
  cell.className = "day";
  cell.classList.toggle("tracked", share !== null);
  cell.classList.toggle("today", iso === data.today);
  const level = dayLevel(share);
  if (level !== null && iso !== data.today && !gone) cell.classList.add(`lv${level}`);
  cell.classList.toggle("joker", used && share < 1);
  cell.classList.toggle("away", Boolean(gone) && iso !== data.today);
  cell.textContent = day;

  if (gone) cell.title = AWAY_NAME[gone];
  else if (detail) cell.title = `${detail.done} von ${detail.total}${used ? ` · Joker: ${detail.jokers.join(", ")}` : ""}`;
  else if (share === 0) cell.title = "Nichts geschafft";
  $("calendar").append(cell);
}

function renderCalendar(data) {
  const key = JSON.stringify([data, shownMonth]);
  if (key === lastCalendarKey) return;
  lastCalendarKey = key;

  const { year, month } = shownMonth;
  const [todayYear, todayMonth] = data.today.split("-").map(Number);
  $("month-label").textContent = `${MONTHS[month]} ${year}`;
  $("month-next").disabled = year === todayYear && month === todayMonth - 1;

  $("calendar").replaceChildren();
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
}

function renderHistory(history, today, joker) {
  if (!shownMonth) {
    const [year, month] = today.split("-").map(Number);
    shownMonth = { year, month: month - 1 };
  }
  lastHistory = { ...history, today };
  $("history").hidden = false;
  $("streak").innerHTML = days(history.streak);
  $("best").innerHTML = days(history.best);
  const { done, missed, away: gone = 0 } = history.week;
  $("week-done").innerHTML = `${done}<small>/7</small>`;
  const week = [`${done} geschafft`, ...(gone ? [`${gone} krank oder weg`] : []), `${missed} verpasst`].join(" · ");
  $("week").textContent = `Diese Woche ${week}${joker ? `\nNoch ${joker.left} von ${joker.per_week} Jokern` : ""}`;
  renderCalendar(lastHistory);
}

function moveMonth(step) {
  const moved = new Date(shownMonth.year, shownMonth.month + step, 1);
  shownMonth = { year: moved.getFullYear(), month: moved.getMonth() };
  renderCalendar(lastHistory);
}

function renderDate() {
  $("date").textContent = new Date().toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
}

// Days ill or travelling

function shortDate(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return `${WEEKDAYS[(new Date(year, month - 1, day).getDay() + 6) % 7]}, ${day}. ${month}.`;
}

function addDays(iso, count) {
  const [year, month, day] = iso.split("-").map(Number);
  const moved = new Date(year, month - 1, day + count);
  return isoDay(moved.getFullYear(), moved.getMonth(), moved.getDate());
}

function awayButton(text, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn btn-quiet";
  button.textContent = text;
  button.addEventListener("click", action);
  return button;
}

function awayRow(which, period, text, detail, endText) {
  const row = document.createElement("li");
  const words = document.createElement("div");
  const head = document.createElement("strong");
  const line = document.createElement("span");
  head.textContent = text;
  line.textContent = detail;
  words.append(head, line);
  const actions = document.createElement("div");
  actions.className = "actions";
  actions.append(awayButton("Ändern", () => openAwayForm(which)),
                 awayButton(endText, () => sendAway("/away/end", { planned: which === "planned" })));
  row.append(words, actions);
  return row;
}

function currentDetail(period, today) {
  if (!period.active) return `Wirkt in ${period.pending_minutes} Minuten`;
  if (!period.open) return "Aufgaben frei, Seiten erst nach den Aufgaben";
  return period.open_until < period.until ? `Seiten offen bis ${shortDate(period.open_until)}` : "Aufgaben frei, Seiten offen";
}

function renderAway(next, today) {
  // Missing before the update, null when the mode is switched off.
  $("away").hidden = !next;
  const key = JSON.stringify(next);
  if (!next || key === $("away").dataset.key) return;
  $("away").dataset.key = key;
  away = { ...next, today };
  const { current, planned } = next;
  $("away-list").replaceChildren();
  if (current) {
    $("away-list").append(awayRow("current", current, `${AWAY_NAME[current.kind]} bis ${shortDate(current.until)}`,
                                  currentDetail(current), current.active ? "Wieder da" : "Zurücknehmen"));
  }
  if (planned) {
    $("away-list").append(awayRow("planned", planned, `Reise ab ${shortDate(planned.from)}`,
                                  `Bis ${shortDate(planned.until)}`, "Streichen"));
  }
  showAwayForm(editing);
}

function showAwayForm(which) {
  editing = which;
  $("away-form").hidden = !which;
  $("away-open").hidden = Boolean(which) || Boolean(away.current && away.planned);
  $("away-open").textContent = away.current ? "Reise planen" : "Krank oder auf Reise?";
}

function openAwayForm(which) {
  const period = which === "new" ? null : away[which];
  const kind = period?.kind || (away.current ? "reise" : "krank");
  for (const radio of document.getElementsByName("away-kind")) radio.checked = radio.value === kind;
  // Beside a running period only a trip can be planned, and a planned one stays a trip.
  $("away-kinds").hidden = which === "planned" || (which === "new" && Boolean(away.current));
  $("away-from").value = $("away-until").value = "";
  showAwayForm(which);
  $("away-error").hidden = true;
  fillAwayForm(period);
  $("away-until").focus();
}

const awayKind = () => document.querySelector('[name="away-kind"]:checked').value;

// The earliest and latest day each field allows; the service checks the same again.
function fillAwayForm(period = null) {
  const { today, back_to: backTo, limits, current, used_up: usedUp } = away;
  const ill = awayKind() === "krank";
  const from = $("away-from");
  const until = $("away-until");
  const planning = editing === "new" && Boolean(current);
  from.min = ill ? backTo : planning ? addDays(current.until, 1) : editing === "planned" ? addDays(today, 1) : today;
  from.max = ill ? today : "";
  // Nothing to choose for a running period, or when ill with no day to go back to.
  $("away-from-field").hidden = editing === "current" || (ill && backTo === today);
  $("away-from-label").textContent = ill ? "Krank seit" : "Von";
  if (period) from.value = period.from;
  if (!from.value || from.value < from.min || (from.max && from.value > from.max)) from.value = ill ? today : from.min;
  const first = from.value > today ? from.value : today;
  until.min = first;
  until.max = addDays(first, limits[awayKind()].max_days - 1);
  if (period) until.value = period.until;
  if (!until.value || until.value < until.min || until.value > until.max) until.value = until.min;
  const wait = first > today ? "" : jokerDelay && !(editing === "current" && current.active) ? ` nach ${jokerDelay} Minuten` : "";
  const { max_days: longest, open_days: openDays } = limits[awayKind()];
  const pages = usedUp.includes(awayKind()) && first === today
    ? `Seiten und Spiele öffnen sich erst nach den Aufgaben, denn in 30 Tagen warst du schon ${openDays} Tage ${ill ? "krank" : "weg"}.`
    : `Die Seiten öffnen sich${wait}, Spiele erst nach den Aufgaben.`;
  $("away-info").textContent = `Die Aufgaben sind dann frei und deine Serie bleibt stehen. ${pages} Höchstens ${longest} Tage auf einmal.`;
}

async function sendAway(path, body) {
  if (sendingAway) return;
  sendingAway = true;
  const error = $("away-error");
  error.hidden = true;
  try {
    await post(path, body);
    showAwayForm(null);
    await refresh();
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    sendingAway = false;
  }
}

// What may be offered as open. Inside the extension only what it has confirmed: until it has lifted the block, a link
// would lead straight back here. An extension from before the update answers with a plain true or false.
async function openNow(status) {
  const open = status.open || { rest: status.unlocked, sites: [] };
  const key = JSON.stringify([open.rest, open.sites]);
  if (!inExtension) return { ...open, blocked: false };
  if (key !== shownOpen) {
    shownOpen = key;
    let reply = false;
    try {
      if (open.rest || open.sites.length || confirmedOpen) reply = await chrome.runtime.sendMessage({ type: "sync" });
    } catch {
      reply = { rest: false, sites: [] };
    }
    confirmedOpen = typeof reply === "object" ? reply : { rest: reply === true, sites: [], old: true };
    // It could not reach the service just then: ask again with the next poll.
    const all = confirmedOpen.rest || (!open.rest && open.sites.every((site) => confirmedOpen.sites.includes(site)));
    if (!all && !confirmedOpen.old) shownOpen = null;
  }
  if (!confirmedOpen) return { rest: false, sites: [], blocked: false }; // An earlier poll is still waiting for it.
  const rest = open.rest && confirmedOpen.rest;
  const sites = open.sites.filter((site) => confirmedOpen.rest || confirmedOpen.sites.includes(site));
  return { rest, sites, blocked: Boolean(confirmedOpen.old) && (open.rest || open.sites.length > 0) && !rest && !sites.length };
}

function renderLinks(open, status) {
  const links = [...$("site-links").children];
  for (const link of links) link.hidden = !open.rest && !open.sites.includes(link.dataset.site);
  const some = links.some((link) => !link.hidden);
  $("links").hidden = !some && !open.blocked;
  $("site-links").hidden = !some;
  const names = joinNames(links.filter((link) => !link.hidden).map((link) => link.textContent));
  $("links-text").textContent = open.blocked ? "Lade die Browser-Erweiterung einmal neu, damit die Seiten aufgehen."
    : open.rest ? "Die Seiten sind offen." : `${names} ist schon offen.`;
}

// Moves only the rows that are not in their place yet: moving one takes the focus from what is typed in it.
function placeRows(list, rows) {
  rows.forEach((row, index) => {
    if (list.children[index] !== row) list.insertBefore(row, list.children[index] || null);
  });
}

const rowsOf = (ids) => ids.map((id) => $(`task-${id}`));
const span = (block) => (block.end ? `${block.start}–${block.end}` : block.start);

// "Jetzt, bis 9:15". The times are advice, so a missed one says where it went instead of scolding.
function slotText(block, now) {
  if (["done", "joker", "past"].includes(block.state)) return block.kind === "task" ? "" : span(block);
  if (now) return block.end ? `Jetzt, bis ${block.end}` : "Jetzt";
  return block.state === "late" ? `Nachholen, ${span(block)}` : span(block);
}

function setSlotTime(row, text, now) {
  const time = row.querySelector(".slot-time");
  time.textContent = text;
  time.hidden = !text;
  row.classList.toggle("now", now);
}

// An appointment or a break between the tasks. Rows are kept, so a focused button survives the next poll.
function slotRow(block, plan, now) {
  const key = `slot-${block.kind}-${block.id || block.title}`;
  let row = $(key);
  if (!row) {
    row = $("slot-template").content.firstElementChild.cloneNode(true);
    row.id = key;
    row.querySelector(".slot-skip").addEventListener("click", async () => {
      $("slot-error").hidden = true;
      try {
        await post(`/termine/${block.id}/skip`, { day: plan.day });
        await refresh();
      } catch (failure) {
        $("slot-error").textContent = failure.message;
        $("slot-error").hidden = false;
      }
    });
  }
  row.classList.toggle("pause", block.kind === "pause");
  row.classList.toggle("past", block.state === "past");
  row.style.setProperty("--kind", `var(--kind-${block.termin_kind}, var(--ink-3))`);
  row.querySelector(".slot-title").textContent = block.title;
  const skip = row.querySelector(".slot-skip");
  skip.hidden = !block.weekly || block.state === "past" || now;
  skip.setAttribute("aria-label", `${block.title} fällt heute aus`);
  setSlotTime(row, slotText(block, now), now);
  return row;
}

// Today in the order of the day plan, appointments in between. Without a plan (older service) the tasks stay as they come.
function planRows(plan, counted) {
  const rows = [];
  const open = new Set(counted);
  for (const id of counted) setSlotTime($(`task-${id}`), "", false);
  (plan?.blocks || []).forEach((block, index) => {
    const now = index === plan.now;
    if (block.kind !== "task") rows.push(slotRow(block, plan, now));
    for (const id of block.ids || []) {
      if (!open.delete(id)) continue;
      setSlotTime($(`task-${id}`), slotText(block, now), now);
      rows.push($(`task-${id}`));
    }
  });
  for (const id of (plan?.too_late || []).flatMap((block) => block.ids)) {
    if (open.has(id)) setSlotTime($(`task-${id}`), `Reicht bis ${plan.ends} Uhr nicht mehr`, false);
  }
  return [...rows, ...rowsOf([...open])];
}

// One line that answers "what now?": the current block, the next one, and until when the day is planned.
function nowText(plan) {
  if (!plan) return "";
  const now = plan.blocks[plan.now];
  const next = plan.blocks[plan.next];
  const late = plan.blocks.filter((block) => block.state === "late" && block !== now).map((block) => block.title);
  const parts = [];
  if (now) parts.push(`Jetzt ${now.title}${now.end ? ` bis ${now.end}` : ""}.`);
  if (next && next.state !== "late") parts.push(`${now ? "Danach" : "Als Nächstes"} um ${next.start}: ${next.title}.`);
  if (late.length) parts.push(now?.state === "late" ? `Danach noch ${joinNames(late)}.` : `Abends nachholen: ${joinNames(late)}.`);
  else if (plan.done_by && plan.blocks.filter((block) => ["planned", "late"].includes(block.state) && block.kind === "task").length > 1) {
    parts.push(`Fertig gegen ${plan.done_by}.`);
  }
  if (plan.too_late.length) parts.push(`Bis ${plan.ends} Uhr reicht es nicht mehr für ${joinNames(plan.too_late.map((block) => block.title))}.`);
  return parts.join(" ");
}

function renderToday(plan, counted) {
  const list = $("tasks");
  const line = nowText(plan);
  if ($("now-line").textContent !== line) $("now-line").textContent = line;
  $("now-line").hidden = !line;
  $("today-add").hidden = !plan;
  const rows = planRows(plan, counted);
  for (const row of list.querySelectorAll(".slot")) {
    if (!rows.includes(row)) row.remove();
  }
  // Someone is writing a note: the order can wait until they are done.
  const typing = document.activeElement?.closest?.("#tasks") && document.activeElement.matches("input, textarea");
  if (!typing || rows.some((row) => row.parentElement !== list)) placeRows(list, rows);
}

async function render(status) {
  const ids = Object.keys(status.checks);
  // Optional tasks (free today) count only once they are done: never ticked by themselves, never blocking. Those free
  // for a day away stay in the ring, because the games wait for them.
  const counted = ids.filter((id) => status.checks[id].done || !status.checks[id].optional || status.checks[id].waived);
  const checks = counted.map((id) => status.checks[id]);
  const finished = checks.filter((check) => check.done).length;
  const allDone = finished === checks.length;
  $("offline").hidden = true;
  $("count-done").textContent = finished;
  $("count-total").textContent = `von ${checks.length}`;
  $("progress").textContent = lede(checks.length - finished, status);
  $("title").textContent = title(allDone, status);
  jokerDelay = status.joker?.delay_minutes || 0;
  // A task can leave the list during the day (the Wochenreview once done this week).
  for (const row of document.querySelectorAll(".tasks > .task")) {
    if (!(row.id.slice("task-".length) in status.checks)) row.remove();
  }
  ids.forEach((id, index) => renderTask(id, status.checks[id], index));
  // What is free today moves below, so the first list is exactly what the day asks for.
  const free = ids.filter((id) => !counted.includes(id));
  for (const id of free) setSlotTime($(`task-${id}`), "", false);
  renderToday(status.plan?.today, counted);
  placeRows($("tasks-free"), rowsOf(free));
  $("free-title").hidden = $("tasks-free").hidden = free.length === 0;
  renderRing(counted, status.checks);
  renderHistory(status.history, status.day, status.joker);
  renderAway(status.away, status.day);
  PLOCK_SIDE.render(status.side, status.weeks, status.day, status.plan?.tomorrow);
  renderDate();
  tickTimers();
  const open = await openNow(status);
  $("state").textContent = stateText(status, open);
  document.body.classList.toggle("unlocked", status.unlocked || open.rest || open.sites.length > 0);
  renderLinks(open, status);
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
    $("title").textContent = title(false);
    document.body.classList.remove("unlocked");
    clearRing();
    $("links").hidden = true;
    shownOpen = null;
  }
}

async function post(path, body = {}) {
  const response = await fetch(`${API}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = await response.json();
  if (!response.ok) throw Object.assign(new Error(payload.error), { confirm: payload.confirm });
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
PLOCK_SIDE.wire(post, refresh);
$("today-add").addEventListener("click", () => PLOCK_SIDE.addTermin());

$("month-next").addEventListener("click", () => moveMonth(1));
$("away-open").addEventListener("click", () => openAwayForm("new"));
$("away-cancel").addEventListener("click", () => {
  showAwayForm(null);
  $("away-error").hidden = true;
  $("away-open").focus();
});
$("away-kinds").addEventListener("change", () => fillAwayForm());
// While a day is being typed, the field already reports the first digit as a date: only a possible one counts, the rest
// is put right when the field is left.
$("away-from").addEventListener("change", ({ target }) => {
  if (target.value >= target.min && (!target.max || target.value <= target.max)) fillAwayForm();
});
$("away-from").addEventListener("blur", () => fillAwayForm());
$("away-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const from = $("away-from-field").hidden ? null : $("away-from").value;
  sendAway("/away", { kind: awayKind(), from, until: $("away-until").value });
});

renderDate();
setInterval(tickTimers, 1000);
setInterval(refresh, POLL_MS);
refresh();
