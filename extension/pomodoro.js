// The Pomodoro page. The clock itself runs in the service; this page draws it, rings and shows the statistics.
const T = PLOCK_TODO;
const $ = (id) => document.getElementById(id);
const page = document.querySelector(".pomo-page");
const PHASES = { focus: "Fokus", short: "Kurze Pause", long: "Lange Pause" };
const POLL_MS = 5000;
// Colours of the subjects in the statistics, by the slot the service gives each subject for good.
const CATEGORY_TINT = { todo: "var(--t-green)", none: "var(--ink-3)" };
const tintOf = (category) => CATEGORY_TINT[category.id] || PLOCK.SUBJECT_TINTS[category.slot % PLOCK.SUBJECT_TINTS.length];
const MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const CHECK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 12.5l3 3 6-6.5"/></svg>';
const CROSS = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 7.5l9 9M16.5 7.5l-9 9"/></svg>';

let data = null;
let endsAt = 0; // Local time at which the running phase is over.
let rendered = null; // What the list was last drawn from.
let asking = false;
let version = 0; // A poll that started before the last click must not overwrite its answer.
// SPAN-MEMORY-START
const SPAN_KEY = "plock.statsSpan";
const SPANS = ["week", "month", "year"];

/** The remembered statistics mode; anything invalid or unreadable gives "week". Only the mode is ever stored. */
function readSpan(getStore) {
  try {
    const value = getStore().getItem(SPAN_KEY);
    return SPANS.includes(value) ? value : "week";
  } catch (error) {
    return "week";
  }
}

function saveSpan(getStore, value) {
  if (!SPANS.includes(value)) return false;
  try {
    getStore().setItem(SPAN_KEY, value);
    return true;
  } catch (error) {
    return false; // Storage denied or full: the choice just is not kept.
  }
}
// SPAN-MEMORY-END

let span = readSpan(() => window.localStorage); // Opens on the current period of the remembered mode.
let anchor = null;
let statsKey = null;

async function call(path, body) {
  const response = await fetch(`${PLOCK.api}${path}`, body === undefined ? { cache: "no-store" } : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error);
  return payload;
}

const pomodoros = (count) => `${count} ${count === 1 ? "Pomodoro" : "Pomodoros"}`;
const clockTime = (date) => date.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });

const duration = PLOCK.duration;

function clockText(seconds) {
  const whole = Math.max(0, Math.ceil(seconds - 0.05));
  return `${String(Math.floor(whole / 60)).padStart(2, "0")}:${String(whole % 60).padStart(2, "0")}`;
}

const remaining = () => (data.running ? Math.max(0, (endsAt - Date.now()) / 1000) : data.remaining_seconds);

// Sound: planned ahead on the audio clock, because browsers slow the timers of a page in the background.
const sound = (() => {
  // Each tone is [frequency, start, length, level].
  const TONES = {
    glocke: [[880, 0, 1.8, 1], [1760, 0, 1.1, 0.45], [2637, 0, 0.6, 0.2], [880, 0.9, 1.8, 1], [1760, 0.9, 1.1, 0.45]],
    klang: [[523.25, 0, 0.9, 0.9], [659.25, 0.18, 0.9, 0.9], [783.99, 0.36, 1.4, 0.9]],
    digital: [0, 0.18, 0.36, 0.9, 1.08, 1.26].map((at) => [1320, at, 0.1, 0.7]),
  };
  let context = null;
  let planned = [];
  let plannedFor = null;
  let plannedKey = null;

  function unlock() {
    if (!context && window.AudioContext) context = new AudioContext();
    if (context?.state === "suspended") context.resume();
  }

  function play(name, volume, delay) {
    if (!context || !TONES[name] || !volume) return [];
    return TONES[name].map(([frequency, at, length, level]) => {
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      const start = context.currentTime + delay + at;
      oscillator.frequency.value = frequency;
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.linearRampToValueAtTime(level * (volume / 100) * 0.4, start + 0.01);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + length);
      oscillator.connect(gain).connect(context.destination);
      oscillator.start(start);
      oscillator.stop(start + length + 0.05);
      return oscillator;
    });
  }

  // A ring that has begun (or is about to) plays to its end; only one still ahead is called off.
  function cancel() {
    if (plannedFor !== null && plannedFor > context.currentTime + 1) {
      for (const oscillator of planned) oscillator.stop();
    }
    planned = [];
    plannedFor = null;
  }

  /** Keeps exactly one ring planned for the end of the running phase. */
  function plan() {
    if (context?.state !== "running") return;
    if (!data.running) {
      cancel();
      return;
    }
    const left = remaining();
    const at = context.currentTime + left;
    const key = `${data.settings.sound} ${data.settings.volume}`;
    if (left < 0.2 || (plannedFor !== null && Math.abs(plannedFor - at) < 1 && plannedKey === key)) return;
    cancel();
    plannedFor = at;
    plannedKey = key;
    planned = play(data.settings.sound, data.settings.volume, left);
  }

  function preview(name, volume) {
    unlock();
    play(name, volume, 0.05);
  }
  return { unlock, plan, preview };
})();

