// The calendar page: a month with the names of the deadlines and a ring for the to-dos, the chosen day and both lists
// beside it, a strip of the next weeks below.
const T = PLOCK_TODO;
const MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const STRIP_DAYS = 84;
const $ = (id) => document.getElementById(id);

let data = null;
let selected = null;
let month = null;

function rangeText(event) {
  const start = T.shortDate(event.date) + (event.time ? `, ${event.time} Uhr` : "");
  return event.end ? `${start} – ${T.shortDate(event.end)}` : start;
}

function eventItem(event) {
  const line = T.eventRow(event);
  const meta = [T.countdown(event), rangeText(event), data.kinds[event.kind] || event.kind];
  line.querySelector(".td-meta").textContent = meta.join(" · ");
  if (event.note) line.querySelector(".td-body").append(T.element("span", "td-meta", event.note));
  if (event.id) {
    const remove = T.element("button", "td-btn", "Löschen");
    remove.type = "button";
    remove.setAttribute("aria-label", `Termin löschen: ${event.title}`);
    remove.addEventListener("click", () => removeEvent(event));
    line.append(remove);
  }
  return line;
}

function select(iso) {
  selected = iso;
  const date = T.parse(iso);
  month = { year: date.getFullYear(), month: date.getMonth() };
  render();
}

/** A day of the month: number in the to-do ring (the same one as on the checklist), then the names of the deadlines. */
function monthCell(iso, freshId) {
  const cell = T.element("button", "month-day");
  const events = T.eventsOn(iso, data.events);
  const mark = T.dayCell(iso, data.todos, [], { tag: "span", freshId });
  const label = [mark.title, ...events.map((event) => event.title)];
  for (const name of ["title", "aria-label", "data-day"]) mark.removeAttribute(name);
  cell.type = "button";
  cell.dataset.day = iso;
  cell.title = label.join(" · ");
  cell.setAttribute("aria-label", label.join(", "));
  cell.setAttribute("aria-pressed", String(iso === selected));
  if (iso === data.todos.today) cell.setAttribute("aria-current", "date");
  const markers = T.element("span", "markers");
  markers.append(...events.slice(0, 2).map((event) => {
    const marker = T.element("span", "", event.title);
    marker.style.setProperty("--tint", T.kindTint(event.kind));
    return marker;
  }));
  if (events.length > 2) markers.append(T.element("small", "", `+${events.length - 2}`));
  cell.append(mark, markers);
  cell.addEventListener("click", () => {
    select(iso);
    $("calendar").querySelector(`[data-day="${iso}"]`).focus({ preventScroll: true });
    if (matchMedia("(max-width: 899px)").matches) $("day").scrollIntoView({ block: "nearest" });
  });
  return cell;
}

function otherMonth(iso) {
  const blank = T.element("span", "other-month", String(T.parse(iso).getDate()));
  blank.setAttribute("aria-hidden", "true");
  return blank;
}

function renderCalendar(freshId = null) {
  $("month-label").textContent = `${MONTHS[month.month]} ${month.year}`;
  const first = T.isoOf(new Date(month.year, month.month, 1));
  const length = new Date(month.year, month.month + 1, 0).getDate();
  const lead = (T.parse(first).getDay() + 6) % 7;
  const cells = Array.from({ length: Math.ceil((lead + length) / 7) * 7 }, (_, index) => {
    const iso = T.addDays(first, index - lead);
    return index < lead || index >= lead + length ? otherMonth(iso) : monthCell(iso, freshId);
  });
  $("calendar").style.setProperty("--weeks", cells.length / 7); // The month keeps its height, see pages.css.
  $("calendar").replaceChildren(...T.weekdayHeads(), ...cells);
}

function renderLegend() {
  const legend = [...new Set(data.events.map((event) => event.kind))].map((kind) => {
    const entry = T.element("li", "", data.kinds[kind] || kind);
    entry.style.setProperty("--tint", T.kindTint(kind));
    return entry;
  });
  const todo = T.element("li", "ring", "To-dos");
  todo.style.setProperty("--tint", "var(--ink-2)");
  $("legend").replaceChildren(todo, ...legend);
}

// Tapping a dot names its deadlines below the strip; titles on hover don't exist on touch.
function showStripCaption(dot, events) {
  for (const other of $("strip").querySelectorAll(".strip-dot")) other.setAttribute("aria-pressed", String(other === dot));
  $("strip-caption").replaceChildren(...events.map((event) => {
    const line = T.element("span");
    line.append(T.element("strong", "", T.countdown(event)), ` · ${event.title} · ${rangeText(event)}`);
    return line;
  }));
}

