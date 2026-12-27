// The calendar page: a month with the names of the deadlines and a ring for the to-dos, the chosen day and both lists
// beside it, a strip of the next weeks below.
const T = PLOCK_TODO;
const MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const STRIP_DAYS = 84;
const $ = (id) => document.getElementById(id);

// FREE-SLOTS-START
const FREE_FROM = 8 * 60;
const FREE_TO = 20 * 60;
const FREE_MIN = 30;
const minutesOf = (time) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));
const nextIso = (iso) => {
  const d = new Date(iso + "T12:00:00Z");
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
};
const clock = (min) => String(Math.floor(min / 60)).padStart(2, "0") + ":" + String(min % 60).padStart(2, "0");

/** Busy minutes of one day (0-24 h), overlaps counted once, midnight-crossing events split; all-day/incomplete ones are uncertain. */
function busyMinutes(iso, events) {
  const { busy, uncertain } = dayPeriods(iso, events);
  let total = 0;
  let cursor = 0;
  for (const [from, to] of busy) {
    total += Math.max(0, to - Math.max(from, cursor));
    cursor = Math.max(cursor, to);
  }
  return { minutes: total, uncertain };
}

/** Free gaps (minutes) of one day within 08-20 h; all-day and incomplete events are returned as uncertain. */
function freeSlots(iso, events) {
  const { busy, uncertain } = dayPeriods(iso, events);
  busy.sort((a, b) => a[0] - b[0]);
  const slots = [];
  let cursor = FREE_FROM;
  for (const [from, to] of busy) {
    if (from > cursor && Math.min(from, FREE_TO) - cursor >= FREE_MIN) slots.push({ from: clock(cursor), to: clock(Math.min(from, FREE_TO)) });
    cursor = Math.max(cursor, to);
  }
  if (FREE_TO - cursor >= FREE_MIN) slots.push({ from: clock(cursor), to: clock(FREE_TO) });
  return { slots, uncertain };
}

function dayPeriods(iso, events) {
  const busy = [];
  const uncertain = [];
  for (const e of events) {
    const last = e.end || e.date;
    if (e.date > iso || last < iso) {
      if (!(e.time && e.end_time && !e.end && e.end_time <= e.time && nextIso(e.date) === iso)) continue;
    }
    if (!e.time || !e.end_time) { uncertain.push(e); continue; }
    const endDate = e.end || (e.end_time <= e.time ? nextIso(e.date) : e.date);
    const from = e.date === iso ? minutesOf(e.time) : 0;
    const to = endDate === iso ? minutesOf(e.end_time) : endDate > iso ? 1440 : 0;
    if (to > from) busy.push([from, to]);
  }
  busy.sort((a, b) => a[0] - b[0]);
  return { busy, uncertain };
}
const hoursText = (min) => `${Math.floor(min / 60)} Std.${min % 60 ? ` ${min % 60} Min.` : ""}`;
// FREE-SLOTS-END

// WEEKEND-START
/** Column of a local ISO date in a Monday-first grid (0 = Monday ... 6 = Sunday). */
function weekdayColumn(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return (new Date(year, month - 1, day).getDay() + 6) % 7;
}
const isWeekend = (iso) => weekdayColumn(iso) >= 5;
// WEEKEND-END

// NEXT-EVENT-START
/** Day to show for the next running or upcoming event, or null. An end time of 00:00 is exclusive; all-day events last through their final day. */
function nextEventFocus(events, today, nowTime) {
  let best = null;
  for (const e of events) {
    const last = e.end || e.date;
    let running;
    if (!e.time) running = last >= today;
    else if (!e.end_time) running = e.end ? last >= today : e.date > today || (e.date === today && e.time >= nowTime);
    else {
      const endDate = e.end || (e.end_time <= e.time ? nextIso(e.date) : e.date);
      running = endDate > today || (endDate === today && e.end_time > nowTime);
    }
    if (!running) continue;
    const day = e.date < today ? today : e.date;
    const start = e.date < today ? "" : e.time || "";
    if (!best || day < best.day || (day === best.day && start < best.start)) best = { day, start, event: e };
  }
  return best && { day: best.day, event: best.event };
}
// NEXT-EVENT-END

