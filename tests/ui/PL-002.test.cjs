const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = (name) => fs.readFileSync(path.join(__dirname, "..", "..", "extension", name), "utf8");

class Node {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.style = { setProperty() {}, };
    this.className = "";
    this.classList = { toggle() {}, add() {} };
    this.textContent = "";
  }
  append(...nodes) { for (const n of nodes) if (typeof n !== "string") this.children.push(n); }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  setAttribute() {}
  addEventListener() {}
}

function load() {
  const nodes = new Map();
  const document = {
    createElement: (tag) => new Node(tag),
    createElementNS: (ns, tag) => new Node(tag),
    getElementById: (id) => {
      if (!nodes.has(id)) nodes.set(id, new Node("div"));
      return nodes.get(id);
    },
  };
  const context = vm.createContext({
    document,
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    PLOCK: { api: "http://plock.test" },
  });
  vm.runInContext(read("todo.js").replace("const PLOCK_TODO", "var PLOCK_TODO"), context);
  vm.runInContext(read("today.js").replace("const PLOCK_TODAY", "var PLOCK_TODAY"), context);
  return { context, document };
}

function termine(events, today) {
  const { context, document } = load();
  context.PLOCK_TODAY.render({
    checks: {}, day: today, unlocked: false, termine: events, todos: today ? { today } : undefined,
    joker: { active: false, left: 0, per_week: 0 }, rule: { left: 0 },
  });
  return document.getElementById("termine-list").children;
}

const links = (row) => row.children.filter((child) => child.tag === "a");

test("each appointment row is a real link to its day", () => {
  const rows = termine([{ title: "Treffen", kind: "treffen", state: "upcoming", date: "2026-12-30", days: 4 }], "2026-12-26");
  assert.strictEqual(rows.length, 1);
  const [link] = links(rows[0]);
  assert.ok(link, "row contains an anchor");
  assert.strictEqual(link.href, "http://plock.test/termine?day=2026-12-30");
});

test("link keeps card, label and countdown content", () => {
  const rows = termine([{ title: "Treffen", kind: "treffen", state: "upcoming", date: "2026-12-30", days: 4, time: "10:00" }], "2026-12-26");
  const [link] = links(rows[0]);
  const texts = JSON.stringify(link.children.map((c) => [c.tag, c.textContent, c.children.map((k) => k.textContent)]));
  assert.ok(texts.includes("Treffen"));
  assert.ok(texts.includes("in 4 Tagen · 10:00 Uhr"));
});

test("running multi-day appointment opens on today", () => {
  const rows = termine([{ title: "Kurs", kind: "frist", state: "running", date: "2026-12-24", end: "2026-12-28", end_days: 2 }], "2026-12-26");
  assert.strictEqual(links(rows[0])[0].href, "http://plock.test/termine?day=2026-12-26");
});

test("running range across New Year opens on the current day in the new year", () => {
  const rows = termine([{ title: "Kurs", kind: "frist", state: "running", date: "2026-12-29", end: "2027-01-03", end_days: 2 }], "2027-01-01");
  assert.strictEqual(links(rows[0])[0].href, "http://plock.test/termine?day=2027-01-01");
});

test("today is derived from the countdown when the status has no todos", () => {
  const rows = termine([{ title: "Kurs", kind: "frist", state: "running", date: "2026-12-29", end: "2027-01-03", end_days: 2 }], undefined);
  assert.strictEqual(links(rows[0])[0].href, "http://plock.test/termine?day=2027-01-01");
});

test("single-day and ended-today appointments open on their own day", () => {
  const rows = termine([
    { title: "A", kind: "pruefung", state: "running", date: "2026-12-26", days: 0 },
    { title: "B", kind: "frist", state: "running", date: "2026-12-20", end: "2026-12-26", end_days: 0 },
  ], "2026-12-26");
  assert.strictEqual(links(rows[0])[0].href, "http://plock.test/termine?day=2026-12-26");
  assert.strictEqual(links(rows[1])[0].href, "http://plock.test/termine?day=2026-12-26");
});
