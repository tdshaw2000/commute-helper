# Design

## Context

See proposal.md for why. Today `TUBE_LINES` (env) is parsed once at start-up into
`Settings.tube_lines`, and one `TubeStatusBuilder` built from it filters, groups and orders every
`/api/tube` response. The TfL client already fetches all tube lines in one call
(`/Line/Mode/tube/Status`) and the cache holds that raw payload for 60 seconds, so the set of lines
shown is purely a filter applied after the cache. The page polls `/api/tube` every 60 seconds and
already keeps one per-device setting in `localStorage` (the direction override).

## Goals / Non-Goals

**Goals:**
- Let the browser choose the lines per request, with no new server state and no extra TfL calls.
- Keep the grouping, worst-first ordering and colour logic on the server, where it is tested.
- Keep old cached pages working during a deploy.

**Non-Goals:**
- Server-side storage of the choice, accounts, or syncing between devices.
- Any change to the TfL request, cache, or request budget.

## Decisions

### 1. The browser sends its lines with each request: `GET /api/tube?lines=central,jubilee`

The page sends the saved ids as one comma-separated `lines` query parameter. The server parses it
like `TUBE_LINES` (trim, lower-case, de-duplicate), keeps only ids in the known `LINES` table, and
builds the view for those. No parameter means the server default set, so a page loaded before the
deploy keeps working. An empty value (`lines=`) means "no lines" and returns empty `good` and
`disrupted` lists.

*Alternatives:* (a) return every line and let `app.js` filter: moves grouping and ordering into
JavaScript and duplicates tested logic. (b) a POST to save the choice on the server: rejected by the
owner (per-device choice) and needs persistent storage. Unknown ids from the browser are ignored
silently, not logged: they come from the client, and logging them would let anyone fill the log.

### 2. One fixed display order

A canonical order replaces "the order configured": the five built-in defaults in today's order,
then the other six A to Z. It lives next to `LINES` in `tfl/models.py`. Any chosen set, whether
from the browser or `TUBE_LINES`, is sorted into it. This changes nothing visible for the default
set, and means the picker and the panel always agree.

### 3. The page gets the line list and default set from the server template

`index.html` is rendered with a small JSON blob (in a `<script type="application/json">` element,
which the existing CSP allows because it is not executed) holding each line's id, name, colour and
text colour, in the canonical order, plus the server's default ids. `app.js` builds the picker from
it, setting colours through `element.style` as the existing chips do (the CSP's `style-src 'self'`
blocks inline `style=` attributes in the HTML). One source of truth for names and colours; no extra
request.

### 4. Storage: one `localStorage` key

`commute.tubeLines` holds a JSON array of ids. Missing, unparsable, or not an array of strings
means "no saved choice" (server default applies, and no `lines` parameter is sent). An empty array
is a real choice (no lines). "Reset to defaults" removes the key. Ticking a box writes the key,
re-renders from the last data filtered locally for an instant response, and triggers a Tube
refresh so new lines appear from the server.

For the instant re-render: unticking can hide a line at once from the data already held; ticking
a new line shows it after the refresh returns (one cached request, normally well under a second).

### 5. Picker UI

A `<button aria-expanded aria-controls>` in the existing `.panel-head` row, styled as an outline
button so it does not compete with the blue direction toggle. The picker is a `<fieldset>` of
labelled checkboxes in two columns, rows at least 44 px, each label showing the line's coloured
chip. Focus moves into the list on open and back to the button on Done. Mock-up:
`explorations/tube-line-picker-mockup/` (project files).

## Risks / Trade-offs

- [Choice lost if browser data is cleared] → acceptable for a single user; it falls back to the
  defaults, and "Saved on this device" says where it lives.
- [Two devices disagree] → by design (owner's choice).
- [Query string varies per device, so responses differ] → `/api/tube` is already `no-store`, and the
  server cache is of the raw TfL payload, so there is no cache fragmentation.
- [Old page during deploy] → no `lines` parameter means default set, as today.

## Migration Plan

No data migration. Deploy as usual; `TUBE_LINES` keeps working as the default. Rollback is the
previous image; a saved `localStorage` key is then simply ignored.
