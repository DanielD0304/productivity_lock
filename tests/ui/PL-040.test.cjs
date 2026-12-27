const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/woche.js"), "utf8");

function makeContext() {
  const node = () => new Proxy(function () {}, {
    get: (target, key) => (key in target ? target[key] : key === "elements" ? {} : node()),
    set: () => true,
    apply: () => node(),
  });
  const calls = [];
  const context = vm.createContext({
    document: { getElementById: () => node(), addEventListener() {}, hidden: false },
    PLOCK: { api: "", duration: (s) => `${Math.round(s / 60)}m`, SUBJECT_TINTS: ["x"] },
    fetch: (...args) => { calls.push(args); return Promise.reject(new TypeError("offline")); },
    setInterval() {},
    navigator: {},
    matchMedia: () => ({ matches: true }),
  });
  vm.runInContext(source, context);
  vm.runInContext(`data = {
    week: "2026-12-21", today: "2026-12-27", seconds: 3600,
    days: ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26", "2026-12-27"],
  };`, context);
  calls.length = 0;
  return { context, calls };
}

test("whole hours within bounds are accepted", () => {
  const { context } = makeContext();
  for (const value of ["1", "10", " 60 "]) {
    assert.strictEqual(vm.runInContext(`goalPreview(${JSON.stringify(value)}).ok`, context), true, value);
  }
});

test("fractions and invalid input are rejected", () => {
  const { context } = makeContext();
  for (const value of ["1.5", "1,5", "0", "61", "-3", "", "abc", "1e1", "0x10"]) {
    assert.strictEqual(vm.runInContext(`goalPreview(${JSON.stringify(value)}).ok`, context), false, value);
  }
});

test("comparison week and validity are stated separately", () => {
  const { context, calls } = makeContext();
  const text = vm.runInContext('goalPreview("10").text', context);
  assert.match(text, /Vergleichswoche: 21\. bis 27\. Dezember/);
  assert.match(text, /Gilt erst ab Montag, 28\. Dezember/);
  assert.match(text, /noch nicht gespeichert/);
  assert.strictEqual(calls.length, 0);
});