// The dial: one segment per round while focusing, one calm ring that empties during a break.
const SVG_NS = "http://www.w3.org/2000/svg";
let dialKey = null;

function buildDial(count) {
  const key = `${data.mode} ${count}`;
  if (key === dialKey) return;
  dialKey = key;
  const arcs = [];
  for (const kind of ["track", "fill"]) {
    for (let index = 0; index < count; index += 1) {
      const arc = document.createElementNS(SVG_NS, "circle");
      for (const [name, value] of Object.entries({ cx: 100, cy: 100, r: 92, pathLength: 1000, class: kind })) arc.setAttribute(name, value);
      arcs.push(arc);
    }
  }
  $("dial").replaceChildren(...arcs);
}

function drawDial() {
  const focus = data.mode === "focus";
  const count = focus ? data.settings.rounds : 1;
  buildDial(count);
  const left = remaining() / data.length_seconds;
  const gap = count > 1 ? 36 : 0; // The round caps eat into it.
  const full = 1000 / count - gap;
  const set = (arc, index, part) => {
    arc.setAttribute("stroke-dasharray", `${full * part} 1000`);
    arc.setAttribute("stroke-dashoffset", String(-(index * (1000 / count) + gap / 2)));
    arc.style.visibility = part > 0 ? "visible" : "hidden"; // A round cap would leave a dot.
  };
  const arcs = $("dial").children;
  for (let index = 0; index < count; index += 1) {
    set(arcs[index], index, 1);
    const current = index === data.round ? 1 - left : 0;
    set(arcs[count + index], index, !focus ? left : index < data.round ? 1 : current);
  }
}

function drawClock() {
  const text = clockText(remaining());
  $("time").textContent = text;
  $("time").classList.toggle("long", text.length > 5);
  document.title = data.running || data.started ? `${text} · ${PHASES[data.mode]}` : "Pomodoro";
  drawDial();
}

/** When the open estimates are through, breaks included. */
function finishTime() {
  const { settings } = data;
  const left = data.todos.reduce((sum, item) => sum + Math.max(0, item.estimate - item.full), 0);
  if (!left) return null;
  let seconds = data.mode === "focus" ? 0 : remaining();
  let round = data.mode === "long" ? 0 : data.round;
  for (let index = 0; index < left; index += 1) {
    seconds += index === 0 && data.mode === "focus" ? remaining() : settings.focus * 60;
    round += 1;
    if (index === left - 1) break;
    const long = round >= settings.rounds;
    seconds += (long ? settings.long : settings.short) * 60;
    if (long) round = 0;
  }
  return { left, at: new Date(Date.now() + seconds * 1000) };
}

function drawFinish() {
  const finish = finishTime();
  if (!finish) {
    $("finish").textContent = data.todos.length ? "Mit + schätzt du, wie viele Pomodoros ein To-do braucht." : "";
    return;
  }
  const later = finish.at.toDateString() === new Date().toDateString() ? "" : ` (${T.shortDate(T.isoOf(finish.at))})`;
  $("finish").textContent = `Noch ${pomodoros(finish.left)}, fertig um ${clockTime(finish.at)} Uhr${later}`;
}

/** The next phase boundary of the running timer; nothing while paused or stopped. */
function nextPhaseText() {
  if (!data.running) return "";
  const at = new Date(Date.now() + remaining() * 1000);
  const later = at.toDateString() === new Date().toDateString() ? "" : ` (${T.shortDate(T.isoOf(at))})`;
  const when = `um ${clockTime(at)} Uhr${later}`;
  const focus = data.mode === "focus";
  const automatic = focus ? data.settings.auto_breaks : data.settings.auto_focus;
  const long = data.round + 1 >= data.settings.rounds;
  const upcoming = long ? PHASES.long : PHASES.short;
  if (!automatic) {
    // No autostart: the phase ends and waits for the manual start.
    return focus ? `Fokus endet ${when}. Nächste Pause (${upcoming}) danach manuell starten.` : `${PHASES[data.mode]} endet ${when}. Nächster Fokus danach manuell starten.`;
  }
  if (!focus) return `Nächster Fokus ${when}`;
  return `Nächste Pause ${when} (${upcoming})`;
}

