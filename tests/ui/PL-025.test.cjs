const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../extension/termine.js"), "utf8");
const block = source.slice(source.indexOf("// FREE-SLOTS-START"), source.indexOf("// FREE-SLOTS-END"));
const ctx = vm.createContext({});
vm.runInContext(block + "\nthis.busyMinutes = typeof busyMinutes === 'function' ? busyMinutes : undefined;" +
  "\nthis.freeSlots = freeSlots;", ctx);

test("week busy time counts overlaps once", () => {
  const events = [
    { title: "A", date: "2026-12-21", time: "09:00", end_time: "11:00" },
    { title: "B", date: "2026-12-21", time: "10:00", end_time: "12:30" },
    { title: "C", date: "2026-12-21", time: "14:00", end_time: "15:00" },
  ];
  assert.strictEqual(typeof ctx.busyMinutes, "function");
  assert.strictEqual(ctx.busyMinutes("2026-12-21", events).minutes, 270);
});

test("week busy time splits events at midnight", () => {
  const events = [{ title: "Night", date: "2026-12-21", time: "22:00", end_time: "02:00" }];
  assert.strictEqual(ctx.busyMinutes("2026-12-21", events).minutes, 120);
  assert.strictEqual(ctx.busyMinutes("2026-12-22", events).minutes, 120);
  assert.strictEqual(ctx.busyMinutes("2026-12-23", events).minutes, 0);
});

test("all-day and incomplete events are flagged, not counted", () => {
  const events = [
    { title: "Day", date: "2026-12-21" },
    { title: "Open", date: "2026-12-21", time: "09:00" },
    { title: "Fix", date: "2026-12-21", time: "10:00", end_time: "11:00" },
  ];
  const r = ctx.busyMinutes("2026-12-21", events);
  assert.strictEqual(r.minutes, 60);
  assert.deepStrictEqual(Array.from(r.uncertain, (e) => e.title), ["Day", "Open"]);
});

test("free slot logic still works", () => {
  const events = [{ title: "Fix", date: "2026-12-21", time: "10:00", end_time: "11:00" }];
  const r = ctx.freeSlots("2026-12-21", events);
  assert.deepStrictEqual(Array.from(r.slots, (s) => s.from + "-" + s.to), ["08:00-10:00", "11:00-20:00"]);
});
