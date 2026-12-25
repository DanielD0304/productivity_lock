const API = PLOCK.api;
const WEEKDAYS = ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"];
const MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
  "Oktober", "November", "Dezember"];
const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\(https?:\/\/[^\s)]+\))|(\*[^*\s][^*]*\*)/;
const $ = (id) => document.getElementById(id);

let data = null;

function parse(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
}

function longDate(iso) {
  const date = parse(iso);
  return `${WEEKDAYS[date.getDay()]}, ${date.getDate()}. ${MONTHS[date.getMonth()]} ${date.getFullYear()}`;
}

function shortDate(iso) {
  const date = parse(iso);
  return `${WEEKDAYS[date.getDay()].slice(0, 2)} ${date.getDate()}.${date.getMonth() + 1}.${date.getFullYear()}`;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// Inline Markdown into DOM nodes. Text is never parsed as HTML.
function inline(text) {
  const fragment = document.createDocumentFragment();
  let rest = text;
  while (rest) {
    const match = INLINE.exec(rest);
    if (!match) {
      fragment.append(rest);
      break;
    }
    if (match.index) fragment.append(rest.slice(0, match.index));
    const token = match[0];
    if (match[1]) {
      fragment.append(el("code", "", token.slice(1, -1)));
    } else if (match[2]) {
      const strong = el("strong");
      strong.append(inline(token.slice(2, -2)));
      fragment.append(strong);
    } else if (match[3]) {
      const split = token.lastIndexOf("](");
      const link = el("a");
      link.href = token.slice(split + 2, -1);
      link.target = "_blank";
      link.rel = "noreferrer";
      link.append(inline(token.slice(1, split)));
      fragment.append(link);
    } else {
      const em = el("em");
      em.append(inline(token.slice(1, -1)));
      fragment.append(em);
    }
    rest = rest.slice(match.index + token.length);
  }
  return fragment;
}

const LINK = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g;

// A line made only of links (separated by · , or |) is a list of sources.
function isSourceLine(line) {
  return line.includes("](http") && !line.replace(LINK, "").replace(/[·|,\s]/g, "");
}

function sources(line) {
  const row = el("div", "sources");
  for (const [, label, href] of line.matchAll(LINK)) {
    const chip = el("a", "source");
    chip.href = href;
    chip.target = "_blank";
    chip.rel = "noreferrer";
    chip.append(inline(label));
    row.append(chip);
  }
  return row;
}

// Returns a list of nodes: paragraphs for text, chip rows for source-only lines.
function paragraph(lines) {
  const nodes = [];
  let p = null;
  for (const line of lines) {
    if (isSourceLine(line)) {
      nodes.push(sources(line));
      p = null;
      continue;
    }
    if (p) p.append(el("br"));
    else nodes.push((p = el("p")));
    p.append(inline(line));
  }
  return nodes;
}

// Block Markdown: returns the title and a list of sections, each {heading, nodes}.
function blocks(markdown) {
  const lines = markdown.replace(/\r/g, "").split("\n");
  const sections = [{ heading: null, nodes: [] }];
  let title = "";
  let para = [];
  let list = null;
  let code = null;
  const current = () => sections[sections.length - 1];
  const flush = () => {
    if (para.length) current().nodes.push(...paragraph(para));
    if (list) current().nodes.push(list);
    para = [];
    list = null;
  };

  for (const line of lines) {
    if (code) {
      if (line.trim().startsWith("```")) {
        current().nodes.push(code);
        code = null;
      } else {
        code.firstChild.textContent += (code.firstChild.textContent ? "\n" : "") + line;
      }
      continue;
    }
    if (line.trim().startsWith("```")) {
      flush();
      code = el("pre");
      code.append(el("code"));
      continue;
    }
    const heading = /^(#{1,3})\s+(.*)$/.exec(line);
    if (heading) {
      flush();
      if (heading[1] === "#") title = heading[2];
      else if (heading[1] === "##") sections.push({ heading: heading[2], nodes: [] });
      else current().nodes.push(...paragraph([`**${heading[2]}**`]));
      continue;
    }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) {
      flush();
      current().nodes.push(el("hr"));
      continue;
    }
    const item = /^\s*[-*]\s+(.*)$/.exec(line);
    if (item) {
      if (para.length) {
        current().nodes.push(...paragraph(para));
        para = [];
      }
      list = list || el("ul");
      const li = el("li");
      li.append(inline(item[1]));
      list.append(li);
      continue;
    }
    if (!line.trim()) {
      flush();
      continue;
    }
    if (list) flush();
    para.push(line.trim());
  }
  flush();
  if (code) current().nodes.push(code);
  return { title, sections };
}

function sectionKind(heading) {
  if (/top/i.test(heading)) return "top";
  if (/claude code/i.test(heading)) return "learn";
  if (/weiterlesen|further/i.test(heading)) return "more";
  return "";
}

// Line icons in the app's own style (24 grid, 1.8 stroke) instead of emoji. See DESIGN.md.
const SECTION_ICONS = {
  "🔥": '<path d="M12 3.5c.8 3 4.5 4.6 4.5 9a4.5 4.5 0 0 1-9 0c0-1.8.8-3.1 1.8-4 .2 1.4.9 2.3 1.9 2.6-.3-2.8.2-5.3.8-7.6z"/>',
  "🛠": '<path d="M14.7 4.3a4.2 4.2 0 0 0-4.9 5.6l-5.4 5.4a2 2 0 0 0 2.8 2.8l5.4-5.4a4.2 4.2 0 0 0 5.6-4.9l-2.5 2.5-2.4-.5-.5-2.4z"/>',
  "💬": '<path d="M5 5.5h14a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-8l-4 3v-3H5a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1z"/>',
  "💼": '<rect x="3.5" y="7.5" width="17" height="12" rx="2"/><path d="M9 7.5V6a1.5 1.5 0 0 1 1.5-1.5h3A1.5 1.5 0 0 1 15 6v1.5M3.5 12.5h17"/>',
  "🔗": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  "🎓": '<path d="M4 6.5c3-1 5.5-.6 8 1.4 2.5-2 5-2.4 8-1.4v11.5c-3-1-5.5-.6-8 1.4-2.5-2-5-2.4-8-1.4zM12 7.9v11.5"/>',
};

function iconNode(emoji) {
  const paths = SECTION_ICONS[emoji.replace(/️/g, "")];
  if (!paths) return null;
  const icon = el("span", "icon");
  icon.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
  return icon;
}

function splitIcon(heading) {
  const match = /^(\p{Extended_Pictographic}️?)\s*(.*)$/u.exec(heading);
  return match ? [match[1], match[2]] : ["", heading];
}

function tldrCard(nodes) {
  const items = [];
  for (const node of nodes) {
    if (node.tagName === "UL") items.push(...node.children);
  }
  if (!items.length) return null;
  const card = el("section", "news-card tldr");
  card.append(el("h2", "", "Das Wichtigste in 30 Sekunden"));
  const ol = el("ol");
  for (const item of items) {
    const li = el("li");
    const body = el("span");
    body.append(...item.childNodes);
    li.append(body);
    ol.append(li);
  }
  card.append(ol);
  return card;
}

// The top story opens with "**Headline.** Text": lift the headline onto its own line.
function liftHeadline(nodes) {
  const first = nodes.find((node) => node.tagName === "P");
  if (!first || first.firstChild?.tagName !== "STRONG") return;
  const strong = first.firstChild;
  const headline = el("h3", "top-title");
  headline.append(...strong.childNodes);
  strong.remove();
  const next = first.firstChild;
  // Also drop the dash that joined headline and text ("**Titel** – Text").
  if (next?.nodeType === Node.TEXT_NODE) next.textContent = next.textContent.replace(/^\s*[–—-]?\s*/, "");
  if (first.firstChild?.tagName === "BR") first.firstChild.remove();
  nodes.splice(nodes.indexOf(first), first.textContent.trim() ? 0 : 1, headline);
}

function sectionCard(section) {
  const kind = sectionKind(section.heading);
  const card = el("section", `news-card ${kind}`);
  const [icon, text] = splitIcon(section.heading);
  const h2 = el("h2");
  const iconEl = icon ? iconNode(icon) : null;
  if (iconEl) h2.append(iconEl);
  h2.append(text);
  card.append(h2);
  if (kind === "top") liftHeadline(section.nodes);
  for (const list of section.nodes.filter((node) => node.tagName === "UL")) {
    for (const item of list.children) {
      const lead = item.firstChild;
      if (lead?.nodeName !== "STRONG") continue;
      const heading = el("h3", "item-title");
      heading.append(...lead.childNodes);
      lead.replaceWith(heading);
      item.classList.add("with-title");
    }
  }
  card.append(...section.nodes);
  return card;
}

// A trailing "---" plus a short italic note becomes a footnote under its card.
function takeFootnote(section) {
  const index = section.nodes.findIndex((node) => node.tagName === "HR");
  if (index < 0 || index < section.nodes.length - 2) return null;
  const rest = section.nodes.splice(index);
  const note = rest.find((node) => node.tagName === "P");
  if (!note) return null;
  const footnote = el("p", "footnote");
  footnote.append(...note.childNodes);
  return footnote;
}

function readingMinutes(markdown) {
  const words = markdown.replace(/\(https?:[^)]*\)/g, "").split(/\s+/).filter(Boolean).length;
  return Math.max(1, Math.round(words / 200));
}