function drawNextPhase() {
  const text = nextPhaseText();
  $("next-phase").hidden = !text;
  $("next-phase").textContent = text;
}

function button(className, text, label, onClick) {
  const node = T.element("button", className, text);
  node.type = "button";
  if (label) {
    node.setAttribute("aria-label", label);
    node.title = label;
  }
  node.addEventListener("click", onClick);
  return node;
}

function todoRow(item) {
  const chosen = data.target.todo === item.id;
  const line = T.element("li", `td-row${chosen ? " chosen" : ""}`);
  line.style.setProperty("--tint", T.tintOf(item));
  const check = button("td-check", "", `Erledigt: ${item.text}`, () => attempt(async () => {
    await call(`/todos/${item.id}/done`, { done: true });
    accept(await call("/pomodoro/data"));
  }));
  check.innerHTML = CHECK; // Fixed markup from above.
  const text = button("td-text", item.text, null, () => act("target", chosen ? {} : { todo: item.id }));
  text.setAttribute("aria-pressed", String(chosen));
  const estimate = T.element("div", "estimate");
  const count = T.element("span");
  count.append(T.element("strong", "", String(item.full)), item.estimate ? `/${item.estimate}` : "");
  count.title = item.estimate ? `${item.full} von ${pomodoros(item.estimate)}` : pomodoros(item.full);
  const change = (text_, label, by) => button("", text_, `${label}: ${item.text}`,
    () => act("estimate", { todo: item.id, count: item.estimate + by }));
  const less = change("−", "Ein Pomodoro weniger", -1);
  less.disabled = !item.estimate;
  const more = change("+", "Ein Pomodoro mehr", 1);
  more.disabled = item.estimate >= 20;
  estimate.append(less, count, more);
  line.append(check, text, estimate);
  return line;
}

const nameOf = (node) => node.getAttribute("aria-label") || node.textContent;

function drawWork() {
  const key = JSON.stringify([data.subjects, data.todos, data.target]);
  if (key === rendered) return;
  rendered = key;
  // Redrawing replaces the buttons, so the keyboard focus goes back to the same one.
  const active = document.activeElement?.closest(".subjects, #todos") ? nameOf(document.activeElement) : null;
  $("subjects").replaceChildren(...data.subjects.map((subject) => {
    const chosen = data.target.category === `s:${subject.id}`;
    const pill = button("", subject.title, null, () => act("target", chosen ? {} : { subject: subject.id }));
    pill.style.setProperty("--tint", tintOf(subject));
    pill.setAttribute("aria-pressed", String(chosen));
    return pill;
  }));
  $("todos").replaceChildren(...data.todos.map(todoRow));
  if (active) [...document.querySelectorAll(".subjects button, #todos button")].find((node) => nameOf(node) === active)?.focus();
}

function drawCredit() {
  const { target, credit, mode } = data;
  let text = "Pausen zählen nicht als Fokuszeit.";
  if (mode === "focus") {
    if (credit) {
      const minutes = Math.floor(credit.seconds / 60);
      text = `${credit.title} · ${minutes} von ${credit.minutes} Min. Zählt fürs Wochenziel.`;
      if (minutes >= credit.minutes) text = `${credit.title} · ${minutes} Min heute, auch fürs Wochenziel.`;
      if (credit.state === "done") text = `${credit.title} erledigt. Weitere Fachzeit zählt fürs Wochenziel.`;
    } else if (target.category.startsWith("s:")) {
      text = "Fachzeit zählt fürs Wochenziel.";
    } else {
      text = target.todo ? "To-do-Runden zählen nur für die Statistik." : "Ohne Fach zählt die Runde nur für die Statistik.";
    }
  }
  if ($("credit").textContent !== text) $("credit").textContent = text;
  const link = $("credit-note");
  link.hidden = credit?.state !== "note";
  if (!link.hidden) link.href = `${PLOCK.api}/#task-${credit.id}`;
}

