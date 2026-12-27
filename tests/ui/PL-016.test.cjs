const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/woche.js"), "utf8");

function stubElement() {
  return {
    hidden: false, value: "", textContent: "", disabled: false, focused: false, selected: false,
    addEventListener() {}, focus() { this.focused = true; }, select() { this.selected = true; },
  };
}

function load(clipboard) {
  const elements = {};
  const context = {
    PLOCK: { api: "", duration: (s) => `${s}s`, SUBJECT_TINTS: ["x"] },
    document: { getElementById: (id) => (elements[id] ||= stubElement()), addEventListener() {}, hidden: false },
    navigator: { clipboard },
    fetch: () => Promise.reject(new TypeError("offline")),
    setInterval() {},
    matchMedia: () => ({ matches: true }),
    JSON, Object, Array, Math, Number, String, Date, Error, TypeError, Promise,
  };
  vm.createContext(context);
  vm.runInContext(`${source}\nthis.api = { weekSummary, copyReview, setData: (d) => { data = d; } };`, context);
  return { api: context.api, elements };
}

const days = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26", "2026-12-27"];
function week(parts, seconds, goal = 36000) {
  return { week: days[0], days, parts, seconds, goal_seconds: goal, subjects: [{ id: "geheim", title: "Geheimes Fach" }], tasks: { total: 3, done: 1 }, pots: { ziel: { balance: 123.45 } } };
}

test("summary has range, rounded focus time, goal and active days only", () => {
  const { api } = load({});
  const parts = [{ geheim: 3600 }, { geheim: 3629 }, {}, { geheim: 59 }, {}, {}, {}];
  const text = api.weekSummary(week(parts, 7289));
  assert.strictEqual(text, [
    "Wochenrückblick 21. bis 27. Dezember",
    "Fokuszeit: 2 Std 1 Min",
    "Ziel: 10 Std (20 %)",
    "Aktive Tage: 2 von 7",
  ].join("\n"));
  assert.ok(!/Geheim|Aufgabe|€|123/.test(text));
});

test("rounding goes to the nearest minute and percent", () => {
  const { api } = load({});
  const empty = [{}, {}, {}, {}, {}, {}, {}];
  assert.match(api.weekSummary(week(empty, 29)), /Fokuszeit: 0 Min/);
  assert.match(api.weekSummary(week(empty, 30)), /Fokuszeit: 1 Min/);
  assert.match(api.weekSummary(week(empty, 7170)), /Fokuszeit: 2 Std\n/);
  assert.match(api.weekSummary(week(empty, 12000, 36000)), /\(33 %\)/);
});

test("empty week and zero goal give zeros without NaN", () => {
  const { api } = load({});
  const text = api.weekSummary(week([{}, {}, {}, {}, {}, {}, {}], 0, 0));
  assert.match(text, /Fokuszeit: 0 Min/);
  assert.match(text, /\(0 %\)/);
  assert.match(text, /Aktive Tage: 0 von 7/);
  assert.ok(!/NaN|Infinity/.test(text));
});

test("copy writes the summary to the clipboard on success", async () => {
  const written = [];
  const { api, elements } = load({ writeText: async (t) => { written.push(t); } });
  api.setData(week([{ a: 600 }, {}, {}, {}, {}, {}, {}], 600));
  assert.strictEqual(await api.copyReview(), true);
  assert.strictEqual(written.length, 1);
  assert.match(written[0], /Fokuszeit: 10 Min/);
  assert.strictEqual(elements["review-text"].hidden, true);
});

test("denied clipboard shows a selected text field", async () => {
  const { api, elements } = load({ writeText: async () => { throw new Error("denied"); } });
  api.setData(week([{ a: 600 }, {}, {}, {}, {}, {}, {}], 600));
  assert.strictEqual(await api.copyReview(), false);
  const box = elements["review-text"];
  assert.strictEqual(box.hidden, false);
  assert.strictEqual(box.selected, true);
  assert.match(box.value, /Wochenrückblick/);
  assert.match(elements["review-status"].textContent, /Kopieren nicht erlaubt/);
});

test("missing clipboard API also falls back to manual text", async () => {
  const { api, elements } = load(undefined);
  api.setData(week([{}, {}, {}, {}, {}, {}, {}], 0));
  assert.strictEqual(await api.copyReview(), false);
  assert.strictEqual(elements["review-text"].hidden, false);
});
