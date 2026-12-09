# Proposal

## Why

The owner wants the train panel to look like a traditional UK station departure board: amber
dot-matrix lettering on black, with the confirmed platform still shown inverted. The choices behind
it were settled in the exploration of 2026-12-09 (project file
`explorations/2026-12-09-dot-matrix-train-board.md`, with phone-size mock-ups).

## What Changes

- The train list becomes an always-black board with amber lettering in an open-licensed dot-matrix
  font (Dot Matrix by Daniel Hart, SIL OFL), self-hosted. It stays black in light mode; the rest of
  the page (heading, toggle, Tube panel) still follows the device setting.
- One line per train, like a station board: time, destination, platform, status. Extra facts
  (delay minutes, platform change, reason, bus, altered) go on a second line beneath.
- Platform: confirmed = inverted (amber block, black digits); not yet confirmed = plain amber
  number (the dashed box and "not confirmed" note go); unknown = "-".
- Status is shown in words in amber only. The train panel's red and green go, and cancelled trains
  are not faded.
- Destinations use an agreed list of short names (for example "Marylebone", "Aylesbury VP"). Names
  are never cut short with "…"; a name that does not fit wraps.
- The board's top line shows the direction ("Aylesbury to Marylebone") and a clock that always
  shows the real current London time, ticking every second.
- No glow, no scrolling text, no animation.
- **BREAKING (look only):** the direction heading reads "Aylesbury to Marylebone" instead of
  "Aylesbury → Marylebone", because the font has no arrow.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `dashboard-page`: the high-contrast / dark-mode requirement allows the always-black train board;
  the direction heading wording changes.
- `train-departures`: adds the departure-board look, short destination names and the board clock;
  changes how platform states, delays and bus services are shown.

## Impact

- Front end: `commute_helper/templates/index.html`, `commute_helper/static/app.css`,
  `commute_helper/static/app.js`; new font files and their licence under `commute_helper/static/fonts/`.
- Server: one small addition, a short destination name in the trains JSON (keeps the name list
  testable in Python); the direction label wording.
- Tests: Python unit tests for short names; Playwright page checks for fit, wrapping, board colours
  in both modes and the clock.
- No change to the upstream calls, polling, auth or deployment. Rollback is a revert.
