// To-dos and the calendar with rings, shared by the checklist and the deadlines page.
// In a calendar day the ring belongs to the to-dos (one segment each, filled once done), the filled disc to a deadline.
const PLOCK_TODO = (() => {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const TINTS = ["indigo", "amber", "rose", "blue", "green", "violet", "sand"].map((name) => `var(--t-${name})`);
  const KIND_TINT = { meilenstein: "var(--t-blue)", frist: "var(--t-amber)", pruefung: "var(--t-rose)",
                      treffen: "var(--t-green)", cluster: "var(--t-violet)" };
  const WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
  const CHECK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 12.5l3 3 6-6.5"/></svg>';
  const CROSS = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 7.5l9 9M16.5 7.5l-9 9"/></svg>';
  const FLIGHT_MS = 520;
  const calm = matchMedia("(prefers-reduced-motion: reduce)");

  const tintOf = (item) => TINTS[item.tint % TINTS.length];
  const kindTint = (kind) => KIND_TINT[kind] || "var(--t-graphite)";

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function parse(iso) {
    const [year, month, day] = iso.split("-").map(Number);
    return new Date(year, month - 1, day);
  }

  function isoOf(date) {
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  }

  function addDays(iso, count) {
    const date = parse(iso);
    date.setDate(date.getDate() + count);
    return isoOf(date);
  }

  const mondayOf = (iso) => addDays(iso, -((parse(iso).getDay() + 6) % 7));
  const longDate = (iso) => parse(iso).toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
  const shortDate = (iso) => parse(iso).toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "numeric" });

  /** Suggested days for rescheduling, based on the day the app reports; next Monday is strictly in the future. */
  function rescheduleOptions(today) {
    const sinceMonday = (parse(today).getDay() + 6) % 7;
    return [
      { label: "Heute", day: today },
      { label: "Morgen", day: addDays(today, 1) },
      { label: "Nächster Montag", day: addDays(today, 7 - sinceMonday) },
    ];
  }

  // Open to-dos without a day, or from an earlier one, wait under today.
  function todosOn(iso, { items, today }) {
    return items.filter((item) => {
      if (item.done_on) return item.done_on === iso;
      return iso === today ? !item.day || item.day <= today : iso > today && item.day === iso;
    });
  }

  const eventsOn = (iso, events) => events.filter((event) => event.date <= iso && (event.last_day || event.end || event.date) >= iso);

  function ring(items, freshId) {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 40 40");
    svg.setAttribute("class", "td-ring");
    svg.setAttribute("aria-hidden", "true");
    const gap = items.length > 1 ? Math.min(7, 50 / items.length) : 0; // In percent of the circle, for the visible gap.
    const length = 100 / items.length - gap;
    items.forEach((item, index) => {
      const arc = document.createElementNS(SVG_NS, "circle");
      const attributes = { cx: 20, cy: 20, r: 18, pathLength: 100, "stroke-dasharray": `${length} ${100 - length}`,
                           "stroke-dashoffset": -(index * (100 / items.length) + gap / 2) };
      for (const [key, value] of Object.entries(attributes)) arc.setAttribute(key, value);
      arc.setAttribute("class", `${item.done_on ? "done" : "open"}${item.id === freshId ? " fresh" : ""}`);
      arc.style.setProperty("--tint", tintOf(item));
      svg.append(arc);
    });
    return svg;
  }

  /** One calendar day; `tag` is "a" or "button". */
  function dayCell(iso, data, events, { tag = "button", selected = false, freshId = null } = {}) {
    const cell = element(tag, "td-day");
    const items = todosOn(iso, data);
    const due = eventsOn(iso, events);
    cell.dataset.day = iso;
    cell.classList.toggle("today", iso === data.today);
    cell.classList.toggle("past", iso < data.today);
    if (tag === "button") {
      cell.type = "button";
      cell.setAttribute("aria-pressed", String(selected));
    }
    if (items.length) cell.append(ring(items, freshId));
    const number = element("span", "td-number", String(parse(iso).getDate()));
    if (due.length) {
      // A single day weighs more than a long range that happens to run through it.
      const main = due.find((event) => !event.end) || due[0];
      number.classList.add(main.end ? "range" : "due");
      number.style.setProperty("--tint", kindTint(main.kind));
    }
    cell.append(number);
    const done = items.filter((item) => item.done_on).length;
    const parts = [longDate(iso)];
    if (items.length) parts.push(`${done} von ${items.length} To-dos erledigt`);
    parts.push(...due.map((event) => event.title));
    cell.title = parts.join(" · ");
    cell.setAttribute("aria-label", parts.join(", "));
    return cell;
  }

  function weekdayHeads() {
    return WEEKDAYS.map((name) => element("span", "td-weekday", name));
  }

  function dueText(item, today) {
    if (item.done_on || !item.day) return "";
    if (item.day < today) return `seit ${shortDate(item.day)}`;
    if (item.day === today) return "heute";
    return item.day === addDays(today, 1) ? "morgen" : shortDate(item.day);
  }

  function button(className, text, onClick) {
    const node = element("button", className, text);
    node.type = "button";
    node.addEventListener("click", onClick);
    return node;
  }

  // The colour of a finished to-do travels from its check into the ring of today.
  function fly(from, target, tint) {
    if (calm.matches || !target) return;
    const to = target.getBoundingClientRect();
    const dot = element("span", "td-flight");
    dot.style.setProperty("--tint", tint);
    dot.style.left = `${from.left + from.width / 2}px`;
    dot.style.top = `${from.top + from.height / 2}px`;
    document.body.append(dot);
    const x = to.left + to.width / 2 - from.left - from.width / 2;
    const y = to.top + to.height / 2 - from.top - from.height / 2;
    const at = (part, scale) => `translate(calc(-50% + ${x * part}px), calc(-50% + ${y * part}px)) scale(${scale})`;
    dot.animate([
      { transform: at(0, 1), opacity: 1 },
      { transform: at(0.7, 1.25), opacity: 1, offset: 0.6 },
      { transform: at(1, 0.6), opacity: 0.2 },
    ], { duration: FLIGHT_MS, easing: "cubic-bezier(0.5, 0, 0.2, 1)" }).onfinish = () => dot.remove();
  }

  /**
   * A to-do list in `root`. `send(path, body)` posts and resolves to the new to-do data,
   * `changed(data, freshId)` lets the page redraw and returns the calendar day a finished one flies to.
   */
  function list(root, { send, changed }) {
    let editing = null;
    let drawn = null;
    let last = null;

    let busy = false; // While a request runs, no switching and no further request.
    let isDirty = () => false; // Asks the open editor whether its input differs from the saved to-do.

    async function act(path, body, error) {
      if (busy) return null;
      busy = true;
      try {
        return await send(path, body);
      } catch (failure) {
        error.textContent = failure.message;
        error.hidden = false;
        return null;
      } finally {
        busy = false;
      }
    }

    function errorLine() {
      const error = element("p", "td-error");
      error.setAttribute("role", "alert");
      error.hidden = true;
      return error;
    }

    const triggers = new Map();

    function setEditing(id, restoreFor = null) {
      editing = id;
      redraw();
      if (restoreFor !== null) triggers.get(restoreFor)?.focus();
      else root.querySelector(".td-edit input")?.focus();
    }

    function editor(item, today) {
      const form = element("form", "td-edit");
      const text = element("input", "td-field");
      text.value = item.text;
      text.maxLength = 200;
      text.setAttribute("aria-label", "To-do");
      const day = element("input", "td-field");
      day.type = "date";
      day.value = item.day || "";
      day.setAttribute("aria-label", "Tag, freiwillig");
      // Suggestions only fill the day field; nothing is sent before "Sichern".
      const picks = element("div", "td-picks");
      picks.setAttribute("role", "group");
      picks.setAttribute("aria-label", "Vorschläge für den Tag");
      const choose = (iso) => {
        day.value = iso;
        for (const pick of picks.children) pick.setAttribute("aria-pressed", String(pick.dataset.day === iso));
      };
      for (const option of rescheduleOptions(today)) {
        const pick = button("td-btn td-pick", option.label, () => choose(option.day));
        pick.dataset.day = option.day;
        pick.title = longDate(option.day);
        pick.setAttribute("aria-label", `${option.label}: ${longDate(option.day)}`);
        pick.setAttribute("aria-pressed", String(day.value === option.day));
        picks.append(pick);
      }
      day.addEventListener("input", () => choose(day.value));
      const save = element("button", "td-btn primary", "Sichern");
      save.type = "submit";
      const error = errorLine();
      const close = (data) => {
        if (!data) return;
        setEditing(null);
        changed(data);
      };
      // Leaving without saving asks first when something changed; focus returns to the trigger.
      const dirty = () => text.value !== item.text || day.value !== (item.day || "");
      isDirty = dirty;
      const discard = () => {
        if (busy) return;
        if (dirty() && !confirm("Ungesicherte Änderungen verwerfen?")) return;
        setEditing(null, item.id);
      };
      const actions = element("div", "td-actions");
      actions.append(
        save,
        button("td-btn", "Abbrechen", discard),
        button("td-btn danger", "Löschen", async () => {
          if (busy) return;
          if (!confirm(`„${item.text}“ von der Liste streichen?`)) return;
          close(await act(`/todos/${item.id}/delete`, {}, error));
        }),
      );
      form.append(text, picks, day, error, actions);
      form.addEventListener("keydown", (event) => {
        if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;
        event.preventDefault();
        discard();
      });
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (busy) return;
        close(await act(`/todos/${item.id}/edit`, { text: text.value, day: day.value || null }, error));
      });
      return form;
    }

    function row(item, today) {
      const line = element("li", `td-row${item.done_on ? " done" : ""}`);
      line.style.setProperty("--tint", tintOf(item));
      if (editing === item.id) {
        line.append(editor(item, today));
        return line;
      }
      const error = errorLine();
      const check = button("td-check", "", async () => {
        const from = check.getBoundingClientRect();
        const finished = !item.done_on;
        const data = await act(`/todos/${item.id}/done`, { done: finished }, error);
        if (!data) return;
        const target = changed(data, finished ? item.id : null);
        if (finished) fly(from, target, tintOf(item));
      });
      check.innerHTML = CHECK; // Fixed markup from above.
      check.setAttribute("aria-label", `${item.done_on ? "Wieder öffnen" : "Erledigt"}: ${item.text}`);
      const text = button("td-text", item.text, () => {
        if (busy) return;
        // Same discard protection as "Abbrechen"; on refusal the draft and focus stay untouched.
        if (editing !== null && isDirty() && !confirm("Ungesicherte Änderungen verwerfen?")) return;
        setEditing(item.id);
      });
      text.title = "Bearbeiten";
      triggers.set(item.id, text);
      line.append(check, text);
      const due = dueText(item, today);
      if (due) line.append(element("span", "td-due", due));
      if (!item.done_on) {
        const drop = button("td-drop", "", async () => {
          if (!confirm(`„${item.text}“ von der Liste streichen?`)) return;
          const data = await act(`/todos/${item.id}/delete`, {}, error);
          if (data) changed(data);
        });
        drop.innerHTML = CROSS; // Fixed markup from above.
        drop.title = "Streichen";
        drop.setAttribute("aria-label", `Streichen: ${item.text}`);
        line.append(drop);
      }
      line.append(error);
      return line;
    }

    function redraw() {
      drawn = JSON.stringify(last);
      triggers.clear();
      isDirty = () => false;
      root.replaceChildren(...last.items.map((item) => row(item, last.today)));
    }

    /** Draws only what changed, so the checklist's polling never disturbs a click or an open editor. */
    function render(items, today) {
      last = { items, today };
      if (editing && !items.some((item) => item.id === editing)) editing = null;
      if (editing || JSON.stringify(last) === drawn) return;
      redraw();
    }
    return { render };
  }

  /** A field that adds a to-do; `day()` says for which day. */
  function adder(form, { send, changed, day = () => null }) {
    const field = form.querySelector("input");
    const error = form.querySelector(".td-error");
    field.addEventListener("input", () => { error.hidden = true; });
    let busy = false; // One request per form at a time; other forms are independent.
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (busy) return;
      busy = true;
      form.setAttribute("aria-busy", "true");
      const sent = field.value;
      try {
        const data = await send("/todos", { text: sent, day: day() });
        if (field.value === sent) field.value = ""; // Text typed meanwhile stays.
        error.hidden = true;
        changed(data);
      } catch (failure) {
        error.textContent = failure.message; // The input stays, so a retry is possible.
        error.hidden = false;
      } finally {
        busy = false;
        form.removeAttribute("aria-busy");
      }
    });
  }

  function countdown(event) {
    if (event.state === "running") {
      if (!event.end) return "heute";
      if (event.end_days === 0) return "endet heute";
      return `noch ${event.end_days} ${event.end_days === 1 ? "Tag" : "Tage"}`;
    }
    if (event.state === "past") return event.end_days === -1 ? "gestern" : `vor ${-event.end_days} Tagen`;
    return event.days === 1 ? "morgen" : `in ${event.days} Tagen`;
  }

  function eventRow(event) {
    const line = element("li", `td-row event ${event.state}`);
    line.style.setProperty("--tint", kindTint(event.kind));
    const date = parse(event.date);
    const stamp = element("time", "td-count", String(date.getDate()));
    stamp.dateTime = event.date + (event.time ? `T${event.time}` : "");
    stamp.append(element("small", "", date.toLocaleString("de-DE", { month: "short" }).replace(".", "")));
    const body = element("div", "td-body");
    const time = event.time ? ` · ${event.time} Uhr` : "";
    body.append(element("span", "td-title", event.title), element("span", "td-meta", countdown(event) + time));
    line.append(stamp, body);
    return line;
  }

  return { tintOf, element, parse, isoOf, addDays, mondayOf, longDate, shortDate, todosOn, eventsOn, kindTint, rescheduleOptions, dayCell,
           weekdayHeads, list, adder, countdown, eventRow };
})();
