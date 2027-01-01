const API = PLOCK.api;
const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");
const SVG_NS = "http://www.w3.org/2000/svg";
const WIDE = { width: 540, laneX0: 38, laneGap: 32, labelGap: 27, nodeR: 15 };
// Preserve comfortable hit targets while fitting more stations into short laptop windows.
function stationHeight() {
  return SINGLE_COLUMN.matches ? 68 : Math.max(54, Math.min(68, Math.round(window.innerHeight * 0.075)));
}
const STAGE_H = 40;
const LANE_COLORS = 5;
const SINGLE_COLUMN = window.matchMedia("(max-width: 819px)");

// The map is drawn at the width it gets, so its text keeps its real size on wide and narrow screens alike.
// Below 540 px the lanes move closer together.
let G = { ...WIDE, labelX: WIDE.laneX0 + WIDE.nodeR + WIDE.labelGap };
function updateGeometry(inPath) {
  const available = Math.floor($("track").clientWidth);
  const lanes = Math.max(1, inPath.lanes.length);
  if (!available || available >= WIDE.width) {
    G = { ...WIDE, width: available || WIDE.width,
          labelX: WIDE.laneX0 + (lanes - 1) * WIDE.laneGap + WIDE.nodeR + WIDE.labelGap };
    return;
  }
  const laneGap = 20;
  const laneX0 = 31;
  const nodeR = 13;
  G = { width: available, laneX0, laneGap, nodeR, labelX: laneX0 + (lanes - 1) * laneGap + nodeR + 21 };
}

// Shortens an SVG text node with … until it fits before the right edge.
function fitText(node, text) {
  node.textContent = text;
  const max = G.width - G.labelX - 12;
  if (node.getComputedTextLength() <= max) return;
  let low = 0;
  let high = text.length;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    node.textContent = `${text.slice(0, middle).trimEnd()}…`;
    if (node.getComputedTextLength() <= max) low = middle;
    else high = middle - 1;
  }
  node.textContent = `${text.slice(0, low).trimEnd()}…`;
}
const $ = (id) => document.getElementById(id);

let data = null;
let current = 0;      // index of the visible path
let selected = null;  // paper id
let editing = false;
let comparing = false; // review: recall written, old notes revealed
let drawIn = null;     // id of the line whose route draws itself in on the next redraw

function svg(tag, attrs = {}, parent = null) {
  const element = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  if (parent) parent.append(element);
  return element;
}

function paths() {
  return data.plan.paths;
}

function path() {
  return paths()[current];
}

// A lane may name its colour ("tint": "rose" → --t-rose); otherwise lanes take the palette in order.
function laneColor(lanePath, lane) {
  const index = lanePath.lanes.findIndex((entry) => entry.id === lane);
  const tint = lanePath.lanes[index]?.tint;
  if (tint && /^[a-z]+$/.test(tint)) return `var(--t-${tint})`;
  return `var(--lane-${Math.max(0, index) % LANE_COLORS})`;
}

function germanDate(iso) {
  const [year, month, day] = iso.split("-");
  return `${day}.${month}.${year}`;
}

function isDue(id) {
  return Boolean(data.review && data.review.due.includes(id));
}

function paperById(id) {
  for (const entry of paths()) {
    const paper = entry.papers.find((candidate) => candidate.id === id);
    if (paper) return paper;
  }
  return null;
}

function openPaper(id) {
  if (!path().papers.some((paper) => paper.id === id)) {
    const index = paths().findIndex((entry) => entry.papers.some((paper) => paper.id === id));
    if (index >= 0) goTo(index);
  }
  select(id);
  $("panel").scrollIntoView({ block: SINGLE_COLUMN.matches ? "start" : "nearest", behavior: REDUCED_MOTION.matches ? "auto" : "smooth" });
}

function renderReviewBox() {
  const due = data.review ? data.review.due : [];
  $("review-box").hidden = due.length === 0;
  $("review-list").replaceChildren(...due.map((id) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "secondary";
    button.textContent = paperById(id)?.short || id;
    button.addEventListener("click", () => openPaper(id));
    item.append(button);
    return item;
  }));
}

function nextUnread(inPath) {
  return inPath.papers.find((paper) => !data.progress[paper.id]);
}

function relationsOf(inPath, id) {
  const out = [];
  for (const paper of inPath.papers) {
    for (const relation of paper.related || []) {
      if (!paperById(relation.id)) continue;
      if (paper.id === id) out.push({ other: relation.id, why: relation.why });
      else if (relation.id === id) out.push({ other: paper.id, why: relation.why });
    }
  }
  return out;
}

// Rows in reading order, with a header row before each stage.
function layout(inPath, rowHeight) {
  const lanes = Object.fromEntries(inPath.lanes.map((lane, index) => [lane.id, G.laneX0 + index * G.laneGap]));
  const positions = {};
  const stages = [];
  let y = 8;
  let stage = null;
  inPath.papers.forEach((paper, index) => {
    if (paper.stage !== stage) {
      stage = paper.stage;
      stages.push({ stage, top: y });
      y += STAGE_H;
    }
    const drift = (100 - artwork.get(inPath.id).points[index].y) * .19;
    positions[paper.id] = { x: (lanes[paper.lane] ?? G.laneX0) + drift, y: y + rowHeight / 2, index };
    y += rowHeight;
  });
  return { lanes, positions, stages, height: y + 8 };
}

