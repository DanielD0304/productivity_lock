const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "..", "..", "extension", "todo.js"), "utf8");

class Node {
  constructor(tag, doc) {
    this.tag = tag;
    this.doc = doc;
    this.children = [];
    this.listeners = {};
    this.attrs = {};
    this.dataset = {};
    this.className = "";
    this.value = "";
    this.hidden = false;
    this.style = { setProperty() {} };
    this.classList = { toggle() {} };
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  removeAttribute(key) { delete this.attrs[key]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  getBoundingClientRect() { return { left: 0, top: 0, width: 0, height: 0 }; }
  focus() { this.doc.activeElement = this; }
  set textContent(text) { this.text = text; }
  get textContent() { return this.text; }
  async fire(type, extra = {}) {
    const event = { preventDefault() {}, ...extra };
    for (const fn of this.listeners[type] || []) await fn(event);
  }
  all() { return this.children.flatMap((child) => [child, ...child.all()]); }
  find(predicate) { return this.all().find(predicate); }
}

function setup() {
  const doc = { activeElement: null };
  doc.createElement = (tag) => new Node(tag, doc);
  doc.createElementNS = (ns, tag) => new Node(tag, doc);
  doc.body = new Node("body", doc);
  const root = new Node("ul", doc);
  root.querySelector = (selector) => {
    const form = root.find((node) => node.className === "td-edit");
    return selector === ".td-edit input" && form ? form.find((node) => node.tag === "input") : null;
  };
  const prompts = [];
  const state = { answer: true };
  const context = {
    document: doc,
    matchMedia: () => ({ matches: true }),
    confirm: (message) => { prompts.push(message); return state.answer; },
    console,
  };
  vm.createContext(context);
  vm.runInContext(`${source}\nglobalThis.TODO = PLOCK_TODO;`, context);
  return { context, root, doc, prompts, state };
}

const items = [
  { id: 1, text: "Erstes", day: null, done_on: null, tint: 0 },
  { id: 2, text: "Zweites", day: null, done_on: null, tint: 1 },
];

function mount(send) {
  const env = setup();
  const sent = [];
  const view = env.context.TODO.list(env.root, {
    send: (route, body) => { sent.push(route); return send(route, body); },
    changed: () => null,
  });
  view.render(items, "2026-12-27");
  const row = (index) => env.root.children[index];
  const textButton = (index) => row(index).find((node) => node.className === "td-text");
  const form = () => env.root.find((node) => node.tag === "form");
  const field = () => form().find((node) => node.tag === "input");
  const named = (label) => form().find((node) => node.tag === "button" && node.text === label);
  return { ...env, sent, textButton, form, field, named, row };
}

test("switching with a changed draft asks and keeps draft and focus on refusal", async () => {
  const m = mount(async () => items);
  await m.textButton(0).fire("click");
  m.field().value = "Geändert";
  m.state.answer = false;
  const input = m.field();
  await m.textButton(1)?.fire("click");
  assert.strictEqual(m.prompts.length, 1);
  assert.strictEqual(m.field(), input);
  assert.strictEqual(m.field().value, "Geändert");
  assert.strictEqual(m.doc.activeElement, input);
  assert.deepStrictEqual(m.sent, []);
});

test("switching with a changed draft proceeds after confirmation", async () => {
  const m = mount(async () => items);
  await m.textButton(0).fire("click");
  m.field().value = "Geändert";
  await m.textButton(1).fire("click");
  assert.strictEqual(m.prompts.length, 1);
  assert.strictEqual(m.field().value, "Zweites");
  assert.deepStrictEqual(m.sent, []);
});

test("switching without changes is allowed directly", async () => {
  const m = mount(async () => items);
  await m.textButton(0).fire("click");
  await m.textButton(1).fire("click");
  assert.strictEqual(m.prompts.length, 0);
  assert.strictEqual(m.field().value, "Zweites");
});

test("switching and further requests are blocked while saving, draft survives an error", async () => {
  let release;
  let fail = false;
  const m = mount(() => new Promise((resolve, reject) => {
    release = () => (fail ? reject(new Error("Fehler")) : resolve(items));
  }));
  await m.textButton(0).fire("click");
  m.field().value = "Geändert";
  const pending = m.form().fire("submit");
  fail = true;
  await m.textButton(1)?.fire("click");
  await m.named("Löschen").fire("click");
  await m.form().fire("submit");
  assert.strictEqual(m.field().value, "Geändert");
  assert.deepStrictEqual(m.sent, ["/todos/1/edit"]);
  release();
  await pending;
  assert.strictEqual(m.field().value, "Geändert");
  assert.strictEqual(m.form().find((node) => node.className === "td-error").text, "Fehler");
  // Unlocked after the failure: switching asks again and a retry is sent.
  m.state.answer = false;
  await m.textButton(1)?.fire("click");
  assert.strictEqual(m.prompts.length, 1);
  fail = false;
  const retry = m.form().fire("submit");
  release();
  await retry;
  assert.deepStrictEqual(m.sent, ["/todos/1/edit", "/todos/1/edit"]);
});

test("switching and requests are blocked while deleting", async () => {
  let release;
  const m = mount(() => new Promise((resolve) => { release = () => resolve(items); }));
  await m.textButton(0).fire("click");
  const pending = m.named("Löschen").fire("click");
  await m.textButton(1)?.fire("click");
  await m.form().fire("submit");
  await m.named("Löschen").fire("click");
  assert.deepStrictEqual(m.sent, ["/todos/1/delete"]);
  assert.ok(m.form());
  release();
  await pending;
});