function render() {
  page.dataset.mode = data.mode;
  for (const tab of $("modes").children) tab.setAttribute("aria-pressed", String(tab.dataset.mode === data.mode));
  $("toggle").textContent = data.running ? "Pause" : data.started ? "Weiter" : "Start";
  $("reset").disabled = !data.started;
  const focus = data.mode === "focus";
  const { rounds } = data.settings;
  $("round").textContent = focus ? `Runde ${Math.min(data.round + 1, rounds)} von ${rounds}` : "Durchatmen";
  $("target").textContent = !focus ? "" : data.target.category === "none" ? "Zeit für Fokus" : data.target.title;
  const { today, streak } = data;
  $("summary").textContent = today.seconds || streak
    ? `Heute ${duration(today.seconds)} Fokus · ${pomodoros(today.full)} · ${streak} ${streak === 1 ? "Tag" : "Tage"} in Folge`
    : "Konzentriert arbeiten, kurz durchatmen, weiter.";
  drawWork();
  drawCredit();
  drawFinish();
  drawNextPhase();
  drawClock();
}

function accept(next) {
  const before = data;
  data = next;
  endsAt = Date.now() + data.remaining_seconds * 1000;
  render();
  sound.plan();
  if (before?.running && before.mode === "focus" && data.today.full > before.today.full) {
    const dial = document.querySelector(".dial");
    dial.classList.remove("landed");
    void dial.offsetWidth; // Restarts the animation.
    dial.classList.add("landed");
  }
  const key = `${data.logged_sessions} ${data.day}`;
  if (key !== statsKey) {
    statsKey = key;
    loadStats();
  }
}

async function attempt(work) {
  version += 1;
  $("action-error").hidden = true;
  try {
    await work();
  } catch (error) {
    $("action-error").textContent = error.message;
    $("action-error").hidden = false;
  }
}

const act = (action, body = {}) => attempt(async () => {
  accept(await call(`/pomodoro/${action}`, body));
  PLOCK.loadStatus(); // The sidebar shows the same timer.
});

async function load() {
  if (asking) return;
  asking = true;
  const asked = version;
  try {
    const next = await call("/pomodoro/data");
    if (asked === version) accept(next);
    $("load-error").hidden = true;
    $("content").hidden = false;
  } catch (error) {
    if (!data) $("summary").textContent = "";
    $("load-error").textContent = `Timer nicht erreichbar: ${error.message}`;
    $("load-error").hidden = false;
  } finally {
    asking = false;
  }
}

// Statistics
let stats = null;

