const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/termine.js"), "utf8");

function stub(defaults = {}) {
  const store = { dataset: {}, style: { setProperty() {} }, value: "", textContent: "", ...defaults };
  return new Proxy(store, {
    get: (t, k) => (k in t ? t[k] : typeof k === "symbol" ? undefined : k === "querySelector" ? () => stub() : () => {}),
    set: (t, k, v) => ((t[k] = v), true),
  });
}

function makeTodo() {
  const parse = (iso) => new Date(iso + "T12:00:00");
  const isoOf = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const addDays = (iso, n) => {
    const d = parse(iso);
    d.setDate(d.getDate() + n);
    return isoOf(d);
  };
  return {
    parse, isoOf, addDays,
    mondayOf: (iso) => addDays(iso, -((parse(iso).getDay() + 6) % 7)),
    shortDate: (iso) => iso,
    element: () => stub(),
    eventsOn: () => [],
    todosOn: () => [],
    weekdayHeads: () => [],
    dayCell: () => stub(),
    kindTint: () => "",
    countdown: () => "",
    list: () => ({ render() {} }),
    adder: () => {},
  };
}

async function run({ storage, search = "" }) {
  const elements = {};
  const document = {
    hidden: false,
    getElementById: (id) => (elements[id] ||= stub()),
    querySelector: () => stub(),
    addEventListener() {},
  };
  const data = { kinds: { frist: "Frist" }, events: [], today: "2026-12-26", todos: { today: "2026-12-26", items: [] } };
  const context = {
    PLOCK_TODO: makeTodo(), PLOCK: { api: "" }, document, location: { search }, URLSearchParams,
    Option: function (label, value) { this.label = label; this.value = value; },
    matchMedia: () => ({ matches: false }),
    fetch: async () => ({ ok: true, json: async () => data }),
    setTimeout: () => 0, clearTimeout() {}, confirm: () => false,
  };
  Object.defineProperty(context, "localStorage", { get: storage });
  vm.runInNewContext(source, context);
  await new Promise((resolve) => setImmediate(resolve));
  return elements;
}

const memory = (initial) => {
  const map = new Map(initial ? [["plock.calendarView", initial]] : []);
  return { map, api: { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => map.set(k, String(v)) } };
};

test("stored week preference restores the week view", async () => {
  const m = memory("week");
  const el = await run({ storage: () => m.api });
  assert.strictEqual(el["week-grid"].hidden, false);
  assert.strictEqual(el["calendar"].hidden, true);
});

test("stored month preference keeps the month view", async () => {
  const m = memory("month");
  const el = await run({ storage: () => m.api });
  assert.strictEqual(el["week-grid"].hidden, true);
  assert.strictEqual(el["calendar"].hidden, false);
});

test("invalid stored value falls back to the month view", async () => {
  const m = memory("<script>");
  const el = await run({ storage: () => m.api });
  assert.strictEqual(el["calendar"].hidden, false);
  assert.strictEqual(el["week-grid"].hidden, true);
});

test("blocked storage falls back to the month view and still switches", async () => {
  for (const storage of [
    () => { throw new Error("blocked"); },
    () => ({ getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } }),
  ]) {
    const el = await run({ storage });
    assert.strictEqual(el["calendar"].hidden, false);
    el["week-view"].onclick();
    assert.strictEqual(el["week-grid"].hidden, false);
    el["month-view"].onclick();
    assert.strictEqual(el["calendar"].hidden, false);
  }
});

test("choosing a view stores only the mode, no date", async () => {
  const m = memory(null);
  const el = await run({ storage: () => m.api });
  el["week-view"].onclick();
  assert.deepStrictEqual([...m.map], [["plock.calendarView", "week"]]);
  el["month-view"].onclick();
  assert.deepStrictEqual([...m.map], [["plock.calendarView", "month"]]);
});

test("explicit day link keeps its day in the stored week view", async () => {
  const m = memory("week");
  const el = await run({ storage: () => m.api, search: "?day=2026-03-04" });
  assert.strictEqual(el["week-grid"].hidden, false);
  assert.strictEqual(el["day-stamp"].textContent, "4");
  assert.match(el["day-caption"].textContent, /März 2026/);
});
