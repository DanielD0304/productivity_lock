const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/woche.js"), "utf8");

function fakeElement() {
  const listeners = {};
  const target = {
    textContent: "", value: "", hidden: false, disabled: false, dataset: {},
    style: { setProperty() {} },
    classList: { add() {}, toggle() {} },
    listeners,
    addEventListener(type, fn) { listeners[type] = fn; },
    focus() { target.focused = true; },
    select() { target.selected = true; },
  };
  return new Proxy(target, { get: (t, key) => (key in t ? t[key] : () => {}) });
}

function weekData(week) {
  const start = new Date(`${week}T12:00:00Z`);
  const days = [...Array(7)].map((_, i) => new Date(start.getTime() + i * 86400000).toISOString().slice(0, 10));
  return {
    week, days, first: "2026-01-05", current: true, today: days[2], seconds: 7200, goal_seconds: 36000,
    before_seconds: 0, reached: false, draw: null, steps: [36000, 54000], subjects: [],
    parts: days.map(() => ({})), tasks: { total: 0, done: 0 }, papers: 0, open: [],
    pots: { ziel: { title: "Ziel", balance: 0, target: 100 }, spass: { title: "Spaß", balance: 0 } },
  };
}

async function setup() {
  const elements = {};
  const deferred = [];
  const context = {
    PLOCK: { api: "", duration: (s) => `${s}s`, SUBJECT_TINTS: ["red"] },
    document: {
      hidden: false,
      getElementById: (id) => (elements[id] ??= fakeElement()),
      createElement: () => fakeElement(),
      createElementNS: () => fakeElement(),
      addEventListener() {},
    },
    navigator: {
      clipboard: {
        writeText: () => new Promise((resolve, reject) => deferred.push({ resolve, reject })),
      },
    },
    fetch: async (url) => {
      const week = /week=([\d-]+)/.exec(url)?.[1] ?? "2026-12-21";
      return { ok: true, json: async () => weekData(week) };
    },
    setInterval() {},
    performance: { now: () => 0 },
    requestAnimationFrame() {},
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  await new Promise((resolve) => setImmediate(resolve));
  const click = () => elements["review-copy"].listeners.click();
  const nextWeek = async () => {
    await vm.runInContext('load("2026-12-28")', context);
  };
  const sameWeek = async () => {
    await vm.runInContext('load("2026-12-21")', context);
  };
  return { elements, deferred, click, nextWeek, sameWeek };
}

test("late clipboard success of the old week is ignored", async () => {
  const { elements, deferred, click, nextWeek } = await setup();
  click();
  await nextWeek();
  deferred[0].resolve();
  await new Promise((resolve) => setImmediate(resolve));
  assert.strictEqual(elements["review-text"].value, "");
  assert.strictEqual(elements["review-text"].hidden, true);
  assert.strictEqual(elements["review-status"].textContent, "");
});

test("late clipboard failure of the old week is ignored", async () => {
  const { elements, deferred, click, nextWeek } = await setup();
  click();
  await nextWeek();
  deferred[0].reject(new Error("denied"));
  await new Promise((resolve) => setImmediate(resolve));
  assert.strictEqual(elements["review-text"].value, "");
  assert.strictEqual(elements["review-text"].hidden, true);
  assert.strictEqual(elements["review-status"].textContent, "");
});

test("week change resets a manual copy text and status", async () => {
  const { elements, deferred, click, nextWeek } = await setup();
  click();
  deferred[0].reject(new Error("denied"));
  await new Promise((resolve) => setImmediate(resolve));
  assert.strictEqual(elements["review-text"].hidden, false);
  assert.ok(elements["review-text"].value.startsWith("Wochenrückblick"));
  await nextWeek();
  assert.strictEqual(elements["review-text"].value, "");
  assert.strictEqual(elements["review-text"].hidden, true);
  assert.strictEqual(elements["review-status"].textContent, "");
});

test("existing manual copy survives a reload of the same week", async () => {
  const { elements, deferred, click, sameWeek } = await setup();
  click();
  deferred[0].reject(new Error("denied"));
  await new Promise((resolve) => setImmediate(resolve));
  const text = elements["review-text"].value;
  const status = elements["review-status"].textContent;
  await sameWeek();
  assert.strictEqual(elements["review-text"].hidden, false);
  assert.strictEqual(elements["review-text"].value, text);
  assert.strictEqual(elements["review-status"].textContent, status);
});
