# Design

## Context

See proposal.md for why. Today `platformCell` in `static/app.js` renders
`<span class="plat confirmed">3</span>`, and `app.css` gives `.plat.confirmed` a solid amber
background and black text, filling the 2em platform column. The rest of the board uses the bundled
"Dot Matrix" font (Daniel Hart, SIL OFL), in which every dot is 819 of 8192 units: dots are exactly
**0.1em apart**, capitals and digits are **7 dots tall**, and the bold digits are 6 dots wide
("1" is 4). The visible number is already `aria-hidden`, with a visually hidden "Platform 3,
confirmed" beside it.

## Goals / Non-Goals

**Goals:**
- Draw the confirmed platform only from dots that match the lettering's dots.
- Crisp at every phone size, zoom level and pixel density.
- No taller rows, no wider column, no change to what screen readers hear.

**Non-Goals:**
- Changing the font, the lettering, the server or the JSON.

## Decisions

### 1. Draw the block as an inline SVG of dots, not CSS behind text

The exploration tried lighting a CSS dot grid (a repeating radial gradient on the 0.1em grid)
behind black text. At phone sizes the browser places text and background a fraction of a pixel
apart, so amber slivers show through the digit. An SVG with one `<circle>` per lit dot, sized in em
(`width = cols × 0.1em`, `height = 1.1em`, `viewBox` in dot units), is exact at any size. It is built
with `document.createElementNS` (no inline `style` attribute, so the CSP is unaffected), filled with
the board's amber through CSS, and `aria-hidden="true"`; the visually hidden words stay as they are.

*Alternative:* option B from the exploration (a ring of lit dots around a real-text number) needs
no glyph table but was not the owner's choice.

### 2. Dot patterns come from the bundled bold font, committed as a small table

A constant at the top of `static/app.js` holds the bold font's 7-row dot
patterns for `0-9` and `A-Z`, as strings of `#` and `.`. `scripts/dot_glyphs.py` regenerates it
from `static/fonts/dot-matrix-bold.woff2` with fontTools (each dot contour's bounds divided by 819),
and a test asserts the committed table equals what the script reads from the font, so the two cannot
drift. The table credits the font and its licence (the OFL allows derived use; no Reserved Font Name
is declared).

### 3. Layout: size 2 from the exploration

Characters are placed side by side with one unlit column between them; the block adds a lit border
of 2 dots on every side. One bold digit gives 10 × 11 dots (1.0em × 1.1em); "12" gives 15 × 11.
At the board's largest row font (19 px) the block is about 21 px tall, inside the 44 px row, so the
row does not grow. The SVG sits centred in the existing `.platform` cell, `vertical-align: middle`.

### 4. Fallback: today's solid block

If the platform has a character not in the table (anything but `0-9`, `A-Z`), or the block would be
wider than 20 dots (the 2em column), `platformCell` renders today's `<span class="plat confirmed">`
with its solid amber background. It is still "inverted" and readable. Aylesbury (1-3) and
Marylebone (1-6) never hit this; it exists so an odd RTT value never breaks the row.

## Risks / Trade-offs

- [Inverse digits are harder to read than lit ones at 7 dots tall] → the owner chose this after
  seeing it on a phone screenshot; the 2-dot border and bold digit were picked to help. The owner
  checks it on their phone after deploy (task 3.2).
- [Table and font drift] → the font is vendored and pinned, and the table test fails if they differ.
- [Windows High Contrast / forced colours] → SVG fill is set by CSS; under `forced-colors: active`
  fill uses `CanvasText` so the block still shows. The words for screen readers are unchanged.
