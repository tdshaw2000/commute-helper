# Design

## Context

Greenfield repo. See `proposal.md` for why, the specs for behaviour, and
`openspec/explorations/2026-12-08-commute-helper.md` for API findings and the owner's decisions.
Constraints that shape the design:

- RTT free tier: 10 requests/min, Simple mode, Bearer auth with a **refresh token** that must be
  exchanged for ~20-minute access tokens. Real responses give service times **without** a UTC offset.
- TfL: `GET /Line/Mode/tube/Status`, `app_key` query parameter.
- The cloud dev environment can't reach RTT or TfL, so all automated tests run on fixtures.
- It must slot into the owner's existing Docker/GHCR deploy pattern later (follow-up change), so it
  is shaped like wca-records-analyser: one container, port 8000, `/healthz`, non-root, read-only FS.

## Goals / Non-Goals

**Goals:**
- Small, readable codebase with a clear seam between upstream adapters and display logic.
- Every behaviour in the specs testable without network, including time-of-day and DST cases.
- Safe by construction on rate limits and secrets.

**Non-Goals:**
- Deployment, CI publish, Caddy and basic auth (follow-up change).
- Persistence: no database; all state is in memory and rebuilt on restart.
- Multiple users, accounts or server-side preferences.
- Stations other than AYS and MYB (codes are configuration constants, but nothing else is built for it).

## Decisions

### 1. Layout: FastAPI app with adapters, services and a thin page

```
commute_helper/
  config.py        settings from env (pydantic-settings or plain os.environ), validated at startup
  clock.py         Clock protocol: now() -> aware datetime (UTC); SystemClock, FixedClock for tests
  direction.py     pure functions: direction_at(now), next_change_after(now)
  rtt/client.py    HTTP calls, token exchange, Version header        (adapter)
  rtt/models.py    parse RTT JSON -> Departure, CallingPoint         (pure)
  tfl/client.py    HTTP call with app_key                            (adapter)
  tfl/models.py    parse TfL JSON -> LineStatus view                 (pure)
  upstream.py      cache + single-flight + RTT rate budget           (shared)
  web.py           FastAPI routes: /, /api/departures, /api/calling-points/{id}, /api/tube, /healthz
  templates/index.html, static/app.js, static/app.css
```

Parsing and display decisions (delay, platform state, flags, severity order) live in pure functions
fed by fixtures; the HTTP clients are thin. *Alternative:* one module per panel doing fetch + format
together. Rejected: it couples tests to HTTP mocking.

### 2. Time handling

All internal times are timezone-aware. `zoneinfo.ZoneInfo("Europe/London")` converts for direction
and display. RTT timestamps: if a value has an offset, use it; if not, attach Europe/London (the real
data case). Time comes only from an injected `Clock`, never `datetime.now()` directly, so tests can
pin moments either side of 11:00 and the DST changes. *Alternative:* freezegun. Rejected: explicit
injection is clearer and doesn't patch globals.

### 3. Direction and the override live in the browser

The server computes the time-based direction and the next change point and returns both with every
departures response. The override is stored in the browser's `localStorage` as
`{direction, expiresAt}` where `expiresAt` is the server-provided next change point; the page sends
the wanted direction as `?direction=` when an override is active. This makes the override per device
(spec) and keeps the server stateless. *Alternative:* server-side override. Rejected: it would apply
to every device, which the owner didn't want.

### 4. RTT queries

- Departures: `GET /gb-nr/location?code=<from>&filterTo=<to>&timeWindow=120`, then take the first 6
  services by scheduled departure. 204 means none.
- Calling points: `GET /gb-nr/service?uniqueIdentity=<id>`, only on expand.
- Token: `GET /api/get_access_token` with the refresh token; keep `token` and `validUntil`; renew when
  less than 2 minutes remain; on a 401 from a data call, renew once and retry once.
- Always send `Version: <pinned date>`; the pinned value is the RTT version reported by `/api/info`
  when fixtures are recorded, kept in config.

### 5. Display rules (pure functions, fixture-tested)

- **Expected time**: `realtimeActual` if present, else `realtimeForecast`, else none ("No report"
  when `realtimeNoReport` is true or nothing realtime is present).
- **Delay** = expected − `scheduleAdvertised`, whole minutes; RTT's lateness fields are null until
  departure, so they are not used.
- **Platform**: `actual` → confirmed; else `forecast` or `planned` → not yet confirmed; else unknown.
  "Changed" when the shown platform differs from `planned`.
- **Cancelled**: `departure.isCancelled` or `displayAs == CANCELLED`.
- **Altered**: `displayAs` in `STARTS`/`TERMINATES`/`DIVERTED`, or the service's destination
  list no longer includes a stop at or beyond the commute destination (checked via the destination
  names; calling points are not fetched just for this).
