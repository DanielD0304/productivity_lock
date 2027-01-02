// The phone app without the PC. The app answers every read itself, from the PC or from its last copy (see Gateway.kt),
// and keeps what could not be sent. This script puts the waiting entries on top of the copy, so the pages show what was
// done, and turns a request that cannot reach the PC into such an entry. Outside the app it changes nothing.
const PLOCK_OFFLINE = (() => {
  const active = /ProductivityLock\/([3-9]|\d\d)/.test(globalThis.navigator?.userAgent || "");
  const DATA = ["/status", "/papers/data", "/termine/data", "/news/data"];
  // What may wait for the PC; app/replay.py knows the same paths. Jokers and days away need it at once.
  const WAITS = /^\/(tasks\/[a-z0-9_-]+\/(start|pause|resume|finish|done)|papers\/[a-z0-9_-]+\/(read|review)|termine(\/[a-f0-9]{8}\/(delete|skip))?|todos(\/done)?|news\/read)$/;
  const SLOW = /\/(finish|read|review)$/; // Claude reads these, which takes a while.
  const TEXTS = ["note", "summary", "recall", "title", "text"];
  const CONFIRM_TEXT = { step: "Ja, stimmt", typo: "Ja, korrigieren", subject: "Ja, neues Buch", dispute: "Trotzdem eintragen" };
  const clean = (text) => String(text ?? "").trim().replace(/\s+/g, " ");
  const plain = (name) => (name || "").toLowerCase().match(/[\p{L}\p{N}_]+/gu)?.join(" ") || "";

  const pad = (number) => String(number).padStart(2, "0");
  const isoDate = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  // The learning day a moment (in seconds) belongs to, as on the PC.
  const dayOf = (at, rollover = 0) => isoDate(new Date((at - rollover * 3600) * 1000));
  const daysBetween = (from, to) => Math.round((Date.parse(to) - Date.parse(from)) / 86400000);

  // --- Waiting entries on top of the copy ---------------------------------------------------------

  function laterNumber(check, body) {
    const number = Number(body.number);
    if (!check?.progress || !(number > 0)) return;
    const { last, per } = check.progress;
    const known = last.find((entry) => !per || plain(entry.name) === plain(body.subject));
    check.progress.last = [{ name: known?.name ?? (per ? clean(body.subject) : null), number },
                           ...last.filter((entry) => entry !== known)];
  }

  function noteText(check, body) {
    const number = check.progress ? `${check.progress.label} ${clean(body.number)}` : "";
    const where = [check.progress?.per && clean(body.subject), number].filter(Boolean).join(", ");
    return [where, clean(body.note)].filter(Boolean).join(": ");
  }

  // A timer as the seconds left and since when it runs, so the same steps hold on the PC and here.
  function timersOf(checks, at) {
    const timers = {};
    for (const [id, check] of Object.entries(checks)) {
      if (check.kind !== "timer" || !check.state || check.state === "done") continue;
      timers[id] = { left: check.remaining_seconds || 0, since: check.state === "running" ? at : null, began: check.state !== "idle" };
    }
    return timers;
  }

  function stepTimer(timer, step, at) {
    if (step === "start" && !timer.began) Object.assign(timer, { began: true, since: at });
    if (step === "pause" && timer.since !== null) Object.assign(timer, { left: Math.max(0, timer.left - (at - timer.since)), since: null });
    if (step === "resume" && timer.since === null && timer.left > 0) timer.since = at;
  }

  function showTimer(check, timer, now) {
    if (!timer.began) return;
    const left = Math.round(Math.max(0, timer.left - (timer.since === null ? 0 : now - timer.since)));
    check.remaining_seconds = left;
    check.state = left === 0 ? "note" : timer.since === null ? "paused" : "running";
    check.detail = { note: check.prompt, paused: "Pausiert", running: "Timer läuft" }[check.state];
  }

  // The current block and the next one by the phone's clock; the copy may be hours old.
  function placeNow(plan, now, rollover) {
    const minutes = (clock) => {
      const [hour, minute] = clock.split(":").map(Number);
      return ((hour - rollover + 24) % 24) * 60 + minute;
    };
    const date = new Date(now * 1000);
    const minute = minutes(`${date.getHours()}:${date.getMinutes()}`);
    const open = (block) => ["planned", "late"].includes(block.state);
    const on = (kind) => plan.blocks.findLastIndex((block) => block.kind === kind && open(block) && block.end &&
      minutes(block.start) <= minute && minute < minutes(block.end));
    const current = on("termin") >= 0 ? on("termin") : on("task");
    plan.now = current < 0 ? null : current;
    const next = plan.blocks.findIndex((block, index) => index !== current && block.kind !== "pause" && open(block) &&
      minutes(block.start) > minute);
    plan.next = next < 0 ? null : next;
  }

  function withCountdown(event, today) {
    const end = event.end || event.date;
    return { ...event, days: daysBetween(today, event.date), end_days: daysBetween(today, end),
             state: end < today ? "past" : event.date <= today ? "running" : "upcoming" };
  }

  const terminOf = ({ id, title, date, end, time, until, weekly, kind, note }) => Object.fromEntries(Object.entries({
    id, title: clean(title), date, kind: kind || "frist", time, until, note: clean(note),
    weekly: weekly || undefined, end: end && end !== date ? end : undefined,
  }).filter(([, value]) => value));
  const byDate = (a, b) => `${a.date}${a.time || ""}`.localeCompare(`${b.date}${b.time || ""}`);

  function sideEntry(side, op, today) {
    const { path, body } = op;
    if (path === "/todos" && side.todos && !side.todos.some((todo) => todo.text.toLowerCase() === clean(body.text).toLowerCase())) {
      side.todos.push({ text: clean(body.text), since: today, due: null });
    }
    if (path === "/todos/done" && side.todos) side.todos = side.todos.filter((todo) => todo.text !== body.text);
    if (path === "/news/read" && side.news?.day === body.day) side.news.read = true;
    if (path === "/termine" && side.termine && !body.weekly && !side.termine.some((event) => event.id === body.id)) {
      const event = withCountdown(terminOf(body), today);
      if (event.state !== "past") side.termine = [...side.termine, event].sort(byDate).slice(0, 4);
    }
    const deleted = path.match(/^\/termine\/([a-f0-9]{8})\/delete$/)?.[1];
    if (deleted && side.termine) side.termine = side.termine.filter((event) => event.id !== deleted);
  }

  // `at` is when the copy was made, `now` the phone's clock, both in seconds.
  function applyStatus(source, ops, at, now, offline) {
    const status = structuredClone(source);
    const rollover = status.rollover_hour ?? 0;
    const timers = timersOf(status.checks, at);
    for (const op of ops) {
      const day = dayOf(op.at, rollover);
      const [, id, step] = op.path.match(/^\/tasks\/([a-z0-9_-]+)\/([a-z]+)$/) || [];
      const check = id && status.checks[id];
      if (status.side) sideEntry(status.side, op, status.day);
      if (!check) continue;
      if (day !== status.day) {
        if (day > status.day) continue;
        if (step === "finish") laterNumber(check, op.body);
        if (step === "done") delete status.checks[id];
      } else if (step === "finish" || step === "done") {
        Object.assign(check, { done: true, optional: false, state: check.state && "done",
                               detail: step === "done" ? "Erledigt, wartet auf den PC" : `Wartet auf den PC · ${noteText(check, op.body)}` });
        if (step === "finish") laterNumber(check, op.body);
        delete check.action_path;
        delete timers[id];
      } else if (timers[id]) {
        stepTimer(timers[id], step, op.at);
      }
    }
    for (const [id, timer] of Object.entries(timers)) if (!status.checks[id].done) showTimer(status.checks[id], timer, now);
    const plan = status.plan?.today;
    if (plan) {
      for (const block of plan.blocks) {
        if (block.ids?.every((id) => !status.checks[id] || status.checks[id].done) && block.state !== "joker") block.state = "done";
      }
      if (offline) placeNow(plan, now, rollover);
    }
    return status;
  }

  function applyPapers(source, ops, rollover) {
    const data = structuredClone(source);
    for (const op of ops) {
      const [, id, step] = op.path.match(/^\/papers\/([a-z0-9_-]+)\/(read|review)$/) || [];
      if (step === "read") {
        data.progress[id] = { read_on: dayOf(op.at, rollover), ...data.progress[id], summary: clean(op.body.summary),
                              takeaway: clean(op.body.takeaway), unchecked: true };
      }
      if (step === "review" && data.review) data.review.due = data.review.due.filter((due) => due !== id);
    }
    return data;
  }

  function applyTermine(source, ops, now) {
    const data = structuredClone(source);
    const today = data.today = isoDate(new Date(now * 1000));
    for (const op of ops) {
      const [, id, step] = op.path.match(/^\/termine\/([a-f0-9]{8})\/(delete|skip)$/) || [];
      const list = op.body.weekly ? data.weekly : data.events;
      if (op.path === "/termine" && !list.some((event) => event.id === op.body.id)) list.push(terminOf(op.body));
      if (step === "delete") for (const key of ["events", "weekly"]) data[key] = data[key].filter((event) => event.id !== id);
      const weekly = step === "skip" && data.weekly.find((event) => event.id === id);
      if (weekly) {
        const skip = weekly.skip || [];
        weekly.skip = skip.includes(op.body.day) ? skip.filter((day) => day !== op.body.day) : [...skip, op.body.day];
      }
    }
    data.events = data.events.map((event) => withCountdown(event, today)).sort(byDate);
    return data;
  }

  function applyNews(source, ops, now) {
    const read = source.read || ops.some((op) => op.path === "/news/read" && op.body.day === source.day);
    return { ...source, read, today: isoDate(new Date(now * 1000)) };
  }

  // The headlines of a briefing that came from the Pi while the PC was off.
  function laterNews(side, news) {
    if (!side || !news?.points || (side.news && side.news.day >= news.day)) return;
    side.news = { day: news.day, today: news.day === news.today, points: news.points, read: news.read };
  }

  // --- What the PC would refuse, said at once -----------------------------------------------------

  const refuse = (error, confirm) => ({ error, confirm });

  function numberProblem({ label, per, rule, max_step: longest, last }, body, confirmed) {
    const number = clean(body.number);
    const subject = clean(body.subject);
    if (!/^\d+$/.test(number) || Number(number) < 1) return refuse(`Welche ${label}? Schreib bitte die Zahl dazu`);
    if (per && !subject) return refuse(`Schreib bitte das ${per} dazu`);
    const known = last.find((entry) => !per || plain(entry.name) === plain(subject));
    if (!known) {
      return per && last.length && !confirmed.includes("subject")
        ? refuse(`Neues ${per}? In „${last[0].name}“ warst du auf ${label} ${last[0].number}.`, "subject") : null;
    }
    const step = Number(number) - known.number;
    if (step < 0) return confirmed.includes("typo") ? null : refuse(`Zuletzt hast du ${label} ${known.number} eingetragen. War das ein Tippfehler?`, "typo");
    if (step === 0 && rule === "above") return refuse(`${label} ${known.number} hast du schon eingetragen`);
    return longest && step > longest && !confirmed.includes("step") ? refuse(`Von ${label} ${known.number} auf ${number}, stimmt das?`, "step") : null;
  }

  function problem(path, body, { status, papers }) {
    const [, id, step] = path.match(/^\/(?:tasks|papers)\/([a-z0-9_-]+)\/([a-z]+)$/) || [];
    const check = status?.checks[id];
    if (step === "finish" && check) {
      if (check.done) return refuse("Diese Aufgabe ist heute schon erledigt");
      if (check.state !== "note" && !check.can_skip) return refuse("Der Timer ist noch nicht abgelaufen");
      const wrong = check.progress && numberProblem(check.progress, body, body.confirmed || []);
      if (wrong) return wrong;
      const least = check.min_note_chars || 0;
      if (clean(body.note).length < least) return refuse(`Schreib bitte mindestens ${least} Zeichen dazu`);
    }
    if (step === "read" && papers && clean(body.summary).length < papers.min_summary_chars) {
      return refuse(`Die Kernaussage braucht mindestens ${papers.min_summary_chars} Zeichen`);
    }
    if (path === "/termine") {
      if (clean(body.title).length < 3 || clean(body.title).length > 120) return refuse("Der Titel braucht 3 bis 120 Zeichen");
      if (!body.date) return refuse("Ungültiges Datum");
      if (body.end && body.end < body.date) return refuse("Das Ende liegt vor dem Anfang");
      if (!body.time && (body.until || body.weekly)) return refuse("Ab wann? Dazu fehlt die Uhrzeit");
    }
    if (path === "/todos" && (clean(body.text).length < 3 || clean(body.text).length > 200)) {
      return refuse("Ein Vorhaben braucht 3 bis 200 Zeichen");
    }
    return null;
  }

  const pure = { dayOf, applyStatus, applyPapers, applyTermine, applyNews, laterNews, problem };
  if (!active) return pure;

  // --- Inside the app -----------------------------------------------------------------------------

  const real = globalThis.fetch.bind(globalThis);
  const seen = { status: null, papers: null, offline: false, at: null, waiting: [] };
  const seconds = () => Date.now() / 1000;
  const reply = (code, payload) => new Response(JSON.stringify(payload), { status: code, headers: { "Content-Type": "application/json" } });
  // crypto.randomUUID needs https, this page has none.
  const hex = (bytes) => [...crypto.getRandomValues(new Uint8Array(bytes))].map((byte) => byte.toString(16).padStart(2, "0")).join("");

  // Every entry still on the phone; those with an error were refused by the PC and wait for the user.
  const outbox = async () => (await real("/offline/outbox", { cache: "no-store" })).json();
  async function keep(op) {
    const answer = await real("/offline/add", { cache: "no-store", headers: { "X-Plock-Entry": encodeURIComponent(JSON.stringify(op)) } });
    if (!answer.ok) throw new Error("not kept");
  }
  const drop = (id) => real(`/offline/remove?id=${id}`, { cache: "no-store" });

  async function read(url, init) {
    // Asked before the data: an entry sent in between shows twice at worst, which changes nothing.
    const entries = await outbox();
    const answer = await real(url.href, init);
    const offline = answer.headers.get("X-Plock-Offline") === "1";
    let at = Number(answer.headers.get("X-Plock-At")) || seconds();
    let payload = await answer.json();
    seen.offline = offline;
    seen.waiting = entries.filter((op) => !op.error);
    if (!answer.ok) {
      showNote(at);
      return reply(answer.status, payload);
    }
    if (url.pathname === "/status") {
      const today = dayOf(seconds(), payload.rollover_hour);
      if (offline && payload.day < today) {
        // The PC has not been on today: its forecast of this day is the checklist now.
        const { days } = await real("/offline/days", { cache: "no-store" }).then((stored) => stored.json()).catch(() => ({}));
        if (days?.[today]) payload = days[today];
      }
      if (offline) {
        const news = await real("/news/data", { cache: "no-store" }).then((kept) => (kept.ok ? kept.json() : null)).catch(() => null);
        if (news) laterNews(payload.side, applyNews(news, seen.waiting, seconds()));
      }
      payload = seen.status = applyStatus(payload, seen.waiting, at, seconds(), offline);
      showProblems(entries.filter((op) => op.error));
    } else if (url.pathname === "/papers/data") {
      payload = seen.papers = applyPapers(payload, seen.waiting, seen.status?.rollover_hour || 0);
    } else if (url.pathname === "/termine/data") {
      payload = applyTermine(payload, seen.waiting, seconds());
    } else if (url.pathname === "/news/data") {
      payload = applyNews(payload, seen.waiting, seconds());
    }
    showNote(at);
    return reply(200, payload);
  }

  // The pages expect the new data as the answer, as the PC would send it.
  async function queued(path) {
    const page = path.match(/^\/(papers|termine)/)?.[1];
    return page ? read(new URL(`/${page}/data`, location.origin), { cache: "no-store" }) : reply(200, { queued: true });
  }

  async function write(url, init) {
    const path = url.pathname;
    const body = JSON.parse(init.body || "{}");
    const waits = WAITS.test(path);
    if (path === "/termine") body.id = hex(4);
    const op = { id: hex(8), at: seconds(), path, body };
    // Once something waits, the rest follows it: a note must not arrive before the start of its timer.
    if (!seen.offline && !(waits && seen.waiting.length)) {
      try {
        return await real(url.href, { ...init, body: JSON.stringify(body), headers: { ...init.headers, "X-Plock-Op": op.id },
                                      signal: AbortSignal.timeout(SLOW.test(path) ? 60000 : 8000) });
      } catch {
        seen.offline = true;
      }
    }
    if (!waits) return reply(503, { error: "Dafür muss der PC an sein" });
    const wrong = problem(path, body, seen);
    if (wrong) return reply(400, wrong);
    try {
      await keep(op);
    } catch {
      return reply(500, { error: "Das Handy konnte den Eintrag nicht speichern" });
    }
    seen.waiting = [...seen.waiting, op];
    return queued(path);
  }

  globalThis.fetch = (input, init = {}) => {
    const url = new URL(input instanceof Request ? input.url : input, location.href);
    if (url.origin !== location.origin) return real(input, init);
    if ((init.method || "GET") === "POST") return write(url, init);
    return DATA.includes(url.pathname) ? read(url, init) : real(input, init);
  };

  // --- What the user sees of it -------------------------------------------------------------------

  const entriesText = (count) => (count === 1 ? "1 Eintrag wartet" : `${count} Einträge warten`);

  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  const note = element("p", "sync-note");
  note.setAttribute("role", "status");
  note.hidden = true;
  const problems = element("section", "sync-problems");
  problems.setAttribute("aria-label", "Nicht übernommen");
  problems.hidden = true;
  document.querySelector(".topbar")?.after(note, problems);

  function showNote(at) {
    const count = seen.waiting.length;
    const made = new Date(at * 1000);
    const clock = made.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    const when = isoDate(made) === isoDate(new Date()) ? clock : `${made.getDate()}.${made.getMonth() + 1}., ${clock}`;
    const waiting = count ? ` ${entriesText(count)} auf den PC.` : "";
    const text = seen.offline ? `Ohne PC, Stand ${when}.${waiting || " Was du einträgst, geht später zum PC."}`
      : count ? `${entriesText(count)} noch auf die Bestätigung vom PC.` : "";
    if (note.textContent !== text) note.textContent = text;
    note.hidden = !text;
  }

  function nameOf(op) {
    const [, kind, id] = op.path.match(/^\/(\w+)(?:\/([^/]+))?/);
    if (kind === "tasks") return seen.status?.checks[id]?.title || id;
    return { papers: "Lesepfad", termine: "Termin", todos: "Vorhaben" }[kind] || "Eintrag";
  }

  // What the PC refused stays here with its text until it is changed or thrown away.
  let problemKey = "";
  function showProblems(ops) {
    const key = JSON.stringify(ops);
    if (key === problemKey) return;
    problemKey = key;
    problems.hidden = !ops.length;
    problems.replaceChildren(...ops.map(problemCard));
  }

  function problemCard(op) {
    const card = element("form", "sync-problem");
    const day = new Date(op.at * 1000).toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "numeric" });
    card.append(element("h2", "", `${nameOf(op)}, ${day}: nicht übernommen`), element("p", "", op.error));
    const fields = {};
    for (const key of ["subject", "number", ...TEXTS]) {
      if (typeof op.body[key] !== "string" || (!op.body[key] && key !== "number")) continue;
      const field = fields[key] = element(["note", "summary", "recall"].includes(key) ? "textarea" : "input", "");
      field.value = op.body[key];
      if (key === "number") field.inputMode = "numeric";
      field.setAttribute("aria-label", { subject: "Titel", number: "Zahl" }[key] || "Text");
      card.append(field);
    }
    const again = async (confirmed) => {
      const body = { ...op.body, ...Object.fromEntries(Object.entries(fields).map(([key, field]) => [key, field.value])), confirmed };
      await keep({ id: hex(8), at: op.at, path: op.path, body });
      await drop(op.id);
      card.remove();
    };
    const button = (text, className, action) => {
      const node = element("button", `btn ${className}`, text);
      node.type = "button";
      node.addEventListener("click", action);
      return node;
    };
    const actions = element("div", "sync-actions");
    if (op.confirm) actions.append(button(CONFIRM_TEXT[op.confirm] || "Ja, stimmt", "btn-primary", () => again([...(op.body.confirmed || []), op.confirm])));
    actions.append(button("Erneut senden", op.confirm ? "btn-quiet" : "btn-primary", () => again([])), button("Verwerfen", "btn-quiet", async () => {
      if (!confirm("Diesen Eintrag verwerfen? Der Text ist dann weg.")) return;
      await drop(op.id);
      card.remove();
    }));
    card.append(actions);
    card.addEventListener("submit", (event) => event.preventDefault());
    return card;
  }

  return pure;
})();
