const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/today.js"), "utf8");

function load() {
  const nodes = new Map();
  const renders = [];
  const rings = [];
  const state = { editor: null };
  function el(id = "") {
    const classes = new Set();
    const node = {
      id, dataset: {}, hidden: false, textContent: "", open: false, className: "", style: {}, listeners: {}, attrs: {}, before_: [],
      classList: { toggle: (name, force) => (force ? classes.add(name) : classes.delete(name)), add: (name) => classes.add(name) },
      append() {}, prepend() {}, replaceChildren() {}, focus() {},
      before(...items) {
        this.before_.push(...items);
        for (const added of items) nodes.set(added.id, added);
      },
      addEventListener(type, fn) { this.listeners[type] = fn; },
      setAttribute(key, value) { this.attrs[key] = String(value); },
      querySelector(selector) {
        if (id === "todo-list" && selector === ".td-edit") return state.editor;
        return null;
      },
    };
    return node;
  }
  const byId = (id) => {
    // Like the real DOM, injected nodes do not exist before the script adds them.
    if (id === "todo-hide-done" || id === "todo-overdue") return nodes.get(id) || null;
    if (!nodes.has(id)) nodes.set(id, el(id));
    return nodes.get(id);
  };
  const document = {
    hidden: false,
    getElementById: byId,
    createElement: () => el(),
    querySelector: () => el(),
    querySelectorAll: () => [],
    addEventListener() {},
  };
  const addDays = (iso, count) => {
    const [y, m, d] = iso.split("-").map(Number);
    const date = new Date(Date.UTC(y, m - 1, d + count));
    return date.toISOString().slice(0, 10);
  };
  const PLOCK_TODO = {
    mondayOf: (iso) => {
      const [y, m, d] = iso.split("-").map(Number);
      const dow = (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
      return addDays(iso, -dow);
    },
    addDays,
    shortDate: (iso) => iso,
    todosOn: (iso, { items, today }) => items.filter((item) => {
      if (item.done_on) return item.done_on === iso;
      return iso === today ? !item.day || item.day <= today : iso > today && item.day === iso;
    }),
    weekdayHeads: () => [],
    dayCell: (iso, data) => {
      rings.push(Array.from(PLOCK_TODO.todosOn(iso, data), (item) => item.id));
      return el();
    },
    list: () => ({ render: (items) => renders.push(Array.from(items, (item) => item.id)) }),
    adder() {},
  };
  const context = {
    document,
    PLOCK_TODO,
    PLOCK: { api: "http://pc.local" },
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    console,
  };
  vm.createContext(context);
  const today = vm.runInContext(`${source}\n;PLOCK_TODAY`, context);
  today.wire(async () => ({}), async () => {});
  return { today, byId, renders, rings, state };
}

const DAY = "2026-12-23"; // A Wednesday.
const item = (id, extra = {}) => ({ id, text: id, tint: 0, ...extra });
const data = (items) => ({ today: DAY, items, events: [] });
const mixed = () => data([
  item("o1"), item("d1", { done_on: DAY }), item("l1", { day: "2026-12-25" }), item("o2", { day: "2026-12-20" }),
  item("d2", { done_on: DAY }), item("old", { done_on: "2026-12-21" }),
]);
const toggleOf = (byId) => byId("todo-list").before_.find((node) => node.id === "todo-hide-done");
const last = (list) => list[list.length - 1];

test("default shows everything and offers a toggle with the count of today", () => {
  const { today, byId, renders } = load();
  today.prepare({ todos: mixed() });
  assert.deepStrictEqual(last(renders), ["o1", "o2", "l1", "d1", "d2"]);
  const toggle = toggleOf(byId);
  assert.ok(toggle, "toggle exists");
  assert.strictEqual(toggle.hidden, false);
  assert.match(toggle.textContent, /ausblenden/);
  assert.match(toggle.textContent, /2/);
  assert.strictEqual(toggle.attrs["aria-pressed"], "false");
});

test("toggling hides only today's finished to-dos and keeps order", () => {
  const { today, byId, renders } = load();
  today.prepare({ todos: mixed() });
  const toggle = toggleOf(byId);
  toggle.listeners.click();
  assert.deepStrictEqual(last(renders), ["o1", "o2", "l1"]);
  assert.match(toggle.textContent, /anzeigen/);
  assert.match(toggle.textContent, /2/);
  assert.strictEqual(toggle.attrs["aria-pressed"], "true");
  toggle.listeners.click();
  assert.deepStrictEqual(last(renders), ["o1", "o2", "l1", "d1", "d2"]);
  assert.strictEqual(toggle.attrs["aria-pressed"], "false");
});

test("rings and week count ignore the toggle", () => {
  const { today, byId, rings } = load();
  today.prepare({ todos: mixed() });
  const before = JSON.stringify(rings);
  const foot = byId("todo-foot").textContent;
  assert.strictEqual(foot, "3 diese Woche erledigt");
  toggleOf(byId).listeners.click();
  assert.strictEqual(JSON.stringify(rings), before);
  assert.ok(rings.some((ids) => ids.includes("d1") && ids.includes("d2")));
  assert.strictEqual(byId("todo-foot").textContent, foot);
});

test("new data keeps the choice and updates the count", () => {
  const { today, byId, renders } = load();
  today.prepare({ todos: mixed() });
  toggleOf(byId).listeners.click();
  const next = mixed();
  next.items.push(item("d3", { done_on: DAY }), item("o3"));
  today.prepare({ todos: next });
  assert.deepStrictEqual(last(renders), ["o1", "o2", "o3", "l1"]);
  assert.match(toggleOf(byId).textContent, /3/);
});

test("toggle disappears without finished to-dos and everything shows", () => {
  const { today, byId, renders } = load();
  today.prepare({ todos: mixed() });
  toggleOf(byId).listeners.click();
  today.prepare({ todos: data([item("o1"), item("l1", { day: "2026-12-25" })]) });
  assert.strictEqual(toggleOf(byId).hidden, true);
  assert.deepStrictEqual(last(renders), ["o1", "l1"]);
});

test("nothing is hidden or reshuffled while editing", () => {
  const { today, byId, renders, state } = load();
  today.prepare({ todos: mixed() });
  state.editor = {};
  const count = renders.length;
  toggleOf(byId).listeners.click();
  assert.strictEqual(renders.length, count);
  assert.strictEqual(toggleOf(byId).attrs["aria-pressed"], "false");
  state.editor = null;
  toggleOf(byId).listeners.click();
  assert.deepStrictEqual(last(renders), ["o1", "o2", "l1"]);
});
