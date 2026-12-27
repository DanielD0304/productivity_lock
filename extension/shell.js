// Shared by all pages: where the service is, the navigation, and what a web app on the iOS home screen needs.
const PLOCK = (() => {
  const PC = "http://127.0.0.1:47615";
  // Served by the service (PC, iPhone, iPad) a page asks its own origin; inside the extension it asks the PC.
  const served = location.protocol.startsWith("http");
  const api = served ? location.origin : PC;
  const onPhone = served && !["127.0.0.1", "localhost"].includes(location.hostname);
  const PAGES = [
    { path: "/", label: "Heute", icon: '<circle cx="12" cy="12" r="8.5"/><path d="M8.3 12.3l2.6 2.6 5-5.4"/>' },
    { path: "/pomodoro", label: "Pomodoro", icon: '<circle cx="12" cy="13" r="7.5"/><path d="M12 9v4l2.5 2M9.5 2.8h5"/>' },
    { path: "/papers", label: "Lesepfad", icon: '<circle cx="7" cy="5.5" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="8" cy="18.5" r="2"/><path d="M8.8 6.6l5.4 4M14.3 13.1l-4.6 4.2"/>' },
    { path: "/woche", label: "Woche", icon: '<path d="M5 19v-6M10 19V9M15 19v-8M20 19V5"/>' },
    { path: "/termine", label: "Termine", icon: '<rect x="4" y="5.5" width="16" height="14.5" rx="3"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/>' },
    { path: "/log", label: "Log", icon: '<path d="M5 19.5l1-4L16.5 5a2.1 2.1 0 0 1 3 3L9 18.5zM14.5 7l3 3"/>' },
    { path: "/news", label: "AI News", icon: '<rect x="4" y="5" width="16" height="14" rx="3"/><path d="M8 9.5h8M8 13h8M8 16h4.5"/>' },
  ];

  // Each task gets a colour and glyph; the colours are theme tokens, so light and dark each get their own shade.
  const TASK_STYLE = {
    anki: { tint: "var(--t-indigo)", icon: "cards" },
    leetcode: { tint: "var(--t-amber)", icon: "code" },
    reading: { tint: "var(--t-green)", icon: "book" },
    lernchat: { tint: "var(--t-violet)", icon: "chat" },
    sprachchat: { tint: "var(--t-rose)", icon: "globe" },
    wochenreview: { tint: "var(--t-blue)", icon: "check" },
    projekt: { tint: "var(--t-graphite)", icon: "branch" },
    paper: { tint: "var(--t-blue)", icon: "route" },
    pruefung: { tint: "var(--t-violet)", icon: "focus" }, // "Focused Work"; the id kept its old name for the history.
    tippen: { tint: "var(--t-graphite)", icon: "keyboard" },
    wiederholen: { tint: "var(--t-rose)", icon: "repeat" },
    log: { tint: "var(--t-sand)", icon: "pen" },
  };
  const FALLBACK_TINTS = ["var(--t-blue)", "var(--t-sand)", "var(--t-green)", "var(--t-amber)", "var(--t-violet)", "var(--t-graphite)"];

  // Subjects of the Focused Work, by the slot the service gives each of them for good.
  const SUBJECT_TINTS = ["blue", "amber", "violet", "sand", "indigo"].map((name) => `var(--t-${name})`);

  function renderNav(nav) {
    const path = served ? location.pathname : "/";
    const current = ["/vergleich", "/papers-liste"].includes(path) ? "/papers" : path;
    const secondary = ["/termine", "/log", "/news"];
    const more = document.createElement("details");
    more.className = "nav-more";
    more.innerHTML = '<summary><svg viewBox="0 0 24 24" aria-hidden="true"><path stroke-width="3" d="M5 12h.1M12 12h.1M19 12h.1"/></svg>Mehr</summary><div></div>';
    more.classList.toggle("current", secondary.includes(current));
    for (const page of PAGES) {
      const link = document.createElement("a");
      link.href = api + page.path;
      link.dataset.path = page.path;
      link.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${page.icon}</svg>`; // Fixed markup from above.
      link.append(page.label);
      if (page.path === current) link.setAttribute("aria-current", "page");
      nav.append(link);
      if (secondary.includes(page.path)) {
        link.classList.add("secondary-page");
        more.lastElementChild.append(link.cloneNode(true));
      }
    }
    nav.append(more);
    document.addEventListener("click", (event) => {
      if (!more.contains(event.target) || event.target.closest("a")) more.open = false;
    });
    more.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        more.open = false;
        more.firstElementChild.focus();
      }
    });
    more.addEventListener("focusout", (event) => {
      if (event.relatedTarget && !more.contains(event.relatedTarget)) more.open = false;
    });
  }

  function duration(seconds) {
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes} Min`;
    return `${Math.floor(minutes / 60)} Std${minutes % 60 ? ` ${minutes % 60} Min` : ""}`;
  }

  // Our own pages stay in the app; from the home screen a new tab would open Safari without our login.
  document.addEventListener("click", (event) => {
    const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
    if (!onPhone || !link || new URL(link.href).origin !== location.origin) return;
    event.preventDefault();
    location.assign(link.href);
  });

  // navigator.clipboard only exists on https and localhost, so the phone needs the old way.
  async function copyText(text) {
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const area = document.createElement("textarea");
    area.value = text;
    area.readOnly = true;
    area.style.cssText = "position:fixed;top:0;opacity:0";
    document.body.append(area);
    area.select();
    area.setSelectionRange(0, text.length);
    const copied = document.execCommand("copy");
    area.remove();
    if (!copied) throw new Error("Kopieren ging nicht");
  }

  // theme.js has already applied the stored choice before first paint.
  function renderThemeSwitch(bar) {
    const end = bar.querySelector(".topbar-end") || document.createElement("div");
    end.className = "topbar-end";
    if (!end.parentNode) bar.append(end);
    end.insertAdjacentHTML("afterbegin", `
      <div class="theme-switch" id="theme-switch" role="radiogroup" aria-label="Darstellung">
        <button type="button" role="radio" data-theme-choice="system" aria-label="Wie das System" title="Wie das System">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7.5"/><path d="M12 4.5v15a7.5 7.5 0 0 0 0-15z" class="fill"/></svg>
        </button>
        <button type="button" role="radio" data-theme-choice="light" aria-label="Hell" title="Hell">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.75"/><path d="M12 3.5v2M12 18.5v2M3.5 12h2M18.5 12h2M6 6l1.4 1.4M16.6 16.6L18 18M6 18l1.4-1.4M16.6 7.4L18 6"/></svg>
        </button>
        <button type="button" role="radio" data-theme-choice="dark" aria-label="Dunkel" title="Dunkel">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.5 14.2A7.8 7.8 0 0 1 9.8 4.5a7.8 7.8 0 1 0 9.7 9.7z"/></svg>
        </button>
      </div>
    `);
    const buttons = [...end.querySelectorAll("[data-theme-choice]")];
    function select(choice) {
      for (const button of buttons) {
        const active = button.dataset.themeChoice === choice;
        button.setAttribute("aria-checked", String(active));
        button.tabIndex = active ? 0 : -1;
      }
    }
    buttons.forEach((button, index) => {
      button.addEventListener("click", () => {
        const choice = button.dataset.themeChoice;
        const root = document.documentElement;
        if (choice === "system") delete root.dataset.theme;
        else root.dataset.theme = choice;
        try {
          if (choice === "system") localStorage.removeItem("plock-theme");
          else localStorage.setItem("plock-theme", choice);
        } catch {
          // Storage blocked: the choice holds until the page reloads.
        }
        select(choice);
      });
      button.addEventListener("keydown", (event) => {
        const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[event.key];
        if (!step) return;
        event.preventDefault();
        const next = buttons[(index + step + buttons.length) % buttons.length];
        next.click();
        next.focus();
      });
    });
    select(document.documentElement.dataset.theme || "system");
  }

  // The top bar carries the day's state and the focus timer on every page.
  const top = { timer: null, name: null, time: null, state: null, endsAt: 0 };
  const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.ceil(seconds) % 60).padStart(2, "0")}`;

  function make(tag, className, text = "") {
    const node = document.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  }

  function buildTop(bar) {
    top.timer = make("a", "top-timer");
    top.timer.href = `${api}/pomodoro`;
    top.timer.hidden = true;
    top.name = make("span", "");
    top.time = make("strong", "");
    top.timer.append(top.name, top.time);
    bar.querySelector(".topbar-end").prepend(top.timer);
    if (document.getElementById("state")) return; // The checklist writes its own state.
    top.state = make("span", "state", "…");
    const brand = bar.querySelector(".brand");
    brand.append(top.state);
  }

  function tickTop() {
    if (top.endsAt) top.time.textContent = clock(Math.max(0, Math.ceil((top.endsAt - Date.now()) / 1000)));
  }

  function drawTimer({ pomodoro, checks }) {
    const tasks = Object.values(checks);
    const task = tasks.find((check) => check.state === "running") || tasks.find((check) => check.state === "paused");
    const phase = pomodoro && { focus: "Fokus", short: "Kurze Pause", long: "Lange Pause" }[pomodoro.mode];
    const title = pomodoro && (pomodoro.mode === "focus" && pomodoro.title ? pomodoro.title : phase);
    top.timer.hidden = !pomodoro && !task;
    if (top.timer.hidden) return;
    // A running Pomodoro goes first, then the timer of a task (also a paused one), then a paused Pomodoro.
    const own = !pomodoro?.running && task;
    top.timer.href = api + (own ? "/" : "/pomodoro");
    const seconds = own ? task.remaining_seconds : pomodoro.remaining_seconds;
    const running = own ? task.state === "running" : pomodoro.running;
    top.endsAt = running ? Date.now() + seconds * 1000 : 0;
    top.timer.classList.toggle("running", running);
    if (running) {
      top.name.textContent = own ? task.title : title;
      tickTop();
    } else if (own || pomodoro.started) {
      top.name.textContent = `${own ? task.title : title}, angehalten`;
      top.time.textContent = clock(seconds);
    } else {
      top.name.textContent = "Fokus heute";
      top.time.textContent = duration(pomodoro.today.seconds);
    }
  }

  /** Draws the top bar from the service's status; null when the service doesn't answer. */
  function showStatus(status) {
    if (!top.timer) return;
    if (!status) {
      top.timer.hidden = true;
      top.endsAt = 0;
      if (top.state) {
        // Only a real earlier success gets a time; before that there is nothing to show.
        const at = top.lastOk && new Date(top.lastOk);
        const hhmm = at && `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`;
        top.state.textContent = hhmm ? `Keine Verbindung, Stand ${hhmm} Uhr` : "Keine Verbindung";
      }
      return;
    }
    top.lastOk = Date.now();
    nav.querySelector('[data-path="/woche"]').classList.toggle("waiting", Boolean(status.week?.draw));
    drawTimer(status);
    if (!top.state) return;
    const { finished, required } = status.rule;
    top.state.classList.toggle("free", status.unlocked);
    top.state.textContent = status.unlocked ? "Frei" : `${finished} von ${required}`;
    top.state.title = status.unlocked ? "" : `Noch ${required - finished}, dann ist alles offen`;
  }

  // The checklist asks for the status anyway and passes it on; the other pages ask here, only while they are in sight.
  const ownStatus = Boolean(document.getElementById("tasks"));
  async function loadStatus() {
    if (ownStatus || document.hidden) return;
    try {
      const response = await fetch(`${api}/status`, { cache: "no-store" });
      if (!response.ok) throw new Error(response.status);
      showStatus(await response.json());
    } catch {
      showStatus(null);
    }
  }

  const bar = document.querySelector(".topbar");
  const nav = document.getElementById("nav");
  if (bar) renderThemeSwitch(bar);
  if (nav) {
    renderNav(nav);
    buildTop(bar);
    document.addEventListener("visibilitychange", loadStatus);
    setInterval(loadStatus, 5000);
    setInterval(tickTop, 500);
    loadStatus();
  }
  return { api, onPhone, duration, copyText, TASK_STYLE, FALLBACK_TINTS, SUBJECT_TINTS, showStatus, loadStatus };
})();
