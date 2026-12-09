# Tasks

## 1. Project setup

- [x] 1.1 Create `pyproject.toml` (Python 3.12; fastapi, uvicorn, httpx, jinja2; dev: pytest, ruff, playwright, openapi-core/jsonschema, pyyaml) and `uv.lock`; verify `uv sync --frozen` succeeds
- [x] 1.2 Create the `commute_helper/` package skeleton from design §1 with a placeholder app; verify `uv run ruff check . && uv run ruff format --check .` and `uv run pytest` pass on the empty suite
- [x] 1.3 Fill in `CLAUDE.md`: project description, spec location, and the real lint and test commands; add `.env.example` listing `RTT_REFRESH_TOKEN`, `TFL_APP_KEY`, `TUBE_LINES`, `RTT_API_VERSION` with no values; verify `.env` is git-ignored
- [x] 1.4 Add GitHub Actions CI (hosted runners) running ruff and pytest on pull requests; verify it passes on the PR

## 2. Fixtures and contract tests

- [x] 2.1 Vendor the RTT OpenAPI spec and TfL Swagger doc under `vendor/` with a README noting source URLs and the date taken; verify both files load as YAML/JSON in a test
- [x] 2.2 Add the two recorded RTT samples (`~/rtt-sample.json`, `~/rtt-sample-myb.json`, copied from the box by the owner, HTTP status line removed) and a recorded TfL all-lines response under `tests/fixtures/`; verify they contain no tokens (test greps for `Bearer` and long token-like strings)
- [x] 2.3 Write hand-made RTT fixtures: cancelled with reason, terminates short, diverted, replacement bus, degraded system status, platform changed, BST times without offset, and TfL fixtures: multi-status line, unknown severity; verify each loads
- [x] 2.4 Contract tests: validate every fixture against the vendored schema for its endpoint; verify they pass and that a deliberately broken fixture fails

## 3. Clock and direction (commute-direction)

- [x] 3.1 Implement `Clock` (system and fixed) and `direction_at(now)` / `next_change_after(now)`; verify unit tests cover every scenario in `specs/commute-direction/spec.md` (GMT and BST switches, both DST change days, after midnight, weekend)
- [x] 3.2 Verify `next_change_after` returns 11:00 or 00:00 London correctly either side of both DST changes, with tests

## 4. RTT adapter and departures (train-departures, upstream-access)

- [x] 4.1 Implement RTT timestamp parsing (offset if present, otherwise Europe/London); verify with the no-offset BST fixture
- [x] 4.2 Implement departure parsing and display rules from design §5 (expected time, delay, platform state and change, cancelled, altered, bus, reasons, degraded); verify a test per scenario in `specs/train-departures/spec.md` using the fixtures
- [x] 4.3 Implement "up to 6 in 2 hours" selection and the empty state (including 204); verify tests for busy, quiet and empty
- [x] 4.4 Implement calling-point parsing from `/gb-nr/service`; verify with a hand-made service fixture
- [x] 4.5 Implement the RTT client: token exchange and renewal 2 minutes before expiry, one renew-and-retry on 401, pinned `Version` header, departures and service calls; verify with `httpx.MockTransport` tests, including that no token ever appears in log output

## 5. TfL adapter (tube-status)

- [x] 5.1 Implement the TfL client with optional `app_key`; verify via MockTransport that the key is sent as a query parameter when set and the call works without it
- [x] 5.2 Implement line filtering from `TUBE_LINES` (default five lines, configured order, warning on unknown ids), Good Service grouping, worst-first status ordering, and the line colour/text-colour table; verify tests for every scenario in `specs/tube-status/spec.md`, plus a test that each colour pair meets WCAG AA contrast

## 6. Shared cache and rate budget (upstream-access)

- [x] 6.1 Implement `UpstreamCache` with per-key single-flight, TTLs (departures 30 s, Tube 60 s, calling points 2 min) and last-good-value retention with stale flag and error text; verify concurrency test (many simultaneous requests → one upstream call) and failure-fallback tests
- [x] 6.2 Implement the RTT sliding-window limiter (6 per 60 s, token exchanges included) and `Retry-After` hold-off; verify with fixed-clock tests that a 7th call in a minute is refused and stale data is served, and that a 429 blocks calls for the Retry-After period
- [x] 6.3 Implement startup config validation (refuse to start without `RTT_REFRESH_TOKEN`, warn without `TFL_APP_KEY`); verify tests check the error names the variable and prints no secret

## 7. Web API and page (dashboard-page)