function drawGraph(inPath, graph) {
  updateGeometry(inPath);
  const rowHeight = stationHeight();
  const { lanes, positions, stages, height } = layout(inPath, rowHeight);
  graph.replaceChildren();
  graph.style.setProperty("--star", starColor(inPath));
  graph.setAttribute("viewBox", `0 0 ${G.width} ${height}`);
  svg("title", {}, graph).textContent = `Lesepfad „${inPath.title}“ mit Bezügen zwischen den Papern`;

  for (const entry of stages) {
    svg("rect", { class: "stage-band", x: 0, y: entry.top, width: G.width, height: STAGE_H - 6 }, graph);
  }
  for (const x of Object.values(lanes)) {
    svg("line", { class: "lane-guide", x1: x, x2: x, y1: stages[0].top + STAGE_H, y2: height - 8 }, graph);
  }

  const relationLayer = svg("g", {}, graph);
  for (const paper of inPath.papers) {
    for (const relation of paper.related || []) {
      const a = positions[paper.id];
      const b = positions[relation.id];
      if (!b) continue;
      const bend = Math.max(6, Math.min(a.x, b.x) - 22 - Math.abs(a.y - b.y) * 0.04);
      const active = selected === paper.id || selected === relation.id;
      svg("path", {
        class: `relation${active ? " active" : ""}`,
        d: `M ${a.x} ${a.y} C ${bend} ${a.y}, ${bend} ${b.y}, ${b.x} ${b.y}`,
      }, relationLayer);
    }
  }

  const papers = inPath.papers;
  graph.classList.toggle("draw", drawIn === inPath.id);
  for (let i = 1; i < papers.length; i++) {
    const a = positions[papers[i - 1].id];
    const b = positions[papers[i].id];
    // Rotate a slice of the same drawing between each pair of rows.
    const art = artwork.get(inPath.id);
    const start = art.points[i - 1], end = art.points[i];
    const left = a.x - (100 - start.y) * .19;
    const right = b.x - (100 - end.y) * .19;
    const scale = (b.y - a.y) / (end.x - start.x);
    const skew = (right - left) / (end.x - start.x);
    const slice = svg("svg", { x: 0, y: a.y, width: G.width, height: b.y - a.y,
      overflow: "hidden", "aria-hidden": "true" }, graph);
    slice.setAttribute("class", "route");
    slice.style.setProperty("--delay", (i - 1) * 55 + "ms");
    svg("use", { href: art.href,
      transform: `matrix(${skew} ${scale} -.19 0 ${left + 19 - start.x * skew} ${-start.x * scale})` }, slice);
  }

  const next = nextUnread(inPath);
  papers.forEach((paper, index) => {
    const { x, y } = positions[paper.id];
    const read = data.progress[paper.id];
    const color = laneColor(inPath, paper.lane);
    const row = svg("g", { class: `row${read ? " read" : ""}${selected === paper.id ? " selected" : ""}`, tabindex: 0, role: "button" }, graph);
    row.style.setProperty("--lane", color);
    row.setAttribute("aria-pressed", String(selected === paper.id));
    row.setAttribute("aria-label", `${index + 1}. ${paper.short}${read ? ", gelesen" : ""}`);
    svg("rect", { class: "row-hit", x: 0, y: y - rowHeight / 2 + 2, width: G.width, height: rowHeight - 4, rx: 12 }, row);
    if (next && next.id === paper.id) svg("circle", { class: "node-next", cx: x, cy: y, r: G.nodeR + 6 }, row);
    const ring = svg("circle", { class: "node-ring", cx: x, cy: y, r: G.nodeR }, row);

    if (read) {
      ring.style.fill = color;
      svg("path", { class: "node-check", d: `M ${x - 5} ${y} l 3.5 3.5 l 6.5 -7` }, row);
    } else {
      svg("text", { class: "row-num", x, y, "text-anchor": "middle", dy: "0.35em" }, row).textContent = index + 1;
    }
    const title = svg("text", { class: "row-title", x: G.labelX, y: y - 3 }, row);
    fitText(title, paper.short);
    const sub = svg("text", { class: "row-sub", x: G.labelX, y: y + 14 }, row);
    const due = read && isDue(paper.id);
    if (due) sub.classList.add("due");
    fitText(sub, due ? `↻ heute wiederholen · ${paper.source}`
      : read ? `✓ gelesen am ${germanDate(read.read_on)} · ${paper.source}` : paper.source);
    const tip = svg("title", {}, row);
    // No peeking at the notes while a review is due.
    tip.textContent = read && !due ? `${paper.short}\n\n${read.summary}` : `${paper.short}: ${paper.why}`;
    connectStation(row, index);
    row.addEventListener("click", () => pick(paper.id));
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        pick(paper.id);
      }
    });
  });

  // Labels last, so relation curves pass behind them.
  for (const entry of stages) {
    const label = svg("text", { class: "stage-label", x: 16, y: entry.top + 22 }, graph);
    label.textContent = inPath.stages[String(entry.stage)] || `Stufe ${entry.stage}`;
  }
}

// Each subject has a small version of its header route, including actual reading progress.
function drawPreview(tile, entry) {
  const box = tile.querySelector(".stops");
  const art = artwork.get(entry.id);
  tile.style.setProperty("--star", starColor(entry));
  const preview = svg("svg", { viewBox: "0 0 800 200", preserveAspectRatio: "none", "aria-hidden": "true" }, box);
  svg("use", { href: art.href }, preview);
  for (const { x, y } of art.points) {
    const dot = document.createElement("i");
    dot.style.left = x / 8 + "%";
    dot.style.top = y / 2 + "%";
    box.append(dot);
  }
}

function renderLines() {
  const board = $("lines");
  if (board.children.length !== paths().length) {
    $("topic").replaceChildren(...paths().map((entry, index) => new Option(entry.title, index)));
    board.replaceChildren(...paths().map((entry, index) => {
      const tile = document.createElement("button");
      tile.type = "button";
      tile.className = "line-tile";
      tile.style.setProperty("--lane", laneColor(entry, entry.lanes[0]?.id));
      tile.innerHTML = '<span class="tile-head"><span class="tile-name"></span><span class="tile-count"></span></span><span class="stops"></span>';
      tile.querySelector(".tile-name").textContent = entry.title;
      drawPreview(tile, entry);
      tile.addEventListener("click", () => goTo(index));
      return tile;
    }));
  }
  paths().forEach((entry, index) => {
    const tile = board.children[index];
    const read = entry.papers.filter((paper) => data.progress[paper.id]).length;
    tile.setAttribute("aria-pressed", String(index === current));
    tile.setAttribute("aria-label", `${entry.title}: ${read} von ${entry.papers.length} gelesen`);
    tile.classList.toggle("complete", read === entry.papers.length);
    tile.querySelector(".tile-count").textContent = `${read}/${entry.papers.length}`;
    tile.querySelectorAll(".stops i").forEach((dot, i) => {
      dot.classList.toggle("read", Boolean(data.progress[entry.papers[i].id]));
    });
  });
  const active = board.children[current];
  if (board.scrollWidth > board.clientWidth) {
    board.scrollLeft += active.getBoundingClientRect().left - board.getBoundingClientRect().left
      - (board.clientWidth - active.clientWidth) / 2;
  }
  $("topic").value = String(current);
}

