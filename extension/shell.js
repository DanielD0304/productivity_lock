// Shared by all pages: where the service is, the navigation, and staying inside the phone app.
const PLOCK = (() => {
  const PC = "http://127.0.0.1:47615";
  // Served by the service (PC or phone) a page asks its own origin; inside the extension it asks the PC.
  const served = location.protocol.startsWith("http");
  const api = served ? location.origin : PC;
  const onPhone = served && !["127.0.0.1", "localhost"].includes(location.hostname);
  const android = served && navigator.userAgent.includes("ProductivityLock/2");
  const PAGES = [
    { path: "/", label: "Heute", icon: '<circle cx="12" cy="12" r="8.5"/><path d="M8.3 12.3l2.6 2.6 5-5.4"/>' },
    { path: "/papers", label: "Lesepfad", icon: '<circle cx="7" cy="5.5" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="8" cy="18.5" r="2"/><path d="M8.8 6.6l5.4 4M14.3 13.1l-4.6 4.2"/>' },
    { path: "/termine", label: "Termine", icon: '<rect x="4" y="5.5" width="16" height="14.5" rx="3"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/>' },
    { path: "/news", label: "AI News", icon: '<rect x="4" y="5" width="16" height="14" rx="3"/><path d="M8 9.5h8M8 13h8M8 16h4.5"/>' },
  ];

  function renderNav(nav) {
    const current = served ? location.pathname : "/";
    for (const page of PAGES) {
      const link = document.createElement("a");
      link.href = api + page.path;
      link.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${page.icon}</svg>`; // Fixed markup from above.
      link.append(page.label);
      if (page.path === current) link.setAttribute("aria-current", "page");
      nav.append(link);
    }
  }

  // Our own pages stay in the same window; a new tab would leave the phone app and its login.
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
        if (android) location.href = "plock-app://appearance";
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

  function renderAppMenu(bar) {
    document.documentElement.classList.add("android-lock");
    const end = bar.querySelector(".topbar-end");
    end.insertAdjacentHTML("beforeend", `
      <button id="app-options" type="button" aria-label="App-Einstellungen" aria-haspopup="dialog">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7h6m4 0h8M3 17h10m4 0h4"/><circle cx="11" cy="7" r="2.5"/><circle cx="15" cy="17" r="2.5"/></svg>
      </button>`);
    const sheet = document.createElement("dialog");
    sheet.id = "app-menu";
    sheet.setAttribute("aria-labelledby", "app-heading");
    sheet.innerHTML = `
      <div class="app-heading"><h2 id="app-heading">Einstellungen</h2>
        <button type="button" aria-label="Schließen" autofocus><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6"/></svg></button>
      </div>
      <div class="app-theme">Darstellung</div>
      <a href="plock-app://sync"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 0 0-14-4L4 9m0-5v5h5m-5 4a8 8 0 0 0 14 4l2-2m0 5v-5h-5"/></svg>Synchronisieren</a>
      <a href="plock-app://update"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg>Nach Update suchen</a>
      <a href="plock-app://connection"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/></svg>PC-Verbindung</a>`;
    sheet.querySelector(".app-theme").append(end.querySelector(".theme-switch"));
    document.body.append(sheet);
    end.querySelector("#app-options").onclick = () => sheet.showModal();
    sheet.querySelector(".app-heading button").onclick = () => sheet.close();
    sheet.addEventListener("click", event => {
      if (event.target.closest("a") || (event.target === sheet && event.clientY < sheet.getBoundingClientRect().top)) sheet.close();
    });
  }

  const bar = document.querySelector(".topbar");
  if (bar) renderThemeSwitch(bar);
  if (bar && android) renderAppMenu(bar);
  const nav = document.getElementById("nav");
  if (nav) renderNav(nav);
  return { api, onPhone, copyText };
})();
