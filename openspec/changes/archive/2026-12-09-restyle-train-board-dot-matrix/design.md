# Design

## Context

The train panel is a `<ol id="train-list">` of buttons rendered by `static/app.js` from
`/api/trains`, styled by `static/app.css` with a light and a dark palette. Each row is a two-row grid:
time, a boxed platform (solid and inverted when confirmed, dashed when not), destination, and a
status line coloured red or green. The heading (`#dir-label`) holds the server's `directionLabel`,
which contains "→". Playwright page checks (`tests/test_page.py`) already run in CI against a fake
upstream, with `page.clock` to fix the time.

The exploration (project file `explorations/2026-12-09-dot-matrix-train-board.md`) measured the font
and built phone-size mock-ups; this design follows them.

## Goals / Non-Goals

**Goals:**
- A board that looks like a UK station board and stays readable on a phone, with 6 trains still
  fitting a 390x844 screen without scrolling and nothing scrolling sideways at 320 px.
- Keep every fact the panel shows today, and keep it accessible.

**Non-Goals:**
- No change to the Tube panel, polling, upstream calls, auth or deploy.
- No light version of the board, no theme picker, no glow, scrolling text or unlit-dot grid.

## Decisions

### 1. Font: Dot Matrix by Daniel Hart, self-hosted as woff2

Source: `DanielHartUK/Dot-Matrix-Typeface` on GitHub, files `Dot Matrix Regular.ttf` and
`Dot Matrix Bold.ttf`. The licence is SIL OFL, stated in the README and in each font's name table;
the repo has no LICENSE file and declares no Reserved Font Name, so converting to woff2 is allowed.
Commit `static/fonts/dot-matrix-regular.woff2` and `dot-matrix-bold.woff2` (about 4 KB and 7 KB),
the OFL text as `static/fonts/OFL.txt`, and a `static/fonts/README.md` naming the source repo, the
commit the files came from and the conversion command (fontTools, `flavor="woff2"`).

Bold for the time and platform, Regular for everything else. `font-display: block` with a short
fallback stack (`monospace`) so the board never flashes in a different font on a normal load.

Alternatives: Doto (Google Fonts, OFL) is monospaced and too wide, so names get cut; a CSS dot mask
over the system font shows almost no dots at phone pixel density; petykowski's font copies Tube
boards, not National Rail ones. Loading from a font CDN was rejected: the page makes no third-party
requests today.

Coverage is ASCII plus dashes and curly quotes: no "→", "·" or "…". Board text is written without
them (see 5).

### 2. Layout: a four-column grid per train, sized to the font

Each train's button is a grid: `3.1em` time (Bold "00:00" measures 3.1 em), `minmax(0, 1fr)`
destination, `2em` platform, `4.2em` status ("No report" is the widest at 4.2 em), with `0.45em`
gaps. Font size `clamp(15px, 4.9vw, 19px)`: 19 px on a 390 px phone, about 15.7 px at 320 px. That
leaves 7.7 em for the destination at 320 px, enough for every station on either route once the
short names apply. The line beneath (delay, platform change, reasons, bus, altered) starts under the
destination at 15 px. Rows keep `min-height: 44px` for touch.

The destination uses `overflow-wrap: anywhere` and no `text-overflow: ellipsis`, so an unknown long
name wraps.

The board's top line is the direction (`#dir-label`, now inside the board, in the font) and the
clock. The toggle button and the "Automatic / manual" note and "Updated" or "Stale" marker stay
above the board in the page's normal style, so the freshness signal is unchanged.

Expanded calling points stay inside the board, amber on black, in the dot-matrix font (Regular,
15 px, line-height about 1.75 so the rows do not crowd; owner chose this over the system font after
seeing both in the mock-up). Their station names are shown in full, not shortened: the calling-point
table has the whole row width for the name.

### 3. Colours

Board `#000`, text `#FFA500` (about 10.6:1), confirmed platform `#000` on `#FFA500` (same ratio).
These are fixed values, not the theme variables, so the board is identical in light and dark mode.
Focus outline on the board uses the amber at 3 px so it stays visible on black. The rest of the page
keeps its current variables. `.late`, `.ontime`, `.cancelled` colours and the line-through on
cancelled trains are removed from the train panel.

### 4. Short destination names live on the server

Add `short_name(name: str) -> str` next to the station data in `commute_helper/direction.py` (or a
small `stations.py`), with the table from the spec, and a `destinationShort` field in the trains
JSON beside `destination`. For a joined destination ("A & B" when a train divides), each part is
shortened. Doing it in Python keeps the table unit-tested offline with the other model tests.

On the page the short name is visible with `aria-hidden="true"`, and the full name sits in a
`visually-hidden` span, so a screen reader hears "Aylesbury Vale Parkway". The altered text
("Altered: terminates at Princes Risborough") keeps the full name, on the line beneath.

Alternative: a map in `app.js`. Rejected because JS logic is only tested through Playwright.

### 5. Wording on the board

- Status column: "On time", "Exp 08:35", "Cancelled", "No report".
- Line beneath, in this order when present: "Bus", the altered text or "Not calling" (as today),
  "+8 min", "Platform was 3", then reasons. Separated by two spaces rather than "·".
- Unknown platform "-". The visible "not confirmed" note goes; the visually-hidden
  "Platform 3, not yet confirmed" label stays.
- `directionLabel` from the server becomes "Aylesbury to Marylebone" (drop the arrow); the toggle
  keeps its "⇄ Switch" label because it is outside the board.

### 6. Clock

A `<span id="board-clock" role="timer" aria-label="London time">` (role `timer` is not announced on
every tick). `app.js` formats `new Date()` with
`Intl.DateTimeFormat("en-GB", {timeZone: "Europe/London", hour: "2-digit", minute: "2-digit",
second: "2-digit", hourCycle: "h23"})`, so the device's own time zone never matters. It updates on a
`setTimeout` aligned to the next whole second, and immediately on `visibilitychange` to visible.
It is driven only by the device clock, never by data fetch times.

Alternative: use the server's time. Rejected: it would stop when offline, which is when "the real
current time" matters most, and phones keep network-synced time.

## Risks / Trade-offs

- [Dot fonts get blurry when small, and a long list of stops is busier in dots] → nothing on the
  board is below 15 px, and calling-point rows get extra line spacing.
- [No colour for late trains: delays stand out less] → owner's choice; the status column says
  "Exp 08:35" in place of "On time", and the delay is spelt out beneath.
- [The font's source repo has no LICENSE file] → the licence is in the font files and the README;
  we ship OFL.txt and record the source commit, and the fonts are small enough to replace if that
  ever changes.
- [A name not in the table on a very narrow phone wraps, making that row taller] → only happens for
  unusual destinations; the no-scroll check runs with the real destinations.
- [The fixed-width status column is sized to today's words] → a Playwright check fails if any status
  overflows its column.

## Migration Plan

Front-end change plus one JSON field, deployed by the normal pipeline. Rollback is a revert and
redeploy. Static files are served with ETag and Last-Modified, so a phone may briefly keep the old
CSS by heuristic caching; a reload fixes it. Verify on the owner's phone after deploy.
