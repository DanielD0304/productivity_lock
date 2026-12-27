// Without the network: a slow LeetCode or GitHub must not look like a service that is down.
const STATUS_URL = "http://127.0.0.1:47615/status?network=0";
const HEARTBEAT_URL = "http://127.0.0.1:47615/heartbeat";
const IDLE_SECONDS = 120;
// Learning sites whose time counts; also in host_permissions, so only their tabs show their address.
const LEARNING_TABS = ["*://tv.nrk.no/*"];
const RULESET = "block";
const ALLOW_RULE = 1;
const BLOCKED_TABS = [
  "*://*.youtube.com/*",
  "*://youtu.be/*",
  "*://*.youtube-nocookie.com/*",
  "*://*.netflix.com/*",
  "*://*.instagram.com/*",
  "*://*.linkedin.com/*",
  "*://lnkd.in/*",
  "*://*.reddit.com/*",
  "*://*.redd.it/*",
];

// What is open: every blocked site ("rest") or only those of an early stage. Nothing when the service is unreachable,
// so stopping it opens nothing.
async function readOpen() {
  try {
    const response = await fetch(STATUS_URL, { cache: "no-store", signal: AbortSignal.timeout(4000) });
    if (!response.ok) return { rest: false, sites: [] };
    const status = await response.json();
    // A service from before the stages only knows "unlocked".
    const open = status.open || { rest: status.unlocked };
    return { rest: open.rest === true, sites: open.rest === true ? [] : open.sites || [] };
  } catch {
    return { rest: false, sites: [] };
  }
}

function isOn(sites, url) {
  const { hostname } = new URL(url);
  return sites.some((site) => hostname === site || hostname.endsWith(`.${site}`));
}

async function closeOpenTabs(sites) {
  const tabs = (await chrome.tabs.query({ url: BLOCKED_TABS })).filter((tab) => !isOn(sites, tab.url));
  await Promise.all(tabs.map((tab) => chrome.tabs.update(tab.id, { url: chrome.runtime.getURL("locked.html") })));
}

async function sync() {
  const open = await readOpen();
  // Replaced on every sync, also by nothing: left behind, the rule would keep its sites open over night. It is dynamic
  // so it survives a browser restart, like the switched-off ruleset does.
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [ALLOW_RULE],
    addRules: open.sites.length
      ? [{ id: ALLOW_RULE, priority: 2, action: { type: "allow" },
           condition: { requestDomains: open.sites, resourceTypes: ["main_frame", "sub_frame"] } }]
      : [],
  });
  await chrome.declarativeNetRequest.updateEnabledRulesets(
    open.rest ? { disableRulesetIds: [RULESET] } : { enableRulesetIds: [RULESET] },
  );
  if (!open.rest) await closeOpenTabs(open.sites);
  return open;
}

// Once a minute: is a learning site in front, in the focused window, and is someone there?
// Watching NRK means no typing, so a tab that plays sound counts as attended, unless the screen is locked.
async function heartbeat() {
  try {
    const idle = await chrome.idle.queryState(IDLE_SECONDS);
    if (idle === "locked") return;
    const window = await chrome.windows.getLastFocused();
    if (!window.focused || window.state === "minimized") return;
    const [tab] = await chrome.tabs.query({ active: true, windowId: window.id, url: LEARNING_TABS });
    if (!tab?.url || (idle !== "active" && !tab.audible)) return;
    await fetch(HEARTBEAT_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: tab.url }),
      signal: AbortSignal.timeout(4000),
    });
  } catch {
    // Service down or window gone: this minute simply does not count.
  }
}

chrome.alarms.create("sync", { periodInMinutes: 0.5 });
chrome.alarms.create("heartbeat", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener((alarm) => (alarm.name === "heartbeat" ? heartbeat() : sync()));
chrome.runtime.onInstalled.addListener(sync);
chrome.runtime.onStartup.addListener(sync);
chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (message.type !== "sync") return false;
  sync().then(respond);
  return true;
});
