const API = PLOCK.api;
const WEEKDAYS = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
const $ = (id) => document.getElementById(id);
const KEYS = ["done", "result", "next"];

let data = null;

function germanDate(iso, withWeekday = true) {
  const [year, month, day] = iso.split("-").map(Number);
  const weekday = WEEKDAYS[new Date(year, month - 1, day).getDay()];
  const text = `${String(day).padStart(2, "0")}.${String(month).padStart(2, "0")}.${year}`;
  return withWeekday ? `${weekday} ${text}` : text;
}

function minimum(key) {
  return key === "done" ? data.min_done_chars : data.min_other_chars;
}

function updateCount(key) {
  const length = $(`f-${key}`).value.trim().replace(/\s+/g, " ").length;
  const count = $(`c-${key}`);
  const need = minimum(key);
  count.textContent = length >= need ? `${length} Zeichen ✓` : `${length}/${need} Zeichen`;
  count.classList.toggle("ok", length >= need);
}

function fold(text) {
  return String(text).toLocaleLowerCase("de");
}

// Matches the three text fields and the date (ISO and German notation), case-insensitive.
function matches(entry, query) {
  const needle = fold(query);
  if (!needle) return true;
  const haystack = [...KEYS.map((key) => entry[key]), entry.day, germanDate(entry.day, false)];
  return haystack.some((value) => fold(value).includes(needle));
}

// Latest entry strictly before today with a non-blank "next" value; the list order does not matter.
function previousNext(entries, today) {
  let best = null;
  for (const entry of entries) {
    if (!(entry.day < today) || !String(entry.next || "").trim()) continue;
    if (!best || entry.day > best.day) best = entry;
  }
  return best;
}

function renderHint() {
  const previous = previousNext(data.entries, data.today);
  $("hint").hidden = !previous;
  $("hint-text").textContent = previous ? previous.next : "";
  if (previous) $("hint-summary").textContent = `Zuletzt geplant am ${germanDate(previous.day)}`;
}

function render() {
  renderHint();
  const todayEntry = data.entries.find((entry) => entry.day === data.today);
  const file = data.file ? ` · → ${data.file.split(/[\\/]/).pop()}` : "";
  $("summary").textContent = `${data.entries.length} Einträge · Heute: ${todayEntry ? "✓ geschrieben" : "noch offen"}${file}`;
  $("summary").title = data.file || "";
  $("form-title").textContent = `Heute, ${germanDate(data.today)}`;
  $("submit").textContent = todayEntry ? "Eintrag aktualisieren" : "Eintrag speichern";
  const query = $("q").value.trim();
  const shown = data.entries.filter((entry) => matches(entry, query));
  $("empty").hidden = data.entries.length > 0;
  $("q-reset").hidden = !query;
  $("q-count").textContent = !query || !data.entries.length ? ""
    : shown.length ? `${shown.length} von ${data.entries.length} Einträgen`
      : "Keine Treffer. Versuche einen anderen Suchbegriff.";
  $("entries").replaceChildren(...shown.map((entry) => {
    const item = document.createElement("li");
    item.className = "entry";
    const heading = document.createElement("h3");
    heading.textContent = germanDate(entry.day);
    const list = document.createElement("dl");
    for (const key of KEYS) {
      const term = document.createElement("dt");
      term.textContent = data.fields[key];
      const value = document.createElement("dd");
      value.textContent = entry[key];
      list.append(term, value);
    }
    item.append(heading, list);
    return item;
  }));
}

function fillForm() {
  const todayEntry = data.entries.find((entry) => entry.day === data.today);
  for (const key of KEYS) {
    $(`f-${key}`).value = todayEntry ? todayEntry[key] : "";
    updateCount(key);
  }
}

// Both bounds are optional, inclusive ISO calendar days (plain string comparison, no time zones). Ascending order.
function exportEntries(since, until) {
  return data.entries
    .filter((entry) => (!since || entry.day >= since) && (!until || entry.day <= until))
    .sort((a, b) => (a.day < b.day ? -1 : a.day > b.day ? 1 : 0));
}

