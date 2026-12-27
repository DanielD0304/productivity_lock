const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/todo.js"), "utf8");

function load() {
  const context = { matchMedia: () => ({ matches: true }), document: {}, JSON, Object, Array, Math, Number, String, Date, Error, Promise };
  vm.createContext(context);
  vm.runInContext(`${source}\nthis.T = PLOCK_TODO;`, context);
  return context.T;
}

function makeForm() {
  const field = { value: "", listeners: {}, addEventListener(n, f) { this.listeners[n] = f; } };
  const error = { hidden: true, textContent: "" };
  const form = {
    listeners: {}, attrs: {},
    addEventListener(n, f) { this.listeners[n] = f; },
    querySelector: (sel) => (sel === "input" ? field : error),
    setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; },
  };
  return { form, field, error, submit: () => form.listeners.submit({ preventDefault() {} }) };
}

function deferred() {
  let resolve, reject;
  const promise = new Promise((a, b) => { resolve = a; reject = b; });
  return { promise, resolve, reject };
}

test("double submit sends one request and keeps text typed meanwhile", async () => {
  const T = load();
  const calls = [];
  const gate = deferred();
  const f = makeForm();
  T.adder(f.form, { send: (p, b) => { calls.push(b); return gate.promise; }, changed() {} });
  f.field.value = "Milch";
  const a = f.submit();
  const b = f.submit();
  f.field.value = "Brot";
  gate.resolve({});
  await Promise.all([a, b]);
  assert.strictEqual(calls.length, 1);
  assert.strictEqual(f.field.value, "Brot");
});

test("successful send clears an unchanged field", async () => {
  const T = load();
  const f = makeForm();
  T.adder(f.form, { send: async () => ({}), changed() {} });
  f.field.value = "Milch";
  await f.submit();
  assert.strictEqual(f.field.value, "");
});

test("different forms submit in parallel", async () => {
  const T = load();
  const calls = [];
  const gates = [deferred(), deferred()];
  const forms = [makeForm(), makeForm()];
  forms.forEach((f, i) => {
    T.adder(f.form, { send: () => { calls.push(i); return gates[i].promise; }, changed() {} });
    f.field.value = `x${i}`;
  });
  const pending = forms.map((f) => f.submit());
  assert.deepStrictEqual(calls, [0, 1]);
  gates.forEach((g) => g.resolve({}));
  await Promise.all(pending);
});

test("failure keeps input and allows a retry", async () => {
  const T = load();
  let attempts = 0;
  const f = makeForm();
  T.adder(f.form, {
    send: async () => { attempts++; if (attempts === 1) throw new Error("Offline"); return {}; },
    changed() {},
  });
  f.field.value = "Milch";
  await f.submit();
  assert.strictEqual(f.field.value, "Milch");
  assert.strictEqual(f.error.hidden, false);
  assert.strictEqual(f.error.textContent, "Offline");
  await f.submit();
  assert.strictEqual(attempts, 2);
  assert.strictEqual(f.field.value, "");
  assert.strictEqual(f.error.hidden, true);
});
