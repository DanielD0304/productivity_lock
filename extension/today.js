// Livien's additions to the checklist, kept out of Daniel's locked.js, which only calls PLOCK_TODAY.
const PLOCK_TODAY = (() => {
  const $ = (id) => document.getElementById(id);
  let orderKey = null;
  let jokerOpen = false;

  function title(status) {
    if (status.joker.active) return "Heute ist Pause. Morgen geht es weiter.";
    if (status.rule.finished === status.rule.total) return "Alles geschafft. Stark!";
    return status.unlocked ? "Geschafft. Viel Spaß!" : "Erst lernen, dann der Rest.";
  }

  function lede(status) {
    const { finished, required, total } = status.rule;
    if (status.joker.active) return `Joker: ${status.joker.reason}`;
    if (finished === total) return "Alles erledigt für heute.";
    if (status.unlocked) return `${required} von ${total} reichen. Jede weitere Aufgabe bringt einen Einzel-Joker.`;
    const open = required - finished;
    const rest = open === 1 ? "Noch eine Aufgabe, dann ist alles offen." : `Noch ${open} Aufgaben, dann ist alles offen.`;
    return required < total ? `${rest} ${required} von ${total} reichen.` : rest;
  }

  // Open tasks first, finished ones below a divider, each group in config order.
  // Rows only move when the split changes, so a focused note field keeps its focus.
  function orderTasks(ids, checks) {
    const open = ids.filter((id) => !checks[id].done);
    const done = ids.filter((id) => checks[id].done);
    const key = JSON.stringify([open, done]);
    if (key === orderKey) return;
    orderKey = key;
    let divider = $("tasks-done-divider");
    if (!divider) {
      divider = document.createElement("li");
      divider.id = "tasks-done-divider";
      divider.className = "task-group";
    }
    divider.textContent = `Erledigt · ${done.length}`;
    divider.hidden = !done.length || !open.length;
    $("tasks").append(...open.map((id) => $(`task-${id}`)), divider, ...done.map((id) => $(`task-${id}`)));
  }

  function countdown(event) {
    if (event.state === "running") {
      if (!event.end) return "heute";
      if (event.end_days === 0) return "endet heute";
      return `noch ${event.end_days} ${event.end_days === 1 ? "Tag" : "Tage"}`;
    }
    return event.days === 1 ? "morgen" : `in ${event.days} Tagen`;
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function renderTermine(events = []) {
    $("termine").hidden = events.length === 0;
    $("termine-list").replaceChildren(...events.map((event) => {
      const item = element("li", "termin");
      item.classList.toggle("soon", event.state === "running" || event.days <= 7);
      item.append(element("span", "termin-when", countdown(event)), element("span", "termin-title", event.title));
      return item;
    }));
  }

  function renderNews(news) {
    $("news").hidden = !news || !news.points.length;
    if ($("news").hidden) return;
    const [, month, day] = news.day.split("-").map(Number);
    $("news-meta").textContent = `${news.today ? "Heute" : `Vom ${day}.${month}.`}${news.read ? " · gelesen" : ""}`;
    $("news-points").replaceChildren(...news.points.map((point) => {
      const item = element("li");
      item.append(element("span", "", point));
      return item;
    }));
  }

  function renderJokers({ joker, rule, unlocked }) {
    const canUse = !unlocked && joker.left > 0;
    $("day-joker").hidden = joker.per_week === 0;
    if (joker.active) $("day-joker-info").textContent = "Tages-Joker für heute eingesetzt";
    else if (joker.left > 0) $("day-joker-info").textContent = `Tages-Joker diese Woche: ${joker.left} von ${joker.per_week}`;
    else $("day-joker-info").textContent = "Tages-Joker verbraucht, am Montag gibt es einen neuen";
    $("day-joker-open").hidden = !canUse || jokerOpen;
    $("day-joker-form").hidden = !canUse || !jokerOpen;

    $("single-joker").hidden = !rule.left && !rule.spent_today && !rule.earned_today;
    const parts = [`Einzel-Joker: ${rule.left}`];
    if (rule.earned_today) parts.push(`heute +${rule.earned_today} verdient`);
    if (rule.spent_today) parts.push(`heute ${rule.spent_today} eingesetzt`);
    $("single-joker-info").textContent = parts.join(" · ");
    $("single-joker-use").hidden = unlocked || !rule.left;
  }

  function render(status) {
    orderTasks(Object.keys(status.checks), status.checks);
    renderTermine(status.termine);
    renderNews(status.news);
    renderJokers(status);
  }

  function wire(post, refresh) {
    const error = $("joker-error");
    const setOpen = (open) => {
      jokerOpen = open;
      error.hidden = true;
      $("day-joker-open").hidden = open;
      $("day-joker-form").hidden = !open;
      if (open) $("day-joker-reason").focus();
    };
    const spend = async (path, body) => {
      error.hidden = true;
      try {
        await post(path, body);
        jokerOpen = false;
        await refresh();
      } catch (failure) {
        error.textContent = failure.message;
        error.hidden = false;
      }
    };
    $("day-joker-open").addEventListener("click", () => setOpen(true));
    $("day-joker-cancel").addEventListener("click", () => setOpen(false));
    $("day-joker-form").addEventListener("submit", (event) => {
      event.preventDefault();
      spend("/joker", { reason: $("day-joker-reason").value });
    });
    $("single-joker-use").addEventListener("click", () => spend("/task-joker"));
    // Back from the background (iOS freezes the page there): show the current state at once.
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) refresh();
    });
    // The page can also be the extension's own copy; the subpages only exist on the service.
    for (const link of document.querySelectorAll("a[data-page]")) link.href = PLOCK.api + link.dataset.page;
  }

  return { title, lede, render, wire };
})();
