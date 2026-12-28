const API = PLOCK.api;
const WEEKDAYS = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
const STRIP_DAYS = 84;
const $ = (id) => document.getElementById(id);

let data = null;

function parse(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
}

function germanDate(iso) {
  const date = parse(iso);
  return `${WEEKDAYS[date.getDay()]} ${String(date.getDate()).padStart(2, "0")}.${String(date.getMonth() + 1).padStart(2, "0")}.${date.getFullYear()}`;
}

function rangeText(event) {
  const start = germanDate(event.date) + (event.time ? `, ${timeText(event)}` : "");
  return event.end ? `${start} – ${germanDate(event.end)}` : start;
}

function timeText(event) {
  return `${event.time}${event.until ? `–${event.until}` : ""} Uhr`;
}

// The same rule as dayplan.takes_place, for the day chosen in the calendar.
function weeklyOn(iso) {
  return data.weekly.filter((event) => event.date <= iso && (!event.end || iso <= event.end) && parse(event.date).getDay() === parse(iso).getDay()
    && !(event.skip || []).includes(iso) && !data.holidays.includes(iso));
}

function weeklyItem(event) {
  const item = document.createElement("li");
  item.className = "event";
  const when = document.createElement("span");
  when.className = "when";
  const weekday = document.createElement("strong");
  weekday.textContent = WEEKDAYS[parse(event.date).getDay()];
  when.append(weekday);
  const body = document.createElement("div");
  const chip = document.createElement("span");
  chip.className = "chip";
  chip.style.setProperty("--kind", kindColor(event.kind));
  chip.textContent = data.kinds[event.kind] || event.kind;
  const title = document.createElement("h3");
  title.textContent = event.title;
  const text = document.createElement("p");
  text.className = "note";
  text.textContent = [timeText(event), event.date > data.today && `ab ${germanDate(event.date)}`, event.end && `bis ${germanDate(event.end)}`,
    event.note].filter(Boolean).join(" · ");
  body.append(chip, title, text);
  for (const day of (event.skip || []).filter((iso) => iso >= data.today)) {
    const line = document.createElement("p");
    line.className = "note";
    const back = document.createElement("button");
    back.type = "button";
    back.className = "quiet";
    back.textContent = "Findet doch statt";
    back.addEventListener("click", () => skipWeekly(event, day));
    line.append(`Fällt am ${germanDate(day)} aus `, back);
    body.append(line);
  }
  if (selectedDay) {
    const skip = document.createElement("button");
    skip.type = "button";
    skip.className = "quiet";
    skip.textContent = "Fällt an diesem Tag aus";
    skip.addEventListener("click", () => skipWeekly(event, selectedDay));
    body.append(skip);
  }
  const actions = document.createElement("div");
  actions.className = "actions";
  actions.append(removeButton(event));
  item.append(when, body, actions);
  return item;
}

async function skipWeekly(event, day) {
  try {
    data = await call(`/termine/${event.id}/skip`, { day });
    render();
  } catch (error) {
    alert(error.message);
  }
}

function removeButton(event) {
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "quiet danger";
  remove.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M9 6V3.5h6V6M6 6l1 14h10l1-14M10 10v6m4-6v6"/></svg>';
  remove.title = "Termin löschen";
  remove.setAttribute("aria-label", event.title + " löschen");
  remove.addEventListener("click", () => removeEvent(event));
  return remove;
}

function countdown(event) {
  if (event.state === "running") {
    if (!event.end) return "heute";
    return event.end_days === 0 ? "läuft, endet heute" : `läuft noch ${event.end_days} ${event.end_days === 1 ? "Tag" : "Tage"}`;
  }
  if (event.state === "past") {
    const ago = -event.end_days;
    return ago === 1 ? "gestern" : `vor ${ago} Tagen`;
  }
  if (event.days === 1) return "morgen";
  return `in ${event.days} Tagen`;
}

