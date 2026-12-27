const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/shell.js"), "utf8");

function load() {
  const created = [];
  const cache = new Map();
  function el(className = "") {
    const classes = new Set();
    const node = {
      className, dataset: {}, hidden: false, textContent: "", title: "", href: "", children: [], parentNode: {},
      classList: {
        toggle: (name, force) => (force === undefined ? !classes.has(name) : force) ? classes.add(name) : classes.delete(name),
        add: (name) => classes.add(name),
        contains: (name) => classes.has(name),
      },
      append(...items) { this.children.push(...items); },
      prepend(...items) { this.children.unshift(...items); },
      querySelector(selector) {
        if (!cache.has(this)) cache.set(this, new Map());
        const map = cache.get(this);
        if (!map.has(selector)) map.set(selector, el());
        return map.get(selector);
      },
      querySelectorAll: () => [],
      addEventListener() {},
      setAttribute() {},
      insertAdjacentHTML() {},
      cloneNode: () => el(),
      contains: () => false,
      get lastElementChild() { return el(); },
      get firstElementChild() { return el(); },
    };
    created.push(node);
    return node;
  }
  const bar = el();
  const nav = el();
  const document = {
    hidden: false,
    documentElement: { dataset: {} },
    createElement: () => el(),
    getElementById: (id) => (id === "nav" ? nav : null),
    querySelector: (selector) => (selector === ".topbar" ? bar : null),
    addEventListener() {},
  };
  const clockState = { now: new Date(2026, 11, 26, 9, 5).getTime() };
  class FakeDate extends Date {
    constructor(...args) { super(...(args.length ? args : [clockState.now])); }
    static now() { return clockState.now; }
  }
  const context = {
    document,
    location: { protocol: "http:", origin: "http://pc.local", hostname: "pc.local", pathname: "/woche" },
    Date: FakeDate,
    Element: function Element() {},
    URL,
    setInterval: () => 0,
    fetch: () => Promise.reject(new Error("offline")),
    console,
  };
  vm.createContext(context);
  const plock = vm.runInContext(`${source}\n;PLOCK`, context);
  const state = created.find((node) => node.className === "state");
  return { plock, state, clockState };
}

const status = { rule: { finished: 1, required: 3 }, unlocked: false, pomodoro: null, checks: {}, week: {} };

test("no time is shown before the first success", () => {
  const { plock, state } = load();
  plock.showStatus(null);
  assert.strictEqual(state.textContent, "Keine Verbindung");
  assert.doesNotMatch(state.textContent, /\d{1,2}:\d{2}/);
});

test("last successful fetch is shown as local time on failure", () => {
  const { plock, state, clockState } = load();
  plock.showStatus(status);
  clockState.now = new Date(2026, 11, 26, 9, 20).getTime();
  plock.showStatus(null);
  assert.match(state.textContent, /^Keine Verbindung/);
  assert.match(state.textContent, /09:05/);
  assert.doesNotMatch(state.textContent, /09:20/);
});

test("the hint disappears after reconnecting", () => {
  const { plock, state } = load();
  plock.showStatus(status);
  plock.showStatus(null);
  plock.showStatus(status);
  assert.strictEqual(state.textContent, "1 von 3");
  assert.doesNotMatch(state.textContent, /Verbindung|\d{2}:\d{2}/);
});
