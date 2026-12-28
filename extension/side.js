// The side column of the checklist: tomorrow, the week plan, next deadlines, the Wochenreview's plans, the AI news headlines.
// locked.js hands over status.side on every poll; lists are only rebuilt when their content changed, so a field
// being typed in keeps its focus and text.
const PLOCK_SIDE = (() => {
  const $ = (id) => document.getElementById(id);
  const keys = {};
  let post = null;
  let refresh = null;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function changed(name, value) {
    const key = JSON.stringify(value ?? null);
    if (keys[name] === key) return false;
    keys[name] = key;
    return true;
  }

  function countdown(event) {
    if (event.state === "running") {
      if (!event.end) return "heute";
      if (event.end_days === 0) return "endet heute";
      return `noch ${event.end_days} ${event.end_days === 1 ? "Tag" : "Tage"}`;
    }
    return event.days === 1 ? "morgen" : `in ${event.days} Tagen`;
  }

  const monthLabel = new Intl.DateTimeFormat("de-DE", { month: "short" });

  function renderTermine(events) {
    if (!changed("termine", events)) return;
    const list = events || [];
    $("termine-empty").hidden = list.length > 0;
    $("termine-list").replaceChildren(...list.map((event) => {
      const item = element("li", "termin");
      item.style.setProperty("--kind", `var(--kind-${event.kind}, var(--ink-3))`);
      item.classList.toggle("soon", event.state === "running" || event.days <= 7);
      const start = new Date(event.date + "T12:00:00");
      const when = element("time", "termin-when");
      when.dateTime = event.date;
      when.append(element("strong", "", start.getDate()), monthLabel.format(start).replace(".", ""));
      const text = element("span", "termin-text");
      text.append(element("span", "termin-title", event.title));
      const meta = [countdown(event)];
      if (event.time) meta.push(`${event.time}${event.until ? `–${event.until}` : ""} Uhr`);
      if (event.end) {
        const end = new Date(event.end + "T12:00:00");
        meta.push("bis " + end.toLocaleDateString("de-DE", { day: "numeric", month: "short" }));
      }
      text.append(element("span", "termin-meta", meta.join(" · ")));
      item.append(when, text);
      return item;
    }));
  }

  // Proposals from mails wait on the Termine page; a failed source is said here, so a stale list is noticed.
  function renderSync(sync) {
    if (!changed("termine_sync", sync)) return;
    const parts = [];
    if (sync?.errors?.length) parts.push(`Abgleich fehlgeschlagen: ${sync.errors.join(", ")}`);
    if (sync?.proposals) parts.push(sync.proposals === 1 ? "1 Termin zu prüfen" : `${sync.proposals} Termine zu prüfen`);
    $("termine-sync").hidden = parts.length === 0;
    $("termine-sync").classList.toggle("failed", Boolean(sync?.errors?.length));
    $("termine-sync-text").textContent = parts.join(" · ");
  }

  function renderTodos(todos, due) {
    if (changed("papers_due", due)) {
      $("papers-due").hidden = !due;
      $("papers-due-text").textContent = due === 1 ? "1 Paper ist zum Wiederholen fällig" : `${due} Paper sind zum Wiederholen fällig`;
    }
    if (!changed("todos", todos)) return;
    const list = todos || [];
    $("todo-empty").hidden = list.length > 0;
    $("todo-list").replaceChildren(...list.map((todo) => {
      const item = element("li", "todo");
      const check = element("button", "todo-check");
      check.type = "button";
      check.setAttribute("aria-label", `Erledigt: ${todo.text}`);
      check.title = "Erledigt";
      check.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 12.5l3 3 6-6.5"/></svg>';
      check.addEventListener("click", () => finishTodo(item, todo.text));
      const text = element("span", "todo-text", todo.text);
      if (todo.due) text.append(element("span", "todo-due", `Pflicht am ${dateText(todo.due)}`));
      item.append(check, text);
      return item;
    }));
  }

  const weekday = new Intl.DateTimeFormat("de-DE", { weekday: "short" });
  const dayAndMonth = new Intl.DateTimeFormat("de-DE", { day: "numeric", month: "numeric" });
  const noon = (iso) => new Date(iso + "T12:00:00");
  const dateText = (iso) => `${weekday.format(noon(iso))} ${dayAndMonth.format(noon(iso))}`;
  const FREE = { feiertag: "Feiertag", krank: "Krank", reise: "Auf Reise" };
  const STATE = { done: "erledigt", joker: "Joker", open: "offen geblieben" };
  let weeks = null;
  let shownWeek = 0;

  // The fixed days of the weekly tasks and the plans with a date; what is due every day stands once below.
  function renderWeek(today) {
    $("week-plan").hidden = !weeks;
    if (!weeks || !changed("week", [weeks[shownWeek], shownWeek, today])) return;
    const week = weeks[shownWeek];
    $("week-plan-switch").textContent = shownWeek ? "Diese Woche" : "Nächste Woche";
    $("week-list").replaceChildren(...week.days.map((day) => {
      const row = element("li", "week-day");
      row.classList.toggle("today", day.day === today);
      row.classList.toggle("past", day.day < today);
      if (day.day === today) row.setAttribute("aria-current", "date");
      const when = element("time", "week-when");
      when.dateTime = day.day;
      when.append(element("strong", "", weekday.format(noon(day.day))), ` ${dayAndMonth.format(noon(day.day))}`);
      const items = element("ul", "week-items");
      if (day.free) items.append(element("li", "week-free", FREE[day.free] || "Frei"));
      for (const item of day.items) {
        const line = element("li", `week-item ${item.state}`, item.title);
        if (STATE[item.state]) line.append(" ", element("span", "week-state", STATE[item.state]));
        items.append(line);
      }
      if (!items.children.length) items.append(element("li", "week-free", day.known ? "Nur die täglichen Aufgaben" : "Keine Aufzeichnung"));
      row.append(when, items);
      return row;
    }));
    $("week-list").dataset.today = today;
    $("week-daily").textContent = `Jeden Tag: ${week.daily.join(", ")}`;
  }

  // The day after this one with its usual times, to see in the evening what is coming.
  function renderTomorrow(plan) {
    if (!changed("tomorrow", plan)) return;
    $("tomorrow").hidden = !plan;
    if (!plan) return;
    $("tomorrow-date").textContent = dateText(plan.day);
    const blocks = plan.blocks.filter((block) => block.kind !== "pause");
    $("tomorrow-list").replaceChildren(...blocks.map((block) => {
      const row = element("li", `day-row is-${block.kind}`);
      row.append(element("span", "day-time", block.start), element("span", "day-title", block.title));
      if (block.kind === "termin" && block.end) row.lastChild.append(" ", element("span", "week-state", `bis ${block.end}`));
      return row;
    }));
    const note = !blocks.length ? "Nichts geplant." : plan.too_late.length
      ? `Kein Platz mehr für ${plan.too_late.map((block) => block.title).join(", ")}.`
      : plan.done_by ? `Fertig gegen ${plan.done_by}.` : "";
    $("tomorrow-note").textContent = note;
    $("tomorrow-note").hidden = !note;
  }

  function renderNews(news) {
    if (!changed("news", news)) return;
    $("news").hidden = !news || !news.points.length;
    if ($("news").hidden) return;
    const [, month, day] = news.day.split("-").map(Number);
    $("news-meta").textContent = `${news.today ? "Heute" : `Vom ${day}.${month}.`}${news.read ? " · gelesen" : ""}`;
    $("news-points").replaceChildren(...news.points.map((point) => element("li", "", point)));
  }

  async function finishTodo(item, text) {
    $("todo-error").hidden = true;
    item.classList.add("done");
    try {
      await post("/todos/done", { text });
      await refresh();
    } catch (failure) {
      item.classList.remove("done");
      $("todo-error").textContent = failure.message;
      $("todo-error").hidden = false;
    }
  }

  function render(side, nextWeeks, today, tomorrow) {
    if (!side) return;
    $("side-panels").hidden = false;
    weeks = nextWeeks || null; // Before the update the service sends none.
    renderTomorrow(tomorrow);
    renderWeek(today);
    renderTermine(side.termine);
    renderSync(side.termine_sync);
    renderTodos(side.todos, side.papers_due);
    renderNews(side.news);
  }

  function setTerminOpen(open) {
    $("termin-form").hidden = !open;
    $("termin-open").hidden = open;
    $("termin-error").hidden = true;
    if (!open) $("termin-open").focus();
    if (open) {
      if (!$("termin-date").value) $("termin-date").value = new Date().toLocaleDateString("sv-SE");
      $("termin-title").focus();
    }
  }

  // From the list of today: the same form, already set to today.
  function addTermin() {
    $("termin-date").value = new Date().toLocaleDateString("sv-SE");
    $("termin-kind").value = "treffen";
    setTerminOpen(true);
    $("termin-form").scrollIntoView({ block: "center" });
  }

  function wire(postFn, refreshFn) {
    post = postFn;
    refresh = refreshFn;
    // The checklist can also be the extension's own copy; the pages only exist on the service.
    for (const link of document.querySelectorAll("a[data-page]")) link.href = PLOCK.api + link.dataset.page;

    $("todo-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      $("todo-error").hidden = true;
      try {
        await post("/todos", { text: $("todo-text").value });
        $("todo-text").value = "";
        await refresh();
      } catch (failure) {
        $("todo-error").textContent = failure.message;
        $("todo-error").hidden = false;
      }
    });

    $("week-plan-switch").addEventListener("click", () => {
      shownWeek = shownWeek ? 0 : 1;
      renderWeek($("week-list").dataset.today);
    });

    $("termin-open").addEventListener("click", () => setTerminOpen(true));
    $("termin-cancel").addEventListener("click", () => setTerminOpen(false));
    $("termin-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      $("termin-error").hidden = true;
      try {
        await post("/termine", {
          title: $("termin-title").value,
          date: $("termin-date").value,
          time: $("termin-time").value,
          until: $("termin-until").value,
          weekly: $("termin-weekly").checked,
          kind: $("termin-kind").value,
        });
        $("termin-form").reset();
        setTerminOpen(false);
        await refresh();
      } catch (failure) {
        $("termin-error").textContent = failure.message;
        $("termin-error").hidden = false;
      }
    });
  }

  return { render, wire, addTermin };
})();
