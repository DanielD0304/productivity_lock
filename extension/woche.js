// The week page. The service counts, settles the draw and keeps the pots; this page only shows them.
const $ = (id) => document.getElementById(id);
const DAY_NAMES = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"];
const MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const TIER_TINTS = ["color-mix(in srgb, var(--ink) 24%, var(--ground))", "color-mix(in srgb, var(--ink) 54%, var(--ground))", "var(--ink)"];
const POT_STYLE = { ziel: ["var(--t-blue)", "bag"], spass: ["var(--t-amber)", "star"] };
const GLYPHS = {
  bag: '<path d="M5.5 8.5h13l-.8 11H6.3zM9 8.5V7a3 3 0 0 1 6 0v1.5"/>',
  star: '<path d="M12 4.5l2.2 4.7 5 .7-3.6 3.6.9 5.1-4.5-2.5-4.5 2.5.9-5.1-3.6-3.6 5-.7z"/>',
  swap: '<path d="M5 9h13M14.5 5.5L18 9l-3.5 3.5M19 15H6M9.5 11.5L6 15l3.5 3.5"/>',
  gift: '<rect x="4.5" y="9" width="15" height="10.5" rx="1.8"/><path d="M12 9v10.5M4.5 13h15M12 9C9 9 7.5 7.8 8 6.3S11 5 12 9c1-4 3.5-4.2 4-2.7S15 9 12 9z"/>',
};
const POLL_MS = 60000;
const SPIN_MS = 4200;
const RADIUS = 264;

let data = null;
let drawn = null; // What the page was last drawn from.
let busy = false; // A change or the draw is under way.
let holding = false; // A fresh win stays in the ring until it is taken.
let version = 0; // An answer that started before the last click must not overwrite it.
let reviewRun = 0; // Identifies the latest copy attempt.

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

