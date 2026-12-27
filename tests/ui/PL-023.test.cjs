const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/log.js"), "utf8");
const html = fs.readFileSync(path.join(__dirname, "../../extension/log.html"), "utf8");

function makeElement() {
  const listeners = {};
  return {
    value: "", hidden: false, textContent: "", title: "", disabled: false,
    classList: { toggle() {}, add() {}, remove() {} },
    addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
    async fire(type, event) {
      for (const fn of listeners[type] || []) await fn(event);
    },
    replaceChildren() {}, focus() {}, append() {}, click() {},
  };
}

async function setup() {
  const elements = {};
  const document = {
    getElementById(id) { return (elements[id] = elements[id] || makeElement()); },
    createElement() { return makeElement(); },
  };
  const calls = [];
  const pending = [];
  const payload = {
    today: "2026-12-26", entries: [], file: "", fields: { done: "a", result: "b", next: "c" },
    min_done_chars: 1, min_other_chars: 1,
  };
  const fetch = (url, options) => {
    if (!options || !options.method) return Promise.resolve({ ok: true, json: async () => payload });
    calls.push(options);
    return new Promise((resolve) => pending.push(() => resolve({ ok: true, json: async () => payload })));
  };
  const context = vm.createContext({
    document, fetch, PLOCK: { api: "", copyText: async () => {} }, console, Date,
  });
  const form = document.getElementById("form");
  let validations = 0;
  form.requestSubmit = () => {
    validations += 1;
    return form.fire("submit", { preventDefault() {} });
  };
  vm.runInContext(source, context);
  await new Promise((resolve) => setImmediate(resolve));
  return { document, calls, pending, validations: () => validations };
}

const key = (extra) => ({ key: "Enter", preventDefault() { this.prevented = true; }, ...extra });

test("html announces the shortcut next to the action", () => {
  assert.match(html, /id="shortcut-hint"/);
  assert.match(html, /Strg/);
});

test("Ctrl+Enter and Cmd+Enter submit through the form validation", async () => {
  const t = await setup();
  const field = t.document.getElementById("f-done");
  const ctrl = key({ ctrlKey: true });
  await field.fire("keydown", ctrl);
  assert.strictEqual(ctrl.prevented, true);
  assert.strictEqual(t.validations(), 1);
  t.pending.splice(0).forEach((done) => done());
  await new Promise((resolve) => setImmediate(resolve));
  await t.document.getElementById("f-next").fire("keydown", key({ metaKey: true }));
  assert.strictEqual(t.validations(), 2);
});

test("plain Enter and IME composition do not submit", async () => {
  const t = await setup();
  const field = t.document.getElementById("f-result");
  const plain = key({});
  await field.fire("keydown", plain);
  await field.fire("keydown", key({ ctrlKey: true, isComposing: true }));
  await field.fire("keydown", key({ metaKey: true, keyCode: 229 }));
  assert.strictEqual(plain.prevented, undefined);
  assert.strictEqual(t.validations(), 0);
});

test("no double submission while a request is running", async () => {
  const t = await setup();
  const field = t.document.getElementById("f-done");
  await field.fire("keydown", key({ ctrlKey: true }));
  await field.fire("keydown", key({ ctrlKey: true }));
  await field.fire("keydown", key({ ctrlKey: true, repeat: true }));
  assert.strictEqual(t.calls.length, 1);
  assert.strictEqual(t.document.getElementById("submit").disabled, true);
  t.pending.splice(0).forEach((done) => done());
  await new Promise((resolve) => setImmediate(resolve));
  assert.strictEqual(t.document.getElementById("submit").disabled, false);
  await field.fire("keydown", key({ ctrlKey: true }));
  assert.strictEqual(t.calls.length, 2);
});