$("back-path").addEventListener("click", () => {
  $("path").scrollIntoView({ block: "start" });
  $("topic").focus({ preventScroll: true });
});

$("topic").addEventListener("change", () => goTo(Number($("topic").value)));

function buildTrack() {
  $("track").replaceChildren(...paths().map((entry) => {
    const slide = document.createElement("div");
    slide.className = "slide";
    const graph = svg("svg", { class: "graph", role: "img" });
    graph.dataset.path = entry.id;
    slide.append(graph);
    return slide;
  }));
}

function drawAll() {
  const graphs = $("track").querySelectorAll("svg.graph");
  paths().forEach((entry, index) => {
    graphs[index].parentElement.inert = index !== current;
    drawGraph(entry, graphs[index]);
  });
  $("track").style.height = graphs[current].getBoundingClientRect().height + "px";
  drawIn = null; // The line draws itself once when opened, not on every redraw.
}

function updateCount(input, countId, minimum) {
  const length = input.value.trim().replace(/\s+/g, " ").length;
  const count = $(countId);
  count.hidden = !minimum && !length;
  count.textContent = length >= minimum ? `${length} Zeichen ✓` : `Noch ${minimum - length} Zeichen`;
  count.style.setProperty("--progress", (minimum ? Math.min(length / minimum, 1) : 1) * 100 + "%");
  count.classList.toggle("ok", length >= minimum);
}

// A small orbital drawing for each paper. The track sets the colour and the
// station changes the inclination and spacing of the ellipses.
function drawOrbit(index) {
  const orbit = $("orbit");
  const key = current + "/" + index;
  if (orbit.dataset.station === key) return;
  orbit.dataset.station = key;
  orbit.replaceChildren();
  const group = svg("g", {}, orbit);
  for (let i = 0; i < 38; i++) {
    const t = i / 37;
    const angle = t * Math.PI * (1 + index * 0.44);
    svg("ellipse", {
      cx: 0, cy: 0,
      rx: 39, ry: 10 + 12 * Math.cos(angle) ** 2,
      transform: `translate(${(t - 0.5) * 64} ${Math.sin(angle) * 7}) rotate(${(t - 0.5) * (92 + current * 9) + Math.sin(angle) * 26})`,
      opacity: 0.35 + t * 0.55,
    }, group);
  }
}

// Hovering or focusing either view locates the same paper in the other one.
function connectStation(node, index) {
  const locate = (active) => {
    if (!active && node.matches(":hover, :focus-visible")) return;
    const star = $("stars").children[index];
    const row = $("track").children[current]?.querySelectorAll(".row")[index];
    for (const target of [star, row]) target?.classList.toggle("located", active);
    if (star) $("sky-caption").textContent = path().title + "  /  " +
      (active ? star.title : path().papers.find((paper) => paper.id === selected)?.short || "");
  };
  node.addEventListener("pointerenter", (event) => { if (event.pointerType === "mouse") locate(true); });
  node.addEventListener("pointerleave", () => locate(false));
  node.addEventListener("focus", () => locate(true));
  node.addEventListener("blur", () => locate(false));
}

function setWriting(active) {
  $("panel").classList.toggle("writing", active);
  $("paper-context").hidden = active;
  $("write-mode").setAttribute("aria-pressed", String(active));
  $("write-mode").querySelector("span").textContent = active ? "Übersicht" : "Schreibmodus";
  $("panel").scrollTop = 0;
}

$("write-mode").addEventListener("click", () => {
  const active = !$("panel").classList.contains("writing");
  setWriting(active);
  if (active) {
    const field = $("p-form").hidden ? $("r-recall") : $("p-summary-input");
    field.focus({ preventScroll: true });
    $("panel").scrollIntoView({ block: "start", behavior: REDUCED_MOTION.matches ? "auto" : "smooth" });
  }
});

