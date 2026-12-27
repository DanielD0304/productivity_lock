"""background.js in Node with a stand-in for the browser: what it opens and which tabs it closes."""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.phone import DEFAULT_BLOCKED_APPS  # noqa: E402

EXTENSION = os.path.join(ROOT, "extension")
NODE = shutil.which("node")
HARNESS = """
const fs = require("fs"), vm = require("vm");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const event = { addListener() {} };
let rules = input.rules || [], enabled = true, answer;
const tabs = input.tabs.map((url, id) => ({ id, url }));
const chrome = {
  alarms: { create() {}, onAlarm: event, get: async () => null },
  idle: { queryState: async () => "active", setDetectionInterval() {} },
  action: { onClicked: event },
  windows: { getLastFocused: async () => ({}), getAll: async () => [], onFocusChanged: event },
  runtime: { onInstalled: event, onStartup: event, onMessage: { addListener: (f) => { chrome.listener = f; } },
             getURL: (path) => `chrome-extension://id/${path}`, getManifest: () => ({ version: "1" }) },
  tabs: { query: async () => tabs, update: async (id, change) => { tabs[id].url = change.url; },
          onUpdated: event, onActivated: event, create() {} },
  declarativeNetRequest: {
    updateDynamicRules: async ({ removeRuleIds, addRules }) => {
      rules = rules.filter((rule) => !removeRuleIds.includes(rule.id)).concat(addRules);
    },
    updateEnabledRulesets: async (change) => { enabled = !(change.disableRulesetIds || []).includes("block"); },
  },
};
const fetch = async () => {
  if (answer === null) throw new Error("unreachable");
  return { ok: true, json: async () => answer };
};
const context = vm.createContext({ chrome, fetch, AbortSignal, URL, console, setTimeout, clearTimeout, Promise });
vm.runInContext(fs.readFileSync(input.script, "utf8"), context);
(async () => {
  const seen = [];
  for (const next of input.answers) {
    answer = next;
    await vm.runInContext("sync()", context);
    seen.push({ enabled, allowed: rules.flatMap((rule) => rule.condition.requestDomains),
                open: tabs.map((tab) => tab.url).filter((url) => url.startsWith("http")) });
  }
  process.stdout.write(JSON.stringify(seen));
})();
"""
YOUTUBE = "https://www.youtube.com/watch?v=1"
REDDIT = "https://old.reddit.com/r/x"
STAGE = {"unlocked": False, "open": {"rest": False, "sites": ["youtube.com", "youtu.be"]}}
NOTHING = {"unlocked": False, "open": {"rest": False, "sites": []}}


@unittest.skipUnless(NODE, "Node fehlt")
class BackgroundTest(unittest.TestCase):
    def sync(self, *answers, **more):
        data = {"script": os.path.join(EXTENSION, "background.js"), "answers": answers, "tabs": [YOUTUBE, REDDIT], **more}
        done = subprocess.run([NODE, "-e", HARNESS], input=json.dumps(data), capture_output=True, text=True,
                              encoding="utf-8", timeout=30, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_stage_opens_only_its_sites_and_leaves_their_tabs(self):
        self.assertEqual(self.sync(STAGE), [
            {"enabled": True, "allowed": ["youtube.com", "youtu.be"], "open": [YOUTUBE]}])

    def test_the_night_takes_the_stage_away_again(self):
        self.assertEqual(self.sync(STAGE, NOTHING)[1], {"enabled": True, "allowed": [], "open": []})

    def test_everything_open(self):
        rest = {"unlocked": False, "open": {"rest": True, "sites": ["youtube.com"]}}
        self.assertEqual(self.sync(rest), [{"enabled": False, "allowed": [], "open": [YOUTUBE, REDDIT]}])

    def test_a_service_that_is_down_opens_nothing_and_drops_a_leftover_rule(self):
        leftover = [{"id": 1, "condition": {"requestDomains": ["youtube.com"]}}]
        self.assertEqual(self.sync(None, rules=leftover), [{"enabled": True, "allowed": [], "open": []}])

    def test_a_service_from_before_the_stages(self):
        self.assertEqual(self.sync({"unlocked": True})[0], {"enabled": False, "allowed": [], "open": [YOUTUBE, REDDIT]})
        self.assertEqual(self.sync({"unlocked": False})[0], {"enabled": True, "allowed": [], "open": []})


class StageSitesTest(unittest.TestCase):
    def test_a_stage_names_only_sites_and_apps_that_are_blocked(self):
        def read(*path):
            with open(os.path.join(ROOT, *path), encoding="utf-8") as file:
                return file.read()

        config, background = json.loads(read("config.json")), read("extension", "background.js")
        blocked = {domain for rule in json.loads(read("extension", "rules.json"))
                   for domain in rule["condition"]["requestDomains"]}
        for stage in config["stages"]:
            self.assertLessEqual(set(stage["sites"]), blocked)
            self.assertLessEqual(set(stage["apps"]), set(config.get("phone", {}).get("blocked_apps", DEFAULT_BLOCKED_APPS)))
            for site in stage["sites"]:
                self.assertRegex(background, r'"\*://(\*\.)?' + re.escape(site) + r'/\*"')


if __name__ == "__main__":
    unittest.main()