function render() {
  const { title, sections } = blocks(data.markdown);
  const main = $("content");
  main.replaceChildren();

  const intro = sections.shift();
  const tldr = tldrCard(intro.nodes);
  const index = $("sections");
  index.replaceChildren();
  const article = el("article", "stories");
  let footnote = null;
  for (const section of sections) {
    footnote = takeFootnote(section) || footnote;
    const story = sectionCard(section);
    story.id = "story-" + index.childElementCount;
    story.tabIndex = -1;
    const link = el("a", "", splitIcon(section.heading)[1]);
    link.href = "#" + story.id;
    index.append(link);
    article.append(story);
  }
  index.hidden = index.childElementCount < 2;
  if (tldr) main.append(tldr);
  if (!tldr && intro.nodes.length) article.prepend(...intro.nodes);
  if (title && !sections.length && !intro.nodes.length) article.append(el("p", "empty", title));
  if (footnote) article.append(footnote);
  main.append(article);
  const end = el("p", "read-end");
  main.append(end);
  watchEnd(end);

  renderSummary();
  document.title = `AI News – ${shortDate(data.day)}`;
  main.hidden = false;
  renderNav();
  markSection();
}

// Keep the contents in sync when the reader scrolls or jumps to another story.
let ticking = false;
function markSection() {
  ticking = false;
  const links = Array.from($("sections").children);
  const cutoff = $("sections").offsetHeight + 50;
  let active = links.findLast((link) => $(link.hash.slice(1)).getBoundingClientRect().top <= cutoff);
  if (window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2) active = links.at(-1);
  for (const link of links) {
    if (link !== (active || links[0])) {
      link.removeAttribute("aria-current");
    } else if (!link.hasAttribute("aria-current")) {
      link.setAttribute("aria-current", "location");
      const strip = $("sections");
      if (strip.scrollWidth > strip.clientWidth) {
        strip.scrollLeft = link.offsetLeft - (strip.clientWidth - link.offsetWidth) / 2;
      }
    }
  }
}
function queueSection() {
  if (!ticking) requestAnimationFrame(markSection);
  ticking = true;
}
window.addEventListener("scroll", queueSection, { passive: true });
window.addEventListener("resize", queueSection);

