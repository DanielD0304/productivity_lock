const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const dir = path.join(__dirname, "..", "..", "extension");
const js = fs.readFileSync(path.join(dir, "termine.js"), "utf8");
const html = fs.readFileSync(path.join(dir, "termine.html"), "utf8");

function load() {
  const free = js.match(/\/\/ FREE-SLOTS-START[\s\S]*?\/\/ FREE-SLOTS-END/);
  const next = js.match(/\/\/ NEXT-EVENT-START[\s\S]*?\/\/ NEXT-EVENT-END/);
  assert.ok(free && next, "next-event logic present");
  const ctx = vm.createContext({});
  vm.runInContext(`${free[0]}\n${next[0]}\nthis.fn = nextEventFocus;`, ctx);
  return (events, today, now) => {
    const r = ctx.fn(events, today, now);
    return r && { day: r.day, title: r.event.title };
  };
}

test("button and status exist in the page", () => {
  assert.match(html, /id="month-next-event"[^>]*>Nächster Termin</);
  assert.match(html, /id="next-status"[^>]*role="status"/);
});

test("picks the earliest upcoming event and skips finished ones", () => {
  const f = load();
  const events = [
    { title: "old", date: "2026-12-20", time: "09:00", end_time: "10:00" },
    { title: "later", date: "2026-12-30" },
    { title: "soon", date: "2026-12-27", time: "08:00", end_time: "09:00" },
  ];
  assert.deepStrictEqual(f(events, "2026-12-26", "12:00"), { day: "2026-12-27", title: "soon" });
});

test("empty state returns null", () => {
  const f = load();
  assert.strictEqual(f([], "2026-12-26", "12:00"), null);
  assert.strictEqual(f([{ title: "x", date: "2026-12-25", time: "09:00", end_time: "10:00" }], "2026-12-26", "12:00"), null);
});

test("event ending at 00:00 is over, but runs until then", () => {
  const f = load();
  const ends = [{ title: "late", date: "2026-12-25", time: "22:00", end_time: "00:00" }];
  assert.strictEqual(f(ends, "2026-12-26", "00:00"), null);
  assert.deepStrictEqual(f(ends, "2026-12-25", "23:00"), { day: "2026-12-25", title: "late" });
  const dated = [{ title: "d", date: "2026-12-25", end: "2026-12-26", time: "10:00", end_time: "00:00" }];
  assert.strictEqual(f(dated, "2026-12-26", "00:00"), null);
});

test("running multi-day event focuses today", () => {
  const f = load();
  const events = [
    { title: "trip", date: "2026-12-24", end: "2026-12-28" },
    { title: "next", date: "2026-12-27", time: "10:00", end_time: "11:00" },
  ];
  assert.deepStrictEqual(f(events, "2026-12-26", "12:00"), { day: "2026-12-26", title: "trip" });
});

test("all-day event today counts, also after its day started", () => {
  const f = load();
  assert.deepStrictEqual(f([{ title: "ad", date: "2026-12-26" }], "2026-12-26", "23:59"), { day: "2026-12-26", title: "ad" });
  assert.strictEqual(f([{ title: "ad", date: "2026-12-25" }], "2026-12-26", "08:00"), null);
});

test("event running past midnight is still found next day", () => {
  const f = load();
  const events = [{ title: "night", date: "2026-12-25", time: "22:00", end_time: "02:00" }];
  assert.deepStrictEqual(f(events, "2026-12-26", "01:00"), { day: "2026-12-26", title: "night" });
  assert.strictEqual(f(events, "2026-12-26", "02:00"), null);
});