function renderStrip() {
  const strip = $("strip");
  const { today } = data.todos;
  const position = (iso) => (Math.round((T.parse(iso) - T.parse(today)) / 86400000) / STRIP_DAYS) * 100;
  const at = (className, left) => {
    const node = T.element("div", className);
    node.style.left = `${left}%`;
    return node;
  };
  $("strip-caption").textContent = "Tippe auf einen Punkt, um den Termin zu sehen.";
  strip.replaceChildren(T.element("div", "strip-axis"));
  // A tick on every Monday. On narrow screens only every other one is labelled.
  for (let iso = T.addDays(T.mondayOf(today), 7), week = 0; position(iso) <= 100; iso = T.addDays(iso, 7), week++) {
    const tick = at(`strip-week${week % 2 ? " minor" : ""}`, position(iso));
    const day = T.parse(iso);
    tick.append(T.element("span", "", `${day.getDate()}.${day.getMonth() + 1}.`));
    strip.append(tick);
  }
  // Deadlines too close together for two dots share one, which shows their number.
  const near = (20 / (strip.clientWidth || 800)) * 100;
  const groups = [];
  for (const event of data.events) {
    const start = Math.max(0, position(event.date));
    const end = Math.min(100, position(event.end || event.date));
    if (end < 0 || start > 100) continue;
    if (event.end) {
      const range = at("strip-range", start);
      range.style.width = `${Math.max(0.5, end - start)}%`;
      range.style.setProperty("--tint", T.kindTint(event.kind));
      strip.append(range);
    }
    groups.push({ start, events: [event] });
  }
  groups.sort((a, b) => a.start - b.start);
  const dots = groups.reduce((merged, group) => {
    const last = merged.at(-1);
    if (last && group.start - last.start < near) last.events.push(...group.events);
    else merged.push(group);
    return merged;
  }, []);
  for (const { start, events } of dots) {
    const dot = T.element("button", `strip-dot${events.length > 1 ? " multiple" : ""}`, events.length > 1 ? String(events.length) : "");
    dot.type = "button";
    dot.style.left = `${start}%`;
    if (events.length === 1) dot.style.setProperty("--tint", T.kindTint(events[0].kind));
    dot.title = events.map((event) => `${event.title}: ${rangeText(event)} (${T.countdown(event)})`).join(", ");
    dot.setAttribute("aria-label", dot.title);
    dot.setAttribute("aria-pressed", "false");
    dot.addEventListener("click", () => showStripCaption(dot, events));
    strip.append(dot);
  }
  const now = at("strip-today", 0);
  now.append(T.element("span", "", "heute"));
  strip.append(now);
}

function render(freshId = null) {
  const { todos } = data;
  const upcoming = data.events.filter((event) => event.state !== "past");
  const past = data.events.filter((event) => event.state === "past").reverse();
  const open = todos.items.filter((item) => !item.done_on);
  const next = upcoming[0];
  $("summary").textContent = [
    `${open.length} ${open.length === 1 ? "To-do" : "To-dos"} offen`,
    next ? `nächster Termin: ${next.title}, ${T.countdown(next)}` : "keine anstehenden Termine",
  ].join(" · ");
  renderCalendar(freshId);
  renderLegend();
  renderStrip();

  const dayItems = T.todosOn(selected, todos);
  const dayEvents = T.eventsOn(selected, data.events);
  $("day-title").textContent = selected === todos.today ? "Heute" : T.longDate(selected);
  $("day-add").hidden = selected < todos.today;
  $("day-events").replaceChildren(...dayEvents.map(T.eventRow));
  dayList.render(dayItems, todos.today);
  $("day-empty").hidden = dayItems.length + dayEvents.length > 0;

  const later = open.filter((item) => item.day > todos.today);
  $("later-card").hidden = later.length === 0;
  laterList.render(later, todos.today);

  $("upcoming").replaceChildren(...upcoming.map(eventItem));
  $("upcoming-empty").hidden = upcoming.length > 0;
  $("past-box").hidden = past.length === 0;
  $("past-summary").textContent = `${past.length} ${past.length === 1 ? "vergangener Termin" : "vergangene Termine"}`;
  $("past").replaceChildren(...past.map(eventItem));
}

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

function todosChanged(todos, freshId = null) {
  data.todos = todos;
  render(freshId);
  return $("calendar").querySelector(".td-day.today");
}

const dayList = T.list($("day-todos"), { send: call, changed: todosChanged });
const laterList = T.list($("later"), { send: call, changed: todosChanged });
T.adder($("day-add"), { send: call, changed: todosChanged, day: () => (selected === data.todos.today ? null : selected) });

async function removeEvent(event) {
  if (!confirm(`„${event.title}“ löschen?`)) return;
  try {
    data = await call(`/termine/${event.id}/delete`, {});
    render();
  } catch (error) {
    alert(error.message);
  }
}

async function load() {
  try {
    data = await call("/termine/data");
    $("t-time").parentElement.hidden = !data.supports_time;
  } catch (error) {
    $("summary").textContent = "";
    $("load-error").textContent = `Termine nicht erreichbar: ${error.message}`;
    $("load-error").hidden = false;
    return;
  }
  $("load-error").hidden = true;
  $("content").hidden = false;
  $("add").hidden = false;
  if (selected) {
    render();
    return;
  }
  $("t-kind").replaceChildren(...Object.entries(data.kinds).map(([value, label]) => new Option(label, value)));
  const wanted = new URLSearchParams(location.search).get("day") || "";
  select(/^\d{4}-\d{2}-\d{2}$/.test(wanted) ? wanted : data.todos.today);
}

function moveMonth(step) {
  const moved = new Date(month.year, month.month + step, 1);
  month = { year: moved.getFullYear(), month: moved.getMonth() };
  renderCalendar();
}

$("month-prev").addEventListener("click", () => moveMonth(-1));
$("month-next").addEventListener("click", () => moveMonth(1));
$("month-today").addEventListener("click", () => select(data.todos.today));
$("add").addEventListener("click", () => {
  $("form").reset();
  $("form-error").hidden = true;
  $("t-date").value = selected;
  $("editor").showModal();
});
$("cancel").addEventListener("click", () => $("editor").close());
$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("form-error").hidden = true;
  const date = $("t-date").value;
  try {
    data = await call("/termine", {
      title: $("t-title").value,
      date,
      end: $("t-end").value || null,
      time: $("t-time").value || null,
      kind: $("t-kind").value,
      note: $("t-note").value,
    });
    $("editor").close();
    select(date);
  } catch (error) {
    $("form-error").textContent = error.message;
    $("form-error").hidden = false;
  }
});
// Back from the background: the list may have changed on the PC or the phone.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) load();
});

load();