function renderPanel() {
  const inPath = path();
  const paper = inPath.papers.find((entry) => entry.id === selected);
  if (!paper) return;
  const index = inPath.papers.indexOf(paper);
  const lane = inPath.lanes.find((entry) => entry.id === paper.lane);
  const read = data.progress[paper.id];
  const elsewhere = paths().filter((entry) => entry !== inPath && entry.papers.some((other) => other.id === paper.id));
  $("panel").hidden = false;
  $("panel").style.setProperty("--lane", laneColor(inPath, paper.lane));
  drawOrbit(index);
  $("p-no").textContent = index + 1;
  $("p-meta").textContent = `${lane ? lane.title : paper.lane} · Station ${index + 1} von ${inPath.papers.length}`;
  $("p-title").textContent = paper.title;
  $("p-source").textContent = paper.source;
  $("p-link").href = paper.url;
  $("p-why").textContent = paper.why;
  $("p-elsewhere").hidden = elsewhere.length === 0;
  $("p-elsewhere").textContent = `Auch im Pfad: ${elsewhere.map((entry) => entry.title).join(", ")}`;

  const related = relationsOf(inPath, paper.id);
  $("p-related-box").hidden = related.length === 0;
  $("p-related").replaceChildren(...related.map(({ other, why }) => {
    const target = inPath.papers.find((entry) => entry.id === other);
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = target ? `${inPath.papers.indexOf(target) + 1}. ${target.short}` : paperById(other).short;
    button.addEventListener("click", () => openPaper(other));
    const reason = document.createElement("span");
    reason.textContent = `: ${why}`;
    item.append(button, reason);
    return item;
  }));

  const due = Boolean(read) && isDue(paper.id);
  $("p-notes").hidden = !read || editing || due;
  if (read) {
    $("p-read-on").textContent = `Gelesen am ${germanDate(read.read_on)}`;
    $("p-summary").textContent = read.summary;
    $("p-check").textContent = read.disputed ? `Trotz Einwand eingetragen: ${read.disputed}`
      : "Noch nicht geprüft, Claude war nicht erreichbar. Zum Nachholen Notizen bearbeiten und speichern.";
    $("p-check").hidden = !read.disputed && !read.unchecked;
    $("p-takeaway").textContent = read.takeaway;
    $("p-takeaway-head").hidden = !read.takeaway;
    $("p-takeaway").hidden = !read.takeaway;
    const reviews = (read.reviews || []).map((review) => `${germanDate(review.on)}: ${review.rating}`);
    const last = (read.reviews || []).at(-1);
    $("p-feedback-box").hidden = !last?.feedback;
    $("p-feedback-head").textContent = last ? `Wiederholung: ${last.rating}` : "";
    $("p-feedback").textContent = last?.feedback || "";
    const next = data.review && data.review.next[paper.id];
    const parts = [];
    if (reviews.length) parts.push(`Wiederholt: ${reviews.join(" · ")}`);
    if (data.review) parts.push(next ? `Nächste Wiederholung am ${germanDate(next)}` : "Alle Wiederholungen geschafft");
    $("p-reviews").textContent = parts.join(" — ");
    $("p-reviews").hidden = parts.length === 0;
  }
  $("r-form").hidden = !due;
  $("r-result").hidden = !comparing;
  $("r-compare").hidden = comparing;
  if (due && comparing) {
    $("r-old-summary").textContent = read.summary;
    $("r-old-takeaway").textContent = read.takeaway ? `Mitgenommen: ${read.takeaway}` : "";
  }
  $("r-error").hidden = true;
  $("p-form").hidden = due || (Boolean(read) && !editing);
  $("write-mode").hidden = $("p-form").hidden && ($("r-form").hidden || comparing);
  if ($("write-mode").hidden && $("panel").classList.contains("writing")) setWriting(false);
  $("p-cancel").hidden = !read;
  $("p-error").hidden = true;
  $("p-dispute").hidden = true;
  renderSaving();
}

// Claude reads the core statement for a few seconds. Only the paper being saved is held; others stay editable.
let saving = null;
function renderSaving() {
  const busy = saving !== null && saving === selected;
  const label = data.progress[selected] ? "Notizen speichern" : "Als gelesen abhaken";
  $("p-submit").textContent = busy ? (data.checks_summary ? "Claude prüft …" : "Speichert …") : label;
  $("p-submit").disabled = saving !== null;
  $("p-dispute").disabled = $("p-cancel").disabled = busy;
  $("p-summary-input").readOnly = $("p-takeaway-input").readOnly = busy;
  $("r-compare").textContent = !data.checks_summary ? "Mit meiner Notiz vergleichen" : busy ? "Claude prüft …" : "Von Claude prüfen lassen";
  $("r-compare").disabled = saving !== null;
  $("r-recall").readOnly = comparing || busy;
}

// Keep the unsaved text for each paper until the tab is reloaded.
const drafts = new Map();
function select(id) {
  if (selected !== id) {
    if (selected && (!$("p-form").hidden || !$("r-form").hidden)) {
      drafts.set(selected, {
        summary: $("p-summary-input").value, takeaway: $("p-takeaway-input").value,
        recall: $("r-recall").value, editing,
      });
    }
    setWriting(false);
    const draft = drafts.get(id);
    editing = Boolean(draft?.editing);
    const read = data.progress[id];
    $("p-summary-input").value = draft?.summary ?? read?.summary ?? "";
    $("p-takeaway-input").value = draft?.takeaway ?? read?.takeaway ?? "";
    comparing = false;
    $("r-recall").value = draft?.recall ?? "";
  }
  selected = id;
  updateSky();
  updateCount($("p-summary-input"), "p-summary-count", data.min_summary_chars);
  updateCount($("p-takeaway-input"), "p-takeaway-count", data.min_takeaway_chars);
  if (data.review) updateCount($("r-recall"), "r-count", data.review.min_recall_chars);
  drawAll();
  renderPanel();
}

// A choice made by the user. In the single-column layout the panel sits below
// the whole graph, so bring it into view or the tap seems to do nothing.
function pick(id) {
  select(id);
  if (SINGLE_COLUMN.matches) $("panel").scrollIntoView({ block: "start", behavior: REDUCED_MOTION.matches ? "auto" : "smooth" });
}

function starColor(entry) {
  const palette = { blue: "#77b6ff", amber: "#ffad54", violet: "#cd86ff", green: "#99e580",
    rose: "#ff659d", indigo: "#908cff", sand: "#ebbd90" };
  return palette[entry.lanes[0]?.tint] || "#ccaaff";
}

function stationX(index, count) {
  return count === 1 ? 400 : 100 + 630 * index / (count - 1);
}

