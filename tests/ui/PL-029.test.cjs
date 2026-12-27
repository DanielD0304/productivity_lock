const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/termine.js"), "utf8");
const TODAY = "2026-12-26";

function makeNode() {
  const node = {
    handlers: {}, children: [], dataset: {}, style: { setProperty() {} }, value: "", textContent: "", hidden: false,
    parentElement: {}, classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    addEventListener() {}, append(...c) { node.children.push(...c); }, replaceChildren(...c) { node.children = c; },
    setAttribute() {}, removeAttribute() {}, querySelector: () => makeLeaf(), querySelectorAll: () => [],
    focus() { node.focused = true; }, showModal() {}, close() {},
  };
  return node;
}
const makeLeaf = () => ({ textContent: "", append() {}, setAttribute() {}, style: { setProperty() {} } });

const EVENTS = [
  { id: 1, title: "Alt", date: "2026-12-18", end: "2026-12-19", kind: "frist" },
  { id: 2, title: "Gestern endet Mitternacht", date: "2026-12-25", time: "22:00", end_time: "00:00", kind: "frist" },
  { id: 3, title: "Nacht über Mitternacht", date: "2026-12-25", time: "23:00", end_time: "02:00", kind: "frist" },
  { id: 4, title: "Heute Prüfung", date: "2026-12-26", time: "09:00", end_time: "10:00", kind: "pruefung" },
  { id: 5, title: "Laufend bis heute", date: "2026-12-20", end: "2026-12-26", kind: "frist" },
  { id: 6, title: "Neujahr Prüfung", date: "2027-01-01", kind: "pruefung" },
  { id: 7, title: "Später", date: "2027-01-02", kind: "frist" },
];

async function boot() {
  const nodes = {};
  const parse = (iso) => { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); };
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const T = {
    element: () => makeNode(), eventRow: (e) => Object.assign(makeNode(), { title: e.title }),
    countdown: () => "", shortDate: (s) => s, parse, isoOf: iso, kindTint: () => "red",
    addDays: (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return iso(d); },
    mondayOf: (s) => s, eventsOn: () => [], todosOn: () => [], weekdayHeads: () => [],
    dayCell: () => makeNode(), list: () => ({ render() {} }), adder() {},
  };
  const payload = {
    events: EVENTS, kinds: { frist: "Frist", pruefung: "Prüfung" }, supports_time: true, today: TODAY,
    todos: { today: TODAY, items: [] },
  };
  const context = {
    document: {
      hidden: false, addEventListener() {}, getElementById: (id) => (nodes[id] ||= makeNode()), querySelector: () => makeNode(),
    },
    console, setTimeout() {}, clearTimeout() {}, Math, JSON, Number, String, Object, Array, Date, Promise, Error, Set, Option: function (l, v) { this.label = l; this.value = v; },
    URLSearchParams, location: { search: "" }, localStorage: { getItem: () => null, setItem() {} },
    matchMedia: () => ({ matches: false }), confirm: () => false, PLOCK_TODO: T,
    PLOCK: { api: "http://x" },
    fetch: async () => ({ ok: true, json: async () => JSON.parse(JSON.stringify(payload)) }),
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  await new Promise((resolve) => setImmediate(resolve));
  const apply = (text, kind, range) => {
    nodes["find-event"].value = text;
    nodes["filter-kind"].value = kind;
    nodes["filter-range"].value = range;
    nodes["find-event"].oninput();
  };
  const titles = () => nodes.matches.children.map((c) => c.title);
  return { nodes, apply, titles };
}

test("range 'all' keeps every event when only a kind is chosen", async () => {
  const app = await boot();
  app.apply("", "frist", "");
  assert.deepStrictEqual(app.titles().length, 5);
});

test("range 'today' includes overlaps and respects the midnight boundary", async () => {
  const app = await boot();
  app.apply("", "", "today");
  assert.deepStrictEqual(app.titles(), ["Nacht über Mitternacht", "Heute Prüfung", "Laufend bis heute", "Neujahr Prüfung", "Später"]);
  assert.match(app.nodes["find-summary"].textContent, /5 Treffer · Ab heute/);
});

test("range 'week' covers today plus six days and includes running events", async () => {
  const app = await boot();
  app.apply("", "", "week");
  assert.deepStrictEqual(app.titles(), ["Nacht über Mitternacht", "Heute Prüfung", "Laufend bis heute", "Neujahr Prüfung"]);
});

test("range combines with text and kind", async () => {
  const app = await boot();
  app.apply("prüfung", "", "week");
  assert.deepStrictEqual(app.titles(), ["Heute Prüfung", "Neujahr Prüfung"]);
  app.apply("prüfung", "pruefung", "today");
  assert.deepStrictEqual(app.titles(), ["Heute Prüfung", "Neujahr Prüfung"]);
  app.apply("", "frist", "week");
  assert.deepStrictEqual(app.titles(), ["Nacht über Mitternacht", "Laufend bis heute"]);
});

test("empty result is announced and reset clears all filters", async () => {
  const app = await boot();
  app.apply("Alt", "", "today");
  assert.deepStrictEqual(app.titles(), []);
  assert.match(app.nodes["find-summary"].textContent, /Keine Treffer · Ab heute/);
  assert.strictEqual(app.nodes["find-results"].hidden, false);
  app.nodes["find-reset"].onclick();
  assert.strictEqual(app.nodes["find-event"].value, "");
  assert.strictEqual(app.nodes["filter-kind"].value, "");
  assert.strictEqual(app.nodes["filter-range"].value, "");
  assert.strictEqual(app.nodes["find-results"].hidden, true);
  assert.strictEqual(app.nodes["find-event"].focused, true);
});
