// Shared by all pages: where the service is, the navigation, and what a web app on the iOS home screen needs.
const PLOCK = (() => {
  const PC = "http://127.0.0.1:47615";
  // Served by the service (PC, iPhone, iPad) a page asks its own origin; inside the extension it asks the PC.
  const served = location.protocol.startsWith("http");
  const api = served ? location.origin : PC;
  const onPhone = served && !["127.0.0.1", "localhost"].includes(location.hostname);
  const PAGES = [
    { path: "/", label: "Heute", icon: '<circle cx="12" cy="12" r="8.5"/><path d="M8.3 12.3l2.6 2.6 5-5.4"/>' },
    { path: "/papers", label: "Lesepfad", icon: '<circle cx="7" cy="5.5" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="8" cy="18.5" r="2"/><path d="M8.8 6.6l5.4 4M14.3 13.1l-4.6 4.2"/>' },
    { path: "/termine", label: "Termine", icon: '<rect x="4" y="5.5" width="16" height="14.5" rx="3"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/>' },
    { path: "/log", label: "Log", icon: '<path d="M5 19.5l1-4L16.5 5a2.1 2.1 0 0 1 3 3L9 18.5zM14.5 7l3 3"/>' },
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

  const nav = document.getElementById("nav");
  if (nav) renderNav(nav);
  return { api, onPhone, copyText };
})();
