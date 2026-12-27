const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/pomodoro.js"), "utf8");

function node(id) {
  const listeners = {};
  const attributes = {};
  return {
    id, textContent: "", hidden: false, children: [], dataset: {}, style: { setProperty() {} }, elements: {},
    classList: { toggle() {}, add() {}, remove() {} },
    addEventListener(type, fn) { listeners[type] = fn; },
    setAttribute(name, value) { attributes[name] = value; },
    getAttribute: (name) => attributes[name],
    replaceChildren(...items) { this.children = items; },
    append() {}, focus() {}, closest: () => null, listeners,
  };
}

async function setup(state, start) {
  const clock = { now: start.getTime() };
  class FakeDate extends Date {
    constructor(...args) {
      if (args.length) super(...args);
      else super(clock.now);
    }
    static now() { return clock.now; }
  }
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) {
      const created = node(id);
      if (id === "settings-form") created.elements = { sound: node("sound"), volume: node("volume") };
      elements.set(id, created);
    }
    return elements.get(id);
  };
  const isoOf = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  const context = {
    PLOCK_TODO: {
      element: () => node("x"), adder() {}, tintOf: () => "", isoOf,
      shortDate: (iso) => `${iso.slice(8, 10)}.${iso.slice(5, 7)}.`,
    },
    PLOCK: {
      api: "http://x", duration: (s) => `${s}s`, SUBJECT_TINTS: ["a"], loadStatus() {},
    },
    document: {
      getElementById: get,
      querySelector: () => node("q"),
      querySelectorAll: () => [],
      createElementNS: () => node("svg"),
      addEventListener() {},
      activeElement: null,
      hidden: false,
    },
    window: {},
    fetch: async () => ({ ok: true, json: async () => state }),
    setInterval() {},
    setTimeout() {},
    confirm: () => true,
    Date: FakeDate, String, Number, Boolean, Promise, Math, JSON, Object, Array,
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  await new Promise((resolve) => setTimeout(resolve, 10));
  return { get, clock };
}

const base = (extra) => ({
  mode: "focus", running: true, started: true, round: 0, length_seconds: 1500, remaining_seconds: 600,
  settings: { focus: 25, short: 5, long: 15, rounds: 4, sound: "aus", volume: 0, auto_breaks: false, auto_focus: false },
  todos: [], subjects: [], target: { todo: null, category: "none", title: "" }, credit: null,
  today: { seconds: 0, full: 0 }, streak: 0, logged_sessions: 0, day: "2026-12-26",
  ...extra,
});

const shown = (env) => (env.get("next-phase").hidden ? "" : env.get("next-phase").textContent);

test("running focus names the next short break with local time", async () => {
  const env = await setup(base({}), new Date(2026, 11, 26, 10, 0, 0));
  assert.match(shown(env), /Nächste Pause/);
  assert.match(shown(env), /10:10 Uhr/);
  assert.match(shown(env), /Kurze Pause/);
});

test("last round of the cycle announces the long break", async () => {
  const env = await setup(base({ round: 3 }), new Date(2026, 11, 26, 10, 0, 0));
  assert.match(shown(env), /Lange Pause/);
});

test("running break names the next focus start", async () => {
  const env = await setup(base({ mode: "short", remaining_seconds: 300 }), new Date(2026, 11, 26, 10, 0, 0));
  assert.match(shown(env), /Nächster Fokus/);
  assert.match(shown(env), /10:05 Uhr/);
});

test("paused or stopped timer shows nothing", async () => {
  const paused = await setup(base({ running: false }), new Date(2026, 11, 26, 10, 0, 0));
  assert.strictEqual(shown(paused), "");
  const pausedBreak = await setup(base({ running: false, mode: "long" }), new Date(2026, 11, 26, 10, 0, 0));
  assert.strictEqual(shown(pausedBreak), "");
});

test("boundary after midnight carries the date", async () => {
  const env = await setup(base({ remaining_seconds: 900 }), new Date(2026, 11, 26, 23, 50, 0));
  assert.match(shown(env), /00:05 Uhr/);
  assert.match(shown(env), /27\.12\./);
});

test("same-day boundary has no date", async () => {
  const env = await setup(base({}), new Date(2026, 11, 26, 10, 0, 0));
  assert.doesNotMatch(shown(env), /\d\d\.\d\d\./);
});

test("existing finish forecast still shows next to it", async () => {
  const todos = [{ id: "t", text: "x", estimate: 2, full: 0 }];
  const env = await setup(base({ todos }), new Date(2026, 11, 26, 10, 0, 0));
  assert.match(env.get("finish").textContent, /Noch 2 Pomodoros, fertig um/);
  assert.match(shown(env), /Nächste Pause/);
});
