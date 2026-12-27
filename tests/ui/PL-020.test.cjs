const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/locked.js"), "utf8");

function makeElement() {
  const listeners = {};
  const element = {
    listeners,
    textContent: "",
    innerHTML: "",
    disabled: false,
    hidden: false,
    dataset: {},
    style: { setProperty() {} },
    classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
    children: [],
    addEventListener(type, handler) { (listeners[type] ||= []).push(handler); },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren() { this.children = []; },
    setAttribute() {},
    querySelector: () => makeElement(),
    querySelectorAll: () => [],
    focus() {},
    click() { for (const handler of listeners.click || []) handler({}); },
  };
  return element;
}

function load() {
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) elements.set(id, makeElement());
    return elements.get(id);
  };
  const state = { status: null };
  const context = {
    PLOCK: { api: "", TASK_STYLE: {}, FALLBACK_TINTS: ["x"], showStatus() {} },
    PLOCK_TODAY: { prepare() {}, lede: () => "", title: () => "", render() {}, wire() {}, renderChoices() {} },
    PLOCK_TODO: { parse: (day) => new Date(`${day}T12:00:00`) },
    location: { hash: "" },
    document: {
      getElementById: get,
      createElement: makeElement,
      createElementNS: makeElement,
      querySelectorAll: () => [],
      body: { classList: { toggle() {}, remove() {} } },
    },
    fetch: async () => ({ json: async () => state.status }),
    setInterval() {},
    setTimeout() {},
    Date, JSON, Math, Object, Map, Number, String, Array,
  };
  context.globalThis = context;
  vm.createContext(context);
  vm.runInContext(source, context);
  return { context, get, state };
}

const status = (day) => ({
  checks: {},
  unlocked: false,
  day,
  rule: { required: 1, finished: 0 },
  joker: { active: false },
  history: {
    streak: 0, best: 0, week: { done: 0, joker: 0, missed: 0 },
    first: "2026-12-01", days: {}, details: {},
  },
});

const shown = (context) => vm.runInContext("`${shownMonth.year}-${shownMonth.month}`", context);

test("today button jumps back from an earlier month and disables itself", async () => {
  const { context, get, state } = load();
  state.status = status("2026-12-26");
  await vm.runInContext("refresh()", context);
  assert.ok(get("month-today").listeners.click, "today button has a click listener");
  assert.equal(get("month-today").disabled, true);
  get("month-prev").click();
  get("month-prev").click();
  assert.equal(shown(context), "2026-9");
  assert.equal(get("month-today").disabled, false);
  get("month-today").click();
  assert.equal(shown(context), "2026-11");
  assert.equal(get("month-today").disabled, true);
  assert.equal(get("month-label").textContent, "Dezember 2026");
});

test("polling keeps a manually chosen earlier month", async () => {
  const { context, get, state } = load();
  state.status = status("2026-12-26");
  await vm.runInContext("refresh()", context);
  get("month-prev").click();
  await vm.runInContext("refresh()", context);
  await vm.runInContext("refresh()", context);
  assert.equal(shown(context), "2026-10");
  assert.equal(get("month-today").disabled, false);
});

test("today button follows the app's rollover day", async () => {
  const { context, get, state } = load();
  state.status = status("2026-12-26");
  await vm.runInContext("refresh()", context);
  get("month-prev").click();
  state.status = status("2027-01-01");
  await vm.runInContext("refresh()", context);
  assert.equal(shown(context), "2026-10");
  get("month-today").click();
  assert.equal(shown(context), "2027-0");
  assert.equal(get("month-today").disabled, true);
});