// Each paper contributes a small piece of the ribbon. These are illustrations,
// not measured data. u runs across a paper, t selects a thread from -1 to 1.
const turn = 2 * Math.PI;
const pulse = (x, width) => Math.exp(-((x / width) ** 2));
const wave = (x) => Math.sin(turn * x);
const fork = (x) => Math.tanh(7 * x);
const paperThreads = {
  __proto__: null,
  // Fundamentals: optimisation, a skip connection, splits and calibration.
  adam: (u, t) => (1 - .8 * u) * wave(2 * u + .32 * t),
  resnet: (u, t) => (t < 0 ? .8 : -.65) * Math.sin(Math.PI * u) + .25 * t,
  xgboost: (u, t) => fork(t) * u + .26 * wave(2 * t) * u,
  calib: (u, t) => 1 - 2 * u + t * Math.sin(Math.PI * u),
  transformer: (u, t) => wave(u + t * .46) * Math.cos(Math.PI * t),
  tabular: (u, t) => .45 * fork(t + .3) + .45 * fork(t - .3) + .22 * fork(u - .5),
  // Language models: context, scaling, reasoning, alignment and quantisation.
  bert: (u, t) => wave(u * .5) * t + .45 * wave(u),
  gpt3: (u, t) => u * wave(u * .75 + .5 * t),
  scaling: (u, t) => 1.6 * Math.exp(-u * (3 + 2 * t)) - .7,
  chinchilla: (u, t) => (2 * u - 1) * t,
  cot: (u, t) => wave(1.5 * u + .25 * t) * .8,
  instructgpt: (u, t) => t * (1 - u) + .45 * wave(u * .8),
  flash: (u, t) => wave(2 * u + .25 * t) * pulse(u - .5, .29),
  gptq: (u, t) => Math.round(3 * wave(.8 * u + t * .14)) / 3,
  // Game trees: split, prune and recombine strategy branches.
  cfr: (u, t) => (1 - u) * wave(u + t * .5),
  cepheus: (u, t) => fork(t) * (1 - u),
  dcfr: (u, t) => wave(2 * u + .4 * t) * Math.exp(-2 * u),
  deepstack: (u, t) => fork(t) * u + .2 * wave(t * 3),
  libratus: (u, t) => fork(t) * Math.sin(Math.PI * u),
  pluribus: (u, t) => (Math.floor(t * 2.99) + .5) * .38 * wave(u * .5),
  deepcfr: (u, t) => wave(u * .65 + .45 * t),
  rebel: (u, t) => fork(t) * Math.cos(Math.PI * u),
  // Markets: price movement, odds, scoring and a noisy fit.
  fama: (u, t) => .5 * wave(2 * u) + .35 * wave(3 * u + t * .3),
  parimutuel: (u, t) => (1 - u) * t,
  predmarkets: (u, t) => fork(u - .5 + .21 * t),
  longshot: (u, t) => .6 - 1.6 * u ** (4 + 2 * t),
  scoring: (u, t) => (2 * u - 1 - .25 * t) ** 2 - .5,
  goat: (u, t) => wave(u + t * .25) * .75,
  overfit: (u, t) => wave(3 * u + .33 * t) * wave(u * .75),
  // Sampling: steps, trajectories, turning points and diffusion.
  metropolis: (u, t) => .3 * Math.round(3 * wave(u + t * .15)),
  hmcintro: (u, t) => Math.cos(Math.PI * u + t),
  hmc: (u, t) => wave(u + .4 * t),
  nuts: (u, t) => Math.cos(turn * (u - .15 * t)),
  vae: (u, t) => .5 - 1.5 * pulse(u - .5 - .14 * t, .2),
  ddpm: (u, t) => u * wave(2 * u + t),
  sde: (u, t) => .6 * wave(u + t) + .35 * wave(3 * u + .5 * t),
  // Learning: saturation, recall peaks and spacing.
  habits: (u, t) => .9 - 1.8 * (1 - Math.exp(-u * (3 + 2 * t))),
  testing: (u, t) => .7 - 1.6 * pulse(u - .4, .18 + .09 * t),
  spacing: (u, t) => .7 - 1.5 * (pulse(u - .17, .1) + pulse(u - .68, .17 + .06 * t)),
  techniques: (u, t) => wave(u + .33 * t),
  hlr: (u, t) => .8 - 1.7 * Math.exp(-u * (2 + 1.6 * t)),
  fsrs: (u, t) => .7 - 1.4 * Math.exp(-u * (1.2 + t)),
  // EEG: channel rhythms, layered filters and a speech envelope.
  eegnet: (u, t) => wave(4 * u + t * .32) * pulse(u - .5, .32),
  deepconv: (u, t) => .55 * wave(2 * u + .2 * t) + .45 * wave(5 * u + .4 * t),
  speech: (u, t) => wave(7 * u + t * .4) * (.55 + .45 * wave(2 * u)),
};

// Smoothly blend neighbouring papers, with a different underlying weave per topic.
function waveHeight(x, t, index) {
  const entry = paths()[index];
  const count = entry.papers.length;
  const position = count === 1 ? x / 800 - .5 : (x - 100) / 630 * (count - 1);
  const nearest = Math.max(0, Math.min(count - 1, Math.round(position)));
  const u = Math.max(0, Math.min(1, position - nearest + .5));
  const motif = paperThreads[entry.papers[nearest]?.id];
  const detail = motif ? motif(u, t) * Math.sin(Math.PI * u) ** 2 : 0;
  const s = x / 800;
  return 7 + .88 * topicHeight(entry.id, s, t, detail);
}

function topicHeight(id, s, t, detail) {
  switch (id) {
    case "llm": return 95 + 43 * wave(1.36 * s + t * .32) + 32 * t * wave(2 * s) + 19 * detail;
    case "poker": return 94 + 27 * wave(1.6 * s) + 39 * fork(t) * wave(s) + 13 * t + 21 * detail;
    case "markt": return 125 - 65 * s + 22 * wave(2.6 * s) + t * (13 + 36 * s) + 23 * detail;
    case "sampling": return 139 - 94 * pulse(s - .32 - .09 * t, .15)
      - 86 * pulse(s - .73 + .09 * t, .12) + 26 * t + 21 * detail;
    case "lernen": return 100 + 31 * wave(1.7 * s + .18 * t) + 26 * t + 32 * detail;
    case "eeg": return 97 + 18 * wave(3 * s + .3 * t) + 33 * t + 44 * detail;
    default: return 93 + (64 - 28 * s) * wave(1.8 * s + .4 * t) + 14 * t + 23 * detail;
  }
}
// Build each topic once in 800 × 200 coordinates. The header, thumbnail and
// vertical reading order reference the same SVG, including the same stations.
const artwork = new Map();

