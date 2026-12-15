const STATUS_URL = "http://127.0.0.1:47615/status";
const TYPING_URL = "http://127.0.0.1:47615/typing";
const HEARTBEAT_URL = "http://127.0.0.1:47615/heartbeat";
const IDLE_SECONDS = 120;
// Learning sites whose time counts; also in host_permissions, so only their tabs show their address.
// Empty: no task of type browser_time is set up. A new site also needs the permission "idle" in manifest.json.
const LEARNING_TABS = [];
const RULESET = "block";
const BLOCKED_TABS = [
  "*://*.youtube.com/*",
  "*://youtu.be/*",
  "*://*.youtube-nocookie.com/*",
  "*://*.netflix.com/*",
  "*://*.instagram.com/*",
  "*://*.linkedin.com/*",
  "*://*.chess.com/*",
  "*://*.wowtv.de/*",
  "*://*.wow.com/*",
];

// Stays locked when the service is unreachable, so stopping it opens nothing.
async function isUnlocked() {
  try {
    const response = await fetch(STATUS_URL, { cache: "no-store", signal: AbortSignal.timeout(4000) });
    return response.ok && (await response.json()).unlocked === true;
  } catch {
    return false;
  }
}

async function closeOpenTabs() {
  const tabs = await chrome.tabs.query({ url: BLOCKED_TABS });
  await Promise.all(tabs.map((tab) => chrome.tabs.update(tab.id, { url: chrome.runtime.getURL("locked.html") })));
}

async function sync() {
  const unlocked = await isUnlocked();
  await chrome.declarativeNetRequest.updateEnabledRulesets(
    unlocked ? { disableRulesetIds: [RULESET] } : { enableRulesetIds: [RULESET] },
  );
  if (!unlocked) await closeOpenTabs();
  return unlocked;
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

// Content scripts cannot reach the service themselves: it only accepts the extension's origin.
async function reportTyping(seconds) {
  try {
    const response = await fetch(TYPING_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seconds }),
      signal: AbortSignal.timeout(4000),
    });
    return response.ok;
  } catch {
    return false;
  }
}

chrome.alarms.create("sync", { periodInMinutes: 0.5 });
if (LEARNING_TABS.length) chrome.alarms.create("heartbeat", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener((alarm) => (alarm.name === "heartbeat" ? heartbeat() : sync()));
chrome.runtime.onInstalled.addListener(sync);
chrome.runtime.onStartup.addListener(sync);
chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (message.type === "typing") {
    reportTyping(message.seconds).then(respond);
    return true;
  }
  if (message.type !== "sync") return false;
  sync().then(respond);
  return true;
});
