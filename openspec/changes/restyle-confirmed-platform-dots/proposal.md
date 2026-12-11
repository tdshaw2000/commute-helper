# Proposal

## Why

On the amber dot-matrix train board, a confirmed platform is drawn as a smooth, solid amber
rectangle behind black digits. Everything else on the board is made of round dots, so this one solid
shape looks wrong. The owner wants it in a dot-matrix style. The choices were settled in the
exploration of 2026-12-11 (project file `explorations/2026-12-11-dot-matrix-platform-highlight.md`,
with phone-size mock-ups in `explorations/platform-highlight-mockup/`, option A2, size 2).

## What Changes

- A confirmed platform is drawn as a **block of lit amber dots with the platform number left
  unlit**, like an LED board highlighting a cell. It stays "inverted", just built from dots.
- The dots are the same size and spacing as the lettering's dots. The number uses the font's bold
  digit shapes, with a lit border two dots wide all round. A one-digit platform is 10 dots wide and
  11 dots tall.
- Train rows stay the same height (44 px), and the platform column stays the same width.
- Not-yet-confirmed platforms stay a plain amber number; unknown stays "-". What screen readers hear
  ("Platform 3, confirmed") does not change.
- A platform that cannot be drawn this way (a character outside digits and capital letters, or too
  wide for the column) keeps today's solid block, so it is still shown inverted and readable.

Out of scope: any other part of the board, the Tube panel, the server and its JSON.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `train-departures`: the "Platform state is shown prominently" requirement now says how the
  inverted confirmed platform is drawn (a block of lit dots with the number unlit).

## Impact

- `commute_helper/static/app.js`: `platformCell` draws the confirmed platform as an inline SVG of
  dots from a small table of the bold font's digit and letter dot patterns.
- `commute_helper/static/app.css`: size and alignment of the dot block; the solid block stays only
  as the fallback.
- A committed dot-pattern table read from the bundled bold font, with a script to regenerate it and
  a test that it matches the font (credit to the font's OFL licence kept).
- Tests: page tests for the new drawing, fallback, row height and both colour schemes; the existing
  colour test changes from "amber background" to "dot block".
- No change to the server, its JSON, deployment or upstream calls.
