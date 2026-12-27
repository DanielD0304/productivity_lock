const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/log.js"), "utf8");
const html = fs.readFileSync(path.join(__dirname, "../../extension/log.html"), "utf8");

function load(entries, today) {
  const elements = {};
  const make = () => ({
    hidden: false, textContent: "", value: "", title: "",
    classList: { toggle() {} }, addEventListener() {}, append() {}, replaceChildren() {}, focus() {},
  });
  const document = {
    getElementById: (id) => (elements[id] ||= make()),
    createElement: make,
  };
  const context = {
    document,
    PLOCK: { api: "" },
    fetch: () => new Promise(() => {}),
    console,
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  context.data = null;
  vm.runInContext(
    `data = ${JSON.stringify({
      entries, today, file: "", fields: { done: "a", result: "b", next: "c" },
      min_done_chars: 1, min_other_chars: 1,
    })}; render();`,
    context,
  );
  return { elements, context };
}

const entry = (day, next) => ({ day, done: "x", result: "y", next });

test("hint shows latest earlier entry with a next step, unsorted list", () => {
  const { elements } = load([
    entry("2026-12-20", "older"),
    entry("2026-12-24", "newest earlier"),
    entry("2026-12-22", "middle"),
  ], "2026-12-26");
  assert.strictEqual(elements.hint.hidden, false);
  assert.strictEqual(elements["hint-text"].textContent, "newest earlier");
  assert.match(elements["hint-summary"].textContent, /24\.12\.2026/);
});

test("hint skips today, blank values and future days", () => {
  const { elements } = load([
    entry("2026-12-26", "today"),
    entry("2026-12-27", "future"),
    entry("2026-12-25", "   "),
    entry("2026-12-24", ""),
    entry("2026-12-23", "usable"),
  ], "2026-12-26");
  assert.strictEqual(elements["hint-text"].textContent, "usable");
});

test("hint is hidden when nothing qualifies and never fills the form", () => {
  const { elements } = load([entry("2026-12-26", "today"), entry("2026-12-25", " ")], "2026-12-26");
  assert.strictEqual(elements.hint.hidden, true);
  assert.strictEqual(elements["f-next"].value, "");
});

test("markup has a collapsible, initially hidden hint", () => {
  assert.match(html, /<details[^>]*id="hint"[^>]*hidden/);
  assert.match(html, /<summary id="hint-summary"/);
});
