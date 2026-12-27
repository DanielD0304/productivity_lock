const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(path.join(__dirname, "..", "..", "extension", "locked.js"), "utf8");

class FakeElement {
  constructor(tag) {
    this.tagName = tag;
    this.children = [];
    this.dataset = {};
    this.attributes = {};
    this.listeners = {};
    this.style = { setProperty() {} };
    this.classes = new Set();
    this.textContent = "";
    this.hidden = false;
    this.tabIndex = 0;
    this.focused = false;
    const self = this;
    this.classList = {
      add: (name) => self.classes.add(name),
      remove: (name) => self.classes.delete(name),
      toggle(name, force) {
        const on = force === undefined ? !self.classes.has(name) : Boolean(force);
        if (on) self.classes.add(name);
        else self.classes.delete(name);
        return on;
      },
      contains: (name) => self.classes.has(name),
    };
  }
  set className(value) { this.classes = new Set(String(value).split(" ").filter(Boolean)); }
  get className() { return [...this.classes].join(" "); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name]; }
  addEventListener(type, handler) { (this.listeners[type] ||= []).push(handler); }
  focus() { this.focused = true; }
  dispatch(type, event = {}) {
    for (const handler of this.listeners[type] || []) handler({ type, target: this, preventDefault() { this.prevented = true; }, ...event });
    return event;
  }
  querySelectorAll() { return []; }
}

function load() {
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) elements.set(id, new FakeElement("div"));
    return elements.get(id);
  };
  const document = {
    getElementById: get,
    createElement: (tag) => new FakeElement(tag),
    createElementNS: (ns, tag) => new FakeElement(tag),
    querySelectorAll: () => [],
    body: new FakeElement("body"),
  };
  const context = vm.createContext({
    document,
    location: { hash: "" },
    PLOCK: { api: "", showStatus() {} },
    PLOCK_TODAY: { wire() {}, prepare() {}, render() {}, renderChoices() {} },
    PLOCK_TODO: { parse: (day) => new Date(day) },
    TASK_STYLE: {},
    fetch: () => Promise.reject(new Error("offline")),
    setInterval() {},
    setTimeout() {},
    Date,
    JSON,
    Math,
    Object,
    Map,
    Number,
    String,
    Boolean,
  });
  context.PLOCK.TASK_STYLE = {};
  context.PLOCK.FALLBACK_TINTS = ["#000"];
  vm.runInContext(SOURCE, context);
  return { context, get };
}

const HISTORY = {
  streak: 1,
  best: 2,
  week: { done: 1, joker: 0, missed: 0 },
  first: "2026-12-01",
  details: {
    "2026-12-03": { done: 2, total: 3, required: 3, jokers: [] },
    "2026-12-04": { done: 0, total: 3, required: 3, jokers: [] },
    "2026-12-05": { done: 1, total: 2, required: 2, jokers: ["Lesen"] },
  },
  days: { "2026-12-06": "joker" },
};

function setup() {
  const env = load();
  vm.runInContext("renderHistory", env.context)(HISTORY, "2026-12-26");
  const cells = new Map();
  for (const child of env.get("calendar").children) if (child.dataset.iso) cells.set(child.dataset.iso, child);
  return { ...env, cells, info: () => env.get("day-info").textContent };
}

test("days are focusable buttons with exactly one tab stop", () => {
  const { cells } = setup();
  assert.strictEqual(cells.size, 31);
  for (const cell of cells.values()) assert.strictEqual(cell.tagName, "button");
  const stops = [...cells.values()].filter((cell) => cell.tabIndex === 0);
  assert.strictEqual(stops.length, 1);
  assert.strictEqual(stops[0].dataset.iso, "2026-12-26");
});

test("clicking a day shows the full date and details below the grid", () => {
  const { cells, info } = setup();
  cells.get("2026-12-03").dispatch("click");
  assert.match(info(), /3\. Dezember 2026/);
  assert.match(info(), /Donnerstag/);
  assert.match(info(), /2 von 3 geschafft/);
  assert.strictEqual(cells.get("2026-12-03").getAttribute("aria-pressed"), "true");
  assert.strictEqual(cells.get("2026-12-05").getAttribute("aria-pressed"), "false");
});

test("unknown days, jokers and measured zero read differently", () => {
  const { cells, info } = setup();
  const read = (iso) => {
    cells.get(iso).dispatch("click");
    return info();
  };
  const unknown = read("2026-12-28");
  const dayJoker = read("2026-12-06");
  const taskJoker = read("2026-12-05");
  const measured = read("2026-12-04");
  const empty = read("2026-12-02");
  assert.match(unknown, /Unbekannt/);
  assert.match(dayJoker, /Tages-Joker/);
  assert.match(taskJoker, /Joker: Lesen/);
  assert.match(measured, /Gemessene Null: 0 von 3/);
  assert.match(empty, /Gemessene Null/);
  assert.doesNotMatch(unknown, /Gemessene Null/);
  assert.doesNotMatch(measured, /Unbekannt|Joker/);
});

test("arrow keys, Home and End move the selection and focus", () => {
  const { cells, info, get } = setup();
  const calendar = get("calendar");
  const press = (from, key) => {
    const event = { key, target: cells.get(from), preventDefault() { event.prevented = true; } };
    calendar.dispatch("keydown", event);
    return event;
  };
  press("2026-12-03", "ArrowRight");
  assert.strictEqual(cells.get("2026-12-04").getAttribute("aria-pressed"), "true");
  assert.strictEqual(cells.get("2026-12-04").focused, true);
  assert.strictEqual(cells.get("2026-12-04").tabIndex, 0);
  assert.strictEqual(cells.get("2026-12-03").tabIndex, -1);
  press("2026-12-04", "ArrowDown");
  assert.match(info(), /11\. Dezember 2026/);
  press("2026-12-11", "ArrowLeft");
  press("2026-12-10", "ArrowUp");
  assert.match(info(), /3\. Dezember 2026/);
  press("2026-12-03", "Home");
  assert.match(info(), /1\. Dezember 2026/);
  press("2026-12-01", "End");
  assert.match(info(), /31\. Dezember 2026/);
  const edge = press("2026-12-31", "ArrowRight");
  assert.match(info(), /31\. Dezember 2026/);
  assert.strictEqual(edge.prevented, true);
  const other = press("2026-12-31", "a");
  assert.notStrictEqual(other.prevented, true);
});

test("changing the month resets the selection", () => {
  const { cells, info, context } = setup();
  cells.get("2026-12-03").dispatch("click");
  assert.match(info(), /Dezember 2026/);
  vm.runInContext("moveMonth", context)(-1);
  assert.match(info(), /auswählen/);
  assert.strictEqual(vm.runInContext("selectedDay", context), null);
  vm.runInContext("moveMonth", context)(1);
  assert.match(info(), /auswählen/);
});

test("selection survives a data refresh in the same month", () => {
  const { cells, info, context, get } = setup();
  cells.get("2026-12-05").dispatch("click");
  const changed = { ...HISTORY, streak: 5 };
  vm.runInContext("renderHistory", context)(changed, "2026-12-26");
  assert.match(info(), /5\. Dezember 2026/);
  const pressed = get("calendar").children.filter((child) => child.getAttribute?.("aria-pressed") === "true");
  assert.strictEqual(pressed.length, 1);
});
