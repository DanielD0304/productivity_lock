---
name: Productivity Lock
description: A calm daily checklist that keeps distractions locked until the learning is done.
colors:
  ground: "#f7f1e5"
  surface: "#fffcf5"
  ink: "#29231e"
  ink-secondary: "#605b53"
  ink-tertiary: "#6b655b"
  ground-dark: "#161618"
  surface-dark: "#232326"
  ink-dark: "#ececef"
  ink-secondary-dark: "#a1a1a6"
  switch-shadow: "rgb(0 0 0 / 0.12)"
  fill: "rgb(101 79 46 / 0.065)"
  fill-strong: "rgb(101 79 46 / 0.14)"
  fill-dark: "rgba(118, 118, 128, 0.2)"
  fill-strong-dark: "rgba(118, 118, 128, 0.32)"
  danger: "#c4161c"
  danger-dark: "#ff6b63"
  go: "#287b42"
  go-dark: "#4fb873"
  task-indigo: "#504bb8"
  task-amber: "#975912"
  task-green: "#327747"
  task-violet: "#8145a2"
  task-rose: "#b23a55"
  task-blue: "#315fbc"
  task-sand: "#836036"
  task-indigo-dark: "#8f8cf5"
  task-amber-dark: "#e7a542"
  task-green-dark: "#5ec27f"
  task-violet-dark: "#bb8deb"
  task-rose-dark: "#f27792"
  task-blue-dark: "#69a3fa"
  task-sand-dark: "#c9a678"
typography:
  display:
    fontFamily: "Host Grotesk, Segoe UI Variable Text, system-ui, sans-serif"
    fontSize: "clamp(30px, 3.4vw, 42px)"
    fontWeight: 650
    lineHeight: 1.06
    letterSpacing: "-0.03em"
  ring-count:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "52px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.035em"
  headline:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 650
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 600
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "\"tnum\""
  label:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
  lede:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "17px"
    fontWeight: 400
    lineHeight: 1.4
  stat:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "26px"
    fontWeight: 600
    letterSpacing: "-0.03em"
  ring-count-phone:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "36px"
    fontWeight: 600
  small:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
  micro:
    fontFamily: "Host Grotesk, system-ui, sans-serif"
    fontSize: "11.5px"
    fontWeight: 550
  code:
    fontFamily: "ui-monospace, Cascadia Mono, Consolas, monospace"
    fontSize: "0.92em"
rounded:
  code: "6px"
  field: "10px"
  icon: "11px"
  group: "16px"
  pill: "999px"
spacing:
  row-y: "16px"
  row-x: "18px"
  section: "44px"
  column-gap: "40px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.surface}"
    rounded: "{rounded.pill}"
    padding: "0 16px"
    height: "34px"
  button-quiet:
    textColor: "{colors.ink-secondary}"
    rounded: "{rounded.pill}"
    padding: "0 12px"
    height: "34px"
  task-group:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.group}"
    padding: "16px 18px"
  field:
    rounded: "{rounded.field}"
    padding: "10px 12px"
---

# Design System: Productivity Lock

## Overview

**Creative North Star: "The quiet ledger"** (proposed by the build, not yet confirmed by the owner)

The lock page is met in an interrupted moment: a blocked site or app was just closed and the page takes its place. It
answers one question first, how much of today is still open, and makes the next task one tap away. The look follows
the restraint of Apple's own apps: a warm paper or graphite ground, grouped lists on it, ink-coloured actions, and colour
spent only where it identifies a task. Light and dark are equal citizens: the page follows the system, and a switch in
the top bar pins either one on that device.

**Key Characteristics:**
- One segmented progress ring, one segment per task, filled in the task's own colour.
- Tasks live in one grouped list with hairline separators, never as separate cards.
- Primary actions are ink pills (black on light, white on dark); secondary actions are quiet text buttons.
- History uses one calm green ramp for completion; joker days get an amber ring.

## Colors

