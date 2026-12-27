const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/pomodoro.js"), "utf8");
const match = source.match(/\/\/ BEST-DAY-START([\s\S]*?)\/\/ BEST-DAY-END/);
const context = {};
vm.createContext(context);
if (match) vm.runInContext(`${match[1]}\nthis.strongestDay = strongestDay;`, context);

const days = (from, values) => values.map((seconds, index) => {
  const date = new Date(`${from}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + index);
  return { key: date.toISOString().slice(0, 10), parts: seconds ? { todo: seconds } : {} };
});
const week = (values) => ({ span: "week", from: "2026-12-14", to: "2026-12-20", buckets: days("2026-12-14", values) });

test("strongest day is named from complete daily values", () => {
  assert.equal(typeof context.strongestDay, "function");
  const best = context.strongestDay(week([600, 3000, 0, 1200, 0, 0, 0]));
  assert.deepEqual({ key: best.key, seconds: best.seconds }, { key: "2026-12-15", seconds: 3000 });
});

test("a tie names the earliest day", () => {
  assert.equal(context.strongestDay(week([0, 900, 900, 0, 900, 0, 0])).key, "2026-12-15");
});

test("aggregated years and missing days give no maximum", () => {
  const year = { span: "year", from: "2026-01-01", to: "2026-12-31", buckets: [{ key: "2026-01", parts: { todo: 5 } }] };
  assert.equal(context.strongestDay(year), null);
  const gap = week([600, 3000, 0, 1200, 0, 0, 0]);
  gap.buckets.splice(2, 1);
  assert.equal(context.strongestDay(gap), null);
  assert.equal(context.strongestDay(week([0, 0, 0, 0, 0, 0, 0])), null);
});
