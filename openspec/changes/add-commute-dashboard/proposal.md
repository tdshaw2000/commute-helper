# Proposal: add the commute dashboard

## Why

Checking a commute today means opening a train app for Aylesbury ↔ Marylebone and a separate Tube
status page. One compact page that shows both, picks the right direction by itself, and makes the
platform obvious saves that every day. The exploration
(`openspec/explorations/2026-12-08-commute-helper.md`) settled the APIs, the stack and the owner's
choices, so the app itself can now be specified.

## What Changes

- New single-page web app for one user, served by a small Python backend.
- Live train departures from Realtime Trains (RTT): up to 6 trains in the next 2 hours, with scheduled
  time, expected time, delay, destination, platform (confirmed / not yet confirmed / unknown), and
  clear flags for cancelled, altered and bus-replacement services. Calling points on demand.
- Direction picked from London time (Aylesbury → Marylebone before 11:00, the reverse from 11:00), with
  a manual toggle that lasts until the next automatic change.
- A permanent Tube status panel from the TfL Unified API: configurable lines, TfL line colours, a
  compact row for lines with Good Service, a row per disrupted line with an expandable reason, and the
  "Powered by TfL Open Data" attribution.
- A backend proxy that holds the API keys, exchanges the RTT refresh token for access tokens, caches
  responses, and keeps RTT usage well under the free tier's 10 requests/minute however many pages are
  open. "Last updated" times and a stale-data indicator on the page.
- A `/healthz` endpoint. Tests run against recorded and hand-made fixtures; contract tests check those
  fixtures against vendored copies of the RTT and TfL API specs.
- Runs locally in Docker. **Out of scope for this change:** deployment to the OCI box (CI publish,
  SSH deploy, Caddy site block and basic auth). That is a separate follow-up change.

## Capabilities

### New Capabilities

- `commute-direction`: which way the commute runs at a given moment, from London time and the manual
  override.
- `train-departures`: the next departures for the current direction and what each one shows,
  including platform state, delays, cancellations, alterations and calling points.
- `tube-status`: the status of the chosen Tube lines and how disruptions are presented and attributed.
- `upstream-access`: how the app talks to RTT and TfL: credentials, caching, rate limits, stale data
  and health reporting.
- `dashboard-page`: the single compact page: layout, refresh cadence, freshness indicators and the
  direction toggle.

### Modified Capabilities

None (no existing specs).

## Impact

- New code: Python package (FastAPI, uvicorn, httpx, Jinja2), one HTML template, one small JavaScript
  file, one stylesheet, a Dockerfile and a local `compose.yaml`.
- New dev tooling: `uv`, `ruff`, `pytest`, a JSON Schema / OpenAPI validator for contract tests.
- Vendored API specs: the RTT OpenAPI 3.1 spec and the TfL Swagger 2.0 document, with the date they
  were taken.
- External services: RTT (`data.rtt.io`, free tier, refresh token) and TfL (`api.tfl.gov.uk`,
  `app_key`). Credentials come from environment variables only.
- `CLAUDE.md` gets real lint and test commands for the reviewer.
- No change to other repos in this change. The follow-up deployment change will touch
  scramble-challenge's shared Caddyfile.