- [x] 7.1 Add routes `/api/departures?direction=`, `/api/calling-points/{id}`, `/api/tube`, `/healthz`; each data response carries `fetchedAt`, `stale` and the direction/next-change info; verify with TestClient tests, including that no response body contains a credential and `/healthz` makes no upstream call
- [x] 7.2 Build the Jinja page, `app.js` and `app.css`: train panel above Tube panel, prominent platform with confirmed/not-confirmed styling, flags, expandable calling points and reasons as `aria-expanded` buttons, "Updated HH:MM:SS", stale marking, direction toggle with `localStorage` override expiring at the server-given change point, refresh intervals paused while hidden, `textContent` only for upstream text, dark mode via `prefers-color-scheme`, "Powered by TfL Open Data" link; verify by running locally against fixtures served by a fake upstream
- [x] 7.3 Playwright tests: no scrolling at 390×844 with 6 trains and all-good Tube; no horizontal scroll at 320 wide; keyboard expand; toggle switches direction and survives reload; stale marking appears when data ages; verify they pass locally and in CI

## 8. Packaging and end-to-end check

- [x] 8.1 Add the Dockerfile (python:3.12-slim, non-root, `HEALTHCHECK` on `/healthz`, port 8000) and a local `compose.yaml` reading `.env`; verify `docker compose up` serves the page and the health check turns healthy
- [x] 8.2 Add a README section on running locally with fixtures and with real keys; verify the documented commands work as written

## 9. Deployment (deployment)

- [x] 9.1 Copy puzzle-trainer's `deploy/` mechanism, renamed for commute-helper: `deploy-launcher.sh`, `run_deploy.sh`, `pull_deploy.py` (image key `COMMUTE_IMAGE`), `compose.yaml` (no ports, read-only, tmpfs, 128m limit, `env_file`, edge network alias `commute-helper`); verify with unit tests for `pull_deploy.py` (new digest kept when healthy, rollback and `bad-images` when not, no-op when unchanged) and a test that parses `deploy/compose.yaml` and asserts no `ports` and the alias
- [x] 9.2 Extend `ci.yml` with `image` (build on PRs), `publish` (main only: amd64+arm64 to `ghcr.io/tdshaw2000/commute-helper:main` and `:sha-<commit>`) and `deploy` (main only, hosted runner, host-key pinning, `webfactory/ssh-agent`, `concurrency: deploy-commute-helper`); verify actionlint passes and a test asserts publish/deploy run only on `main`
- [x] 9.3 Add `deploy/caddy/commute-helper.caddy` (health path unauthenticated, everything else behind `basic_auth` from `{$COMMUTE_BASIC_AUTH_USER}`/`{$COMMUTE_BASIC_AUTH_HASH}`); verify `caddy validate` passes on it in CI with dummy values
- [x] 9.4 Write `docs/runbook.md` modelled on puzzle-trainer's: one-time setup, generating the bcrypt hash and quoting it in `.env`, secrets, everyday operations, rollback; verify every command in it against puzzle-trainer's working runbook
- [ ] 9.5 Open a PR on tdshaw2000/scramble-challenge adding the site block to `edge/Caddyfile` and `COMMUTE_SITE_ADDRESS` (bare-port default), `COMMUTE_BASIC_AUTH_USER`, `COMMUTE_BASIC_AUTH_HASH` (harmless dummy defaults, so the edge stack still starts in CI) to `edge/compose.yaml` and `edge/README.md`; verify its CI smoke test passes
- [ ] 9.6 In the same scramble-challenge PR: JSON access log for the commute site to a bind-mounted `/var/log/caddy/access.log`, plus `edge/fail2ban/` filter and jail (`caddy-auth`: 5 failures in 10 min, 1 h ban, `chain = DOCKER-USER`) and README install steps; verify with `fail2ban-regex` against sample 401 and 200 log lines (401 matches and captures the IP, 200 doesn't)
- [ ] 9.7 Owner does the one-time server and GitHub setup from the runbook (deploy checkout, launcher, `/srv/commute-helper/.env`, deploy key and secrets, public GHCR package, Caddy `.env` and reload, fail2ban jail install); verify the re-run `deploy` job reports deployed
- [ ] 9.8 Live check: unauthenticated request to `https://commute.tds-hub.duckdns.org/` gets 401; `/healthz` answers without credentials; after signing in the page shows live trains and Tube status; verify `/healthz` shows recent successful calls to both APIs; then trigger 5 failed logins from a test IP (e.g. a phone on mobile data), confirm it is banned and blocked, and unban it
- [ ] 9.9 Record real RTT and TfL responses on the server, add any that differ from the existing fixtures to `tests/fixtures/`, and pin `RTT_API_VERSION` to the value `/api/info` reports; verify the contract and parsing tests still pass with them

## Workflow follow-up

- Code PRs go through the reviewer loop in `CLAUDE.md`; OpenSpec docs are reviewed by the owner only.
- Archive this change once it is live on the server (group 9 done) and the owner is happy.
