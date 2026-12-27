const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../extension/log.js"), "utf8");

const FIELDS = { done: "Gemacht", result: "Ergebnis", next: "Als Nächstes" };
const ENTRIES = ["2026-03-09", "2026-03-08", "2026-03-07", "2026-03-06"].map((day) => ({
  day, done: `done ${day}`, result: `result ${day}`, next: `next ${day}`,
}));

function setup() {
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) {
      const listeners = {};
      elements.set(id, {
        id, value: "", textContent: "", hidden: false, title: "",
        classList: { toggle() {} },
        addEventListener(type, fn) { listeners[type] = fn; },
        listeners, replaceChildren() {}, focus() {},
      });
    }
    return elements.get(id);
  };
  const copied = [];
  const context = {
    PLOCK: { api: "http://x", copyText: async (text) => { copied.push(text); } },
    document: { getElementById: get, createElement: () => ({ append() {}, classList: {} }) },
    fetch: async () => ({
      ok: true,
      json: async () => ({
        entries: ENTRIES.map((entry) => ({ ...entry })), fields: FIELDS, today: "2026-03-09",
        min_done_chars: 1, min_other_chars: 1, file: "",
      }),
    }),
    Date, String, Number, Boolean, Promise,
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  return { get, copied };
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 10));

async function ready() {
  const env = setup();
  await tick();
  return env;
}

async function click(env) {
  await env.get("copy").listeners.click();
}

test("inclusive range copies ascending with all fields", async () => {
  const env = await ready();
  env.get("since").value = "2026-03-07";
  env.get("until").value = "2026-03-08";
  await click(env);
  assert.strictEqual(env.copied.length, 1);
  const text = env.copied[0];
  assert.ok(text.includes("07.03.2026") && text.includes("08.03.2026"));
  assert.ok(!text.includes("09.03.2026") && !text.includes("06.03.2026"));
  assert.ok(text.indexOf("07.03.2026") < text.indexOf("08.03.2026"));
  for (const key of ["done", "result", "next"]) {
    assert.ok(text.includes(`- ${FIELDS[key]}: ${key} 2026-03-08`));
  }
});

test("empty until keeps the range open", async () => {
  const env = await ready();
  env.get("since").value = "2026-03-08";
  env.get("until").value = "";
  await click(env);
  assert.ok(env.copied[0].includes("09.03.2026") && env.copied[0].includes("08.03.2026"));
  assert.ok(!env.copied[0].includes("07.03.2026"));
});

test("preview shows the count and updates on change", async () => {
  const env = await ready();
  env.get("since").value = "2026-03-06";
  env.get("until").value = "2026-03-07";
  env.get("until").listeners.change();
  assert.match(env.get("export-count").textContent, /^2 /);
  env.get("until").value = "2026-03-06";
  env.get("until").listeners.change();
  assert.match(env.get("export-count").textContent, /^1 /);
});

test("invalid order copies nothing and shows a message", async () => {
  const env = await ready();
  env.get("since").value = "2026-03-09";
  env.get("until").value = "2026-03-06";
  env.get("until").listeners.change();
  await click(env);
  assert.strictEqual(env.copied.length, 0);
  assert.match(env.get("copied").textContent, /Bis-Datum/);
  assert.match(env.get("export-count").textContent, /Bis-Datum/);
});

test("same day for both bounds is valid", async () => {
  const env = await ready();
  env.get("since").value = "2026-03-08";
  env.get("until").value = "2026-03-08";
  await click(env);
  assert.strictEqual(env.copied.length, 1);
  assert.ok(env.copied[0].includes("08.03.2026") && !env.copied[0].includes("07.03.2026"));
});
