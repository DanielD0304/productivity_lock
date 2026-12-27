const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/papers.js"), "utf8");

class El {
  constructor(tag, id) {
    this.tag = tag;
    this.id = id;
    this.children = [];
    this.listeners = {};
    this.attrs = {};
    this.dataset = {};
    this.style = {};
    this.value = "";
    this.hidden = false;
    this.textContent = "";
    this.className = "";
    this.classList = { add() {}, remove() {}, toggle() {} };
    return new Proxy(this, {
      get: (t, p) => (p in t ? t[p] : typeof p === "symbol" ? undefined : () => undefined),
    });
  }
  append(...n) { this.children.push(...n); }
  replaceChildren(...n) { this.children = n; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(t, f) { (this.listeners[t] ||= []).push(f); }
  getComputedTextLength() { return 10; }
  querySelectorAll(sel) {
    const out = [];
    const walk = (n) => {
      for (const c of n.children) {
        if (!(c instanceof Object) || !c.children) continue;
        const cls = c.attrs.class || c.className;
        if (sel === "button" ? c.tag === "button" : sel === "svg.graph" ? c.tag === "svg" && cls === "graph" : false) out.push(c);
        walk(c);
      }
    };
    walk(this);
    return out;
  }
  querySelector() { return undefined; }
}

function boot(data) {
  const els = {};
  const document = {
    getElementById: (id) => (els[id] ||= new El("div", id)),
    createElement: (t) => new El(t),
    createElementNS: (_, t) => new El(t),
    querySelector: () => new El("div"),
    querySelectorAll: () => [],
    addEventListener() {},
    fonts: { ready: Promise.resolve() },
  };
  const ctx = {
    document,
    window: { matchMedia: () => ({ matches: false }), addEventListener() {} },
    PLOCK: { api: "", loadStatus() {} },
    location: { hash: "" },
    history: { replaceState() {} },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    fetch: async () => ({ ok: true, json: async () => data }),
    setTimeout, clearTimeout, confirm: () => true, console, JSON, Math, Object, Array, Map, Set, Promise, String, Boolean, Number, decodeURIComponent,
  };
  vm.createContext(ctx);
  vm.runInContext(source, ctx);
  return { els, ctx };
}

const paper = (id, lane = "a") => ({ id, short: `Short ${id}`, title: `Title ${id}`, source: "S", url: "https://example.org", why: "W", stage: 1, lane, related: [] });
const fixture = () => ({
  project: "P", today: "2026-01-02", min_summary_chars: 10, min_takeaway_chars: 10,
  progress: { p2: { read_on: "2026-01-01", summary: "s", takeaway: "t" } },
  review: null, unmarked: null,
  plan: {
    default: "x",
    paths: [
      { id: "x", title: "X", lanes: [{ id: "a", title: "A" }], stages: { 1: "One" }, papers: [paper("p1"), paper("p2"), paper("p3")] },
      { id: "y", title: "Y", lanes: [{ id: "a", title: "A" }], stages: { 1: "One" }, papers: [paper("q1")] },
    ],
  },
});
const settle = () => new Promise((r) => setTimeout(r, 20));

test("unread list shows only unread papers of the current path in order", async () => {
  const data = fixture();
  const before = JSON.stringify(data);
  const { els } = boot(data);
  await settle();
  assert.strictEqual(els["unread-box"].hidden, false);
  assert.strictEqual(els["unread-list"].hidden, true);
  els["unread-toggle"].listeners.click[0]();
  assert.strictEqual(els["unread-list"].hidden, false);
  assert.strictEqual(els["unread-toggle"].attrs["aria-expanded"], "true");
  assert.deepStrictEqual(els["unread-list"].children.map((li) => li.children[0].textContent), ["1. Short p1", "3. Short p3"]);
  assert.strictEqual(els.track.children.length, 2, "full path graph stays");
  assert.strictEqual(JSON.stringify(data), before, "data untouched");
});

test("selecting an unread entry opens that paper", async () => {
  const { els } = boot(fixture());
  await settle();
  els["unread-toggle"].listeners.click[0]();
  els["unread-list"].children[1].children[0].listeners.click[0]();
  assert.strictEqual(els["p-title"].textContent, "Title p3");
});
