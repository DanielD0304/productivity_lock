const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "..", "extension", "gehirn.js"), "utf8");

class Node {
  constructor(id) {
    this.id = id;
    this.attrs = {};
    this.listeners = {};
    this.style = { setProperty() {} };
    this.dataset = {};
    this.classList = { add() {}, remove() {}, toggle() {} };
    this.children = [];
    this.hidden = false;
    this.value = "";
    this.textContent = "";
    this.innerHTML = "";
    this.viewBox = { baseVal: { width: 100 } };
  }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type, event) {
    for (const fn of this.listeners[type] || []) fn(event);
  }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  removeAttribute(name) { delete this.attrs[name]; }
  getAttribute(name) { return this.attrs[name] ?? null; }
  contains() { return false; }
  scrollBy() {}
  closest() { return null; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  scrollIntoView() {}
  focus() {}
  getBoundingClientRect() { return { width: 0, height: 0, left: 0, top: 0 }; }
  getContext() {
    const g = { addColorStop() {} };
    return new Proxy({}, { get: (t, k) => (k in t ? t[k] : () => g), set: (t, k, v) => ((t[k] = v), true) });
  }
}

const TITLES = [
  "Attention Is All You Need", "Attention Variant Two", "Attention Variant Three", "Attention Variant Four",
  "Attention Variant Five", "Attention Variant Six", "Attention Variant Seven", "Attention Variant Eight",
  "Attention Variant Nine", "Attention Variant Ten", "Diffusion Policy Study", "Über Größen",
];

function fixture() {
  const papers = TITLES.map((title, i) => ({
    id: "p" + i, short: i === 10 ? "DiffPol" : "Att" + i, title, why: "Synthetic.", url: "https://example.org/" + i, stage: "s",
  }));
  return {
    plan: { default: "main", paths: [{ id: "main", stages: {}, papers }] },
    progress: {}, today: "2026-12-26", project: "Test", min_summary_chars: 10, min_takeaway_chars: 10,
  };
}

async function show() {
  const nodes = {};
  const requests = [];
  const get = (id) => (nodes[id] ||= new Node(id));
  const document = {
    hidden: false,
    getElementById: get,
    createElement: (tag) => new Node(tag),
    addEventListener() {},
  };
  const observer = class { observe() {} };
  const context = vm.createContext({
    document, console, Proxy, Object, Set, Math, Date, Number, String, Array, JSON, Promise,
    PLOCK: { api: "", loadStatus() {} },
    Reading: { writer: { open: false }, draft: () => null, wave: () => "", store: () => true, close() {}, confirmUndo: () => true },
    getComputedStyle: () => ({ getPropertyValue: () => "#abcdef" }),
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    ResizeObserver: observer,
    IntersectionObserver: observer,
    requestAnimationFrame() {},
    performance: { now: () => 0 },
    innerWidth: 1200,
    devicePixelRatio: 1,
    location: { hash: "", assign() {} },
    setTimeout() {},
    clearTimeout() {},
    fetch: async (url, options = {}) => {
      requests.push({ url, method: options.method || "GET" });
      return { ok: true, json: async () => fixture() };
    },
  });
  vm.runInContext(source, context);
  await new Promise((resolve) => setImmediate(resolve));
  return { get, requests };
}

const type = (q, text) => {
  q.value = text;
  q.dispatch("input", { target: q });
};
const key = (q, name) => {
  const event = { key: name, target: q, prevented: false, preventDefault() { this.prevented = true; } };
  q.dispatch("keydown", event);
  return event;
};
const options = (list) => [...list.innerHTML.matchAll(/<li [^>]*role="option"[^>]*>/g)].length;

test("search lists at most eight hits by title", async () => {
  const { get } = await show();
  type(get("q"), "attention");
  assert.strictEqual(options(get("qres")), 8);
  assert.strictEqual(get("qres").hidden, false);
  assert.strictEqual(get("q").getAttribute("aria-expanded"), "true");
});

test("search matches short names and ignores accents", async () => {
  const { get } = await show();
  type(get("q"), "diffpol");
  assert.strictEqual(options(get("qres")), 1);
  assert.match(get("qres").innerHTML, /Diffusion Policy Study/);
  type(get("q"), "uber grossen");
  assert.strictEqual(options(get("qres")), 0);
  assert.strictEqual(get("qres").hidden, true);
  assert.match(get("qs").textContent, /Keine Treffer/);
  type(get("q"), "uber");
  assert.strictEqual(options(get("qres")), 1);
});

test("arrow keys move the selection and Enter opens the paper panel", async () => {
  const { get, requests } = await show();
  const q = get("q");
  type(q, "diffusion");
  assert.ok(key(q, "ArrowDown").prevented);
  assert.strictEqual(q.getAttribute("aria-activedescendant"), "qo-0");
  type(q, "variant");
  key(q, "ArrowDown");
  key(q, "ArrowDown");
  assert.strictEqual(q.getAttribute("aria-activedescendant"), "qo-1");
  key(q, "ArrowUp");
  key(q, "ArrowUp");
  assert.strictEqual(q.getAttribute("aria-activedescendant"), "qo-7");
  type(q, "diffusion");
  key(q, "ArrowDown");
  key(q, "Enter");
  assert.match(get("panel").innerHTML, /Diffusion Policy Study/);
  assert.strictEqual(get("qres").hidden, true);
  // Opening a paper must not mark it as read or send anything.
  assert.doesNotMatch(get("panel").innerHTML, /Gelesen am/);
  assert.deepStrictEqual(requests.filter((r) => r.method !== "GET"), []);
});

test("Escape closes the list first, then clears the text", async () => {
  const { get } = await show();
  const q = get("q");
  type(q, "attention");
  assert.ok(key(q, "Escape").prevented);
  assert.strictEqual(get("qres").hidden, true);
  assert.strictEqual(q.value, "attention");
  key(q, "Escape");
  assert.strictEqual(q.value, "");
});

test("the finder leaves other keys and the rest of the page alone", async () => {
  const { get } = await show();
  const q = get("q");
  assert.strictEqual(key(q, "ArrowDown").prevented, false);
  assert.strictEqual(key(q, "Escape").prevented, false);
  assert.strictEqual(key(q, "Enter").prevented, false);
  type(q, "attention");
  assert.strictEqual(key(q, "a").prevented, false);
  assert.strictEqual((get("note").listeners.keydown || []).length, 0);
  assert.ok(get("road").innerHTML.length > 0);
  assert.ok(get("areas").innerHTML.length > 0);
  assert.ok(get("map").innerHTML.length > 0);
});
