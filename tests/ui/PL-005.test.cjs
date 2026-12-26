const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "..", "extension", "todo.js"), "utf8");

// Minimal synthetic DOM, just enough for the to-do list.
class Node {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.attributes = {};
    this.listeners = {};
    this.dataset = {};
    this.style = { setProperty() {} };
    this.className = "";
    this.textContent = "";
    this.value = "";
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  focus() {}
  hasClass(name) { return this.className.split(/\s+/).includes(name); }
  all() { return this.children.flatMap((child) => [child, ...child.all()]); }
  querySelector(selector) {
    const [first, second] = selector.split(" ");
    const scope = first.startsWith(".") ? this.all().find((node) => node.hasClass(first.slice(1))) : null;
    if (!scope) return null;
    return second ? scope.all().find((node) => node.tag === second) || null : scope;
  }
  async fire(type) {
    const event = { preventDefault() {} };
    for (const fn of this.listeners[type] || []) await fn(event);
  }
}

function load(today) {
  const calls = [];
  const document = {
    createElement: (tag) => new Node(tag),
    createElementNS: (ns, tag) => new Node(tag),
    body: new Node("body"),
  };
  const context = vm.createContext({
    document,
    matchMedia: () => ({ matches: true }),
    confirm: () => true,
  });
  vm.runInContext(`${source}\nthis.T = PLOCK_TODO;`, context);
  const root = new Node("ul");
  const send = async (url, body) => { calls.push({ url, body }); return { items: [], today }; };
  const view = context.T.list(root, { send, changed: () => null });
  view.render([{ id: 7, text: "Aufgabe", day: null, tint: 0 }], today);
  const row = root.children[0];
  return { T: context.T, root, row, calls, open: () => row.all().find((n) => n.hasClass("td-text")).fire("click") };
}

const plain = (value) => JSON.parse(JSON.stringify(value));
const days = (T, today) => plain(T.rescheduleOptions(today).map((o) => o.day));

test("suggestions on a Sunday reach the very next day", () => {
  const { T } = load("2026-12-27");
  assert.deepStrictEqual(days(T, "2026-12-27"), ["2026-12-27", "2026-12-28", "2026-12-28"]);
});

test("next Monday on a Monday is a week ahead, never today", () => {
  const { T } = load("2026-12-28");
  assert.deepStrictEqual(days(T, "2026-12-28"), ["2026-12-28", "2026-12-29", "2027-01-04"]);
});

test("suggestions cross the new year", () => {
  const { T } = load("2026-12-31");
  assert.deepStrictEqual(days(T, "2026-12-31"), ["2026-12-31", "2027-01-01", "2027-01-04"]);
});

test("editor offers three German suggestions and sends only on save", async () => {
  const { row, root, calls, open } = load("2026-12-31");
  await open();
  const editRow = root.children[0];
  const picks = editRow.all().filter((n) => n.hasClass("td-pick"));
  assert.deepStrictEqual(picks.map((n) => n.textContent), ["Heute", "Morgen", "Nächster Montag"]);
  assert.ok(picks.every((n) => n.attributes["aria-label"] && n.tag === "button"));
  await picks[2].fire("click");
  assert.strictEqual(calls.length, 0, "choosing a suggestion sends nothing");
  const form = editRow.all().find((n) => n.tag === "form");
  await form.fire("submit");
  assert.strictEqual(calls.length, 1);
  assert.strictEqual(calls[0].url, "/todos/7/edit");
  assert.deepStrictEqual(plain(calls[0].body), { text: "Aufgabe", day: "2027-01-04" });
  assert.ok(row);
});