function buildArtwork() {
  const library = svg("svg", { width: 0, height: 0, "aria-hidden": true }, document.body);
  library.style.position = "absolute";
  const defs = svg("defs", {}, library);
  paths().forEach((entry, index) => {
    const id = "subject-" + index;
    const accent = starColor(entry);
    const gradient = svg("linearGradient", { id: id + "-ink", gradientUnits: "userSpaceOnUse", x1: 0, x2: 800 }, defs);
    const colors = {
      ml: ["#5870ff", "#59e1fa", accent, "#b0a1ff"],
      llm: ["#686aff", accent, "#ff95d9", "#9478ff"],
      poker: ["#ab54ff", accent, "#ff936b", "#ff448b"],
      markt: ["#ff8871", accent, "#ffdc8a", "#ff9263"],
      sampling: ["#4edfe5", accent, "#c482ff", "#669bff"],
      lernen: ["#42ccac", accent, "#e0f790", "#52dda6"],
      eeg: ["#ff986a", accent, "#ffdfb4", "#bc8eff"],
    }[entry.id] || ["#786aff", "#997aff", accent, "#ffbd86"];
    colors.forEach((color, i) => svg("stop", { offset: i / 3, "stop-color": color }, gradient));
    const ink = "url(#" + gradient.id + ")";
    const group = svg("g", { id, fill: "none", stroke: ink, "stroke-linecap": "round" }, defs);
    const points = entry.papers.map((paper, i) => {
      const x = stationX(i, entry.papers.length);
      return { x, y: waveHeight(x, 0, index), paper };
    });
    artwork.set(entry.id, { href: "#" + id, points });
    const line = (d, opacity, width = 1) => svg("path", { d, opacity, "stroke-width": width }, group);
    const dot = (x, y, r) => svg("circle", { cx: x, cy: y, r, fill: accent, stroke: "none" }, group);
    const curve = (fn, step = 3) => {
      let d = "";
      for (let x = 0; x <= 800; x += step) d += (x ? "L" : "M") + x + " " + fn(x).toFixed(1);
      return d;
    };
    if (entry.id === "ml") {
      // Layered neural network, with the papers embedded in the layers.
      let previous = [];
      points.forEach(({ x, y }, i) => {
        const size = 3 + 2 * Math.min(i, points.length - i - 1, 2);
        const layer = [y];
        for (let j = 0; j < size; j++) {
          const v = 24 + j * 144 / (size - 1);
          if (Math.abs(v - y) > 24) layer.push(v);
        }
        for (const v of layer) {
          for (const p of previous) line(`M${p.x} ${p.y}L${x} ${v}`, .32, 1.25);
          dot(x, v, 3.5);
        }
        previous = layer.map(v => ({ x, y: v }));
      });
    } else if (entry.id === "llm") {
      // Causal attention: each token can look back at earlier tokens.
      for (let i = 1; i < points.length; i++) {
        const b = points[i];
        for (const a of points.slice(0, i)) {
          const mid = (a.x + b.x) / 2;
          for (let k = -2; k <= 2; k++) {
            const h = (i % 2 ? 10 : 175) + k * 5;
            line(`M${a.x} ${a.y} C${mid} ${h} ${mid} ${h} ${b.x} ${b.y}`, .29, 1.15);
          }
        }
      }
    } else if (entry.id === "poker") {
      // Decision tree. Small leaves are choices, not additional papers.
      for (let i = 1; i < points.length; i++) {
        const a = points[i - 1], b = points[i], mid = (a.x + b.x) / 2;
        const split = (x, y, end, v) => {
          const m = (x + end) / 2;
          line(`M${x} ${y}C${m} ${y} ${m} ${v} ${end} ${v}`, .83, 2.2);
        };
        const y = a.y < 95 ? 140 : 46;
        split(a.x, a.y, mid, y);
        dot(mid, y, 3);
        for (const dy of [-20, 0, 20]) {
          split(mid, y, b.x, y + dy);
          dot(b.x, y + dy, 3);
        }
      }
    } else if (entry.id === "markt") {
      // Illustrative candlesticks, not live prices.
      for (let x = 10; x < 800; x += 13) {
        const y = waveHeight(x, 0, index);
        const height = 8 + 22 * Math.abs(Math.sin(x * .13));
        line(`M${x} ${y - height}v${2 * height}`, .8, 1.3);
        svg("rect", { x: x - 4, y: y - height / 2, width: 8, height, rx: 1.5,
          fill: Math.sin(x) > 0 ? ink : "#151529", "stroke-width": 1.5 }, group);
      }
    } else if (entry.id === "lernen") {
      // Recall rises at each review, then decays until the next one.
      points.forEach((p, i) => {
        const end = points[i + 1]?.x ?? 800;
        for (let k = 0; k < 18; k++) {
          const y = p.y + (172 - p.y) * (.44 + .03 * k);
          line(`M${p.x} ${p.y} Q${p.x + 14} ${y} ${end} ${y} L${end} ${points[i + 1]?.y ?? y}`, .45);
        }
      });
    } else {
      // Distributions, EEG traces and a woven fallback for new subjects.
      const count = entry.id === "eeg" ? 9 : 30;
      for (let n = -count; n <= count; n++) {
        const t = n / count;
        line(curve(x => waveHeight(x, t, index), 2), .75 - Math.abs(t) * .52, 1);
      }
    }
    const route = points.map(({ x, y }, i) => {
      if (!i) return `M${x} ${y}`;
      const a = points[i - 1], m = (a.x + x) / 2;
      return `C${m} ${a.y} ${m} ${y} ${x} ${y}`;
    }).join(" ");
    line(["ml", "llm", "poker"].includes(entry.id) ? route : curve(x => waveHeight(x, 0, index), 2), .92, 2);
    // Explicit references are distinct from the recommended reading order.
    const byId = new Map(points.map(point => [point.paper.id, point]));
    for (const a of points) {
      for (const relation of a.paper.related || []) {
        const b = byId.get(relation.id);
        if (!b) continue;
        const edge = line(`M${a.x} ${a.y} Q${(a.x + b.x) / 2} 0 ${b.x} ${b.y}`, 1, 2);
        edge.setAttribute("stroke-dasharray", "5 4");
        edge.setAttribute("stroke", "#fff");
      }
    }
  });
}

