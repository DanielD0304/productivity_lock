const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/gehirn.js"), "utf8");

function makeElement() {
  const listeners = {};
  return {
    listeners,
    textContent: "",
    innerHTML: "",
    value: "",
    hidden: false,
    disabled: false,
    dataset: {},
    style: { setProperty() {} },
    classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
    children: [],
    viewBox: { baseVal: { width: 100 } },
    scrollLeft: 0,
    scrollWidth: 0,
    clientWidth: 0,
    addEventListener(type, handler) { (listeners[type] ||= []).push(handler); },
    setAttribute() {},
    removeAttribute() {},
    querySelector: () => makeElement(),
    querySelectorAll: () => [],
    closest: () => null,
    contains: () => false,
    focus() {},
    scrollIntoView() {},
    scrollBy() {},
    getContext: () => new Proxy({}, {
      get: (_, name) => name === "createRadialGradient" ? () => ({ addColorStop() {} }) : () => ({ width: 0 }),
    }),
  };
}

const paper = (id, title) => ({ id, short: id.toUpperCase(), title, why: "w", stage: 0, url: "https://example.org/" + id });

function fixture(due) {
  const read = (day) => ({ read_on: day, takeaway: "t", summary: "s", reviews: [] });
  return {
    today: "2026-12-26",
    project: "Demo",
    plan: { default: "p", paths: [{ id: "p", stages: ["Stufe 1: Basis"], papers: [
      paper("a", "Zebra study"), paper("b", "Alpha study"), paper("c", "Middle study"),
      paper("d", "Unread study"), paper("e", "Quiet study"),
    ] }] },
    progress: { a: read("2026-12-01"), b: read("2026-12-02"), c: read("2026-12-03"), e: read("2026-12-04") },
    review: {
      due,
      next: { a: "2026-12-20", b: "2026-12-20", c: "2026-12-18", d: "2026-12-10" },
      min_recall_chars: 10,
    },
  };
}

async function load(payload) {
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) elements.set(id, makeElement());
    return elements.get(id);
  };
  const calls = [];
  const media = () => ({ matches: false, addEventListener() {} });
  const observer = class { observe() {} };
  const context = {
    PLOCK: { api: "", loadStatus() {} },
    Reading: {
      writer: { open: false },
      wave: () => "",
      draft: () => undefined,
      store: () => true,
      close() {},
      confirmUndo: () => true,
    },
    location: { hash: "", assign() {} },
    document: {
      getElementById: get,
      createElement: makeElement,
      addEventListener() {},
      hidden: false,
    },
    fetch: async (url, options) => {
      calls.push({ url, method: options?.method || "GET" });
      return { ok: true, json: async () => payload };
    },
    matchMedia: media,
    getComputedStyle: () => ({ getPropertyValue: () => "#ffffff" }),
    ResizeObserver: observer,
    IntersectionObserver: observer,
    requestAnimationFrame() {},
    performance: { now: () => 0 },
    innerWidth: 1200,
    devicePixelRatio: 1,
    console,
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  for (let i = 0; i < 10; i++) await new Promise((resolve) => setImmediate(resolve));
  return { get, calls };
}

const ids = (html) => [...html.matchAll(/data-k="(\w+)"/g)].map((m) => m[1]);

test("overview lists only read due papers by due date, then title", async () => {
  const { get } = await load(fixture(["a", "b", "c", "d", "zz"]));
  assert.equal(get("due-list").hidden, false);
  assert.match(get("due-sum").textContent, /\(3\)/);
  assert.deepEqual(ids(get("due-items").innerHTML), ["c", "b", "a"]);
});

test("overview stays hidden when nothing is due", async () => {
  const { get } = await load(fixture([]));
  assert.equal(get("due-list").hidden, true);
  assert.equal(get("due-items").innerHTML, "");
});

test("choosing an entry opens the existing review dialog without sending anything", async () => {
  const { get, calls } = await load(fixture(["a", "b", "c"]));
  const handlers = get("due-items").listeners.click;
  assert.ok(handlers && handlers.length, "overview has a click handler");
  const button = { dataset: { k: "b" } };
  for (const handler of handlers) handler({ target: { closest: () => button } });
  const panel = get("panel").innerHTML;
  assert.match(panel, /Heute wiederholen/);
  assert.match(panel, /id="rec"/);
  assert.deepEqual(calls.filter((c) => c.method !== "GET"), []);
});

test("existing quick action and route views stay in place", async () => {
  const { get } = await load(fixture(["a", "c"]));
  assert.deepEqual(ids(get("due").innerHTML), ["a", "c"]);
  assert.ok(get("due").onclick, "quick action keeps its handler");
  assert.ok(get("road").innerHTML.includes("data-r="), "roadmap is rendered");
  assert.ok(get("map").innerHTML.includes("data-k="), "net plan is rendered");
});
