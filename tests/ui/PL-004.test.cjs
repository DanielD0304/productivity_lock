const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "..", "extension", "pomodoro.js"), "utf8");
const start = source.indexOf("// SESSION-FILTER-START");
const end = source.indexOf("// SESSION-FILTER-END");

function load() {
  assert.ok(start >= 0 && end > start, "session filter logic exists");
  const context = vm.createContext({});
  vm.runInContext(source.slice(start, end) + "\nthis.filterSessions = filterSessions; this.sessionSummary = sessionSummary;", context);
  return context;
}

const fmt = (seconds) => `${Math.round(seconds / 60)} Min`;
const plain = (value) => JSON.parse(JSON.stringify(value));
const sessions = [
  { id: 1, title: "Mathe", seconds: 1500, full: true },
  { id: 2, title: "Deutsch", seconds: 600, full: false },
  { id: 3, title: "mathe Übung", seconds: 900, full: false },
  { id: 4, title: "Ärger", seconds: 1500, full: true },
];

test("empty data gives an empty selection and no summary", () => {
  const { filterSessions, sessionSummary } = load();
  const selection = plain(filterSessions([], "x", "all"));
  assert.deepStrictEqual(selection, { shown: [], count: 0, seconds: 0 });
  assert.strictEqual(sessionSummary(selection, 0, 0, fmt), "");
});

test("all kinds with an empty search show everything and sum it", () => {
  const { filterSessions } = load();
  const selection = filterSessions(sessions, "  ", "all");
  assert.strictEqual(selection.count, 4);
  assert.strictEqual(selection.seconds, 4500);
});

test("title search ignores case and surrounding blanks", () => {
  const { filterSessions } = load();
  const selection = filterSessions(sessions, " MATHE ", "all");
  assert.deepStrictEqual(plain(selection.shown.map((s) => s.id)), [1, 3]);
  assert.strictEqual(selection.seconds, 2400);
  assert.deepStrictEqual(plain(filterSessions(sessions, "ä", "all").shown.map((s) => s.id)), [4]);
});

test("kind switch separates full from started sessions", () => {
  const { filterSessions } = load();
  const full = filterSessions(sessions, "", "full");
  const partial = filterSessions(sessions, "", "partial");
  assert.deepStrictEqual(plain(full.shown.map((s) => s.id)), [1, 4]);
  assert.deepStrictEqual(plain(partial.shown.map((s) => s.id)), [2, 3]);
  assert.strictEqual(partial.seconds, 1500);
  assert.strictEqual(filterSessions(sessions, "mathe", "partial").count, 1);
  assert.strictEqual(filterSessions(sessions, "nichts", "full").count, 0);
});

test("filtering does not change the input", () => {
  const { filterSessions } = load();
  const copy = plain(sessions);
  filterSessions(sessions, "mathe", "full");
  assert.deepStrictEqual(plain(sessions), copy);
});

test("summary names count and duration and marks a truncated list", () => {
  const { filterSessions, sessionSummary } = load();
  const selection = filterSessions(sessions, "mathe", "all");
  assert.strictEqual(sessionSummary(selection, 4, 4, fmt), "2 Einträge · 40 Min Fokus");
  assert.match(sessionSummary(selection, 4, 9, fmt), /gekürzte Liste: nur die neuesten 4 von 9/);
  assert.match(sessionSummary(filterSessions(sessions, "Deutsch", "all"), 4, 4, fmt), /^1 Eintrag · /);
});