function kindColor(kind) {
  return `var(--kind-${kind}, var(--muted))`;
}

function eventItem(event) {
  const item = document.createElement("li");
  item.className = `event ${event.state}`;
  const when = document.createElement("time");
  when.className = "when";
  when.dateTime = event.date;
  const start = parse(event.date);
  const number = document.createElement("strong");
  number.textContent = start.getDate();
  when.append(number, start.toLocaleDateString("de-DE", { month: "short" }).replace(".", ""));

  const body = document.createElement("div");
  const chip = document.createElement("span");
  chip.className = "chip";
  chip.style.setProperty("--kind", kindColor(event.kind));
  chip.textContent = data.kinds[event.kind] || event.kind;
  const title = document.createElement("h3");
  title.textContent = event.title;
  const date = document.createElement("p");
  date.className = "note";
  date.textContent = rangeText(event);
  const timing = document.createElement("span");
  timing.className = "countdown";
  timing.textContent = countdown(event);
  body.append(chip, timing, title, date);
  if (event.tz && event.time) {
    const zone = document.createElement("p");
    zone.className = "note";
    zone.textContent = `Uhrzeit hier, eingeladen in Zeitzone ${event.tz}`;
    body.append(zone);
  }
  if (event.note) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = event.note;
    body.append(note);
  }

  if (event.sources?.length) {
    const origin = document.createElement("p");
    origin.className = "note origin";
    origin.textContent = "Abgeglichen aus " + event.sources.map(sourceName).join(", ");
    body.append(origin);
  }

  const actions = document.createElement("div");
  actions.className = "actions";
  if (event.id) actions.append(removeButton(event));
  item.append(when, body, actions);
  return item;
}

function sourceName(source) {
  const [type, name] = source.split(/:(.*)/s);
  return `${type === "mail" ? "Mail" : "Kalender"} ${name}`;
}

