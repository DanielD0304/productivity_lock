const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/todo.js"), "utf8");

function setup({ answer = true } = {}) {
  const state = { active: null, confirms: [], sends: [] };
  function makeElement(tag) {
    const listeners = {};
    const node = {
      tagName: tag, className: "", children: [], dataset: {}, style: { setProperty() {} }, attrs: {},
      value: "", textContent: "", hidden: false, title: "", type: "",
      classList: { toggle() {}, add() {}, remove() {} },
      setAttribute(key, value) { node.attrs[key] = value; },
      addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
      append(...nodes) { node.children.push(...nodes); },
      replaceChildren(...nodes) { node.children = nodes; },
      focus() { state.active = node; },
      getBoundingClientRect() { return { left: 0, top: 0, width: 0, height: 0 }; },
      async fire(type, event = {}) {
        for (const fn of listeners[type] || []) await fn({ preventDefault() { event.prevented = true; }, ...event });
        return event;
      },
      find(predicate) {
        for (const child of node.children) {
          if (predicate(child)) return child;
          const hit = child.find && child.find(predicate);
          if (hit) return hit;
        }
        return null;
      },
      querySelector() { return node.find((child) => child.tagName === "input"); },
    };
    return node;
  }
  const document = {
    createElement: makeElement,
    createElementNS: makeElement,
    body: makeElement("body"),
  };
  const context = vm.createContext({
    document, console, Date, JSON, Map,
    matchMedia: () => ({ matches: true }),
    confirm: (message) => { state.confirms.push(message); return answer; },
  });
  const api = vm.runInContext(`${source}; PLOCK_TODO`, context);
  const root = makeElement("ul");
  const data = { items: [{ id: "a", text: "Alpha", day: null, done_on: null, tint: 0 }], today: "2026-12-26" };
  const list = api.list(root, {
    send: async (url, body) => { state.sends.push({ url, body }); return data; },
    changed() {},
  });
  list.render(data.items, data.today);
  const row = () => root.children[0];
  const trigger = () => row().find((child) => child.className === "td-text");
  const form = () => row().find((child) => child.className === "td-edit");
  const buttonNamed = (name) => form().find((child) => child.textContent === name);
  return { state, root, trigger, form, buttonNamed };
}

async function open(t) {
  await t.trigger().fire("click");
  assert.ok(t.form());
  return t.form().find((child) => child.tagName === "input");
}

test("Escape without changes closes without request and refocuses the trigger", async () => {
  const t = setup();
  await open(t);
  const event = await t.form().fire("keydown", { key: "Escape" });
  assert.strictEqual(event.prevented, true);
  assert.strictEqual(t.form(), null);
  assert.strictEqual(t.state.sends.length, 0);
  assert.strictEqual(t.state.confirms.length, 0);
  assert.strictEqual(t.state.active, t.trigger());
});

test("Escape during IME composition is ignored", async () => {
  const t = setup();
  await open(t);
  await t.form().fire("keydown", { key: "Escape", isComposing: true });
  await t.form().fire("keydown", { key: "Escape", keyCode: 229 });
  assert.ok(t.form());
  assert.strictEqual(t.state.confirms.length, 0);
});

test("unsaved changes ask before discarding", async () => {
  const refuse = setup({ answer: false });
  const field = await open(refuse);
  field.value = "Beta";
  await refuse.form().fire("keydown", { key: "Escape" });
  assert.strictEqual(refuse.state.confirms.length, 1);
  assert.ok(refuse.form());

  const accept = setup({ answer: true });
  const input = await open(accept);
  input.value = "Beta";
  await accept.buttonNamed("Abbrechen").fire("click");
  assert.strictEqual(accept.state.confirms.length, 1);
  assert.strictEqual(accept.form(), null);
  assert.strictEqual(accept.state.sends.length, 0);
  assert.strictEqual(accept.state.active, accept.trigger());
});

test("delete in the editor is confirmed like on the list", async () => {
  const refuse = setup({ answer: false });
  await open(refuse);
  await refuse.buttonNamed("Löschen").fire("click");
  assert.strictEqual(refuse.state.confirms.length, 1);
  assert.match(refuse.state.confirms[0], /Alpha/);
  assert.strictEqual(refuse.state.sends.length, 0);

  const accept = setup({ answer: true });
  await open(accept);
  await accept.buttonNamed("Löschen").fire("click");
  assert.strictEqual(accept.state.sends.length, 1);
  assert.match(accept.state.sends[0].url, /delete$/);
});