function rangeInvalid(since, until) {
  return Boolean(since && until && since > until);
}

function updatePreview() {
  const since = $("since").value;
  const until = $("until").value;
  const preview = $("export-count");
  if (rangeInvalid(since, until)) {
    preview.textContent = "Das Von-Datum liegt nach dem Bis-Datum.";
    return;
  }
  const count = exportEntries(since, until).length;
  preview.textContent = count === 1 ? "1 Eintrag im Zeitraum" : `${count} Einträge im Zeitraum`;
}

function exportText(since, until) {
  const entries = exportEntries(since, until);
  return entries.map((entry) => [
    `${germanDate(entry.day)}`,
    ...KEYS.map((key) => `- ${data.fields[key]}: ${entry[key]}`),
  ].join("\n")).join("\n\n");
}

async function load() {
  try {
    const response = await fetch(`${API}/log/data`, { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error);
    data = payload;
  } catch (error) {
    $("summary").textContent = "";
    $("load-error").textContent = `Forschungslog nicht erreichbar: ${error.message}`;
    $("load-error").hidden = false;
    return;
  }
  $("content").hidden = false;
  const weekAgo = new Date();
  weekAgo.setDate(weekAgo.getDate() - 7);
  const pad = (number) => String(number).padStart(2, "0");
  $("since").value = `${weekAgo.getFullYear()}-${pad(weekAgo.getMonth() + 1)}-${pad(weekAgo.getDate())}`;
  fillForm();
  render();
  updatePreview();
}

for (const key of KEYS) $(`f-${key}`).addEventListener("input", () => updateCount(key));

$("q").addEventListener("input", () => { if (data) render(); });
$("q-reset").addEventListener("click", () => {
  $("q").value = "";
  if (data) render();
  $("q").focus();
});

let saving = false;

// Ctrl/Cmd+Enter submits through the form, so validation is identical to the button.
function onFieldKeydown(event) {
  if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey)) return;
  if (event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  if (event.repeat || saving) return;
  const form = $("form");
  if (typeof form.requestSubmit === "function") form.requestSubmit($("submit"));
  else $("submit").click();
}

for (const key of KEYS) $(`f-${key}`).addEventListener("keydown", onFieldKeydown);

$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (saving) return;
  saving = true;
  $("submit").disabled = true;
  $("form-error").hidden = true;
  $("saved").hidden = true;
  try {
    const body = Object.fromEntries(KEYS.map((key) => [key, $(`f-${key}`).value]));
    const response = await fetch(`${API}/log`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error);
    data = payload;
    render();
    updatePreview();
    $("saved").textContent = data.file ? "Gespeichert, auch in der Markdown-Datei." : "Gespeichert.";
    $("saved").hidden = false;
  } catch (error) {
    $("form-error").textContent = error.message;
    $("form-error").hidden = false;
  } finally {
    saving = false;
    $("submit").disabled = false;
  }
});

for (const id of ["since", "until"]) {
  $(id).addEventListener("input", () => { $("copied").textContent = ""; if (data) updatePreview(); });
  $(id).addEventListener("change", () => { $("copied").textContent = ""; if (data) updatePreview(); });
}

$("copy").addEventListener("click", async () => {
  const since = $("since").value;
  const until = $("until").value;
  if (rangeInvalid(since, until)) {
    $("copied").textContent = "Das Von-Datum liegt nach dem Bis-Datum. Nichts kopiert.";
    return;
  }
  const text = exportText(since, until);
  if (!text) {
    $("copied").textContent = "Keine Einträge in diesem Zeitraum.";
    return;
  }
  try {
    await PLOCK.copyText(text);
    $("copied").textContent = "Kopiert.";
  } catch {
    $("copied").textContent = "Kopieren ging nicht.";
  }
});

load();
