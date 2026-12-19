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
    const drift = Math.round(9 * Math.sin(index * 1.65 + 0.6));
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
    const middle = (a.y + b.y) / 2;
    const bend = i % 2 ? 17 : -17;
    const done = data.progress[papers[i - 1].id] && data.progress[papers[i].id];
    const strandPath = (offset) =>
      `M ${a.x} ${a.y} C ${a.x + bend + offset} ${middle}, ${b.x + bend + offset} ${middle}, ${b.x} ${b.y}`;
    const group = svg("g", { stroke: laneColor(inPath, papers[i].lane), fill: "none" }, graph);
    group.style.setProperty("--delay", (i - 1) * 55 + "ms");
    svg("path", { class: done ? "route done" : "route", pathLength: 1, d: strandPath(0) }, group);
    if (inPath === path()) {
      // Draw the fine outer strands only for the path currently on screen.
      const strands = [-9, -6, -3, 3, 6, 9].map(strandPath).join(" ");
      svg("path", { class: "route strands", pathLength: 1, d: strands }, group);
    }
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
function drawPreview(tile, entry, index) {
  const box = tile.querySelector(".stops");
  const accent = starColor(entry);
  tile.style.setProperty("--star", accent);
  const preview = svg("svg", { viewBox: "0 0 220 36", preserveAspectRatio: "none", "aria-hidden": "true" }, box);
  for (let strand = -6; strand <= 6; strand++) {
    const points = [];
    for (let x = 0; x <= 220; x += 2) {
      points.push(x + "," + (1 + waveHeight(x / 220 * 800, strand / 8, index) * 0.18).toFixed(1));
    }
    svg("polyline", { points: points.join(" "), fill: "none", stroke: accent,
      opacity: strand === 0 ? 1 : 0.32 - Math.abs(strand) * 0.035 }, preview);
  }
  entry.papers.forEach((paper, i) => {
    const dot = document.createElement("i");
    const x = stationX(i, entry.papers.length);
    dot.style.left = x / 8 + "%";
    dot.style.top = (1 + waveHeight(x, 0, index) * 0.18) / 36 * 100 + "%";
    box.append(dot);
  });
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
      drawPreview(tile, entry, index);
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
    button.textContent = `${inPath.papers.indexOf(target) + 1}. ${target.short}`;
    button.addEventListener("click", () => select(other));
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
    $("p-takeaway").textContent = read.takeaway;
    $("p-takeaway-head").hidden = !read.takeaway;
    $("p-takeaway").hidden = !read.takeaway;
    const reviews = (read.reviews || []).map((review) => `${germanDate(review.on)}: ${review.rating}`);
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
  $("r-recall").readOnly = comparing;
  if (due && comparing) {
    $("r-old-summary").textContent = read.summary;
    $("r-old-takeaway").textContent = read.takeaway ? `Mitgenommen: ${read.takeaway}` : "";
  }
  $("r-error").hidden = true;
  $("p-form").hidden = due || (Boolean(read) && !editing);
  $("write-mode").hidden = $("p-form").hidden && ($("r-form").hidden || comparing);
  if ($("write-mode").hidden && $("panel").classList.contains("writing")) setWriting(false);
  $("p-cancel").hidden = !read;
  $("p-submit").textContent = read ? "Notizen speichern" : "Als gelesen abhaken";
  $("p-error").hidden = true;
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

function waveHeight(x, t, index) {
  const phase = index * 0.63;
  return 89 + 33 * Math.sin(x / 114 + phase + t * 1.7)
    + 16 * Math.cos(x / 66 - t + phase) + t * (35 + 22 * Math.cos(x / 92));
}

// A second view of the current route. Its numbered stops use the same selection as the list.
function drawSky() {
  const ribbon = $("ribbon");
  const stars = $("stars");
  ribbon.replaceChildren();
  stars.replaceChildren();
  const defs = svg("defs", {}, ribbon);
  const spectrum = svg("linearGradient", { id: "spectrum" }, defs);
  const accent = starColor(path());
  document.documentElement.style.setProperty("--star", accent);
  ["#786aff", "#997aff", accent, "#ffbd86"].forEach((color, i) => {
    svg("stop", { offset: i / 3, "stop-color": color }, spectrum);
  });
  // Offset each strand in depth so the crossings change with the subject.
  for (let n = -32; n <= 32; n++) {
    const t = n / 32;
    const points = [];
    for (let x = 0; x <= 800; x += 4) points.push(x + "," + waveHeight(x, t, current).toFixed(1));
    svg("polyline", { points: points.join(" "), stroke: "url(#spectrum)", fill: "none",
      "stroke-width": n === 0 ? 2 : 0.8, opacity: n === 0 ? 1 : 0.7 - Math.abs(t) * 0.55 }, ribbon);
  }
  path().papers.forEach((paper, i, papers) => {
    const x = stationX(i, papers.length);
    const stop = document.createElement("button");
    stop.type = "button";
    stop.style.left = x / 8 + "%";
    stop.style.top = waveHeight(x, 0, current) / 2 + "%";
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

function renderSummary() {
  const inPath = path();
  const total = inPath.papers.length;
  const done = inPath.papers.filter((paper) => data.progress[paper.id]).length;
  const today = Object.values(data.progress).some((entry) => entry.read_on === data.today);
  const all = new Set(paths().flatMap((entry) => entry.papers.map((paper) => paper.id)));
  const readAll = [...all].filter((id) => data.progress[id]).length;
  $("summary").textContent = `${readAll} von ${all.size} Papern gelesen, ${done} von ${total} auf dieser Linie${today ? " · heute eins abgehakt" : ""}`;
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
  if (!data || (event.target instanceof Element && event.target.closest("textarea, input, button, select"))) return;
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

$("p-summary-input").addEventListener("input", (event) => updateCount(event.target, "p-summary-count", data.min_summary_chars));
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
$("p-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("p-error").hidden = true;
  const id = selected;
  try {
    const response = await fetch(`${API}/papers/${selected}/read`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ summary: $("p-summary-input").value, takeaway: $("p-takeaway-input").value }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error);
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
  }
});

$("r-recall").addEventListener("input", (event) => updateCount(event.target, "r-count", data.review.min_recall_chars));
$("r-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const length = $("r-recall").value.trim().replace(/\s+/g, " ").length;
  if (length < data.review.min_recall_chars) {
    $("r-error").textContent = `Schreib erst mindestens ${data.review.min_recall_chars} Zeichen aus dem Kopf.`;
    $("r-error").hidden = false;
    return;
  }
  comparing = true;
  renderPanel();
});
for (const button of document.querySelectorAll(".ratings button")) {
  button.addEventListener("click", async () => {
    const id = selected;
    try {
      const response = await fetch(`${API}/papers/${id}/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ recall: $("r-recall").value, rating: button.dataset.rating }),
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
    }
  });
}

load();
// Row titles are cut to their measured width, so measure again once the real font is there.
document.fonts.ready.then(() => { if (data) drawAll(); });