Warm paper tones carry the page in light mode, neutral graphite in dark; muted jewel tints identify tasks and nothing else.

### Primary
- **Ink** (#29231e light / #ececef dark): text, primary buttons, today's calendar ring.

### Neutral
- **Ground** (#f7f1e5 paper / #161618 graphite, never pure black): page background.
- **Surface** (#fffcf5 / #232326): grouped lists and panels.
- **Secondary ink** (#605b53 / #a1a1a6): details, hints, labels, quiet buttons.
- **Fills** (a brown at 6–14% in light mode, grey in dark): pill backgrounds, inputs, ring track, hover states.

### Task tints
Indigo (Anki), amber (LeetCode), green (Lesen), violet (Lernchat), rose (Sprachchat); blue, sand and graphite for
custom tasks. Each tint appears as a 14% chip behind the task icon, the icon itself, the filled check, the running
timer, the input caret and focus ring, and the task's ring segment. Dark mode uses lighter variants of the same hues.

### State
- **Danger** (#c4161c / #ff6b63): errors and the "Gesperrt" dot. **Go** (#287b42 / #4fb873): the "Frei" dot and the
  calendar's completion ramp.

### Named Rules
**The Task Owns Its Colour Rule.** A tint only ever marks its own task. Navigation, buttons and chrome stay neutral;
the calendar uses the state green, never a task tint.

**The No Teal Rule.** Turquoise and teal are out; the owner rejected them explicitly.

## Typography

**Font:** Host Grotesk (self-hosted variable WOFF2 in `extension/fonts/`), falling back to Segoe UI Variable and
system-ui. Tabular numerals everywhere, so timers and counts never jitter.

### Hierarchy
- **Display** (650, clamp(30px, 3.4vw, 42px), 1.06, -0.03em): the page heading next to the ring; 26px on phones.
- **Ring count** (600, 52px, -0.035em): the finished-task count in the ring centre; 36px on phones.
- **Headline** (650, 20px, -0.02em): section titles ("Heute", "Verlauf").
- **Title** (600, 16px, -0.01em): task names.
- **Body** (400, 15px, 1.45): base text; lede at 17px in secondary ink.
- **Label** (400, 13–14px): details, hints, stats labels, legend.

## Layout

Every page shares one frame (`--frame`, 92vw up to 1500px) under the top bar, whose current page is underlined. From
1500px the checklist has three columns: greeting, open and finished tasks / Focused Work and history / to-dos,
deadlines and news. At 1905x950 checklist, week, Pomodoro, deadlines and log fit without scrolling. Text gets more
columns, never longer lines.

Below that two columns: today's work (ring, list) and the side panels;
below 920px one column with history under the tasks; below 640px the ring shrinks to 128px, the brand name and date
hide, task actions span the row's full width and buttons grow to 40px for touch. Safe-area insets are respected for the
phone's WebView.

## Elevation & Depth

Mostly tonal: cream surfaces on a paper ground. In light mode lists and panels carry one soft ambient shadow
(`0 1px 2px rgb(0 0 0 / .04), 0 6px 20px -8px rgb(0 0 0 / .08)`); in dark mode none, the lighter surface on the graphite ground is
enough. Never a border and a shadow together.

## Shapes

16px for grouped lists and panels, 11px for task icon chips, 10px for fields, full pills for buttons, state badge,
site links and the theme switch. Circles for checks and calendar days.

## Components

- **Top bar:** lock glyph, name, state pill with a coloured dot, date, a three-way theme switch (System / Hell /
  Dunkel, icons with labels for assistive tech) and a round refresh button.
- **Progress ring:** 200-unit SVG, radius 90, 16px stroke, round caps, 24-unit gaps; segments animate with an
  exponential ease-out over 1.1s; empty segments fade out so no cap dots remain.
- **Task row:** icon chip, title and detail, optional timer, check circle. Expanded content (hints, link, actions, joker
  and note forms) aligns with the title on wide screens and spans the row on phones.
- **Check:** 26px circle with a 1.75px inset ring; done fills with the tint and pops once; excused (joker) fills with
  35% tint.
- **History panel:** three stats (Serie, Rekord, Woche), a week footnote, then the month calendar with completion as
  a green ramp (16/32/55/100%), joker days as an amber ring, today as an ink ring.

## Do's and Don'ts

- Do keep colour inside the task: chip, check, ring segment, timer.
- Do keep every feature reachable from its row: timer, note, joker and chat buttons sit with their task.
- Do test both themes and a 390px width before shipping a change.
- Don't add cards around individual tasks or nest panels.
- Don't put a label or badge above the main heading.
- Don't reintroduce teal, a page background other than paper and graphite, or pure black in dark mode.

## Study pages

Reading path, research log, deadlines and AI news share the tokens (`extension/tokens.css`) and the top bar
(`extension/shell.css`, `shell.js`).

- **Navigation:** The top bar from 641px, with the day's state beside the name and a pill for today's focus or the
  running timer (from 1041px); below 641px a tab bar at the bottom, clear of the home indicator.
- **Open first:** open tasks come first in the checklist, finished ones follow under a grey divider.
- **To-dos and deadlines** (`extension/todo.js`, `todo.css`) share one row: a coloured circle, then the text. A to-do's
  circle is its check, a deadline's holds the days left. In calendar days the ring is for to-dos (one segment each,
  filled once done) and the filled disc for a deadline. The big month on the deadlines page names its deadlines in tinted
  pills below the ringed number instead; on phones the pills shrink to dots and the chosen day lists them. To-dos never count for the lock.
- **Strip of 12 weeks** under the month: one dot per deadline, a numbered one where they would overlap; a tap names them.
- **Pausing:** a running timer offers a quiet "Pause", a paused one greys its time and offers the ink pill "Weiter".
- **Finishing a to-do** sends its colour into today's ring; the last one makes the day jump once. Nothing for reduced motion.
- **Subjects of a timer** (`choices` in the config) are tinted pills in the task's own colour; picking one starts the timer.
- **Pomodoro** (`app/pomodoro.py`, `extension/pomodoro.*`): the service runs the clock, the page only draws it. The dial
  reuses the segmented ring, one segment per round; its colour marks the phase (rose focus, green short, blue long break).
  In the statistics every subject keeps its colour for good; to-dos are green, focus without a task is grey. Focus on
  a subject counts towards the timer task offering it; to-dos and focus without a task never count for the lock.
- **Week** (`app/week.py`, `extension/woche.*`): one ring and one screen on a PC. A lap is the weekly goal of Pomodoro focus on
  the subjects, more runs over the first lap; green stays "achieved". For the draw the same ring turns into the wheel in
  shades of ink, and only the win is green. The service settles each draw once and stores it. A new goal holds from next
  Monday. Nothing here counts for the lock, and no money moves: a transfer is ticked off by hand, then the pot grows.
  Phones reach it through the card on "Heute", the tab bar stays at six; a green dot in the top bar means a draw waits.
- **Reading path** (`extension/gehirn.*`): a brain of neurons, one per paper, then a roadmap and a net plan below. The
  brain sits in a rounded field of night blue, dark in both themes because the neurons glow. The roadmap below follows the theme with muted lane colours on paper. Ticking a paper off makes its neuron
  grow and fire; a due review fades it. The main list comes live from `papers.json`, the second route (robotics, RL,
  LLMs) from `gehirn.json` next to it. The old list stays at `/papers-liste`.
- **Comparison** (`extension/vergleich.*`): the reader's notes in violet, Claude's claims in orange, checked quotes in green,
  always with a label, never colour alone. The reader's own points come first. On a PC the list scrolls inside its column.
- **Reading path lanes** (old list) use the task tints. Colour never stands alone: every lane is named in the legend.
- **iPhone and iPad:** fields use at least 16px type, otherwise Safari zooms in on focus.
