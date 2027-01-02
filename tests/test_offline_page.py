"""offline.js in Node: what the phone shows while its entries wait for the PC, and how it keeps them."""
import json
import os
import shutil
import subprocess
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extension", "offline.js")
NODE = shutil.which("node")
# Times are local in the script, so the tests name them as local times too.
PRELUDE = """
const fs = require("fs"), vm = require("vm");
const source = fs.readFileSync(process.argv[1], "utf8");
const at = (text) => new Date(text).getTime() / 1000;
const plan = () => ({ blocks: [
  { kind: "task", ids: ["reading"], title: "Lesen", start: "09:00", end: "09:30", state: "planned" },
  { kind: "task", ids: ["anki"], title: "Anki", start: "12:00", end: "12:30", state: "planned" }], now: 0, next: 1, too_late: [] });
const status = (reading = {}) => ({ day: "2026-11-03", rollover_hour: 1, unlocked: false, checks: {
  reading: { kind: "timer", title: "Lesen", state: "idle", minutes: 20, remaining_seconds: 1200, done: false, prompt: "Was?",
             min_note_chars: 20, progress: { label: "Seite", per: "Buch", rule: "above", max_step: 150, last: [{ name: "Graphen", number: 40 }] }, ...reading },
  anki: { kind: "anki", title: "Anki", done: false, detail: "offen" } },
  side: { todos: [{ text: "Alt", due: null }], termine: [], news: null }, plan: { today: plan(), tomorrow: null } });
const op = (time, path, body = {}) => ({ id: "0", at: at(time), path, body });
const NOTE = { note: "Kapitel drei über Graphen gelesen", number: "60", subject: "graphen" };
"""
PAGE = PRELUDE + """
const stored = [], calls = [];
let online = true, days = {};
const json = (payload, headers = {}, code = 200) => new Response(JSON.stringify(payload), { status: code, headers });
const node = () => ({ setAttribute() {}, append() {}, after() {}, replaceChildren(...cards) { this.cards = cards; }, addEventListener() {},
                      remove() {}, set textContent(text) { this.text = text; }, get textContent() { return this.text || ""; } });
const made = [];
const context = vm.createContext({
  navigator: { userAgent: "Android ProductivityLock/3" }, location: { origin: "http://pc", href: "http://pc/" },
  document: { createElement: () => { const fresh = node(); made.push(fresh); return fresh; }, querySelector: () => node() },
  crypto: globalThis.crypto, structuredClone, Response, Request, URL, AbortSignal, Uint8Array, console,
  fetch: async (input, init = {}) => {
    const url = new URL(input, "http://pc/");
    calls.push(`${init.method || "GET"} ${url.pathname}`);
    if (url.pathname === "/offline/outbox") return json(stored);
    if (url.pathname === "/offline/days") return json({ days });
    if (url.pathname === "/offline/add") { stored.push(JSON.parse(decodeURIComponent(init.headers["X-Plock-Entry"]))); return json({}); }
    if ((init.method || "GET") === "POST") {
      if (!online) throw new TypeError("Failed to fetch");
      return json({ sent: init.headers["X-Plock-Op"] });
    }
    return json(globalThis.answer, online ? {} : { "X-Plock-Offline": "1", "X-Plock-At": String(Date.now() / 1000 - 60) });
  } });
vm.runInContext(source, context);
const ask = async (path, body) => {
  const answer = await context.fetch(path, body === undefined ? {} : { method: "POST", headers: {}, body: JSON.stringify(body) });
  return { code: answer.status, body: await answer.json() };
};
"""