const monthName = (iso) => `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;
const partSum = (bucket) => Object.values(bucket.parts).reduce((sum, seconds) => sum + seconds, 0);
const bucketName = (key) => (stats.span === "year" ? monthName(key) : T.longDate(key));

function periodName() {
  if (stats.span === "year") return stats.from.slice(0, 4);
  if (stats.span === "month") return monthName(stats.from);
  if (stats.today >= stats.from && stats.today <= stats.to) return "Diese Woche";
  const short = (iso) => T.parse(iso).toLocaleDateString("de-DE", { day: "numeric", month: "short" });
  return `${short(stats.from)} – ${short(stats.to)}`;
}

/** Round steps in minutes, so that at most four lines are needed. */
function scale(maximum) {
  const steps = [5, 15, 30, 60, 120, 180, 240, 360, 600, 1200, 2400, 4800, 9600];
  const step = steps.find((minutes) => maximum <= minutes * 60 * 4) || 14400;
  const count = Math.max(1, Math.ceil(maximum / (step * 60)));
  return { top: step * 60 * count, ticks: Array.from({ length: count + 1 }, (_, index) => index * step) };
}

const tickText = (minutes) => (minutes === 0 ? "0" : minutes < 60 ? `${minutes} m` : `${String(minutes / 60).replace(".", ",")} h`);

function columnLabel(index) {
  if (stats.span === "year") return MONTHS[index][0];
  if (stats.span === "week") return ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"][index];
  return index % 7 === 0 ? String(index + 1) : "";
}

const hideTip = () => document.getElementById("tip")?.remove();

function showTip(column, bucket) {
  hideTip();
  const tip = T.element("div", "tip");
  tip.id = "tip";
  tip.append(T.element("strong", "", duration(partSum(bucket))), T.element("span", "", bucketName(bucket.key)));
  for (const category of stats.categories.filter(({ id }) => bucket.parts[id])) {
    const part = T.element("span", "part");
    part.style.setProperty("--tint", tintOf(category));
    part.append(T.element("strong", "", duration(bucket.parts[category.id])), category.title);
    tip.append(part);
  }
  $("chart").append(tip);
  const chart = $("chart").getBoundingClientRect();
  const box = column.getBoundingClientRect();
  const left = box.left + box.width / 2 - chart.left - tip.offsetWidth / 2;
  tip.style.left = `${Math.max(0, Math.min(chart.width - tip.offsetWidth, left))}px`;
  tip.style.top = `${column.querySelector("i.top").getBoundingClientRect().top - chart.top - tip.offsetHeight - 8}px`;
}

function chartColumn(bucket, index, top, now) {
  const column = T.element("div", `column${bucket.key === now ? " now" : ""}`);
  const parts = stats.categories.filter(({ id }) => bucket.parts[id]);
  parts.forEach((category, position) => {
    const bar = T.element("i", position === parts.length - 1 ? "top" : "");
    bar.style.setProperty("--tint", tintOf(category));
    bar.style.height = `max(2px, calc(${(bucket.parts[category.id] * 100) / top}% - ${position ? 2 : 0}px))`;
    column.append(bar);
  });
  column.append(T.element("span", "label", columnLabel(index)));
  if (parts.length) {
    column.tabIndex = 0;
    column.setAttribute("role", "img");
    column.setAttribute("aria-label", `${bucketName(bucket.key)}: ${duration(partSum(bucket))}`);
    for (const event of ["pointerenter", "focus"]) column.addEventListener(event, () => showTip(column, bucket));
    for (const event of ["pointerleave", "blur"]) column.addEventListener(event, hideTip);
  }
  return column;
}

function drawChart() {
  const { top, ticks } = scale(Math.max(...stats.buckets.map(partSum)));
  const axis = T.element("div", "ticks");
  const plot = T.element("div", "plot");
  for (const minutes of stats.seconds ? ticks : [0]) {
    const tick = T.element("span", "tick", tickText(minutes));
    const line = T.element("div", "grid");
    tick.style.bottom = `${(minutes * 6000) / top}%`;
    line.style.bottom = tick.style.bottom;
    axis.append(tick);
    plot.append(line);
  }
  if (!stats.seconds) plot.append(T.element("p", "nothing", "In diesem Zeitraum gibt es noch keinen Fokus."));
  const now = stats.span === "year" ? stats.today.slice(0, 7) : stats.today;
  const columns = T.element("div", "columns");
  columns.append(...stats.buckets.map((bucket, index) => chartColumn(bucket, index, top, now)));
  plot.append(columns);
  $("chart").replaceChildren(axis, plot);
  $("legend").replaceChildren(...stats.categories.map((category) => {
    const entry = T.element("li", "", category.title);
    entry.style.setProperty("--tint", tintOf(category));
    return entry;
  }));
  $("legend").hidden = stats.categories.length < 2;
}

function drawTable() {
  const head = T.element("tr");
  const titles = [stats.span === "year" ? "Monat" : "Tag", ...stats.categories.map((category) => category.title), "Gesamt"];
  head.append(...titles.map((title) => T.element("th", "", title)));
  $("table").replaceChildren(head, ...stats.buckets.filter(partSum).map((bucket) => {
    const line = T.element("tr");
    line.append(T.element("th", "", bucketName(bucket.key)),
      ...stats.categories.map(({ id }) => T.element("td", "", bucket.parts[id] ? duration(bucket.parts[id]) : "–")),
      T.element("td", "", duration(partSum(bucket))));
    return line;
  }));
}

function shareRow(target) {
  const line = T.element("div", "share");
  const bar = T.element("div", "bar");
  bar.style.width = `${(target.seconds * 100) / stats.targets[0].seconds}%`;
  line.style.setProperty("--tint", tintOf(stats.categories.find(({ id }) => id === target.category)));
  const amount = duration(target.seconds) + (target.full ? ` · ${pomodoros(target.full)}` : "");
  line.append(T.element("span", "", target.title), T.element("span", "amount", amount), bar);
  return line;
}

function sessionRow(session) {
  const line = T.element("li", "td-row");
  const body = T.element("div", "td-body");
  const begin = clockTime(new Date(session.start * 1000));
  const meta = [T.shortDate(session.day), `${begin} Uhr`, duration(session.seconds), session.full ? "ganzer Pomodoro" : "angefangen"];
  body.append(T.element("span", "td-title", session.title), T.element("span", "td-meta", meta.join(" · ")));
  const drop = button("td-drop", "", `Eintrag löschen: ${session.title}, ${begin} Uhr`, () => {
    if (!confirm(`Eintrag „${session.title}“ von ${begin} Uhr löschen?`)) return;
    attempt(async () => accept(await call(`/pomodoro/sessions/${session.id}/delete`, {})));
  });
  drop.innerHTML = CROSS; // Fixed markup from above.
  line.append(body, drop);
  return line;
}

// SESSION-FILTER-START
/** Picks the sessions matching a title search and a kind ("all", "full" or "partial"); sums what is left. */
function filterSessions(sessions, query, kind) {
  const needle = String(query || "").trim().toLocaleLowerCase("de-DE");
  const shown = sessions.filter((session) => {
    if (kind === "full" && !session.full) return false;
    if (kind === "partial" && session.full) return false;
    return !needle || String(session.title).toLocaleLowerCase("de-DE").includes(needle);
  });
  return { shown, count: shown.length, seconds: shown.reduce((sum, session) => sum + session.seconds, 0) };
}

function sessionSummary(selection, loaded, total, format) {
  if (!total) return "";
  const word = selection.count === 1 ? "Eintrag" : "Einträge";
  const text = `${selection.count} ${word} · ${format(selection.seconds)} Fokus`;
  return total > loaded ? `${text} · gekürzte Liste: nur die neuesten ${loaded} von ${total} geladen` : text;
}
// SESSION-FILTER-END

// BEST-DAY-START
/** The strongest day of a period, only from complete daily values; null for months-as-buckets or gaps. */
function strongestDay(period) {
  const buckets = period?.buckets;
  if (!period || period.span === "year" || !Array.isArray(buckets) || !buckets.length) return null;
  const isoDay = /^\d{4}-\d{2}-\d{2}$/;
  let expected = period.from;
  let best = null;
  for (const bucket of buckets) {
    if (!isoDay.test(String(bucket.key)) || bucket.key !== expected || !bucket.parts) return null;
    const seconds = Object.values(bucket.parts).reduce((sum, value) => sum + value, 0);
    if (!Number.isFinite(seconds)) return null;
    if (seconds > 0 && (!best || seconds > best.seconds)) best = { key: bucket.key, seconds };
    const next = new Date(`${expected}T12:00:00Z`);
    next.setUTCDate(next.getUTCDate() + 1);
    expected = next.toISOString().slice(0, 10);
  }
  return period.to && buckets[buckets.length - 1].key !== period.to ? null : best;
}
// BEST-DAY-END

let sessionQuery = "";
let sessionKind = "all";

function renderSessions() {
  for (const tab of $("session-kind").children) tab.setAttribute("aria-pressed", String(tab.dataset.kind === sessionKind));
  const selection = filterSessions(stats.sessions, sessionQuery, sessionKind);
  $("sessions").replaceChildren(...selection.shown.map(sessionRow));
  $("sessions-summary").textContent = stats.count
    ? sessionSummary(selection, stats.sessions.length, stats.count, duration)
      + (selection.count ? "" : ". Keine Einträge für diese Auswahl.")
    : "";
}

function renderStats() {
  for (const tab of $("spans").children) tab.setAttribute("aria-pressed", String(tab.dataset.span === span));
  $("period").textContent = periodName();
  $("older").disabled = stats.first >= stats.from;
  $("newer").disabled = stats.to >= stats.today;
  const figures = [["Fokuszeit", duration(stats.seconds)], ["Pomodoros", String(stats.full)],
    ["Tage mit Fokus", String(stats.days)], ["Schnitt pro Fokustag", stats.days ? duration(stats.seconds / stats.days) : "–"]];
  const best = strongestDay(stats);
  if (best) figures.push(["Stärkster Fokustag", `${duration(best.seconds)} · ${T.shortDate(best.key)}`]);
  $("figures").replaceChildren(...figures.map(([name, value]) => {
    const tile = T.element("div");
    tile.append(T.element("dt", "", name), T.element("dd", "", value));
    return tile;
  }));
  drawChart();
  $("breakdown").replaceChildren(...stats.targets.map(shareRow));
  drawTable();
  $("table-box").hidden = !stats.seconds;
  $("sessions-box").hidden = !stats.count;
  renderSessions();
  $("sessions-more").textContent = stats.count > stats.sessions.length
    ? `Die neuesten ${stats.sessions.length} von ${stats.count}. Alle stehen in der CSV-Datei.` : "";
  $("export").parentElement.hidden = !data.logged_sessions;
}

async function loadStats() {
  const requested = `${span}${anchor ? `&day=${anchor}` : ""}`;
  try {
    const wanted = requested;
    const next = await call(`/pomodoro/stats?span=${wanted}`);
    if (wanted !== `${span}${anchor ? `&day=${anchor}` : ""}`) return; // Another period was chosen meanwhile.
    stats = next;
    renderStats();
  } catch (error) {
    if (requested !== `${span}${anchor ? `&day=${anchor}` : ""}`) return; // An old request failing must not hide the new period.
    $("period").textContent = `Nicht geladen: ${error.message}`;
  }
}

function movePeriod(step) {
  const day = T.addDays(step < 0 ? stats.from : stats.to, step);
  anchor = day >= stats.today ? null : day;
  loadStats();
}

// Controls
const sure = (text) => !data.running || confirm(text);

$("toggle").addEventListener("click", () => act(data.running ? "pause" : "start"));
$("reset").addEventListener("click", () => {
  if (sure("Diese Phase neu beginnen?")) act("reset");
});
$("skip").addEventListener("click", () => {
  if (sure("Diese Phase beenden und weiter zur nächsten?")) act("skip");
});
for (const tab of $("modes").children) {
  tab.addEventListener("click", () => {
    if (tab.dataset.mode !== data.mode && sure("Der Timer läuft noch. Trotzdem wechseln?")) act("mode", { mode: tab.dataset.mode });
  });
}
for (const tab of $("spans").children) {
  tab.addEventListener("click", () => {
    span = tab.dataset.span;
    anchor = null;
    saveSpan(() => window.localStorage, span);
    loadStats();
  });
}
$("session-search").addEventListener("input", (event) => {
  sessionQuery = event.target.value;
  if (stats) renderSessions();
});
for (const tab of $("session-kind").children) {
  tab.addEventListener("click", () => {
    sessionKind = tab.dataset.kind;
    if (stats) renderSessions();
  });
}
$("older").addEventListener("click", () => movePeriod(-1));
$("newer").addEventListener("click", () => movePeriod(1));
T.adder($("todo-add"), { send: call, changed: () => attempt(async () => accept(await call("/pomodoro/data"))) });

// Settings
const form = $("settings-form");
const fields = form.elements;
const CHECKS = ["auto_breaks", "auto_focus"];
const NUMBERS = ["focus", "short", "long", "rounds", "volume"];
$("settings-open").addEventListener("click", () => {
  for (const name of CHECKS) fields[name].checked = data.settings[name];
  for (const name of [...NUMBERS, "sound"]) fields[name].value = data.settings[name];
  $("settings-error").hidden = true;
  $("settings").showModal();
});
$("settings-cancel").addEventListener("click", () => $("settings").close());
for (const name of ["sound", "volume"]) {
  fields[name].addEventListener("change", () => sound.preview(fields.sound.value, Number(fields.volume.value)));
}
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const wanted = { sound: fields.sound.value };
  for (const name of CHECKS) wanted[name] = fields[name].checked;
  for (const name of NUMBERS) wanted[name] = Number(fields[name].value);
  version += 1;
  try {
    accept(await call("/pomodoro/settings", wanted));
    $("settings").close();
  } catch (error) {
    $("settings-error").textContent = error.message;
    $("settings-error").hidden = false;
  }
});

// Browsers only allow sound after a click or a key.
for (const name of ["pointerdown", "keydown"]) {
  document.addEventListener(name, () => {
    sound.unlock();
    setTimeout(() => data && sound.plan(), 200);
  });
}
document.addEventListener("keydown", (event) => {
  if (event.code !== "Space" || !data || event.repeat || $("settings").open) return;
  if (event.target.closest("button, input, select, textarea, a, summary")) return;
  event.preventDefault();
  act(data.running ? "pause" : "start");
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) load();
});

let finishMinute = null;
setInterval(() => {
  if (!data) return;
  drawClock();
  const minute = new Date().getMinutes();
  if (minute !== finishMinute) {
    finishMinute = minute;
    drawFinish();
    drawNextPhase();
  }
  // The service moves on to the next phase; fetch it right away.
  if (data.running && remaining() === 0) load();
}, 250);
setInterval(load, POLL_MS);
load();