function drawSky() {
  const ribbon = $("ribbon");
  const stars = $("stars");
  ribbon.replaceChildren();
  stars.replaceChildren();
  const art = artwork.get(path().id);
  document.documentElement.style.setProperty("--star", starColor(path()));
  svg("use", { href: art.href }, ribbon);
  art.points.forEach(({ paper, x, y }, i) => {
    const stop = document.createElement("button");
    stop.type = "button";
    stop.style.left = x / 8 + "%";
    stop.style.top = y / 2 + "%";
    stop.className = data.progress[paper.id] ? "read" : "";
    stop.textContent = i + 1;
    stop.title = paper.short;
    stop.setAttribute("aria-label", (i + 1) + ". " + paper.short + (data.progress[paper.id] ? ", gelesen" : ""));
    connectStation(stop, i);
    stop.addEventListener("click", () => pick(paper.id));
    stars.append(stop);
  });
  updateSky();
}

function updateSky() {
  const index = path().papers.findIndex((paper) => paper.id === selected);
  Array.from($("stars").children).forEach((star, i) => {
    star.setAttribute("aria-pressed", String(i === index));
    star.classList.remove("located");
  });
  document.querySelectorAll(".line-tile .stops i.active").forEach((dot) => dot.classList.remove("active"));
  $("lines").children[current]?.querySelectorAll(".stops i")[index]?.classList.add("active");
  $("sky-caption").textContent = index < 0 ? path().title : path().title + "  /  " + path().papers[index].short;
}

// A paper may belong to several subjects. Draw its leaf only once, connecting
// every parent subject to it. Only explicit references join two paper leaves.
const network = $("reading-network");
$("show-network").addEventListener("click", () => {
  const subjects = paths().filter(entry => entry.papers.some(p => data.progress[p.id]));
  const leaves = new Map();
  for (const entry of subjects) {
    for (const paper of entry.papers) {
      if (!data.progress[paper.id] || leaves.has(paper.id)) continue;
      leaves.set(paper.id, { paper, entry, y: 30 + leaves.size * 56 });
    }
  }
  $("network-count").textContent = leaves.size + " Paper gelesen";
  const tree = $("network-tree");
  tree.replaceChildren();
  const height = Math.max(leaves.size, subjects.length) * 56 + 4;
  tree.style.height = height + "px";
  const edges = svg("svg", { viewBox: "0 0 300 " + height, preserveAspectRatio: "none", "aria-hidden": true }, tree);
  const links = new Set();
  subjects.forEach((entry, i) => {
    const color = starColor(entry);
    const y = (i + .5) * height / subjects.length;
    const label = document.createElement("strong");
    label.style.top = y + "px";
    label.style.color = color;
    label.textContent = entry.title;
    tree.append(label);
    for (const paper of entry.papers) {
      const leaf = leaves.get(paper.id);
      if (!leaf) continue;
      for (let k = -4; k <= 4; k++) {
        svg("path", { d: `M0 ${y} C145 ${y + 6 * k} 155 ${leaf.y - 6 * k} 300 ${leaf.y}`,
          stroke: color, opacity: k ? .32 : .95 }, edges);
      }
      for (const { id } of paper.related || []) {
        const target = leaves.get(id);
        const key = [paper.id, id].sort().join("/");
        if (!target || links.has(key)) continue;
        links.add(key);
        svg("path", { d: `M300 ${leaf.y} C170 ${leaf.y} 170 ${target.y} 300 ${target.y}`,
          stroke: "#fff", "stroke-dasharray": "4 4", "stroke-width": 2 }, edges);
      }
    }
  });
  $("network-key").hidden = !links.size;
  for (const { paper, entry, y } of leaves.values()) {
    const button = document.createElement("button");
    button.type = "button";
    button.style.top = y + "px";
    button.style.setProperty("--leaf", starColor(entry));
    button.textContent = paper.short;
    button.title = paper.title;
    button.onclick = () => {
      network.close();
      openPaper(paper.id);
    };
    tree.append(button);
  }
  network.showModal();
  network.scrollTop = 0;
});
$("close-network").onclick = () => network.close();

function renderSummary() {
  const inPath = path();
  const total = inPath.papers.length;
  const done = inPath.papers.filter((paper) => data.progress[paper.id]).length;
  const today = Object.values(data.progress).some((entry) => entry.read_on === data.today);
  const all = new Set(paths().flatMap((entry) => entry.papers.map((paper) => paper.id)));
  const readAll = [...all].filter((id) => data.progress[id]).length;
  $("show-network").hidden = !readAll;
  $("show-network").textContent = `${readAll} von ${all.size} Papern gelesen ↗`;
  $("summary").textContent = `${readAll ? " · " : "0 von " + all.size + " Papern gelesen · "}${done} von ${total} auf dieser Linie${today ? " · heute eins abgehakt" : ""}`;
  $("path-title").textContent = inPath.title;
  $("path-source").textContent = inPath.source ? `Quelle: ${inPath.source}` : "";
  $("prev").disabled = current === 0;
  $("next").disabled = current === paths().length - 1;
  document.documentElement.style.setProperty("--lane", laneColor(inPath, inPath.lanes[0]?.id));
  renderLines();
  drawSky();
}

// Called whenever the visible line changes, by swipe, arrow, tile or key.
function showPath(index) {
  if (index === current && selected) return;
  current = index;
  try { history.replaceState(null, "", `#${path().id}`); } catch { /* ignore */ }
  drawIn = path().id;
  renderSummary();
  if (!path().papers.some((paper) => paper.id === selected)) {
    select((nextUnread(path()) || path().papers[0]).id);
  } else {
    drawAll();
    renderPanel();
  }
}

function goTo(index, smooth = true) {
  const clamped = Math.max(0, Math.min(paths().length - 1, index));
  const track = $("track");
  track.scrollTo({ left: clamped * track.clientWidth, behavior: smooth && !REDUCED_MOTION.matches ? "smooth" : "auto" });
  showPath(clamped);
}