let data = null;
let freeShown = false;
let selected = null;
let month = null;

let editing = null;
const VIEW_KEY = "plock.calendarView";
// Only the view mode ("month" or "week") is stored; anything else, or blocked storage, means the month.
function savedView() {
  try {
    return localStorage.getItem(VIEW_KEY) === "week" ? "week" : "month";
  } catch {
    return "month";
  }
}
function saveView(value) {
  try {
    localStorage.setItem(VIEW_KEY, value);
  } catch {
    // Blocked storage: the view still switches for this visit.
  }
}
let view = savedView();
let sync = {};
let syncTimer;
let requestNumber = 0;
let needsRefresh = false;
let actionError = "";

function rangeText(event) {
  const start = T.shortDate(event.date) + (event.time ? `, ${event.time}` : "");
  const end = event.end ? ` – ${T.shortDate(event.end)}${event.end_time ? ", " : ""}` : event.end_time ? "–" : "";
  return start + end + (event.end_time || "") + (event.time ? " Uhr" : "");
}

function eventItem(event, compact = false) {
  const line = T.eventRow(event);
  const timing = compact && !event.end
    ? event.time ? event.end_time ? "bis " + event.end_time + " Uhr" : "Beginn" : "Ganztägig"
    : rangeText(event);
  const meta = [compact ? timing : T.countdown(event), data.kinds[event.kind] || event.kind];
  if (!compact) meta.splice(1, 0, rangeText(event));
  if (event.google) meta.push(event.conflict ? "Konflikt" : event.pending ? "Ausstehend" : event.readonly ? "Google · nur lesen" : "Google");
  if (event.calendar) meta.push(event.calendar);
  line.querySelector(".td-meta").textContent = meta.join(" · ");
  const body = line.querySelector(".td-body");
  if (event.location) body.append(T.element("span", "td-meta place", event.location));
  if (event.note) body.append(T.element("span", "td-meta", event.note));
  const stamp = line.querySelector("time");
  if (compact) stamp.textContent = event.time && selected === event.date ? event.time : event.time ? "läuft" : "Tag";
  if (event.id && !event.readonly) {
    const edit = T.element("button", "td-btn edit", event.conflict ? "!" : "✎");
    edit.type = "button";
    edit.setAttribute("aria-label", `Termin bearbeiten: ${event.title}`);
    edit.addEventListener("click", () => event.conflict ? openGoogle() : openEvent(event));
    line.append(edit);
    const copy = T.element("button", "td-btn template", "Vorlage");
    copy.type = "button";
    copy.setAttribute("aria-label", `Als Vorlage für neuen Termin verwenden: ${event.title}`);
    copy.addEventListener("click", () => openEvent(null, event));
    line.append(copy);
  }
  return line;
}

function renderWeek(){
  const start = T.mondayOf(selected);
  const days = Array.from({length:7},(_,i)=>T.addDays(start,i));
  $("month-label").textContent = `${T.parse(start).getDate()}. – ${T.parse(days[6]).toLocaleDateString("de-DE",{day:"numeric",month:"short",year:"numeric"})}`;
  if (start.slice(0,7) !== days[6].slice(0,7)) $("month-label").textContent = T.shortDate(start)+" – "+T.shortDate(days[6]);
  $("week-grid").replaceChildren(...days.map(iso=>{
    const row = T.element("button","week-row");
    row.type = "button";
    row.dataset.day = iso;
    row.setAttribute("aria-pressed",String(iso===selected));
    const date = T.element("span","week-date",T.shortDate(iso));
    if (iso===data.todos.today) date.append(T.element("small","","Heute"));
    const items = T.element("span","week-items");
    for (const e of T.eventsOn(iso,data.events)) {
      const item=T.element("span","week-event",`${e.date===iso && e.time?e.time+"  ":""}${e.title}`);
      item.style.setProperty("--tint", T.kindTint(e.kind));
      items.append(item);
    }
    const load = busyMinutes(iso, data.events);
    if (load.minutes) items.append(T.element("small", "week-busy", `Belegt: ${hoursText(load.minutes)}`));
    if (load.uncertain.length) items.append(T.element("small", "week-unsure", `${load.uncertain.length} ganztägig oder ohne Endzeit, nicht gezählt`));
    const tasks = T.todosOn(iso,data.todos);
    if(tasks.length) items.append(T.element("small","muted",`${tasks.filter(i=>i.done_on).length}/${tasks.length} To-dos erledigt`));
    if(!items.childElementCount) items.append(T.element("span","muted","Keine Einträge"));
    row.append(date,items);
    row.onclick=()=>{select(iso); if(matchMedia("(max-width: 899px)").matches)$("day").scrollIntoView({block:"start"});};
    return row;
  }));
}