@unittest.skipUnless(NODE, "Node fehlt")
class OfflinePageTest(unittest.TestCase):
    def run_node(self, script, prelude=PRELUDE):
        done = subprocess.run([NODE, "-e", f"{prelude}\n(async () => {{ {script} }})().catch((e) => {{ console.error(e); process.exit(1); }});",
                               SCRIPT], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def apply(self, ops, now, reading="{}", at="2026-11-03T08:00"):
        return self.run_node(f"""
          const page = vm.runInNewContext(source + ";PLOCK_OFFLINE", {{ structuredClone }});
          console.log(JSON.stringify(page.applyStatus(status({reading}), {ops}, at("{at}"), at("{now}"), true)));""")

    def test_a_timer_runs_pauses_and_ends_by_the_phones_clock(self):
        start = 'op("2026-11-03T09:00", "/tasks/reading/start")'
        pause = 'op("2026-11-03T09:05", "/tasks/reading/pause")'
        resume = 'op("2026-11-03T10:00", "/tasks/reading/resume")'
        running = self.apply(f"[{start}]", "2026-11-03T09:02")["checks"]["reading"]
        self.assertEqual((running["state"], running["remaining_seconds"]), ("running", 18 * 60))
        paused = self.apply(f"[{start}, {pause}]", "2026-11-03T09:50")["checks"]["reading"]
        self.assertEqual((paused["state"], paused["remaining_seconds"]), ("paused", 15 * 60))
        over = self.apply(f"[{start}, {pause}, {resume}]", "2026-11-03T10:15")["checks"]["reading"]
        self.assertEqual((over["state"], over["detail"]), ("note", "Was?"))

    def test_a_timer_begun_on_the_pc_goes_on(self):
        check = self.apply("[]", "2026-11-03T08:10", '{ state: "running", remaining_seconds: 900 }')["checks"]["reading"]
        self.assertEqual((check["state"], check["remaining_seconds"]), ("running", 300))

    def test_a_note_ticks_the_task_but_opens_nothing(self):
        status = self.apply('[op("2026-11-03T09:30", "/tasks/reading/finish", NOTE)]', "2026-11-03T12:10")
        check = status["checks"]["reading"]
        self.assertTrue(check["done"])
        self.assertIn("Wartet auf den PC", check["detail"])
        self.assertEqual(check["progress"]["last"], [{"name": "Graphen", "number": 60}])
        self.assertFalse(status["unlocked"])
        plan = status["plan"]["today"]
        self.assertEqual((plan["blocks"][0]["state"], plan["now"], plan["next"]), ("done", 1, None))

    def test_yesterdays_note_moves_the_page_but_does_not_tick_today(self):
        # Half past midnight is still the day before.
        check = self.apply('[op("2026-11-03T00:30", "/tasks/reading/finish", NOTE)]', "2026-11-03T09:00")["checks"]["reading"]
        self.assertFalse(check["done"])
        self.assertEqual(check["progress"]["last"][0]["number"], 60)

    def test_plans_and_termine_show_at_once(self):
        status = self.apply("""[op("2026-11-03T09:00", "/todos", { text: "Koffer" }), op("2026-11-03T09:01", "/todos/done", { text: "Alt" }),
          op("2026-11-03T09:02", "/termine", { id: "00c0ffee", title: "Zahnarzt", date: "2026-11-05", kind: "treffen" })]""", "2026-11-03T10:00")
        self.assertEqual([todo["text"] for todo in status["side"]["todos"]], ["Koffer"])
        self.assertEqual((status["side"]["termine"][0]["days"], status["side"]["termine"][0]["state"]), (2, "upcoming"))

    def test_mistakes_are_said_at_once(self):
        asked = self.run_node("""
          const page = vm.runInNewContext(source + ";PLOCK_OFFLINE", { structuredClone });
          const ask = (reading, body) => page.problem("/tasks/reading/finish", { ...NOTE, ...body }, { status: status(reading) });
          const ready = { state: "note" };
          console.log(JSON.stringify([ask({}, {}), ask(ready, {}), ask(ready, { note: "kurz" }), ask(ready, { number: "" }), ask(ready, { number: "40" }),
            ask(ready, { number: "12" }), ask(ready, { number: "900" }), ask(ready, { subject: "Neu" }), ask(ready, { subject: "Neu", confirmed: ["subject"] })]));""")
        self.assertIn("noch nicht abgelaufen", asked[0]["error"])
        self.assertIsNone(asked[1])
        self.assertTrue(all("error" in answer for answer in asked[2:5]))
        self.assertEqual([answer.get("confirm") for answer in asked[5:8]], ["typo", "step", "subject"])
        self.assertIsNone(asked[8])

    def test_sent_at_once_while_the_pc_answers(self):
        result = self.run_node("""
          globalThis.answer = status();
          await ask("/status");
          const sent = await ask("/tasks/reading/start", {});
          console.log(JSON.stringify({ sent, stored }));""", PAGE)
        self.assertRegex(result["sent"]["body"]["sent"], r"^[a-f0-9]{16}$")
        self.assertEqual(result["stored"], [])

    def test_kept_when_the_pc_goes_away_and_the_rest_follows_in_order(self):
        result = self.run_node("""
          const today = new Date(Date.now() - 3600e3);
          globalThis.answer = { ...status(), day: `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}` };
          await ask("/status");
          online = false;
          const start = await ask("/tasks/reading/start", {});
          const shown = await ask("/status");
          const joker = await ask("/tasks/anki/joker", { reason: "müde" });
          online = true;
          await ask("/status");
          await ask("/tasks/reading/pause", {});
          console.log(JSON.stringify({ start, state: shown.body.checks.reading.state, joker, stored, notes: made.map((entry) => entry.textContent) }));""", PAGE)
        self.assertEqual(result["start"]["code"], 200)
        self.assertEqual(result["state"], "running")
        self.assertEqual(result["joker"]["code"], 503)
        self.assertEqual([op["path"] for op in result["stored"]], ["/tasks/reading/start", "/tasks/reading/pause"])
        self.assertTrue(any("wartet noch" in note for note in result["notes"]), result["notes"])

    def test_a_new_day_without_the_pc_takes_the_forecast(self):
        result = self.run_node("""
          const today = new Date(Date.now() - 3600e3);
          const day = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
          globalThis.answer = status({ done: true, state: "done" });
          days = { [day]: { ...status(), day } };
          online = false;
          const { body } = await ask("/status");
          console.log(JSON.stringify({ right: body.day === day, done: body.checks.reading.done }));""", PAGE)
        self.assertEqual(result, {"right": True, "done": False})

    def test_news_from_the_pi_reach_the_checklist(self):
        self.run_node("""
          const page = vm.runInNewContext(source + ";PLOCK_OFFLINE", { structuredClone });
          const assert = require("assert");
          const read = [op("2026-11-03T09:00", "/news/read", { day: "2026-11-03" })];
          const news = page.applyNews({ day: "2026-11-03", today: "2026-11-02", points: ["Neu"], read: false }, read, at("2026-11-03T10:00"));
          assert.deepEqual([news.read, news.today], [true, "2026-11-03"]);
          const side = { news: { day: "2026-11-02", points: ["Alt"] } };
          page.laterNews(side, news);
          assert.equal(JSON.stringify(side.news), JSON.stringify({ day: "2026-11-03", today: true, points: ["Neu"], read: true }));
          page.laterNews(side, { ...news, day: "2026-11-01" });
          assert.equal(side.news.day, "2026-11-03");
          page.laterNews(null, news);
          console.log("null");
        """)


if __name__ == "__main__":
    unittest.main()
