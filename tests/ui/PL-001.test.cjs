const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/log.js"), "utf8");

function makeElement(id) {
  const el = {
    id, value: "", textContent: "", hidden: false, title: "", children: [], listeners: {},
    className: "", focused: false,
    classList: { toggle() {} },
    addEventListener(type, fn) { (el.listeners[type] ||= []).push(fn); },
    append(...nodes) { el.children.push(...nodes); },
    replaceChildren(...nodes) { el.children = nodes; },
    focus() { el.focused = true; },
    fire(type) { for (const fn of el.listeners[type] || []) fn({ preventDefault() {} }); },
  };
  return el;
}

function text(node) {
  return [node.textContent, ...node.children.map(text)].join(" ");
}

const FIXTURE = {
  today: "2026-03-10",
  file: "",
  min_done_chars: 10,
  min_other_chars: 5,
  fields: { done: "Gemacht", result: "Ergebnis", next: "Als Nächstes" },
  entries: [
    { day: "2026-03-10", done: "Messreihe Alpha", result: "Größe stabil", next: "Wiederholung" },
    { day: "2026-03-09", done: "Literatur gelesen", result: "Nichts, weil Pause", next: "ÄNDERUNG prüfen" },
    { day: "2026-02-01", done: "Aufbau", result: "Rauschen", next: "Kalibrierung" },
  ],
};

async function setup() {
  const elements = {};
  const document = {
    getElementById: (id) => (elements[id] ||= makeElement(id)),
    createElement: (tag) => makeElement(tag),
  };
  const context = {
    document,
    PLOCK: { api: "", copyText: async () => {} },
    fetch: async () => ({ ok: true, json: async () => JSON.parse(JSON.stringify(FIXTURE)) }),
    Date, String, Number, Object, JSON, Promise, console,
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  for (let i = 0; i < 10; i++) await new Promise((resolve) => setImmediate(resolve));
  const $ = (id) => document.getElementById(id);
  const search = (value) => { $("q").value = value; $("q").fire("input"); };
  return { $, search, rows: () => $("entries").children.length };
}

test("shows all entries without a query", async () => {
  const { rows, $ } = await setup();
  assert.strictEqual(rows(), 3);
  assert.strictEqual($("q-count").textContent, "");
});

test("searches all three fields case-insensitively", async () => {
  const { rows, search } = await setup();
  search("MESSREIHE");
  assert.strictEqual(rows(), 1);
  search("nichts");
  assert.strictEqual(rows(), 1);
  search("kalibrierung");
  assert.strictEqual(rows(), 1);
});

test("searches the date in ISO and German notation", async () => {
  const { rows, search } = await setup();
  search("2026-02");
  assert.strictEqual(rows(), 1);
  search("09.03.2026");
  assert.strictEqual(rows(), 1);
});

test("handles umlauts in both cases", async () => {
  const { rows, search } = await setup();
  search("größe");
  assert.strictEqual(rows(), 1);
  search("GRÖSSE".replace("SS", "ß"));
  assert.strictEqual(rows(), 1);
  search("änderung");
  assert.strictEqual(rows(), 1);
  search("nächstes");
  assert.strictEqual(rows(), 0);
});

test("reports the hit count", async () => {
  const { $, search } = await setup();
  search("e");
  assert.match($("q-count").textContent, /^\d+ von 3 Einträgen$/);
  search("2026-03");
  assert.strictEqual($("q-count").textContent, "2 von 3 Einträgen");
});

test("zero hits show an empty state", async () => {
  const { $, search, rows } = await setup();
  search("xyzzy");
  assert.strictEqual(rows(), 0);
  assert.match($("q-count").textContent, /^Keine Treffer/);
});

test("reset restores the list and hides the button", async () => {
  const { $, search, rows } = await setup();
  search("alpha");
  assert.strictEqual($("q-reset").hidden, false);
  $("q-reset").fire("click");
  assert.strictEqual($("q").value, "");
  assert.strictEqual(rows(), 3);
  assert.strictEqual($("q-reset").hidden, true);
  assert.strictEqual($("q-count").textContent, "");
});

test("filtering keeps unsaved form text and the export range", async () => {
  const { $, search, rows } = await setup();
  $("f-done").value = "ungespeicherter Entwurf";
  $("f-result").value = "halber Befund";
  $("f-next").value = "morgen";
  $("since").value = "2026-01-15";
  search("xyzzy");
  assert.strictEqual(rows(), 0);
  search("alpha");
  assert.strictEqual(rows(), 1);
  assert.match(text($("entries").children[0]), /Messreihe Alpha/);
  $("q-reset").fire("click");
  assert.strictEqual($("f-done").value, "ungespeicherter Entwurf");
  assert.strictEqual($("f-result").value, "halber Befund");
  assert.strictEqual($("f-next").value, "morgen");
  assert.strictEqual($("since").value, "2026-01-15");
});
