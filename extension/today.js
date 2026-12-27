// Checklist additions. The main script calls PLOCK_TODAY.
const PLOCK_TODAY = (() => {
  const $ = (id) => document.getElementById(id);
  let orderKey = null;
  let jokerOpen = false;
  let todoKey = null;
  let todoData = null;
  let todoList = null;
  let hideDone = false;
  let shown = null;
  let postTo = null;
  let refreshPage = null;
  const COLUMNS = matchMedia("(min-width: 1500px)");

  function title({ joker, rule, unlocked }) {
    if (joker.active) return "Heute ist Pause.";
    if (rule.finished === rule.total) return "Alles geschafft!";
    if (unlocked) return "Tagesziel erreicht";
    const left = rule.required - rule.finished;
    return left === 1 ? "Noch eine Aufgabe" : `Noch ${left} Aufgaben`;
  }

  function lede({ joker, rule, unlocked }) {
    const { finished, required, total, base, earned_today } = rule;
    if (joker.active) return `Tages-Joker · ${joker.reason}`;
    if (earned_today) return `${finished} von ${total} erledigt · ${earned_today} Einzel-Joker verdient.`;
    if (finished === total) return "Alle Aufgaben für heute erledigt.";
    if (unlocked) {
      const threshold = base ?? required;
      if (threshold === total) return `${finished} von ${total} erledigt.`;
      return threshold > finished ? `Ab der ${threshold + 1}. Aufgabe verdienst du Einzel-Joker.`
        : "Jede weitere Aufgabe bringt einen Einzel-Joker.";
    }
    return required < total ? `${required} von ${total} reichen zur Freigabe.`
      : "Erledige die offenen Aufgaben für die Freigabe.";
  }

  // Keep the checklist intact. Only the supporting panels move between columns.
  function arrange() {
    const wide = COLUMNS.matches;
    const stacked = matchMedia("(max-width: 920px)").matches;
    if (wide) $("middle").append($("week-panel"), $("history"));
    else {
      $("side").prepend($("week-panel"));
      $(stacked ? "side" : "below-tasks").append($("history"));
    }
  }

  function orderTasks({ checks, day, unlocked }) {
    const ids = Object.keys(checks);
    const open = ids.filter((id) => !checks[id].done);
    const done = ids.filter((id) => checks[id].done);
    $("list-title").textContent = unlocked && open.length ? "Bonusaufgaben" : "Heute";
    const key = JSON.stringify([open, done, day]);
    if (key === orderKey) return;
    orderKey = key;
    const completed = $("completed");
    if (completed.dataset.day !== day) completed.open = false;
    completed.dataset.day = day;
    const rows = (list) => list.map((id) => $(`task-${id}`));
    // Move only changed nodes, preserving text selection and keyboard focus during polling.
    function sync(list, nodes) {
      nodes.forEach((node, i) => {
        if (list.children[i] !== node) list.insertBefore(node, list.children[i] || null);
      });
      while (list.children.length > nodes.length) list.lastElementChild.remove();
    }
    const pending = rows(open), finished = rows(done);
    sync($("finished-tasks"), finished);
    sync($("tasks"), pending);
    $("tasks").hidden = !open.length;
    $("completed-label").textContent = `Erledigt · ${done.length}`;
    completed.hidden = !done.length;
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  /** The day an appointment opens on: a running range opens on today, anything else on its first day. */
  function termineDay(event, today) {
    const last = event.last_day || event.end || event.date;
    if (event.state !== "running") return event.date;
    const now = today || (Number.isInteger(event.end_days) ? PLOCK_TODO.addDays(last, -event.end_days) : event.date);
    if (now < event.date) return event.date;
    return now > last ? last : now;
  }

  function termineRow(event, today) {
    const line = PLOCK_TODO.eventRow(event);
    const link = element("a", "td-link");
    link.href = `${PLOCK.api}/termine?day=${termineDay(event, today)}`;
    link.append(...line.children);
    line.append(link);
    return line;
  }

  function renderTermine(events = [], today = null) {
    $("termine").hidden = events.length === 0;
    $("termine-list").replaceChildren(...events.map((event) => termineRow(event, today)));
  }

  /** Open to-dos with a day before today: how many, and the oldest day. */
  function overdueOf(items, today) {
    const late = items.filter((item) => !item.done_on && item.day && item.day < today);
    if (!late.length) return null;
    return { count: late.length, oldest: late.reduce((min, item) => (item.day < min ? item.day : min), late[0].day) };
  }

  // One quiet line above the list; the list itself is drawn only once.
  function renderOverdue(items, today) {
    let note = $("todo-overdue");
    if (!note) {
      note = element("p", "todo-overdue");
      note.id = "todo-overdue";
      $("todo-list").before(note);
    }
    const late = overdueOf(items, today);
    note.hidden = !late;
    if (!late) {
      note.textContent = "";
      return;
    }
    const noun = late.count === 1 ? "überfälliges To-do" : "überfällige To-dos";
    note.textContent = `${late.count} ${noun} · ältestes seit ${PLOCK_TODO.shortDate(late.oldest)}`;
  }

  const isEditing = () => Boolean($("todo-list").querySelector(".td-edit"));

  // Hiding is local and cosmetic: rings, week count and data keep using every to-do.
  function paintList() {
    const { open, later, done, today } = shown;
    todoList.render(hideDone && done.length ? [...open, ...later] : [...open, ...later, ...done], today);
  }

  function renderDoneToggle() {
    let toggle = $("todo-hide-done");
    if (!toggle) {
      toggle = element("button", "todo-toggle");
      toggle.id = "todo-hide-done";
      toggle.type = "button";
      toggle.addEventListener("click", () => {
        if (isEditing()) return; // Never reshuffle the list under an open editor.
        hideDone = !hideDone;
        renderDoneToggle();
        paintList();
      });
      $("todo-list").before(toggle);
    }
    const count = shown.done.length;
    toggle.hidden = !count;
    if (!count) return;
    const hidden = hideDone;
    toggle.textContent = `${hidden ? "Erledigte anzeigen" : "Erledigte ausblenden"} · ${count}`;
    toggle.setAttribute("aria-pressed", String(hidden));
  }

  // To-dos: this week as rings, the list below. `freshId` is the one just ticked off.
  function renderTodos(todos, freshId = null) {
    const key = JSON.stringify(todos);
    if (key === todoKey) return;
    todoKey = key;
    todoData = todos;
    const { today, items, events } = todos;
    const monday = PLOCK_TODO.mondayOf(today);
    const now = PLOCK_TODO.todosOn(today, todos);
    const open = now.filter((item) => !item.done_on);
    const done = now.filter((item) => item.done_on);
    // Every open to-do stays in sight until it is done or struck off, also those planned for a later day.
    const later = items.filter((item) => !item.done_on && item.day > today);
    $("todo-week").replaceChildren(...PLOCK_TODO.weekdayHeads(), ...Array.from({ length: 7 }, (_, index) => {
      const iso = PLOCK_TODO.addDays(monday, index);
      const cell = PLOCK_TODO.dayCell(iso, todos, events, { tag: "a", freshId });
      cell.href = `${PLOCK.api}/termine?day=${iso}`;
      cell.classList.toggle("complete", iso === today && Boolean(freshId) && !open.length);
      return cell;
    }));
    renderOverdue(items, today);
    shown = { open, later, done, today };
    renderDoneToggle();
    paintList();
    $("todo-empty").hidden = open.length > 0;
    if (done.length) {
      const count = done.length === 1 ? "Ein To-do" : `${done.length} To-dos`;
      $("todo-empty").replaceChildren(element("strong", "", later.length ? "Für heute alles weg." : "Alles weg. Kopf frei."), `${count} heute erledigt.`);
    } else {
      $("todo-empty").textContent = "Was steht heute an?";
    }
    const week = items.filter((item) => item.done_on >= monday).length;
    $("todo-foot").textContent = week ? `${week} diese Woche erledigt` : "";
  }

  function lastDone(day) {
    const ago = Math.round((PLOCK_TODO.parse(todoData.today) - PLOCK_TODO.parse(day)) / 86400000);
    return ago <= 0 ? "heute" : ago === 1 ? "gestern" : `vor ${ago} Tagen`;
  }

  // A timer with subjects: picking one starts it, picking another while it runs only changes the subject.
  function renderChoices(row, id, check) {
    const box = row.querySelector(".choices");
    box.hidden = !check.choices || check.done;
    if (box.hidden) return;
    const key = JSON.stringify([check.choices, check.choice, check.state, todoData?.today]);
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    box.replaceChildren(...check.choices.map((choice) => {
      const button = element("button", "choice");
      button.type = "button";
      button.setAttribute("aria-pressed", String(choice.id === check.choice));
      button.append(element("span", "", choice.title));
      if (check.state === "idle") {
        button.classList.add("starts");
        button.setAttribute("aria-label", `Timer für ${choice.title} starten`);
      }
      if (check.state === "idle" && choice.last && todoData) button.append(element("small", "", lastDone(choice.last)));
      button.addEventListener("click", async () => {
        const error = row.querySelector(".action-error");
        error.hidden = true;
        try {
          await postTo(`/tasks/${id}/start`, { choice: choice.id });
          await refreshPage();
        } catch (failure) {
          error.textContent = failure.message;
          error.hidden = false;
        }
      });
      return button;
    }));
  }

  function renderPomodoro(pomodoro) {
    $("pomodoro").hidden = !pomodoro;
    if (!pomodoro) return;
    const phase = { focus: "Fokus", short: "Kurze Pause", long: "Lange Pause" }[pomodoro.mode];
    const left = `noch ${Math.ceil(pomodoro.remaining_seconds / 60)} Min`;
    const what = pomodoro.mode === "focus" && pomodoro.title ? pomodoro.title : phase;
    if (pomodoro.running) $("pomodoro-state").textContent = `${what}, ${left}`;
    else $("pomodoro-state").textContent = pomodoro.started ? `Angehalten, ${left}` : "Bereit";
    $("pomodoro-today").textContent = `${PLOCK.duration(pomodoro.today.seconds)} Fokus heute`;
  }

  function renderWeek(week) {
    $("week-panel").hidden = !week;
    if (!week) return;
    $("week-focus").textContent = `${PLOCK.duration(week.seconds)} von ${PLOCK.duration(week.goal_seconds)} Fachzeit`;
    $("week-fill").style.width = `${Math.min(100, 100 * week.seconds / week.goal_seconds)}%`;
    $("week-draw").textContent = week.draw ? "Ein Dreh wartet" : "";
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

  /** Runs before the tasks are drawn: the subject buttons need the current learning day. */
  function prepare(status) {
    // A service from before the to-dos sends none; the checklist must work all the same.
    $("todos").hidden = !status.todos;
    if (status.todos) renderTodos(status.todos);
  }

  function render(status) {
    orderTasks(status);
    renderTermine(status.termine, status.todos?.today);
    renderPomodoro(status.pomodoro);
    renderWeek(status.week);
    renderNews(status.news);
    renderJokers(status);
  }

  function wire(post, refresh) {
    postTo = post;
    refreshPage = refresh;
    arrange();
    document.querySelector(".month-details").open = COLUMNS.matches;
    COLUMNS.addEventListener("change", arrange);
    matchMedia("(max-width: 920px)").addEventListener("change", arrange);
    // The answer to a change holds all finished to-dos, the status only this week's: trim it to the same shape.
    const changed = (data, freshId = null) => {
      const monday = PLOCK_TODO.mondayOf(data.today);
      const items = data.items.filter((item) => !item.done_on || item.done_on >= monday);
      renderTodos({ today: data.today, items, events: todoData?.events || [] }, freshId);
      return $("todo-week").querySelector(".td-day.today");
    };
    todoList = PLOCK_TODO.list($("todo-list"), { send: post, changed });
    PLOCK_TODO.adder($("todo-add"), { send: post, changed });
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

  return { title, lede, prepare, render, renderChoices, wire };
})();
