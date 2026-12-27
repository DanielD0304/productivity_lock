const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/woche.js"), "utf8");

function makeNode() {
  const node = {
    handlers: {}, children: [], dataset: {}, style: { setProperty() {} }, value: "", textContent: "", hidden: false,
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    addEventListener(type, fn) { (node.handlers[type] ||= []).push(fn); },
    append(...c) { node.children.push(...c); }, replaceChildren(...c) { node.children = c; },
    setAttribute() {}, querySelector: () => null, querySelectorAll: () => [], focus() {}, select() {},
    showModal() { node.open = true; }, close() { node.open = false; },
  };
  return node;
}

async function boot() {
  const week = {
    week: "2026-12-21", first: "2026-01-05", current: true, today: "2026-12-23", reached: false, draw: null,
    days: ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26", "2026-12-27"],
    parts: [{ a: 3600 }, { a: 3600 }, {}, {}, {}, {}, {}], subjects: [{ id: "a", title: "Mathe", slot: 0 }],
    seconds: 7200, before_seconds: 0, goal_seconds: 36000, steps: [36000, 54000], tasks: { done: 0, total: 0 }, papers: 0,
    settings: { goal: 10, bonus: 5, cap: 50, gifts: ["a", "b", "c"], euros: [1, 2, 3], },
    pots: { ziel: { title: "Reise", target: 500, balance: 10 }, spass: { title: "Spaß", balance: 5 } }, open: [],
    month: { key: "2026-12", given: 0 }, odds: [], wheel: [],
  };
  const nodes = {};
  const form = makeNode();
  form.elements = { goal: makeNode(), bonus: makeNode(), cap: makeNode(), gift: [makeNode(), makeNode(), makeNode()],
    euro: [makeNode(), makeNode(), makeNode()], pot: makeNode(), target: makeNode(), saved: makeNode(), fun: makeNode() };
  nodes["settings-form"] = form;
  const requests = [];
  const document = {
    hidden: false, addEventListener() {},
    getElementById: (id) => (nodes[id] ||= makeNode()),
    createElement: () => makeNode(), createElementNS: () => makeNode(),
  };
  const context = {
    document, console, setInterval() {}, Math, JSON, Number, String, Object, Array, Date, Promise, Error, TypeError,
    matchMedia: () => ({ matches: true }), performance: { now: () => 0 }, requestAnimationFrame() {},
    navigator: {},
    PLOCK: {
      api: "http://x", SUBJECT_TINTS: ["red"],
      duration: (s) => `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, "0")}`,
    },
    fetch: async (url, init) => {
      requests.push({ url, init });
      return { ok: true, json: async () => JSON.parse(JSON.stringify(week)) };
    },
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  await new Promise((resolve) => setImmediate(resolve));
  Object.defineProperty(context, "loaded", { get: () => vm.runInContext("data", context) });
  return { nodes, form, requests, week, context };
}

const fire = (node, type, event = {}) => (node.handlers[type] || []).forEach((fn) => fn(event));
const type = (app, value) => {
  app.form.elements.goal.value = value;
  fire(app.form, "input", { target: { name: "goal" } });
};

test("preview shows progress for the typed goal without requests or mutation", async () => {
  const app = await boot();
  const before = app.requests.length;
  const snapshot = JSON.stringify(app.context.loaded);
  fire(app.nodes["settings-open"], "click");
  assert.strictEqual(app.form.elements.goal.value, 10);
  type(app, "4");
  const text = app.nodes["goal-preview"].textContent;
  assert.match(text, /nicht gespeichert/);
  assert.match(text, /50 %/);
  type(app, "2");
  assert.match(app.nodes["goal-preview"].textContent, /geschafft/);
  assert.strictEqual(app.requests.length, before);
  assert.strictEqual(JSON.stringify(app.context.loaded), snapshot);
  assert.strictEqual(app.context.loaded.goal_seconds, 36000);
});

test("invalid input shows a hint and still sends nothing", async () => {
  const app = await boot();
  const before = app.requests.length;
  fire(app.nodes["settings-open"], "click");
  for (const bad of ["", "abc", "0", "-3", "61", "Infinity"]) {
    type(app, bad);
    assert.match(app.nodes["goal-preview"].textContent, /1 bis 60/, bad);
  }
  assert.strictEqual(app.requests.length, before);
});

test("cancel clears the preview and sends nothing", async () => {
  const app = await boot();
  const before = app.requests.length;
  fire(app.nodes["settings-open"], "click");
  type(app, "5");
  assert.notStrictEqual(app.nodes["goal-preview"].textContent, "");
  fire(app.nodes["settings-cancel"], "click");
  assert.strictEqual(app.nodes["goal-preview"].textContent, "");
  assert.strictEqual(app.nodes.settings.open, false);
  type(app, "5");
  fire(app.nodes.settings, "cancel");
  assert.strictEqual(app.nodes["goal-preview"].textContent, "");
  assert.strictEqual(app.requests.length, before);
  assert.strictEqual(app.context.loaded.goal_seconds, 36000);
});