const clockFormat = new Intl.DateTimeFormat("de-DE", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function when(iso) {
  return iso ? clockFormat.format(new Date(iso)) + " Uhr" : "noch nie";
}

function renderSync() {
  const sync = data.sync;
  $("sync").hidden = !sync;
  if (!sync) return;
  if (!sync.configured) {
    $("sync-text").textContent = "Kein Abgleich eingerichtet (data/termine_quellen.json, siehe README).";
    $("sync-now").hidden = true;
    $("sync-errors").hidden = true;
    $("proposals").hidden = true;
    return;
  }
  $("sync-now").hidden = false;
  const failed = sync.sources.filter((source) => source.error);
  const ok = sync.sources.filter((source) => !source.error).map((source) => source.name);
  $("sync-text").textContent = `Letzter Abgleich ${when(sync.last_run)}` + (ok.length ? ` · ${ok.join(", ")} ok` : "");
  $("sync-errors").hidden = failed.length === 0;
  $("sync-errors").replaceChildren(...failed.map((source) => {
    const item = document.createElement("li");
    item.className = "error";
    const last = source.ok_at ? `, zuletzt erfolgreich ${when(source.ok_at)}` : "";
    item.textContent = `${source.name}: fehlgeschlagen ${when(source.error_at)}${last}. ${source.error}`;
    return item;
  }));
  $("proposals").hidden = selectedDay !== null || sync.proposals.length === 0;
  $("proposal-list").replaceChildren(...sync.proposals.map(proposalItem));
}

function proposalItem(proposal) {
  const item = document.createElement("li");
  item.className = "event proposal";
  const start = parse(proposal.date);
  const day = document.createElement("time");
  day.className = "when";
  day.dateTime = proposal.date;
  const number = document.createElement("strong");
  number.textContent = start.getDate();
  day.append(number, start.toLocaleDateString("de-DE", { month: "short" }).replace(".", ""));

  const body = document.createElement("div");
  const title = document.createElement("h3");
  title.textContent = proposal.title;
  const date = document.createElement("p");
  date.className = "note";
  date.textContent = rangeText(proposal) + (proposal.sender ? ` · von ${proposal.sender}` : "");
  const kind = document.createElement("select");
  kind.setAttribute("aria-label", "Art");
  kind.append(...Object.entries(data.kinds).map(([value, label]) => new Option(label, value, false, value === proposal.kind)));
  const take = document.createElement("button");
  take.type = "button";
  take.textContent = "Übernehmen";
  take.addEventListener("click", () => answerProposal(proposal, "accept", { kind: kind.value }));
  const drop = document.createElement("button");
  drop.type = "button";
  drop.className = "quiet";
  drop.textContent = "Verwerfen";
  drop.addEventListener("click", () => answerProposal(proposal, "dismiss", {}));
  const row = document.createElement("div");
  row.className = "proposal-actions";
  row.append(kind, take, drop);
  body.append(title, date, row);
  item.append(day, body);
  return item;
}

async function answerProposal(proposal, answer, body) {
  try {
    data = await call(`/termine/vorschlaege/${proposal.id}/${answer}`, body);
    render();
  } catch (error) {
    alert(error.message);
  }
}

$("sync-now").addEventListener("click", async () => {
  const button = $("sync-now");
  button.disabled = true;
  button.textContent = "Gleicht ab …";
  try {
    data = await call("/termine/sync", {});
    render();
  } catch (error) {
    alert(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Jetzt abgleichen";
  }
});

let month = null;
let selectedDay = null;
const monthFormat = new Intl.DateTimeFormat("de-DE", { month: "long", year: "numeric" });

function firstOfMonth(iso) {
  const date = parse(iso);
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

function onDay(iso) {
  return data.events.filter((event) => event.date <= iso && (event.end || event.date) >= iso);
}

function chooseDay(iso) {
  selectedDay = iso;
  for (const cell of $("calendar").querySelectorAll("button")) {
    cell.setAttribute("aria-pressed", String(cell.dataset.day === iso));
  }
  renderAgenda();
}

function drawMonth() {
  const grid = $("calendar");
  $("month").textContent = monthFormat.format(month);
  grid.replaceChildren();
  for (let i = 1; i <= 7; i++) {
    const label = document.createElement("span");
    label.className = "weekday";
    label.textContent = WEEKDAYS[i % 7];
    grid.append(label);
  }

  const year = month.getFullYear();
  const index = month.getMonth();
  const lead = (month.getDay() + 6) % 7;
  const last = new Date(year, index + 1, 0).getDate();
  for (let day = 1 - lead; day <= Math.ceil((lead + last) / 7) * 7 - lead; day++) {
    const date = new Date(year, index, day);
    const iso = [year, String(index + 1).padStart(2, "0"), String(day).padStart(2, "0")].join("-");
    if (day < 1 || day > last) {
      const blank = document.createElement("span");
      blank.className = "other-month";
      blank.textContent = date.getDate();
      blank.setAttribute("aria-hidden", "true");
      grid.append(blank);
      continue;
    }
    const cell = document.createElement("button");
    cell.type = "button";
    cell.dataset.day = iso;
    cell.setAttribute("aria-pressed", String(selectedDay === iso));
    if (iso === data.today) cell.setAttribute("aria-current", "date");
    const number = document.createElement("span");
    number.className = "number";
    number.textContent = day;
    const events = onDay(iso);
    cell.title = [germanDate(iso), ...events.map((event) => event.title)].join(", ");
    cell.setAttribute("aria-label", cell.title);
    const markers = document.createElement("span");
    markers.className = "markers";
    for (const event of events.slice(0, 2)) {
      const marker = document.createElement("span");
      marker.style.setProperty("--kind", kindColor(event.kind));
      marker.textContent = event.title;
      markers.append(marker);
    }
    if (events.length > 2) {
      const more = document.createElement("small");
      more.textContent = "+" + (events.length - 2);
      markers.append(more);
    }
    cell.append(number, markers);
    cell.addEventListener("click", () => {
      chooseDay(selectedDay === iso ? null : iso);
      if (selectedDay && window.matchMedia("(max-width: 899px)").matches) {
        $("agenda").scrollIntoView({ block: "nearest" });
      }
    });
    grid.append(cell);
  }
}

function shiftMonth(delta) {
  month = new Date(month.getFullYear(), month.getMonth() + delta, 1);
  selectedDay = null;
  drawMonth();
  renderAgenda();
}

function openEditor(iso) {
  $("form-error").hidden = true;
  $("t-date").value = iso;
  $("editor").showModal();
}

$("prev").addEventListener("click", () => shiftMonth(-1));
$("next").addEventListener("click", () => shiftMonth(1));
$("today").addEventListener("click", () => {
  month = firstOfMonth(data.today);
  shiftMonth(0);
});
$("reset-day").addEventListener("click", () => chooseDay(null));
$("add").addEventListener("click", () => openEditor(selectedDay || data.today));
$("add-day").addEventListener("click", () => openEditor(selectedDay));
$("cancel").addEventListener("click", () => $("editor").close());
$("editor").addEventListener("close", () => {
  $("form").reset();
  labelEnd();
});
function labelEnd() {
  $("t-end-label").textContent = $("t-weekly").checked ? "Zum letzten Mal am (optional)" : "Letzter Tag (optional)";
}
$("t-weekly").addEventListener("change", labelEnd);

// Tapping a dot names the event below the strip (hover titles don't exist on touch).
function showStripCaption(dot, events) {
  for (const other of $("strip").querySelectorAll(".strip-dot")) {
    other.setAttribute("aria-pressed", String(other === dot));
  }
  const caption = $("strip-caption");
  caption.replaceChildren(...events.map((event) => {
    const line = document.createElement("span");
    const when = document.createElement("strong");
    when.textContent = countdown(event);
    line.append(when, ` · ${event.title} · ${rangeText(event)}`);
    return line;
  }));
  caption.classList.remove("placeholder");
}

function renderStrip() {
  const strip = $("strip");
  strip.replaceChildren();
  $("strip-caption").textContent = "Tippe auf einen Punkt, um den Termin zu sehen.";
  $("strip-caption").classList.add("placeholder");
  const today = parse(data.today);
  const position = (iso) => ((parse(iso) - today) / 86400000 / STRIP_DAYS) * 100;
  const axis = document.createElement("div");
  axis.className = "strip-axis";
  strip.append(axis);
  // A tick on every Monday. On narrow screens only every other one is labelled.
  let week = 0;
  for (let offset = 0; offset <= STRIP_DAYS; offset++) {
    const day = new Date(today);
    day.setDate(day.getDate() + offset);
    if (day.getDay() !== 1) continue;
    const tick = document.createElement("div");
    tick.className = `strip-week${week++ % 2 ? " minor" : ""}`;
    tick.style.left = `${(offset / STRIP_DAYS) * 100}%`;
    const label = document.createElement("span");
    label.textContent = `${day.getDate()}.${day.getMonth() + 1}.`;
    tick.append(label);
    strip.append(tick);
  }
  const groups = new Map();
  for (const event of data.events) {
    const start = Math.max(0, position(event.date));
    const end = Math.min(100, position(event.end || event.date));
    if (end < 0 || start > 100) continue;
    if (event.end) {
      const range = document.createElement("div");
      range.className = "strip-range";
      range.style.left = `${start}%`;
      range.style.width = `${Math.max(0.5, end - start)}%`;
      range.style.background = kindColor(event.kind);
      range.title = `${event.title}: ${rangeText(event)}`;
      strip.append(range);
    }
    // Events starting on the same day share one target, including ongoing events at day zero.
    if (!groups.has(start)) groups.set(start, []);
    groups.get(start).push(event);
  }
  for (const [start, events] of groups) {
    const dot = document.createElement("button");
    dot.type = "button";
    dot.className = "strip-dot";
    dot.style.left = `${start}%`;
    if (events.length === 1) {
      dot.style.background = kindColor(events[0].kind);
    } else {
      dot.classList.add("multiple");
      dot.textContent = events.length;
    }
    const text = events.map((event) => `${event.title}: ${rangeText(event)} (${countdown(event)})`).join(", ");
    dot.title = text;
    dot.setAttribute("aria-label", text);
    dot.setAttribute("aria-pressed", "false");
    dot.addEventListener("click", () => showStripCaption(dot, events));
    strip.append(dot);
  }
  const marker = document.createElement("div");
  marker.className = "strip-today";
  marker.style.left = "0";
  const label = document.createElement("span");
  label.textContent = "heute";
  marker.append(label);
  strip.append(marker);
}

function renderAgenda() {
  const upcoming = data.events.filter((event) => event.state !== "past");
  const past = data.events.filter((event) => event.state === "past").reverse();
  const visible = selectedDay ? onDay(selectedDay) : upcoming;
  $("agenda-title").textContent = selectedDay
    ? parse(selectedDay).toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "long" })
    : "Anstehend";
  $("reset-day").hidden = !selectedDay;
  $("add-day").hidden = !selectedDay;
  const weekly = selectedDay ? weeklyOn(selectedDay) : data.weekly;
  $("weekly-box").hidden = weekly.length === 0;
  $("weekly").replaceChildren(...weekly.map(weeklyItem));
  $("empty").hidden = visible.length > 0 || Boolean(selectedDay && weekly.length);
  $("empty").textContent = selectedDay ? "Keine Termine an diesem Tag." : "Keine anstehenden Termine.";
  $("upcoming").replaceChildren(...visible.map(eventItem));
  if (data.sync?.configured) $("proposals").hidden = Boolean(selectedDay) || data.sync.proposals.length === 0;
  $("past-box").hidden = Boolean(selectedDay) || past.length === 0;
  $("past-summary").textContent = past.length === 1 ? "1 vergangener Termin" : past.length + " vergangene Termine";
  $("past").replaceChildren(...past.map(eventItem));
}

function render() {
  const upcoming = data.events.filter((event) => event.state !== "past");
  $("summary").textContent = upcoming.length === 1 ? "1 anstehender Termin" : upcoming.length + " anstehende Termine";
  // Start with the next appointment in view, even across a year boundary.
  if (!month) month = firstOfMonth(upcoming[0]?.date > data.today ? upcoming[0].date : data.today);
  drawMonth();
  renderSync();
  renderAgenda();
  renderStrip();
}

async function call(path, body) {
  const response = await fetch(`${API}${path}`, body === undefined ? { cache: "no-store" } : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error);
  return payload;
}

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
  } catch (error) {
    $("summary").textContent = "";
    $("load-error").textContent = `Termine nicht erreichbar: ${error.message}`;
    $("load-error").hidden = false;
    return;
  }
  $("content").hidden = false;
  $("add").disabled = false;
  $("t-kind").replaceChildren(...Object.entries(data.kinds).map(([value, label]) => new Option(label, value)));
  render();
}

$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("form-error").hidden = true;
  try {
    data = await call("/termine", {
      title: $("t-title").value,
      date: $("t-date").value,
      end: $("t-end").value || null,
      time: $("t-time").value,
      until: $("t-until").value,
      weekly: $("t-weekly").checked,
      kind: $("t-kind").value,
      note: $("t-note").value,
    });
    selectedDay = $("t-date").value;
    month = firstOfMonth(selectedDay);
    $("editor").close();
    render();
  } catch (error) {
    $("form-error").textContent = error.message;
    $("form-error").hidden = false;
  }
});

load();
