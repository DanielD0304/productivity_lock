const test = require("node:test");
const assert = require("node:assert");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const dir = path.join(__dirname, "../../extension");
const source = fs.readFileSync(path.join(dir, "gehirn.js"), "utf8");
const html = fs.readFileSync(path.join(dir, "gehirn.html"), "utf8");
const start = source.indexOf("// MAP-CENTER-START");
const end = source.indexOf("// MAP-CENTER-END");
const ctx = vm.createContext({});
vm.runInContext((start >= 0 && end > start ? source.slice(start, end) : "throw new Error('missing block');") +
  "\nthis.mapCenter = mapCenter;", ctx);

const base = { x: 500, y: 100, vw: 1000, vh: 400, sw: 2000, sh: 800, ox: 0, oy: 0, cw: 600, ch: 800, W: 2000, H: 800 };

test("centres the node at the current zoom", () => {
  const r = ctx.mapCenter(base);
  assert.strictEqual(r.left, 700);
  assert.strictEqual(r.top, 0);
});

test("zoom scales the node position", () => {
  const r = ctx.mapCenter({ ...base, sw: 3000, W: 3000, x: 500 });
  assert.strictEqual(r.left, 1200);
});

test("offset of a centred svg is respected", () => {
  assert.strictEqual(ctx.mapCenter({ ...base, ox: 100, x: 500 }).left, 800);
});

test("result is limited to the scrollable area", () => {
  assert.strictEqual(ctx.mapCenter({ ...base, x: 0 }).left, 0);
  assert.strictEqual(ctx.mapCenter({ ...base, x: 1000 }).left, 1400);
  assert.strictEqual(ctx.mapCenter({ ...base, W: 500 }).left, 0);
});

test("invalid measurements give no target", () => {
  assert.strictEqual(ctx.mapCenter({ ...base, x: NaN }), null);
  assert.strictEqual(ctx.mapCenter({ ...base, vw: 0 }), null);
});

test("button exists, is disabled without node and respects reduced motion", () => {
  assert.match(html, /id="map-center"[^>]*disabled[^>]*>Zum ausgewählten Paper</);
  assert.match(source, /\$\("map-center"\)\.disabled=!mapNode\(\)/);
  assert.match(source, /behavior:still\?"auto":"smooth"/);
});
