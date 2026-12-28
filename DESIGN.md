---
name: Productivity Lock
description: A calm daily checklist that keeps distractions locked until the learning is done.
colors:
  ground: "#f5f5f7"
  surface: "#ffffff"
  ink: "#1d1d1f"
  ink-secondary: "#6e6e73"
  ink-tertiary: "#8e8e93"
  ground-dark: "#161618"
  surface-dark: "#232326"
  ink-dark: "#ececef"
  ink-secondary-dark: "#a1a1a6"
  switch-shadow: "rgb(0 0 0 / 0.12)"
  fill: "rgba(118, 118, 128, 0.1)"
  fill-strong: "rgba(118, 118, 128, 0.18)"
  fill-dark: "rgba(118, 118, 128, 0.2)"
  fill-strong-dark: "rgba(118, 118, 128, 0.32)"
  danger: "#c4161c"
  danger-dark: "#ff6b63"
  go: "#248a3d"
  go-dark: "#4fb873"
  task-indigo: "#5754d0"
  task-amber: "#b26a00"
  task-green: "#2f8a4f"
  task-violet: "#8a4fbf"
  task-rose: "#c63a5d"
  task-blue: "#2b6fd6"
  task-sand: "#94744a"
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
the restraint of Apple's own apps: neutral grounds, white or graphite grouped lists, ink-coloured actions, and colour
spent only where it identifies a task. Light and dark are equal citizens: the page follows the system, and a switch in
the top bar pins either one on that device.

**Key Characteristics:**
- One segmented progress ring, one segment per task, filled in the task's own colour.
- Tasks live in one grouped list with hairline separators, never as separate cards.
- Primary actions are ink pills (black on light, white on dark); secondary actions are quiet text buttons.
- History uses one calm green ramp for completion; joker days get an amber ring, days ill or travelling a dashed one.

## Colors

Neutral greys carry the page; muted jewel tints identify tasks and nothing else.

### Primary
- **Ink** (#1d1d1f light / #ececef dark): text, primary buttons, today's calendar ring.

### Neutral
- **Ground** (#f5f5f7 / #161618 graphite, never pure black): page background.
- **Surface** (#ffffff / #232326): grouped lists and panels.
- **Secondary ink** (#6e6e73 / #a1a1a6): details, hints, labels, quiet buttons.
- **Fills** (rgb(118 118 128) at 10–32%): pill backgrounds, inputs, ring track, hover states.

### Task tints
Indigo (Anki), amber (LeetCode), green (Lesen), violet (Lernchat), rose (Sprachchat); blue, sand and graphite for
custom tasks. Each tint appears as a 14% chip behind the task icon, the icon itself, the filled check, the running
timer, the input caret and focus ring, and the task's ring segment. Dark mode uses lighter variants of the same hues.

### State
- **Danger** (#c4161c / #ff6b63): errors and the "Gesperrt" dot. **Go** (#248a3d / #4fb873): the "Frei" dot and the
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

A centred column up to 1120px. On wide screens two columns: today's work (ring, list) and a 340px sticky history panel;
below 920px one column with history under the tasks; below 640px the ring shrinks to 128px, the brand name and date
hide, task actions span the row's full width and buttons grow to 40px for touch. Safe-area insets are respected for the
phone's WebView.

## Elevation & Depth

Mostly tonal: white surfaces on a light grey ground. In light mode lists and panels carry one soft ambient shadow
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
- **Day plan:** the list of today is in the order of the day. Each row carries its time as a small quiet line above the title;
  only the current one is bold ("Jetzt, bis 9:15"). Appointments and breaks are slim rows between the tasks with a dot in the
  colour of their kind and no ring, because there is nothing to tick. Missed is "Nachholen", never red.
- **Free today:** weekly tasks that are not due sit in a second list under a small heading ("Heute frei"), so the first list
  is exactly what the day asks for.
- **Week plan:** first panel of the side column, one hairline row a day with date and items as plain text. Today is set off
  by weight only; past items carry a short word (erledigt, Joker, offen geblieben). A text button switches to next week.
- **Check:** 26px circle with a 1.75px inset ring; done fills with the tint and pops once; excused (joker) fills with
  35% tint.
- **History panel:** three stats (Serie, Rekord, Woche), a week footnote, then the month calendar with completion as
  a green ramp (16/32/55/100%), joker days as an amber ring, days ill or travelling as a dashed grey ring, today as an ink
  ring. The week footnote also tells how many jokers are left.
- **Note form:** the number and the book it belongs to in one row (stacked below 620px), then the sentence, then one ink
  pill. An error is red text above the pill; a question that needs a yes ("Von Seite 64 auf 300, stimmt das?") is ink text
  and turns the pill into its answer.
- **Away line:** a quiet text button under the task list ("Krank oder auf Reise?") that opens its form in place. While it is
  active, the line says until when, with "Wieder da" next to it. It is never a card of its own.
- **States of the page:** locked, partly open (a stage), night, away, done. The heading and the lede name the state, the
  state pill repeats it in one or two words, and links appear only for what is open right now.

## Do's and Don'ts

- Do keep colour inside the task: chip, check, ring segment, timer.
- Do keep every feature reachable from its row: timer, note, joker and chat buttons sit with their task.
- Do test both themes and a 390px width before shipping a change.
- Don't add cards around individual tasks or nest panels.
- Don't put a label or badge above the main heading.
- Don't reintroduce teal, a coloured page background or pure black in dark mode.
