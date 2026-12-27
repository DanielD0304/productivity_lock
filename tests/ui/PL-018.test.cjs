const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/termine.js"), "utf8");
const block = source.match(/\/\/ WEEKEND-START([\s\S]*?)\/\/ WEEKEND-END/);

function load() {
  assert.ok(block, "weekend helpers missing");
  const context = vm.createContext({});
  vm.runInContext(`${block[1]}\nthis.api = { weekdayColumn, isWeekend };`, context);
  return context.api;
}

test("weekday columns are Monday-first for local dates", () => {
  const { weekdayColumn } = load();
  assert.strictEqual(weekdayColumn("2026-12-28"), 0);
  assert.strictEqual(weekdayColumn("2026-12-26"), 5);
  assert.strictEqual(weekdayColumn("2026-12-27"), 6);
});

test("Sunday as first of the month and month boundaries map correctly", () => {
  const { weekdayColumn, isWeekend } = load();
  assert.strictEqual(weekdayColumn("2026-11-01"), 6);
  assert.strictEqual(weekdayColumn("2026-02-01"), 6);
  assert.strictEqual(isWeekend("2026-10-31"), true);
  assert.strictEqual(isWeekend("2026-11-02"), false);
  assert.strictEqual(isWeekend("2027-01-01"), false);
  assert.strictEqual(isWeekend("2027-01-02"), true);
});

test("a full week flags exactly Saturday and Sunday", () => {
  const { isWeekend } = load();
  const week = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"];
  assert.deepStrictEqual(week.map(isWeekend), [false, false, false, false, false, true, true]);
});

test("leap day and year change stay consistent", () => {
  const { weekdayColumn } = load();
  assert.strictEqual(weekdayColumn("2028-02-29"), 1);
  assert.strictEqual(weekdayColumn("2026-12-31"), 3);
});
