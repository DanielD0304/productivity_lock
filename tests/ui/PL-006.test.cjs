const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "..", "extension", "woche.js"), "utf8");

class Node {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.style = { setProperty() {} };
    this.dataset = {};
    this.className = "";
    this.textContent = "";
    this.hidden = false;
    this.classList = { add() {}, toggle() {} };
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute() {}
  addEventListener() {}
  querySelector() { return null; }
  querySelectorAll() { return []; }
}

const DAYS = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26", "2026-12-27"];

function fixture(today, seconds, current = true) {
  return {
    week: DAYS[0], first: DAYS[0], days: DAYS, today, current, seconds, goal_seconds: 10 * 3600,
    before_seconds: 0, reached: seconds >= 10 * 3600, draw: null, parts: DAYS.map(() => ({})), subjects: [],
    pots: {}, open: [], tasks: { total: 0, done: 0 }, papers: 0, steps: [], month: { key: "2026-12" },
  };
}

async function show(payload) {
  const nodes = {};
  const document = {
    hidden: false,
    getElementById: (id) => (nodes[id] ||= new Node(id)),
    createElement: (tag) => new Node(tag),
    createElementNS: (ns, tag) => new Node(tag),
    addEventListener() {},
  };
  const context = vm.createContext({
    document,
    PLOCK: {
      api: "",
      SUBJECT_TINTS: ["red"],
      duration: (s) => `${Math.floor(s / 3600)} Std ${Math.round((s % 3600) / 60)} Min`,
    },
    fetch: async () => ({ ok: true, json: async () => payload }),
    setInterval() {},
  });
  vm.runInContext(source, context);
  await new Promise((resolve) => setImmediate(resolve));
  return document.getElementById("pace");
}

test("midweek spreads the missing time over the days left, today included", async () => {
  const pace = await show(fixture("2026-12-23", 4 * 3600));
  assert.strictEqual(pace.hidden, false);
  assert.match(pace.textContent, /Noch 6 Std 0 Min/);
  assert.match(pace.textContent, /5 Tage inklusive heute/);
  assert.match(pace.textContent, /1 Std 12 Min pro Tag/);
});

test("on Sunday the whole rest falls on today", async () => {
  const pace = await show(fixture("2026-12-27", 7 * 3600));
  assert.match(pace.textContent, /Noch 3 Std 0 Min bis zum Wochenziel, heute: 3 Std 0 Min pro Tag/);
});

test("a reached goal shows no duration at all", async () => {
  for (const seconds of [10 * 3600, 12 * 3600]) {
    const pace = await show(fixture("2026-12-24", seconds));
    assert.strictEqual(pace.textContent, "Wochenziel erreicht, nichts mehr offen.");
    assert.doesNotMatch(pace.textContent, /-|Min/);
  }
});

test("an archived week gets no forecast", async () => {
  const pace = await show(fixture("2026-12-27", 3 * 3600, false));
  assert.strictEqual(pace.textContent, "");
  assert.strictEqual(pace.hidden, true);
});
