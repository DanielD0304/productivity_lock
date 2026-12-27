const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/termine.js"), "utf8");

function node(tag = "div") {
  return {
    tag, className: "", hidden: false, disabled: false, checked: false, value: "", dataset: {}, listeners: {},
    style: { setProperty() {} }, children: [], _text: "", parentElement: { hidden: false },
    classList: { toggle() {}, add() {}, remove() {} },
    addEventListener(name, fn) { this.listeners[name] = fn; },
    setAttribute() {}, removeAttribute() {}, focus() {}, querySelector: () => null, querySelectorAll: () => [],
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
    reset() {}, showModal() { this.open = true; }, close() { this.open = false; },
    set textContent(value) { this._text = String(value); this.children = []; },
    get textContent() { return this._text + this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join(""); },
  };
}

const base = { date: "2026-12-28", time: "10:00", end_time: "11:00", end: "", kind: "frist", location: "Raum 4", note: "geheim" };
const events = [
  { ...base, id: "e1", title: "Gekoppelt", revision: 7, google: "g-1", shared: true },
  { ...base, id: "e2", title: "Lokal", revision: 3 },
];

function lineOf(event) {
  const line = node("li");
  const parts = { ".td-meta": node(), ".td-body": node(), time: node() };
  line.querySelector = (sel) => parts[sel] || null;
  return line;
}

async function run() {
  const els = new Map();
  const get = (id) => {
    if (!els.has(id)) els.set(id, node());
    return els.get(id);
  };
  const posts = [];
  const T = {
    shortDate: (iso) => iso, countdown: () => "", eventRow: lineOf,
    element: (tag, cls = "", text = "") => { const n = node(tag); n.className = cls; n._text = text; return n; },
    parse: (iso) => new Date(iso + "T12:00:00"), isoOf: (d) => d.toISOString().slice(0, 10),
    addDays: (iso, n) => { const d = new Date(iso + "T12:00:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); },
    mondayOf: (iso) => iso, eventsOn: () => [], todosOn: () => [], kindTint: () => "red", weekdayHeads: () => [],
    dayCell: () => node(), list: () => ({ render() {} }), adder() {},
  };
  const data = {
    kinds: { frist: "Frist" }, supports_time: true, today: "2026-12-26", events,
    todos: { today: "2026-12-26", items: [] },
  };
  const context = {
    PLOCK: { api: "http://x" }, PLOCK_TODO: T,
    document: { getElementById: get, querySelector: () => node(), addEventListener() {}, hidden: false },
    location: { search: "" }, localStorage: { getItem: () => null, setItem() {} },
    fetch: async (url, opts) => {
      if (opts && opts.method === "POST") posts.push({ url, body: JSON.parse(opts.body) });
      return { ok: true, json: async () => (url.endsWith("/status") ? {} : data) };
    },
    matchMedia: () => ({ matches: false }), confirm: () => true, setTimeout() { return 0; }, clearTimeout() {},
    Option: function (label, value) { return { label, value }; }, URLSearchParams,
    JSON, Object, Array, Math, Number, String, Boolean, Date, Error, Promise, Set, RegExp,
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  for (let i = 0; i < 10; i++) await new Promise((resolve) => setImmediate(resolve));
  return { get, posts };
}

function templateButton(get, title) {
  const all = get("upcoming").children.filter((l) => l.children.some((c) => c.className.includes("template")));
  return all[title === "Gekoppelt" ? 0 : 1].children.find((c) => c.className.includes("template"));
}

for (const [name, index] of [["linked", 0], ["local-only", 1]]) {
  test(`template from ${name} event opens a new local entry without identity data`, async () => {
    const { get, posts } = await run();
    templateButton(get, index ? "Lokal" : "Gekoppelt").listeners.click();
    assert.strictEqual(get("editor").open, true);
    assert.strictEqual(get("t-title").value, events[index].title);
    assert.strictEqual(get("t-kind").value, "frist");
    assert.strictEqual(get("t-location").value, "Raum 4");
    assert.strictEqual(get("t-time").value, "10:00");
    assert.strictEqual(get("t-until").value, "11:00");
    assert.strictEqual(get("t-date").value, "2026-12-28");
    assert.strictEqual(get("t-note").value, "");
    assert.strictEqual(get("t-sync").checked, false);
    assert.strictEqual(get("t-sync").disabled, false);
    assert.strictEqual(get("delete-event").hidden, true);
    assert.strictEqual(get("save-event").textContent, "Hinzufügen");
    assert.strictEqual(posts.length, 0);
    await get("form").listeners.submit({ preventDefault() {} });
    assert.strictEqual(posts.length, 1);
    assert.strictEqual(posts[0].url, "http://x/termine");
    assert.strictEqual(posts[0].body.revision, undefined);
    assert.strictEqual(posts[0].body.sync, false);
    assert.strictEqual(posts[0].body.note, "");
    assert.strictEqual(posts[0].body.id, undefined);
  });
}