// FIND-RANGE-START
const RANGE_LABELS = { today: "Ab heute", week: "Nächste 7 Tage" };
const shiftIso = (iso, days) => {
  const d = new Date(iso + "T12:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
};
/** True if the event overlaps the range ("" = all, "today" = from today on, "week" = today plus six days). A timed end of 00:00 is exclusive. */
function inRange(e, range, today) {
  if (!range || !RANGE_LABELS[range]) return true;
  let last = e.end || (e.time && e.end_time && e.end_time <= e.time ? nextIso(e.date) : e.date);
  if (e.time && e.end_time === "00:00" && last > e.date) last = shiftIso(last, -1);
  if (last < today) return false;
  return range === "today" || e.date <= shiftIso(today, 6);
}
// FIND-RANGE-END

function search(){
  if(!data)return;
  const text=$("find-event").value.trim().toLocaleLowerCase("de");
  const kind=$("filter-kind").value;
  const range=$("filter-range").value;
  $("find-results").hidden=!text&&!kind&&!range;
  if($("find-results").hidden)return;
  const matches=data.events.filter(e=>(!kind||e.kind===kind)&&inRange(e,range,data.todos.today)&&
    [e.title,e.note,e.location].some(value=>value&&value.toLocaleLowerCase("de").includes(text)));
  $("find-summary").textContent=matches.length?`${matches.length} Treffer · ${RANGE_LABELS[range]||"Alle Monate"}`:
    `Keine Treffer · ${RANGE_LABELS[range]||"Alle Monate"}`;
  $("matches").replaceChildren(...matches.map(e=>{
    const line=eventItem(e);
    const jump=T.element("button","td-btn","Anzeigen");
    jump.onclick=()=>{select(e.date);$("day").scrollIntoView({block:"nearest"});};
    line.append(jump);
    return line;
  }));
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
  if (isWeekend(iso)) cell.dataset.weekend = "true";
  cell.title = label.join(" · ");
  cell.setAttribute("aria-label", label.join(", "));
  cell.setAttribute("aria-pressed", String(iso === selected));
  if (iso === data.todos.today) cell.setAttribute("aria-current", "date");
  const markers = T.element("span", "markers");
  markers.append(...events.slice(0, 2).map((event) => {
    const marker = T.element("span", "", (event.time && iso===event.date ? event.time+" " : "")+event.title);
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
  if (isWeekend(iso)) blank.dataset.weekend = "true";
  return blank;
}

function renderCalendar(freshId = null) {
  const weekly=view==="week";
  $("calendar").hidden=weekly;
  $("week-grid").hidden=!weekly;
  $("month-view").setAttribute("aria-pressed",String(!weekly));
  $("week-view").setAttribute("aria-pressed",String(weekly));
  $("month-prev").setAttribute("aria-label",weekly?"Vorige Woche":"Voriger Monat");
  $("month-next").setAttribute("aria-label",weekly?"Nächste Woche":"Nächster Monat");
  if(weekly)return renderWeek();
  $("month-label").textContent = `${MONTHS[month.month]} ${month.year}`;
  const first = T.isoOf(new Date(month.year, month.month, 1));
  const length = new Date(month.year, month.month + 1, 0).getDate();
  const lead = (T.parse(first).getDay() + 6) % 7;
  const cells = Array.from({ length: Math.ceil((lead + length) / 7) * 7 }, (_, index) => {
    const iso = T.addDays(first, index - lead);
    return index < lead || index >= lead + length ? otherMonth(iso) : monthCell(iso, freshId);
  });
  $("calendar").style.setProperty("--weeks", cells.length / 7); // The month keeps its height, see pages.css.
  const heads = T.weekdayHeads();
  heads.forEach((head, column) => { if (column >= 5) head.dataset.weekend = "true"; });
  $("calendar").replaceChildren(...heads, ...cells);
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
    const end = Math.min(100, position(event.last_day || event.end || event.date));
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
  const now = new Date();
  const next = upcoming.find(e=>e.date>data.today || e.end>data.today || !e.time ||
    (e.end_time||e.time)>=now.toTimeString().slice(0,5));
  $("summary").textContent = [
    `${open.length} ${open.length === 1 ? "To-do" : "To-dos"} offen`,
    next ? `nächster Termin: ${next.title}, ${T.countdown(next)}` : "keine anstehenden Termine",
  ].join(" · ");
  renderCalendar(freshId);
  renderLegend();
  search();
  renderStrip();

  const dayItems = T.todosOn(selected, todos);
  const dayEvents = T.eventsOn(selected, data.events);
  const date=T.parse(selected);
  $("day-title").textContent = selected === data.today ? "Heute" : date.toLocaleDateString("de-DE",{weekday:"long"});
  $("day-caption").textContent = date.toLocaleDateString("de-DE",{day:"numeric",month:"long",year:"numeric"});
  $("day-stamp").textContent=String(date.getDate());
  $("task-count").textContent=dayItems.length ? `${dayItems.filter(t=>t.done_on).length} / ${dayItems.length}` : "";
  const periods=dayEvents.filter(e=>e.time&&e.end_time).map(e=>[e.date===selected?e.time:"00:00",
    (e.end||e.date)===selected?e.end_time:"24:00"]).filter(([a,b])=>b>a);
  const conflict=periods.some(([a,b],i)=>periods.slice(i+1).some(([x,y])=>a<y&&x<b));
  $("overlap").hidden=!conflict;
  $("overlap").textContent="Termine überschneiden sich.";
  $("free-toggle").setAttribute("aria-pressed", String(freeShown));
  $("free-toggle").textContent = freeShown ? "Freie Zeit ausblenden" : "Freie Zeit anzeigen";
  $("free-time").hidden = !freeShown;
  if (freeShown) {
    const free = freeSlots(selected, data.events);
    const lines = free.slots.map((s) => T.element("li", "", `${s.from}–${s.to} Uhr frei`));
    if (!lines.length) lines.push(T.element("li", "", "Keine freie Zeit von 08 bis 20 Uhr (mindestens 30 Minuten)."));
    if (free.uncertain.length) {
      const names = free.uncertain.map((e) => e.title).join(", ");
      lines.push(T.element("li", "free-unsure", `Unsicher: ${names} (ganztägig oder ohne Endzeit, nicht berücksichtigt).`));
    }
    $("free-list").replaceChildren(...lines);
  }
  $("day-add").hidden = selected < todos.today;
  $("day-events").replaceChildren(...dayEvents.map(e=>eventItem(e,true)));
  dayList.render(dayItems, todos.today);
  $("day-empty").hidden = dayItems.length > 0;
  $("day-empty").textContent = "Keine To-dos für diesen Tag.";

  const later = open.filter((item) => item.day > todos.today);
  $("later-card").hidden = later.length === 0;
  laterList.render(later, todos.today);

  $("upcoming").replaceChildren(...upcoming.map(e=>eventItem(e)));
  $("upcoming-empty").hidden = upcoming.length > 0;
  $("past-box").hidden = past.length === 0;
  $("past-summary").textContent = `${past.length} ${past.length === 1 ? "vergangener Termin" : "vergangene Termine"}`;
  $("past").replaceChildren(...past.map(e=>eventItem(e)));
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
  const suffix=event.google?" in Prod Lock und in Google Kalender":"";
  if (!confirm(`„${event.title}“${suffix} löschen?`)) return;
  try {
    data = await call(`/termine/${event.id}/delete`, {sync:!!event.google,revision:event.revision});
    $("editor").close();
    render();
    refreshSync();
  } catch (error) {
    $("form-error").textContent=error.message;
    $("form-error").hidden=false;
  }
}

async function load() {
  try {
    data = await call("/termine/data");
    $("t-time").parentElement.hidden = !data.supports_time;
    $("t-until").parentElement.hidden = !data.supports_time;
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
  $("filter-kind").append(...Object.entries(data.kinds).map(([v,label])=>new Option(label,v)));
  const wanted = new URLSearchParams(location.search).get("day") || "";
  select(/^\d{4}-\d{2}-\d{2}$/.test(wanted) ? wanted : data.todos.today);
}

function moveMonth(step) {
  if(view==="week")return select(T.addDays(selected,7*step));
  const moved = new Date(month.year, month.month + step, 1);
  moved.setDate(Math.min(T.parse(selected).getDate(),new Date(moved.getFullYear(),moved.getMonth()+1,0).getDate()));
  select(T.isoOf(moved));
}

$("month-prev").addEventListener("click", () => moveMonth(-1));
$("month-next").addEventListener("click", () => moveMonth(1));
$("month-today").addEventListener("click", () => select(data.todos.today));
// Navigation only: jumps to the day of the next running or upcoming event, or explains that there is none.
$("month-next-event").addEventListener("click", () => {
  const found = nextEventFocus(data.events, data.todos.today, new Date().toTimeString().slice(0, 5));
  if (!found) {
    $("next-status").textContent = "Keine laufenden oder kommenden Termine.";
    return;
  }
  $("next-status").textContent = `Nächster Termin: ${found.event.title}, ${T.shortDate(found.day)}`;
  select(found.day);
});
// A template copies only title, kind, location and times into a new local entry; never id, revision, Google link, sharing or note.
function openEvent(event=null,template=null){
  editing=event;
  $("form").reset();
  $("editor-title").textContent=event?"Termin bearbeiten":template?"Neuer Termin aus Vorlage":"Neuer Termin";
  $("save-event").textContent=event?"Speichern":"Hinzufügen";
  $("delete-event").hidden=!event;
  $("form-error").hidden=true;
  $("t-title").maxLength=event?250:120;
  const source=event||template;
  for(const key of ["title","date","time","end","kind","location","note"]){
    const copied=key==="note"&&!event?"":source?.[key];
    $("t-"+key).value=copied||(key==="date"?selected:key==="kind"?"frist":"");
  }
  $("t-until").value=source?.end_time||"";
  $("share-row").hidden=!sync.connected&&!event?.google;
  $("t-sync").checked=!!event?.google;
  $("t-sync").disabled=!!event?.google;
  $("share-text").textContent = event?.google ? "Mit Google verknüpft" + (event.calendar ? " · " + event.calendar : "")
    : "Mit Google synchronisieren" + (sync.desktop ? "" : " · Hauptkalender");
  const destinations = sync.destinations || [];
  $("t-destination").replaceChildren(...destinations.map(d => new Option(d.name, d.key, d.primary, d.primary)));
  showShare();
  if(event?.google&&!sync.connected){
    $("form-error").textContent="Bitte zuerst am PC wieder mit Google verbinden.";
    $("form-error").hidden=false;
  }
  $("editor").showModal();
}
$("editor").addEventListener("close", () => { if (needsRefresh) refreshSync(); });
function showShare(){
  $("share-info").hidden=!$("t-sync").checked;
  $("destination-row").hidden=!$("t-sync").checked||!!editing?.google||!$("t-destination").options.length;
}
$("t-sync").onchange=showShare;
document.querySelector(".planner").addEventListener("keydown", event => {
  const offset = {ArrowLeft:-1, ArrowRight:1, ArrowUp:-7, ArrowDown:7}[event.key];
  const day = event.target.dataset.day;
  if (!day || !offset) return;
  event.preventDefault();
  select(T.addDays(day, view === "week" ? Math.sign(offset) : offset));
  const grid = view === "week" ? $("week-grid") : $("calendar");
  grid.querySelector(`[data-day="${selected}"]`)?.focus();
});
$("month-view").onclick=()=>{view="month";saveView(view);renderCalendar();};
$("week-view").onclick=()=>{view="week";saveView(view);renderCalendar();};
$("free-toggle").onclick=()=>{freeShown=!freeShown;render();};
$("find-event").oninput=search;
$("filter-kind").onchange=search;
$("filter-range").onchange=search;
$("find-reset").onclick=()=>{
  $("find-event").value="";
  $("filter-kind").value="";
  $("filter-range").value="";
  search();
  $("find-event").focus();
};
$("add").onclick=$("day-new").onclick=()=>openEvent();
$("cancel").onclick=()=>$("editor").close();
$("delete-event").onclick=()=>removeEvent(editing);
$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("form-error").hidden = true;
  const date = $("t-date").value;
  $("save-event").disabled=true;
  try {
    data = await call(editing?`/termine/${editing.id}/edit`:"/termine", {
      title: $("t-title").value, date,
      end: $("t-end").value || null, time: $("t-time").value || null, end_time:$("t-until").value||null,
      kind: $("t-kind").value, location:$("t-location").value, note: $("t-note").value,
      sync:$("t-sync").checked, revision:editing?.revision,
      destination:$("destination-row").hidden?undefined:$("t-destination").value,
    });
    $("editor").close();
    select(date);
    refreshSync();
  } catch (error) {
    $("form-error").textContent = error.message;
    $("form-error").hidden = false;
  } finally {$("save-event").disabled=false;}
});

function renderSync(){
  const {connected,busy,configured,authorized,preview,error,pending,conflicts=[],desktop}=sync;
  const btn=$("sync-submit"), list=$("google-list");
  const disconnect=$("disconnect");
  $("google").dataset.state=error||conflicts.length?"warn":connected?"ok":"off";
  $("sync-label").textContent=error?"Sync prüfen":conflicts.length?"Konflikte prüfen":busy?"Verbindung läuft …":
    pending?`${pending} ausstehend`:connected?"Google verbunden":"Google Kalender";
  const failed=sync.failed?.length?" Betroffen: "+sync.failed.join(", "):"";
  $("sync-error").textContent=actionError||(error?error+failed:"");
  $("sync-error").hidden=!(actionError||error);
  $("setup-steps").hidden=!desktop||configured||busy||authorized;
  $("sync-options").hidden=!desktop||!authorized||connected;
  $("sync-policy").hidden=!desktop;
  disconnect.hidden=!desktop||!(authorized||busy);
  disconnect.disabled=busy&&connected;
  disconnect.textContent=busy&&!connected?"Abbrechen":"Trennen";
  btn.hidden=!desktop||(!configured&&!authorized);
  btn.disabled=!!busy;
  let message="Für die erste Anmeldung brauchst du einen Google-Desktop-Client.";
  if(connected){
    btn.textContent="Jetzt abgleichen";
    btn.dataset.action="sync";
    message=(sync.name||"Google Kalender")+" · "+(sync.last?"Zuletzt "+new Date(sync.last).toLocaleString("de-DE"):"Erster Abgleich")+
      ". Automatisch alle fünf Minuten, neue Kalender kommen automatisch dazu. Geteilte und abonnierte Kalender, Serien, Einladungen und besondere Terminarten sind schreibgeschützt.";
  }else if(authorized){
    message="Alle Kalender des Kontos werden gemeinsam verbunden. Die Vorschau verändert keine Termine.";
    const names=sync.calendars||[];
    const values=JSON.stringify(names);
    if(list.dataset.values!==values){
      list.replaceChildren(...names.map(name=>T.element("li","",name)));
      list.dataset.values=values;
    }
    $("calendar-count").textContent=`${names.length} Kalender:`;
    const ready=!!preview;
    btn.textContent=ready?`Alle ${preview.calendars} Kalender synchronisieren`:"Vorschau für alle Kalender laden";
    btn.dataset.action=ready?"activate":"preview";
    $("preview-text").textContent=ready?
      `${preview.count} Termine aus ${preview.calendars} Kalendern ab ${T.shortDate(preview.from)} bis vor ${T.shortDate(preview.until)}. Lokale Termine bleiben privat, bis du sie einzeln freigibst.`+
      (preview.failed.length?` Noch nicht lesbar (wird erneut versucht): ${preview.failed.join(", ")}.`:""):"";
  }else{
    btn.textContent="Mit Google anmelden";
    btn.dataset.action="connect";
    if(configured)message="Die Anmeldung öffnet sich im Standardbrowser deines PCs.";
  }
  if(busy)message=authorized?"Kalender wird abgeglichen …":"Bitte die Google-Anmeldung im Browser abschließen.";
  if(!desktop)message+=" Die Verbindung verwaltest du auf dem PC.";
  if(pending)message+=` ${pending} Änderungen warten auf den Abgleich mit dem zugehörigen Kalender.`;
  if ($("sync-state").textContent !== message) $("sync-state").textContent = message;
  const conflictKey = JSON.stringify([sync.version, busy, conflicts]);
  if ($("conflicts").dataset.rendered === conflictKey) return;
  $("conflicts").dataset.rendered = conflictKey;
  $("conflicts").replaceChildren(...conflicts.map(c=>{
    const box=T.element("section","conflict");
    const describe=e=>e?[e.title,rangeText(e),e.location].filter(Boolean).join(" · "):"Gelöscht";
    box.append(T.element("h3","",c.remote ? "Beide Seiten wurden geändert" : "In Google gelöscht"),
      T.element("p","",`Lokal · ${c.deleting?"Löschen · ":""}${describe(c.local)}`),
      T.element("p","",`Google · ${describe(c.remote)}`));
    const actions=T.element("div","form-actions");
    for(const [choice,label] of [["both","Lokale Kopie behalten"],["google","Google übernehmen"],
      ["local",c.deleting?"Auch in Google löschen":"Google überschreiben"]]){
      if(choice==="local"&&(!c.writable||!c.remote||c.remote.readonly))continue;
      const button=T.element("button","secondary",choice==="google"&&!c.remote?"Auch lokal löschen":label);
      button.disabled=busy;
      button.onclick=()=>{if(confirm(button.textContent+"?"))changeSync("resolve",{choice,id:c.local.id,version:sync.version});};
      actions.append(button);
    }
    box.append(actions);
    return box;
  }));
}

async function refreshSync(action=null,extra={}){
  clearTimeout(syncTimer);
  const number=++requestNumber;
  try{
    const next=await (action?call("/calendar/google",{action,...extra}):call("/calendar/status"));
    if(number!==requestNumber)return;
    needsRefresh ||= sync.version !== undefined && next.version !== sync.version;
    sync=next;
    renderSync();
    if (needsRefresh && !$("editor").open && !document.querySelector(".agenda input:focus")) {
      needsRefresh = false;
      await load();
    }
  }catch(error){
    if (action) actionError = error.message;
    $("sync-error").textContent=error.message;
    $("sync-error").hidden=false;
    $("sync-submit").disabled=false;
    $("google").dataset.state="warn";
  }finally{
    if(number===requestNumber&&!document.hidden)syncTimer=setTimeout(()=>refreshSync(),sync.busy||(sync.connected&&sync.pending&&!sync.conflicts?.length)||$("google-panel").open?2200:30000);
  }
}
function changeSync(action,params){
  actionError = "";
  $("sync-submit").disabled=true;
  return refreshSync(action,params);
}
function openGoogle(){
  actionError = "";
  $("google-panel").showModal();
  refreshSync();
}
$("google").onclick=openGoogle;
$("sync-close").onclick=()=>$("google-panel").close();
$("check-client").onclick=async()=>{
  await refreshSync();
  if(!sync.configured)$("sync-state").textContent="Datei noch nicht gefunden. Ordner und Dateiendung prüfen.";
};
$("sync-submit").onclick=()=>changeSync($("sync-submit").dataset.action,{});
$("disconnect").onclick=()=>{
  if(confirm("Verbindung beenden? Gespeicherte Termine bleiben lokal erhalten."))changeSync("disconnect");
};
document.addEventListener("visibilitychange",()=>{
  if(!document.hidden){load();refreshSync();}
  else clearTimeout(syncTimer);
});
refreshSync();

load();
