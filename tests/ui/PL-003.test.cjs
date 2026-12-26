const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "..", "extension", "termine.js"), "utf8");
const start = source.indexOf("// FREE-SLOTS-START");
const end = source.indexOf("// FREE-SLOTS-END");

function freeSlots(day, events) {
  assert.ok(start >= 0 && end > start, "free-slot logic exists");
  const context = vm.createContext({});
  vm.runInContext(source.slice(start, end) + "\nthis.freeSlots = freeSlots;", context);
  const result = context.freeSlots(day, events);
  return JSON.parse(JSON.stringify(result));
}

const day = "2026-12-26";
const ranges = (r) => r.slots.map((s) => `${s.from}-${s.to}`);

test("empty day is free from 08 to 20", () => {
  const r = freeSlots(day, []);
  assert.deepStrictEqual(ranges(r), ["08:00-20:00"]);
  assert.strictEqual(r.uncertain.length, 0);
});

test("full day has no free slot", () => {
  const r = freeSlots(day, [{ title: "A", date: day, time: "07:00", end_time: "13:00" }, { title: "B", date: day, time: "13:00", end_time: "21:00" }]);
  assert.deepStrictEqual(ranges(r), []);
});

test("overlapping and adjacent events merge, short gaps are dropped", () => {
  const r = freeSlots(day, [
    { title: "A", date: day, time: "09:00", end_time: "11:00" },
    { title: "B", date: day, time: "10:00", end_time: "12:00" },
    { title: "C", date: day, time: "12:00", end_time: "13:00" },
    { title: "D", date: day, time: "13:20", end_time: "15:00" },
  ]);
  assert.deepStrictEqual(ranges(r), ["08:00-09:00", "15:00-20:00"]);
});

test("exactly 30 minutes counts as free", () => {
  const r = freeSlots(day, [{ title: "A", date: day, time: "08:30", end_time: "20:00" }]);
  assert.deepStrictEqual(ranges(r), ["08:00-08:30"]);
});

test("overnight events block the start and end of the days they touch", () => {
  const prev = { title: "N", date: "2026-12-25", time: "22:00", end_time: "09:30" };
  assert.deepStrictEqual(ranges(freeSlots(day, [prev])), ["09:30-20:00"]);
  const multi = { title: "M", date: "2026-12-25", end: "2026-12-27", time: "10:00", end_time: "10:00" };
  assert.deepStrictEqual(ranges(freeSlots(day, [multi])), []);
  const late = { title: "L", date: day, time: "19:00", end_time: "02:00" };
  assert.deepStrictEqual(ranges(freeSlots(day, [late])), ["08:00-19:00"]);
});

test("all-day and incomplete events are flagged uncertain, others ignored", () => {
  const r = freeSlots(day, [
    { title: "Ganztag", date: day },
    { title: "Ohne Ende", date: day, time: "10:00" },
    { title: "Andere", date: "2026-12-27" },
  ]);
  assert.deepStrictEqual(r.uncertain.map((e) => e.title), ["Ganztag", "Ohne Ende"]);
  assert.deepStrictEqual(ranges(r), ["08:00-20:00"]);
});
