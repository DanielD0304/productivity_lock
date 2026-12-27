const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/woche.js"), "utf8");
const html = fs.readFileSync(path.join(__dirname, "../../extension/woche.html"), "utf8");

function node(tag = "div") {
  return {
    tag, className: "", hidden: false, disabled: false, dataset: {}, style: { setProperty() {} }, children: [], _text: "",
    classList: { toggle() {}, add() {}, remove() {} },
    addEventListener() {}, setAttribute() {}, focus() {}, querySelector: () => null, querySelectorAll: () => [],
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
    set textContent(value) { this._text = String(value); this.children = []; },
    get textContent() { return this._text + this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join(""); },
  };
}

const days = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26", "2026-12-27"];
const fixture = {
  week: days[0], days, today: "2026-12-24", current: true, first: days[0], seconds: 5400, goal_seconds: 36000,
  before_seconds: 0, reached: false, draw: null, pots: {}, open: [], steps: [], tasks: { total: 0, done: 0 }, papers: 0,
  subjects: [{ id: "a", title: "Mathe", slot: 0 }, { id: "b", title: "Physik", slot: 1 }],
  parts: [{ a: 1800, b: 600 }, {}, { b: 1200 }, { a: 1800 }, {}, {}, {}],
};

async function run() {
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) elements.set(id, node());
    return elements.get(id);
  };
  const calls = [];
  const context = {
    PLOCK: { api: "http://x", duration: (s) => `${s / 60} Min`, SUBJECT_TINTS: ["red", "blue"] },
    document: { getElementById: get, createElement: node, createElementNS: node, addEventListener() {}, hidden: false },
    fetch: async (url) => {
      calls.push(url);
      return { ok: true, json: async () => fixture };
    },
    matchMedia: () => ({ matches: false }),
    setInterval() {}, requestAnimationFrame() {}, performance: { now: () => 0 },
    JSON, Object, Array, Math, Number, String, Boolean, Date, Error, TypeError, Promise,
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  for (let i = 0; i < 10; i++) await new Promise((resolve) => setImmediate(resolve));
  return { rows: get("week-rows").children, calls };
}

test("table lists all seven days with focus time and top subject", async () => {
  const { rows } = await run();
  assert.strictEqual(rows.length, 7);
  const cells = rows.map((row) => row.children.map((c) => c.textContent));
  assert.match(cells[0][0], /^Montag/);
  assert.deepStrictEqual(cells[0].slice(1), ["40 Min", "Mathe"]);
  assert.deepStrictEqual(cells[2].slice(1), ["20 Min", "Physik"]);
  assert.deepStrictEqual(cells[3].slice(1), ["30 Min", "Mathe"]);
});

test("past days without activity show zero, future days are open", async () => {
  const { rows } = await run();
  assert.strictEqual(rows[1].children[1].textContent, "0");
  assert.strictEqual(rows[4].children[1].textContent, "offen");
  assert.strictEqual(rows[6].children[1].textContent, "offen");
  assert.strictEqual(rows[6].children[2].textContent, "offen");
});

test("table total matches the week and uses no extra request", async () => {
  const { rows, calls } = await run();
  const minutes = rows.map((row) => parseInt(row.children[1].textContent, 10)).filter((n) => !Number.isNaN(n));
  assert.strictEqual(minutes.reduce((a, b) => a + b, 0) * 60, fixture.seconds);
  assert.strictEqual(calls.length, 1);
});

test("markup has a collapsible table with row headers", () => {
  assert.match(html, /<details[^>]*id="week-table"/);
  assert.match(html, /id="week-rows"/);
});