function el(tag, className = "", ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

function svg(tag, attributes, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

function button(text, className, action) {
  const node = el("button", className, text);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

const parse = (iso) => new Date(`${iso}T12:00:00`);
function shift(iso, days) {
  const date = parse(iso);
  date.setDate(date.getDate() + days);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
const euros = (amount) => `${amount.toLocaleString("de-DE", { minimumFractionDigits: Number.isInteger(amount) ? 0 : 2, maximumFractionDigits: 2 })} €`;
const label = (prize) => prize.gift ?? euros(prize.euro);
const duration = PLOCK.duration;
const tintOf = (subject) => PLOCK.SUBJECT_TINTS[subject.slot % PLOCK.SUBJECT_TINTS.length];
const daySeconds = (parts) => Object.values(parts).reduce((a, b) => a + b, 0);
const needsPot = (draw) => Boolean(draw) && draw.won.euro !== undefined && !draw.pot;

// Ring

function point(share, radius = RADIUS) {
  const angle = (share * 2 - 0.5) * Math.PI;
  return [320 + radius * Math.cos(angle), 320 + radius * Math.sin(angle)].map((n) => n.toFixed(2));
}

function arc(from, to, stroke, className = "") {
  const d = `M${point(from).join(" ")}A${RADIUS} ${RADIUS} 0 ${to - from > 0.5 ? 1 : 0} 1 ${point(to).join(" ")}`;
  const path = svg("path", { d, class: className });
  path.style.stroke = stroke;
  return path;
}

// One lap is the goal. Past it the ring runs over itself, and its tip casts a shadow on the first lap.
function weekRing() {
  const share = data.seconds / data.goal_seconds;
  const lap = { cx: 320, cy: 320, r: RADIUS };
  const group = svg("g", {}, svg("circle", { class: "track", ...lap }));
  if (share < 1) {
    if (share > 0) group.append(arc(0, Math.max(0.0005, share), "var(--go)"));
    return group;
  }
  group.append(svg("circle", { class: "turn", ...lap }));
  const over = Math.min(share - 1, 0.97);
  if (over > 0.01) {
    const band = svg("mask", { id: "band", maskUnits: "userSpaceOnUse", x: 0, y: 0, width: 640, height: 640 }, svg("circle", { ...lap, fill: "none", stroke: "#fff", "stroke-width": 58 }));
    const [cx, cy] = point(over);
    const tip = svg("circle", { class: "tip", cx, cy, r: 29 });
    group.append(band, svg("g", { mask: "url(#band)" }, tip), arc(0, over, "color-mix(in srgb, var(--go) 86%, #fff)"));
  }
  return group;
}

function wheel(parts, at, won) {
  const isWon = (part) => won && part.from === won.from;
  const [cx, cy] = point(at);
  return svg("g", {},
    ...parts.map((part) => {
      // The round ends reach over, so each part stops short; a thin one is left as a dot.
      const center = (part.from + part.to) / 2;
      const half = Math.max(0.0005, (part.to - part.from) / 2 - 0.0175);
      return arc(center - half, center + half, isWon(part) ? "var(--go)" : TIER_TINTS[part.tier], "seg");
    }),
    ...parts.map((part) => {
      const [x, y] = point((part.from + part.to) / 2, 228);
      const side = (x - 320) / 228;
      const anchor = side > 0.35 ? "end" : side < -0.35 ? "start" : "middle";
      const name = label(part);
      return svg("text", { class: `prize${isWon(part) ? " hit" : ""}`, x, y, "text-anchor": anchor, "dominant-baseline": "central" },
        name.length > 18 ? `${name.slice(0, 17)}…` : name);
    }),
    svg("circle", { class: "ball", r: 16, cx, cy }));
}

function center(...children) {
  const box = el("div", "mid", ...children);
  box.setAttribute("aria-live", "polite");
  return box;
}

function middle() {
  if (needsPot(data.draw)) {
    const choices = Object.entries(data.pots).map(([pot, { title }]) =>
      button(title, "secondary", () => act(() => call("/woche/pot", { week: data.week, pot }), true)));
    return center(el("p", "word", label(data.draw.won)), el("p", "unit", "Wohin damit?"), el("div", "act", ...choices));
  }
  const total = duration(data.seconds);
  const number = el("p", "num", total);
  number.classList.toggle("long", total.length > 7);
  if (data.draw) return center(number, el("p", "unit", "Fachzeit"));
  if (data.reached) {
    const percent = Math.floor(100 * data.seconds / data.goal_seconds);
    return center(number, el("p", "unit", `${percent} % vom Ziel`),
      el("div", "act", button("Drehen", "", spin)), button("Chancen", "quiet", showOdds));
  }
  const goal = duration(data.goal_seconds);
  const box = center(number, el("p", "unit", `von ${goal}`));
  if (data.current && !data.seconds) {
    const start = el("a", "primary", "Pomodoro starten");
    start.href = `${PLOCK.api}/pomodoro`;
    box.append(el("div", "act", start));
  }
  if (data.current) box.append(button("Was gibt es zu gewinnen?", "quiet", showOdds));
  return box;
}

function drawRing(content, inside, enter = false) {
  if (enter) content.classList.add("enter");
  $("ring").replaceChildren(svg("svg", { viewBox: "0 0 640 640", "aria-hidden": "true" }, content), inside);
}

// Right side

function headline() {
  const { draw, current, seconds, goal_seconds: goal } = data;
  if (draw) return `${label(draw.won)} gewonnen.`;
  if (!seconds) return current ? "Die Woche ist noch leer." : "In dieser Woche war kein Fokus.";
  if (seconds >= goal) return seconds - goal >= 60 ? `Ziel geschafft, ${duration(seconds - goal)} drauf.` : "Ziel geschafft.";
  const missing = duration(Math.ceil((goal - seconds) / 60) * 60);
  return current ? `Noch ${missing} bis zum Dreh.` : `${missing} haben zum Ziel gefehlt.`;
}

function lead() {
  const { current, seconds, before_seconds: before, tasks, papers } = data;
  if (current && !seconds) {
    return `Starte einen Pomodoro auf ein Fach, dann füllt sich der Ring. Ab ${duration(data.goal_seconds)} darfst du drehen.`;
  }
  const parts = [];
  const gap = Math.abs(seconds - before);
  if (before && gap >= 60) {
    const until = current && data.today !== data.days[6] ? " bis heute" : "";
    parts.push(`${duration(gap)} ${seconds > before ? "mehr" : "weniger"} als ${current ? "letzte Woche" : "in der Woche davor"}${until}.`);
  }
  const extra = [];
  if (tasks.total) extra.push(`${tasks.done} von ${tasks.total} Aufgaben`);
  if (papers) extra.push(papers === 1 ? "ein Paper" : `${papers} Paper`);
  if (extra.length) parts.push(`Dazu ${extra.join(" und ")}.`);
  const next = data.steps.find((step) => step > seconds);
  if (current && data.reached && !data.draw && next) parts.push(`Ab ${duration(next)} steigen deine Chancen.`);
  return parts.join(" ");
}

// Missing focus time spread evenly over the days left, today included. Only for the running week.
function pace() {
  const { current, seconds, goal_seconds: goal, today, days } = data;
  if (!current || !goal) return "";
  if (seconds >= goal) return "Wochenziel erreicht, nichts mehr offen.";
  const left = days.filter((day) => day >= today).length;
  if (!left) return "";
  const missing = Math.ceil((goal - seconds) / 60) * 60;
  const each = Math.ceil(missing / left / 60) * 60;
  const span = left === 1 ? "heute" : `auf ${left} Tage inklusive heute`;
  return `Noch ${duration(missing)} bis zum Wochenziel, ${span}: ${duration(each)} pro Tag.`;
}

function rangeText(week) {
  const first = parse(week.week);
  const last = parse(week.days[6]);
  const month = first.getMonth() === last.getMonth() ? "" : ` ${MONTHS[first.getMonth()]}`;
  return `${first.getDate()}.${month} bis ${last.getDate()}. ${MONTHS[last.getMonth()]}`;
}

// Whole minutes, rounded: "0 Min", "45 Min", "2 Std", "3 Std 20 Min".
function minutesText(seconds) {
  const total = Math.max(0, Math.round(seconds / 60));
  const hours = Math.floor(total / 60);
  const minutes = total % 60;
  if (!hours) return `${minutes} Min`;
  return minutes ? `${hours} Std ${minutes} Min` : `${hours} Std`;
}

// Only range, focus time, goal and active days. No tasks, notes, subjects or money.
function weekSummary(week) {
  const active = week.parts.filter((parts) => daySeconds(parts) >= 60).length;
  const percent = week.goal_seconds > 0 ? Math.round(100 * week.seconds / week.goal_seconds) : 0;
  return [
    `Wochenrückblick ${rangeText(week)}`,
    `Fokuszeit: ${minutesText(week.seconds)}`,
    `Ziel: ${minutesText(week.goal_seconds)} (${percent} %)`,
    `Aktive Tage: ${active} von 7`,
  ].join("\n");
}

// A copy answer that arrives after a week change belongs to the old week and is dropped.
function resetReview() {
  reviewRun += 1;
  const box = $("review-text");
  box.value = "";
  box.hidden = true;
  $("review-status").textContent = "";
}

async function copyReview() {
  const text = weekSummary(data);
  const box = $("review-text");
  const status = $("review-status");
  const run = ++reviewRun;
  box.value = text;
  try {
    await navigator.clipboard.writeText(text);
    if (run !== reviewRun) return false;
    box.hidden = true;
    status.textContent = "Rückblick kopiert.";
    return true;
  } catch {
    if (run !== reviewRun) return false;
    box.hidden = false;
    box.focus();
    box.select();
    status.textContent = "Kopieren nicht erlaubt. Der Text ist markiert, bitte selbst kopieren.";
    return false;
  }
}

function drawRange() {
  $("range").textContent = rangeText(data);
  $("earlier").disabled = data.week <= data.first;
  $("later").disabled = data.current;
}

// Pointing at a bar shows that day in place of the average.
function read(column) {
  const gone = data.days.filter((day) => day <= data.today).length;
  const [name, value] = column ? [column.dataset.day, column.dataset.time] : ["Tagesschnitt", duration(data.seconds / gone)];
  $("read").replaceChildren(el("small", "", name), el("strong", "", value));
}

function drawChart() {
  const top = Math.max(2.5 * 3600, ...data.parts.map((parts) => daySeconds(parts) * 1.05));
  const step = top > 8 * 3600 ? 4 : top > 4 * 3600 ? 2 : 1;
  const lines = [];
  for (let hour = 0; hour * 3600 <= top; hour += step) {
    const line = el("div", "line", ...(hour ? [el("span", "", `${hour} Std`)] : []));
    line.style.setProperty("--at", hour * 3600 / top);
    lines.push(line);
  }
  const columns = data.days.map((day, index) => {
    const parts = data.parts[index];
    const seconds = daySeconds(parts);
    const stack = el("div", "stack", ...data.subjects.filter((subject) => parts[subject.id]).map((subject) => {
      const part = el("i");
      part.style.flex = `${parts[subject.id]} 0 0`;
      part.style.setProperty("--tint", tintOf(subject));
      return part;
    }));
    stack.style.height = `${seconds / top * 100}%`;
    const column = el("div", `col${day === data.today ? " now" : ""}`, stack, el("span", "name", DAY_NAMES[index].slice(0, 2)));
    if (seconds >= 60) {
      Object.assign(column.dataset, { day: DAY_NAMES[index], time: duration(seconds) });
      column.tabIndex = 0;
      column.setAttribute("role", "img");
      column.setAttribute("aria-label", `${DAY_NAMES[index]}: ${duration(seconds)}`);
    }
    return column;
  });
  $("chart").replaceChildren(...lines, ...columns);
  $("key").replaceChildren(...data.subjects.map((subject) => {
    const total = data.parts.reduce((sum, parts) => sum + (parts[subject.id] || 0), 0);
    const item = el("li", "", el("b", "", subject.title), el("span", "", duration(total)));
    item.style.setProperty("--tint", tintOf(subject));
    return item;
  }));
  read();
  drawTable();
}

// Same sums as the chart, read from the same data. Days after today are still open; past days without focus show 0.
function drawTable() {
  const rows = data.days.map((day, index) => {
    const parts = data.parts[index];
    const seconds = daySeconds(parts);
    const name = el("th", "", `${DAY_NAMES[index]}, ${parse(day).getDate()}.`);
    name.scope = "row";
    if (day > data.today) return el("tr", "open", name, el("td", "", "offen"), el("td", "", "offen"));
    let top = null;
    for (const subject of data.subjects) {
      if (parts[subject.id] > 0 && (!top || parts[subject.id] > parts[top.id])) top = subject;
    }
    return el("tr", "", name, el("td", "", seconds ? duration(seconds) : "0"), el("td", "", top ? top.title : "–"));
  });
  $("week-rows").replaceChildren(...rows);
}

function row([tint, glyph], ...content) {
  const tile = el("span", "tile");
  tile.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${GLYPHS[glyph]}</svg>`; // Fixed markup from above.
  const item = el("li", "", tile, ...content);
  item.style.setProperty("--tint", tint);
  return item;
}

function potRow([id, pot]) {
  const name = el("span", "grow", pot.title);
  const sum = el("span", "sum", euros(pot.balance));
  if (pot.target) {
    const bar = el("i");
    bar.style.width = `${Math.min(100, pot.balance / pot.target * 100)}%`;
    name.append(el("span", "save", bar));
    sum.append(" ", el("small", "", `von ${euros(pot.target)}`));
  }
  return row(POT_STYLE[id], name, sum);
}

function openRow(item) {
  const money = item.euro !== undefined;
  const name = money ? `${euros(item.euro)} in ${data.pots[item.pot].title}` : item.gift;
  const done = button(money ? "Erledigt" : "Einlösen", "",
    () => act(() => call(`/woche/items/${item.id}/done`, { week: data.week })));
  done.setAttribute("aria-label", `${done.textContent}: ${name}`);
  const note = el("small", "", money ? `${item.why}, in Revolut umbuchen` : "Belohnung");
  return row(money ? ["var(--t-green)", "swap"] : ["var(--t-rose)", "gift"], el("span", "grow", name, note), done);
}

function drawSide() {
  drawRange();
  $("title").textContent = headline();
  $("lead").textContent = lead();
  const text = pace();
  $("pace").textContent = text;
  $("pace").hidden = !text;
  drawChart();
  $("list").replaceChildren(...Object.entries(data.pots).map(potRow), ...data.open.map(openRow));
}

function render(next, enter = false) {
  const key = JSON.stringify(next);
  if (data && data.week !== next.week) resetReview();
  data = next;
  if (key === drawn) return; // Nothing new: keep focus and hover where they are.
  drawn = key;
  $("loading").hidden = true;
  $("ring").hidden = $("side").hidden = false;
  if (!holding) drawRing(needsPot(data.draw) ? wheel(data.draw.parts, data.draw.at, data.draw.won) : weekRing(), middle(), enter);
  drawSide();
}

function showError(message) {
  $("error").textContent = message;
  $("error").hidden = !message;
}

/** Without a week the service picks: the one waiting for its draw, else this week. */
async function load(week) {
  const mine = ++version;
  try {
    const next = await call(`/woche/data${week ? `?week=${week}` : ""}`);
    if (mine !== version) return;
    if (data && next.week !== data.week) holding = false;
    render(next);
    showError("");
  } catch (error) {
    if (mine !== version) return;
    if (data) showError(error instanceof TypeError ? "Keine Verbindung zum Lock." : error.message);
    else $("loading").textContent = "Keine Verbindung zum Lock. Läuft er auf dem PC?";
  }
}

async function act(request, enter = false) {
  if (busy) return;
  busy = true;
  version += 1;
  try {
    render(await request(), enter);
    showError("");
  } catch (error) {
    showError(error.message);
  } finally {
    busy = false;
  }
}

// Draw: the service has already settled and stored the result; the ball only travels there.
async function spin() {
  if (busy) return;
  busy = true;
  version += 1;
  try {
    const next = await call("/woche/draw", { week: data.week });
    showError("");
    const { parts, at, won } = next.draw;
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) await travel(parts, at);
    if (!needsPot(next.draw)) {
      holding = true;
      drawRing(wheel(parts, at, won), center(el("p", "word", label(won)), el("p", "unit", "Gehört dir."),
        el("div", "act", button("Behalten", "secondary", () => {
          holding = false;
          drawRing(weekRing(), middle(), true);
        }))));
    }
    render(next);
    $("ring").querySelector(".mid button")?.focus({ preventScroll: true });
  } catch (error) {
    showError(error.message);
  } finally {
    busy = false;
  }
}

function travel(parts, at) {
  const word = el("p", "word", "\u00a0");
  drawRing(wheel(parts, 0), el("div", "mid", word), true);
  const ball = $("ring").querySelector(".ball");
  const names = [...$("ring").querySelectorAll(".prize")];
  const start = performance.now() + 450;
  return new Promise((done) => {
    const step = (now) => {
      const gone = Math.max(0, Math.min(1, (now - start) / SPIN_MS));
      const where = (5 + at) * (1 - (1 - gone) ** 3.6);
      const here = Math.max(0, parts.findIndex((part) => where % 1 < part.to));
      const [x, y] = point(where);
      ball.setAttribute("cx", x);
      ball.setAttribute("cy", y);
      word.textContent = label(parts[here]);
      names.forEach((name, index) => name.classList.toggle("hit", index === here));
      if (gone < 1) requestAnimationFrame(step);
      else done();
    };
    requestAnimationFrame(step);
  });
}

// Dialogs

function showOdds() {
  const { settings, month, steps } = data;
  $("odds-text").textContent = `Du gewinnst immer etwas. Ab ${duration(steps[0])} steigen die Chancen, ab ${duration(steps[1])} sind sie am besten. `
    + `Im ${MONTHS[Number(month.key.slice(5)) - 1]} sind ${euros(month.given)} von höchstens ${euros(settings.cap)} verteilt.`;
  $("odds-list").replaceChildren(...data.odds.map((percent, tier) => {
    const prizes = data.wheel.filter((part) => part.tier === tier).map(label);
    const item = el("li", "", el("i"), el("span", "", prizes.join(" oder ")), el("b", "", `${percent} %`));
    item.style.setProperty("--tint", TIER_TINTS[tier]);
    return item;
  }));
  $("odds").showModal();
}

// Local preview only: reads the loaded week, sends nothing and changes nothing.
function goalPreview(value) {
  const text = String(value).trim();
  const hours = /^\d{1,3}$/.test(text) ? Number(text) : NaN;
  if (!Number.isInteger(hours) || hours < 1 || hours > 60) {
    return { ok: false, text: "Bitte ganze Stunden von 1 bis 60 eingeben, zum Beispiel 10." };
  }
  const goal = hours * 3600;
  const { seconds } = data;
  const weekday = parse(data.today).getDay();
  const monday = parse(shift(data.today, (8 - weekday) % 7 || 7));
  const valid = `Gilt erst ab Montag, ${monday.getDate()}. ${MONTHS[monday.getMonth()]}, nicht rückwirkend.`;
  const compare = `Vergleichswoche: ${rangeText(data)} mit ${duration(seconds)} Fokuszeit.`;
  const head = `Vorschau (noch nicht gespeichert): Mit ${duration(goal)} Ziel`;
  const percent = Math.floor(100 * seconds / goal);
  const result = seconds >= goal
    ? `${head} wäre die Vergleichswoche geschafft (${percent} %).`
    : `${head} wären in der Vergleichswoche ${percent} % erreicht, es fehlten noch ${duration(Math.ceil((goal - seconds) / 60) * 60)}.`;
  return { ok: true, text: `${result} ${compare} ${valid}` };
}

function showPreview() {
  const box = $("goal-preview");
  if (!data) return;
  const result = goalPreview($("settings-form").elements.goal.value);
  box.textContent = result.text;
  box.classList.toggle("invalid", !result.ok);
}

function openSettings() {
  const { elements } = $("settings-form");
  const { settings, pots } = data;
  for (const name of ["goal", "bonus", "cap"]) elements[name].value = settings[name];
  settings.gifts.forEach((gift, index) => { elements.gift[index].value = gift; });
  settings.euros.forEach((euro, index) => { elements.euro[index].value = euro; });
  elements.pot.value = pots.ziel.title;
  elements.target.value = pots.ziel.target;
  elements.saved.value = pots.ziel.balance;
  elements.fun.value = pots.spass.balance;
  $("settings-error").hidden = true;
  showPreview();
  $("settings").showModal();
}

function closeSettings() {
  $("goal-preview").textContent = "";
  $("settings").close();
}

async function saveSettings(event) {
  event.preventDefault();
  const { elements } = event.target;
  const number = (name) => Number(elements[name].value);
  version += 1;
  try {
    render(await call("/woche/settings", {
      week: data.week, goal: number("goal"), bonus: number("bonus"), cap: number("cap"),
      gifts: [...elements.gift].map((input) => input.value), euros: [...elements.euro].map((input) => Number(input.value)),
      pot: elements.pot.value, target: number("target"), saved: number("saved"), fun: number("fun"),
    }));
    closeSettings();
  } catch (error) {
    $("settings-error").textContent = error.message;
    $("settings-error").hidden = false;
  }
}

const go = (days) => {
  if (!busy) load(shift(data.week, days));
};
const poll = () => {
  if (!document.hidden && !busy) load(data?.week);
};
$("earlier").addEventListener("click", () => go(-7));
$("later").addEventListener("click", () => go(7));
$("settings-open").addEventListener("click", openSettings);
$("settings-cancel").addEventListener("click", closeSettings);
$("settings").addEventListener("cancel", () => { $("goal-preview").textContent = ""; });
$("settings-form").addEventListener("input", (event) => {
  if (event.target?.name === "goal") showPreview();
});
$("settings-form").addEventListener("submit", saveSettings);
$("odds-close").addEventListener("click", () => $("odds").close());
$("review-copy").addEventListener("click", () => {
  if (data) copyReview();
});
for (const kind of ["pointerover", "focusin"]) {
  document.addEventListener(kind, (event) => {
    if (data) read(event.target.closest?.(".col[data-day]"));
  });
}
document.addEventListener("visibilitychange", poll);
setInterval(poll, POLL_MS);
load();
