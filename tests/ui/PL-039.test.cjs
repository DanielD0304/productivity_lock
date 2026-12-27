const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/pomodoro.js"), "utf8");
const start = source.indexOf("/** The next phase boundary");
const end = source.indexOf("function drawNextPhase");
assert.ok(start >= 0 && end > start, "nextPhaseText not found");

function textFor(mode, settings) {
  const context = {
    data: { running: true, mode, round: 0, settings: { rounds: 4, ...settings } },
    remaining: () => 600,
    T: { shortDate: (value) => value, isoOf: (date) => date.toISOString() },
    PHASES: { focus: "Fokus", short: "Kurze Pause", long: "Lange Pause" },
    clockTime: () => "12:00",
  };
  vm.createContext(context);
  vm.runInContext(`${source.slice(start, end)}\nthis.result = nextPhaseText();`, context);
  return context.result;
}

test("focus with autostart of breaks promises the next break", () => {
  const text = textFor("focus", { auto_breaks: true, auto_focus: false });
  assert.match(text, /^Nächste Pause/);
  assert.doesNotMatch(text, /manuell/);
});

test("focus without autostart of breaks names end and manual continuation", () => {
  const text = textFor("focus", { auto_breaks: false, auto_focus: true });
  assert.doesNotMatch(text, /^Nächste/);
  assert.match(text, /Fokus endet/);
  assert.match(text, /manuell/);
});

test("break with autostart of focus promises the next focus", () => {
  const text = textFor("short", { auto_breaks: false, auto_focus: true });
  assert.match(text, /^Nächster Fokus/);
  assert.doesNotMatch(text, /manuell/);
});

test("break without autostart of focus names end and manual continuation", () => {
  const text = textFor("long", { auto_breaks: true, auto_focus: false });
  assert.doesNotMatch(text, /^Nächster/);
  assert.match(text, /Lange Pause endet/);
  assert.match(text, /manuell/);
});
