const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/today.js"), "utf8");

function node(id) {
  return {
    id, textContent: "", hidden: false, className: "", children: [], dataset: {}, style: {}, open: false,
    classList: { toggle() {}, add() {}, remove() {} },
    addEventListener() {}, append() {}, prepend() {}, focus() {}, setAttribute() {},
    replaceChildren(...items) { this.children = items; },
    querySelector: () => node("q"),
    before(other) { this.inserted = other; },
  };
}

function setup() {
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) elements.set(id, node(id));
    return elements.get(id);
  };
  const created = [];
  const renders = [];
  const parse = (iso) => {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d);
  };
  const media = () => ({ matches: false, addEventListener() {} });
  const context = {
    PLOCK_TODO: {
      mondayOf: () => "2026-12-21",
      addDays: (iso) => iso,
      parse,
      todosOn: (iso, { items, today }) => items.filter((item) => (item.done_on ? item.done_on === iso
        : !item.day || item.day <= today)),
      weekdayHeads: () => [],
      dayCell: () => node("cell"),
      shortDate: (iso) => `${iso.slice(8, 10)}.${iso.slice(5, 7)}.`,
      list: () => ({ render: (...args) => renders.push(args) }),
      adder() {},
    },
    PLOCK: { api: "http://x", duration: (s) => `${s}s` },
    matchMedia: media,
    document: {
      getElementById: (id) => (id === "todo-overdue" ? (elements.get(id) || null) : get(id)),
      createElement: (tag) => {
        const made = node(tag);
        created.push(made);
        made.before = () => {};
        elements.set("__made" + created.length, made);
        return made;
      },
      querySelector: () => node("q"),
      querySelectorAll: () => [],
      addEventListener() {},
      hidden: false,
    },
    JSON, Object, Array, Math, Number, String, Boolean,
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  const api = vm.runInContext("PLOCK_TODAY", context);
  api.wire(async () => ({}), async () => {});
  return { api, created, renders };
}

const item = (id, day, done_on = null) => ({ id, text: id, day, done_on, tint: 0 });
const status = (items) => ({ todos: { today: "2026-12-26", items, events: [] } });
const noteOf = (env) => env.created.find((made) => made.className === "todo-overdue");

test("mixed list counts only open overdue items and names the oldest day", () => {
  const env = setup();
  env.api.prepare(status([
    item("a", "2026-12-20"),
    item("b", "2026-12-24"),
    item("c", null),
    item("d", "2026-12-26"),
    item("e", "2026-12-30"),
    item("f", "2026-12-01", "2026-12-25"),
  ]));
  const note = noteOf(env);
  assert.ok(note, "overdue note exists");
  assert.strictEqual(note.hidden, false);
  assert.match(note.textContent, /^2 überfällige To-dos/);
  assert.match(note.textContent, /20\.12\./);
});

test("single overdue item uses the singular", () => {
  const env = setup();
  env.api.prepare(status([item("a", "2026-12-25")]));
  assert.match(noteOf(env).textContent, /^1 überfälliges To-do/);
});

test("empty list hides the note", () => {
  const env = setup();
  env.api.prepare(status([]));
  const note = noteOf(env);
  assert.ok(note);
  assert.strictEqual(note.hidden, true);
  assert.strictEqual(note.textContent, "");
});

test("list is rendered once per update", () => {
  const env = setup();
  env.api.prepare(status([item("a", "2026-12-20")]));
  assert.strictEqual(env.renders.length, 1);
});
