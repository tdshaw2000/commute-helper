# Proposal

## Why

The owner wants to choose which Tube lines the dashboard shows from the app itself. The first
exploration recorded this as "a server config option", so today the only way is the `TUBE_LINES`
environment setting on the server, and the page has no control for it. The choices behind this
change were settled in the exploration of 2026-12-09 (project file
`explorations/2026-12-09-tube-line-picker.md`, with phone-size mock-ups in
`explorations/tube-line-picker-mockup/`).

## What Changes

- The Tube panel heading gains a small "Lines" button. It opens, in place, a checklist of all 11
  Tube lines, each shown as its coloured line name, with a "Reset to defaults" link and a note that
  the choice is saved on this device. While open the button reads "Done" and closes the list.
- Ticking or unticking a line takes effect straight away; Done only closes the list.
- The choice is kept per device, in the browser. Nothing new is stored on the server, and phone and
  desktop are set separately.
- Lines appear in a fixed order: the five default lines in today's order, then any other chosen
  lines A to Z. There is no reordering.
- A device that has never chosen shows the server's default set: `TUBE_LINES` if set, otherwise
  Hammersmith & City, Circle, Metropolitan, Central and Jubilee (unchanged).
- Unticking every line is allowed: the panel then says "No lines chosen" and still shows the Lines
  button and the TfL attribution.
- The browser tells the server which lines it wants when it asks for Tube status. The server still
  makes one cached TfL call for all lines, so the number of TfL calls does not change.

Out of scope: storing the choice on the server or syncing it between devices; reordering lines;
the dark-mode Northern line chip noted in the exploration.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `tube-status`: the shown lines become the user's per-device choice (server setting is now only
  the default), with a fixed order; adds the in-panel line picker and the "No lines chosen" state.

## Impact

- `commute_helper/web.py`: `/api/tube` accepts an optional `lines` list; the page template gets the
  list of all lines (ids, names, colours) and the default set.
- `commute_helper/tfl/models.py`: building the view for a requested set of lines, in the fixed
  order; unknown ids ignored.
- `commute_helper/templates/index.html`, `static/app.js`, `static/app.css`: the Lines button,
  picker, `localStorage` key, and sending the chosen lines with each Tube poll.
- Tests: offline unit tests for the API parameter and ordering; page tests for the picker.
- No change to deployment, secrets, or the TfL request budget.