let scrollTimer = null;
function onScroll() {
  clearTimeout(scrollTimer);
  scrollTimer = setTimeout(() => {
    const track = $("track");
    const index = Math.round(track.scrollLeft / Math.max(1, track.clientWidth));
    if (index !== current) showPath(index);
  }, 90);
}

async function load() {
  try {
    const response = await fetch(`${API}/papers/data`, { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error);
    data = payload;
  } catch (error) {
    $("summary").textContent = "";
    $("load-error").textContent = `Lesepfad nicht erreichbar: ${error.message}`;
    $("load-error").hidden = false;
    return;
  }
  if (!data.min_takeaway_chars) $("p-takeaway-label").textContent += " (optional)";
  buildArtwork();
  buildTrack();
  renderReviewBox();
  const wanted = decodeURIComponent(location.hash.slice(1)) || data.plan.default;
  const start = Math.max(0, paths().findIndex((entry) => entry.id === wanted));
  current = -1;
  goTo(start, false);
}

$("track").addEventListener("scroll", onScroll, { passive: true });
$("prev").addEventListener("click", () => goTo(current - 1));
$("next").addEventListener("click", () => goTo(current + 1));
document.addEventListener("keydown", (event) => {
  if (network.open || !data || (event.target instanceof Element && event.target.closest("textarea, input, button, select"))) return;
  if (event.key === "ArrowLeft") goTo(current - 1);
  if (event.key === "ArrowRight") goTo(current + 1);
});
let resizeTimer = null;
let drawnWidth = 0;
let drawnHeight = stationHeight();
window.addEventListener("resize", () => {
  if (!data) return;
  $("track").scrollLeft = current * $("track").clientWidth;
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    const width = $("track").clientWidth;
    if (width === drawnWidth && drawnHeight === stationHeight()) return;
    drawnHeight = stationHeight();
    drawnWidth = width;
    drawAll();
  }, 120);
});

$("p-summary-input").addEventListener("input", (event) => {
  updateCount(event.target, "p-summary-count", data.min_summary_chars);
  $("p-dispute").hidden = true; // Insisting holds only for the text Claude refused.
});
$("p-takeaway-input").addEventListener("input", (event) => updateCount(event.target, "p-takeaway-count", data.min_takeaway_chars));
$("p-edit").addEventListener("click", () => {
  editing = true;
  renderPanel();
  $("p-summary-input").focus();
});
$("p-unread").addEventListener("click", async () => {
  const paper = paperById(selected);
  if (!confirm(`Haken bei „${paper?.short || selected}“ entfernen? Deine Notizen dazu gehen verloren.`)) return;
  try {
    const response = await fetch(`${API}/papers/${selected}/unread`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error);
    data = payload;
    $("p-summary-input").value = "";
    $("p-takeaway-input").value = "";
    renderSummary();
    renderReviewBox();
    drawAll();
    renderPanel();
  } catch (error) {
    alert(error.message);
  }
});
$("p-cancel").addEventListener("click", () => {
  drafts.delete(selected);
  editing = false;

  $("p-summary-input").value = data.progress[selected].summary;
  $("p-takeaway-input").value = data.progress[selected].takeaway || "";
  updateCount($("p-summary-input"), "p-summary-count", data.min_summary_chars);
  updateCount($("p-takeaway-input"), "p-takeaway-count", data.min_takeaway_chars);
  renderPanel();
});
async function saveNotes(confirmed) {
  if (saving !== null) return;
  $("p-error").hidden = true;
  $("p-dispute").hidden = true;
  const id = selected;
  saving = id;
  renderSaving();
  try {
    const response = await fetch(`${API}/papers/${selected}/read`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ summary: $("p-summary-input").value, takeaway: $("p-takeaway-input").value, confirmed }),
    });
    const payload = await response.json();
    if (!response.ok) throw Object.assign(new Error(payload.error), { confirm: payload.confirm });
    data = payload;
    drafts.delete(id);
    if (selected === id) editing = false;
    renderSummary();
    renderReviewBox();
    drawAll();
    renderPanel();
  } catch (error) {
    if (selected !== id) return;
    $("p-error").textContent = error.message;
    $("p-error").hidden = false;
    $("p-dispute").hidden = error.confirm !== "dispute";
  } finally {
    saving = null;
    renderSaving();
  }
}
$("p-form").addEventListener("submit", (event) => {
  event.preventDefault();
  saveNotes([]);
});
$("p-dispute").addEventListener("click", () => saveNotes(["dispute"]));

$("r-recall").addEventListener("input", (event) => updateCount(event.target, "r-count", data.review.min_recall_chars));
$("r-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const length = $("r-recall").value.trim().replace(/\s+/g, " ").length;
  if (length < data.review.min_recall_chars) {
    $("r-error").textContent = `Schreib erst mindestens ${data.review.min_recall_chars} Zeichen aus dem Kopf.`;
    $("r-error").hidden = false;
    return;
  }
  if (data.checks_summary) {
    saveReview();
    return;
  }
  comparing = true;
  renderPanel();
});
// Claude rates the recall; without a check the user compares it with the old notes and sends a rating.
async function saveReview(rating) {
  if (saving !== null) return;
  const id = selected;
  saving = id;
  $("r-error").hidden = true;
  renderSaving();
  try {
    const response = await fetch(`${API}/papers/${id}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ recall: $("r-recall").value, rating }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error);
    data = payload;
    drafts.delete(id);
    if (selected === id) {
      comparing = false;
      $("r-recall").value = "";
    }
    renderSummary();
    renderReviewBox();
    drawAll();
    renderPanel();
  } catch (error) {
    if (selected !== id) return;
    $("r-error").textContent = error.message;
    $("r-error").hidden = false;
  } finally {
    saving = null;
    renderSaving();
  }
}
for (const button of document.querySelectorAll(".ratings button")) {
  button.addEventListener("click", () => saveReview(button.dataset.rating));
}

load();
// Row titles are cut to their measured width, so measure again once the real font is there.
document.fonts.ready.then(() => { if (data) drawAll(); });