function renderSummary() {
  const summary = $("summary");
  summary.replaceChildren(el("span", "", longDate(data.day)), el("span", "duration", `ca. ${readingMinutes(data.markdown)} Min. Lesezeit`));
  if (data.read) summary.append(el("span", "read-badge", "✓ gelesen"));
  else if (data.day !== data.today && data.day === data.days[0]) {
    summary.append(el("span", "stale", "Heutiges Briefing kommt noch"));
  }
  $("content").querySelector(".read-end").textContent = data.read ? "✓ Gelesen. Bis morgen!" : "";
}

// Reaching the end of a briefing marks it as read (only a hint on the checklist, never a task).
let endObserver = null;

function watchEnd(end) {
  endObserver?.disconnect();
  if (data.read) return;
  const day = data.day;
  endObserver = new IntersectionObserver(async (entries) => {
    if (!entries[0].isIntersecting || window.scrollY < 200) return;
    endObserver.disconnect();
    try {
      const response = await fetch(`${API}/news/read`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ day }),
      });
      if (response.ok && data.day === day) {
        data.read = true;
        renderSummary();
      }
    } catch {
      // Not important enough to bother the reader.
    }
  });
  endObserver.observe(end);
}

function renderNav() {
  const index = data.days.indexOf(data.day);
  $("day-nav").hidden = data.days.length < 2;
  $("older").disabled = index >= data.days.length - 1;
  $("newer").disabled = index <= 0;
  $("day-select").replaceChildren(...data.days.map((day, i) => {
    const option = el("option", "", i === 0 ? `${shortDate(day)} (neuestes)` : shortDate(day));
    option.value = day;
    option.selected = day === data.day;
    return option;
  }));
}

async function load(day) {
  const query = day ? `?day=${encodeURIComponent(day)}` : "";
  try {
    const response = await fetch(`${API}/news/data${query}`, { cache: "no-store" });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || "Konnte nicht geladen werden");
    data = body;
    $("load-error").hidden = true;
    const url = new URL(location.href);
    if (day) url.searchParams.set("day", day);
    else url.searchParams.delete("day");
    history.replaceState(null, "", url);
    render();
    window.scrollTo({ top: 0 });
  } catch (error) {
    if (error.message === "Noch kein Briefing vorhanden") {
      $("summary").textContent = "Noch kein Briefing da. Die tägliche Claude-Aufgabe legt es als data/news/JJJJ-MM-TT.md ab.";
      return;
    }
    $("summary").textContent = "";
    $("load-error").textContent = error.message === "Failed to fetch"
      ? "Der Lock-Dienst läuft nicht." : error.message;
    $("load-error").hidden = false;
  }
}

function step(offset) {
  const index = data.days.indexOf(data.day) + offset;
  if (index >= 0 && index < data.days.length) load(data.days[index]);
}

$("older").addEventListener("click", () => step(1));
$("newer").addEventListener("click", () => step(-1));
$("day-select").addEventListener("change", (event) => load(event.target.value));
document.addEventListener("keydown", (event) => {
  if (!data || event.defaultPrevented || event.target.closest("select, input, textarea, button")) return;
  if (event.key === "ArrowLeft") step(1);
  if (event.key === "ArrowRight") step(-1);
});

load(new URLSearchParams(location.search).get("day"));