- **Reasons**: `reasons[]` short text (long text when present) for delay or cancel.
- **Bus**: `scheduleMetadata.modeType == REPLACEMENT_BUS`.
- **Degraded**: `systemStatus.realtimeNetworkRail != OK` or `systemStatus.rttCore != OK`.

### 6. Tube severity order and colours

"Worst first" uses a fixed rank table keyed on `statusSeverity`, derived from TfL's
`/Line/Meta/Severity` list for mode `tube` (for example Closed / Suspended / Part Suspended before
Severe Delays before Reduced Service before Minor Delays). Unknown severities sort after known
disruptions but before Good Service. Line colours are a constant table from TfL's colour standard,
with a text colour per line chosen to pass WCAG AA (dark text on Circle yellow and H&C pink).
Lines are configured by TfL line id (`hammersmith-city,circle,metropolitan,central,jubilee`) in an
env var, so changing them is a config edit and a restart.

### 7. Cache, single-flight and the RTT budget

One in-process `UpstreamCache` keyed by resource (`departures:AYS:MYB`, `calling:<id>`, `tube`).
Each entry holds the last good value, its fetch time and any last error. A request either returns a
fresh-enough entry or awaits a single shared refresh (`asyncio.Lock` per key). RTT calls pass through
a sliding-window limiter (6 per 60 s, token exchanges included) and a `Retry-After` hold-off; if the
limiter refuses, the stale entry is returned with `stale: true`. Because refreshes only happen when a
page asks, a closed page costs nothing (spec: polled only while in use). *Alternative:* a background
poller. Rejected: it spends the budget when nobody is looking. Single process, so in-memory is enough;
run uvicorn with one worker.

Worst case per minute: departures 2 + token ~0.1 + calling points (expanding several trains) capped by
the limiter → never above 6.

### 8. Front end

Jinja renders the page shell; `app.js` (no framework) fetches `/api/departures` and `/api/tube` on
their intervals, renders rows with `textContent` (never `innerHTML` with upstream text, since TfL and
RTT text is untrusted), pauses on `visibilitychange`, and computes staleness from the response's
`fetchedAt` against the browser clock. Expandable rows are `<button aria-expanded>` controls. CSS is
one small file with a `prefers-color-scheme: dark` block; system font stack; no web fonts.

### 9. Tests and fixtures

- `tests/fixtures/rtt/`: the two recorded samples from the box (AYS morning, MYB with confirmed
  platforms), plus hand-written fixtures for cancelled, terminates short, diverted, bus replacement,
  degraded status, platform change, no-offset BST times, 204 and 429.
- `tests/fixtures/tfl/`: a recorded all-lines response (from the owner's browser or the box) plus
  hand-written ones for multi-status lines and unknown severities.
- Contract tests validate every fixture against `vendor/rtt-openapi.yml` and `vendor/tfl-swagger.json`
  (JSON Schema via `openapi-core`/`jsonschema`). The RTT spec is **known to be looser than reality**
  on time formats; the contract test checks structure, and the time-without-offset case is covered by
  its own unit test.
- HTTP clients tested with `httpx.MockTransport`; routes with FastAPI's `TestClient`; the page's
  layout and no-scroll requirement with a Playwright check at 390×844 and 320 widths (as
  scramble-challenge already does in CI).

### 10. Packaging

`pyproject.toml` with `uv`; Dockerfile on `python:3.12-slim`, non-root uid, `HEALTHCHECK` on
`/healthz`, `CMD uvicorn commute_helper.web:app --host 0.0.0.0 --port 8000`. A local `compose.yaml`
reads `.env` (git-ignored) for running against the real APIs on a machine that can reach them. CI
(GitHub Actions on hosted runners) runs ruff, pytest and the Playwright check on PRs; publishing and
deploying come in the follow-up change.

## Risks / Trade-offs

- [RTT spec drifts from reality, as with time offsets and `platform.forecast`] → Pin `Version`;
  record fresh fixtures from the box after deploy; keep parsing tolerant (missing fields → unknown,
  never a crash).
- [Free-tier budget exhausted by expanding many trains] → Limiter caps total at 6/min; calling points
  cached 2 min; a refused expand shows "try again shortly" rather than failing the panel.
- [Altered detection from destination names is approximate] → Uses RTT's explicit `displayAs` first;
  name matching only as a fallback; covered by fixtures; refine when real alteration data is recorded.
- [In-memory cache lost on restart] → First request after restart costs one call per resource; fine.
- [Browser clock wrong, skewing staleness] → Stale flag from the server still applies; client age is a
  secondary signal.
- [TfL line colours are hard-coded] → They change very rarely; one constant table.

## Migration Plan

Not applicable: new app. Deployment is the follow-up change.

## Open Questions

- Exact pinned RTT `Version` value: read from `/api/info` on the box when the first fixtures are
  recorded during implementation. Doesn't change the approach.
