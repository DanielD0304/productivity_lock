const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/pomodoro.js"), "utf8");
const start = source.indexOf("// SPAN-MEMORY-START");
const end = source.indexOf("// SPAN-MEMORY-END");
const ctx = vm.createContext({});
vm.runInContext((start >= 0 && end > start ? source.slice(start, end) : "throw new Error('missing block');") +
  "\nthis.readSpan = readSpan; this.saveSpan = saveSpan;", ctx);

const fake = (initial) => {
  const items = new Map(initial === undefined ? [] : [["plock.statsSpan", initial]]);
  return { items, getItem: (key) => (items.has(key) ? items.get(key) : null), setItem: (key, value) => items.set(key, value) };
};

test("restores each valid mode", () => {
  for (const mode of ["week", "month", "year"]) assert.strictEqual(ctx.readSpan(() => fake(mode)), mode);
});

test("invalid or missing values fall back to week", () => {
  for (const bad of [undefined, "", "decade", "__proto__", "WEEK", "{\"a\":1}"]) {
    assert.strictEqual(ctx.readSpan(() => fake(bad)), "week");
  }
});

test("denied storage is handled when reading and writing", () => {
  const denied = () => { throw new Error("SecurityError"); };
  assert.strictEqual(ctx.readSpan(denied), "week");
  assert.strictEqual(ctx.saveSpan(denied, "month"), false);
  const full = { getItem: () => null, setItem: denied };
  assert.strictEqual(ctx.saveSpan(() => full, "year"), false);
});

test("stores only the mode and rejects invalid modes", () => {
  const store = fake();
  assert.strictEqual(ctx.saveSpan(() => store, "month"), true);
  assert.deepStrictEqual([...store.items], [["plock.statsSpan", "month"]]);
  assert.strictEqual(ctx.saveSpan(() => store, "Mein Titel"), false);
  assert.strictEqual(store.items.size, 1);
  assert.strictEqual(store.items.get("plock.statsSpan"), "month");
});

test("page restores the mode, saves on switch and ignores stale failures", () => {
  assert.match(source, /let span = readSpan\(/);
  assert.match(source, /saveSpan\(\(\) => window\.localStorage, span\)/);
  assert.match(source, /requested !== /);
});
