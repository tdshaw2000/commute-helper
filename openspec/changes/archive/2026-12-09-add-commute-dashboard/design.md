# Design

## Context

Greenfield repo. See `proposal.md` for why, the specs for behaviour, and
`openspec/explorations/2026-12-08-commute-helper.md` for API findings and the owner's decisions.
Constraints that shape the design:

- RTT free tier: 10 requests/min, Simple mode, Bearer auth with a **refresh token** that must be
  exchanged for ~20-minute access tokens. Real responses give service times **without** a UTC offset.
- TfL: `GET /Line/Mode/tube/Status`, `app_key` query parameter.
- The cloud dev environment can't reach RTT or TfL, so all automated tests run on fixtures.
- It deploys with the owner's existing Docker/GHCR pattern (tdshaw2000/puzzle-trainer and
  wca-records-analyser), so it is shaped the same: one container, port 8000, `/healthz`, non-root,
  read-only FS, on the shared `scramble-challenge-edge` network behind the shared Caddy.

## Goals / Non-Goals

**Goals:**
- Small, readable codebase with a clear seam between upstream adapters and display logic.
- Every behaviour in the specs testable without network, including time-of-day and DST cases.
- Safe by construction on rate limits and secrets.

**Non-Goals:**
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
`/healthz`, `CMD uvicorn commute_helper.web:app --host 0.0.0.0 --port 8000 --workers 1`. A local
`compose.yaml` reads `.env` (git-ignored) for running against the real APIs on a machine that can
reach them.

### 11. Deployment: copy puzzle-trainer's mechanism

Reuse puzzle-trainer's files nearly verbatim, renamed, because they are proven on this server and the
owner already knows how to operate them:

| Piece | Where it runs | Role |
|---|---|---|
| `ci.yml` jobs `test` → `image` → `publish` → `deploy` | GitHub-hosted runners | test on PRs and `main`; on `main` push `ghcr.io/tdshaw2000/commute-helper:main` and `:sha-<commit>` (amd64 + arm64 via QEMU), then SSH to the server |
| `~/apps/commute-helper/deploy-launcher.sh` | server, forced command of the deploy key | `git reset --hard origin/main` on `~/apps/commute-helper/repo`, then exec `deploy/run_deploy.sh` |
| `deploy/run_deploy.sh` | server | copy `deploy/` to `/srv/commute-helper/` (leaving `.env` and `bad-images`), run `pull_deploy.py` |
| `deploy/pull_deploy.py` | server, stdlib Python | pull `:main`; if the digest is new, pin `COMMUTE_IMAGE` in `.env`, `docker compose up -d --wait`, keep if healthy within 120 s, else roll back and add to `bad-images` |
| `deploy/compose.yaml` | server | project `commute-helper`; service `web`, no ports, `read_only`, tmpfs `/tmp`, `mem_limit: 128m`, `env_file: .env`, network `scramble-challenge-edge` alias `commute-helper` |
| `deploy/caddy/commute-helper.caddy` | reference copy | the block added to scramble-challenge's `edge/Caddyfile` |

The `deploy` job uses `concurrency: deploy-commute-helper, cancel-in-progress: false`, as the other
apps do, so two quick merges can't run the launcher at once.

**Caddy block** (in scramble-challenge's `edge/Caddyfile`, with `COMMUTE_SITE_ADDRESS`,
`COMMUTE_BASIC_AUTH_USER` and `COMMUTE_BASIC_AUTH_HASH` passed through `edge/compose.yaml` from
`~/apps/caddy/.env`):

```
{$COMMUTE_SITE_ADDRESS} {
	encode zstd gzip
	@health path /healthz
	handle @health {
		reverse_proxy commute-helper:8000
	}
	handle {
		basic_auth {
			{$COMMUTE_BASIC_AUTH_USER} {$COMMUTE_BASIC_AUTH_HASH}
		}
		reverse_proxy commute-helper:8000
	}
}
```

Defaulting `COMMUTE_SITE_ADDRESS` to a bare port in `edge/compose.yaml` (as the other apps do) keeps
scramble-challenge's CI smoke test from attempting a real certificate.

**Failed-login bans (fail2ban).** The server's fail2ban only has the `sshd` jail (checked
2026-12-09), and Caddy logs to Docker, so nothing currently sees wrong passwords. Add, alongside the
Caddy block in scramble-challenge's `edge/`:

- a `log` block in the commute site writing JSON access logs to `/var/log/caddy/access.log`, a host
  directory bind-mounted into the Caddy container, with size-based rotation;
- `edge/fail2ban/filter.d/caddy-auth.conf` matching JSON lines with `"status":401` and capturing
  `remote_ip`;
- `edge/fail2ban/jail.d/caddy-auth.local`: `maxretry = 5`, `findtime = 10m`, `bantime = 1h`,
  `port = http,https`, **`chain = DOCKER-USER`**. Traffic to a published Docker port never passes
  the host's `INPUT` chain, so a ban there would have no effect.

Docker's default iptables NAT keeps the real client address, so `remote_ip` is the attacker's IP, not
a Docker one. Only the commute site logs, so other apps are unaffected until they opt in.
*Alternative:* Caddy rate-limiting plugin. Rejected: needs a custom Caddy build, which the shared
stack doesn't use.

**Address:** `commute.tds-hub.duckdns.org` resolves through DuckDNS's wildcard under `tds-hub`, so
Caddy's normal HTTP-01 challenge works; no new DuckDNS name is needed.

**Secrets on the server:** `/srv/commute-helper/.env` (0600; `RTT_REFRESH_TOKEN`, `TFL_APP_KEY`,
`TUBE_LINES`, `RTT_API_VERSION`, plus `COMMUTE_IMAGE` written by `pull_deploy.py`), and the two
basic-auth values in `~/apps/caddy/.env`. The hash is produced with
`docker compose exec caddy caddy hash-password`.

*Alternatives considered:* systemd service with Caddy on the host (the original brief), Tailscale
instead of basic auth, and pull-based deploys from a timer. All dropped in favour of matching the
owner's existing apps (exploration §0, §6).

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
- [bcrypt hashes contain `$`, which Docker Compose can try to interpolate in `.env`] → Wrap the hash
  in single quotes in `~/apps/caddy/.env`; the runbook says so and `caddy validate` catches a mangled
  hash before reload.
- [Adding the Caddy block recreates the shared Caddy container] → A few seconds' downtime for all apps
  on the first setup only; later Caddyfile edits use `caddy reload`.
- [Basic auth exposes a login prompt publicly] → bcrypt hash, long password, and a fail2ban jail on
  repeated 401s; `/healthz` is the only unauthenticated path and holds no data.
- [A fail2ban jail on the wrong chain silently does nothing] → The live check (task 9.7) bans a test IP
  and confirms requests from it are dropped, then unbans it.
- [The owner locks themselves out] → 5 tries in 10 minutes is generous; the runbook gives
  `sudo fail2ban-client set caddy-auth unbanip <ip>`.

## Migration Plan

First deploy, following the runbook (`docs/runbook.md`, modelled on puzzle-trainer's):

1. Merge the app PR. `publish` pushes the image; `deploy` fails because the server isn't set up yet
   (expected, as with the other apps).
2. On the server: clone to `~/apps/commute-helper/repo`, install the launcher beside it, create
   `/srv/commute-helper/` and its `.env` with the real keys.
3. Create a dedicated deploy key, restrict it in `authorized_keys` to the launcher, add
   `DEPLOY_HOST` and `DEPLOY_SSH_KEY` to the repo's secrets, delete the key files.
4. Make the GHCR package public; re-run the failed `deploy` job; it reports deployed.
5. Merge the scramble-challenge PR with the site block; on the server copy `edge/` files to
   `~/apps/caddy/`, create `/var/log/caddy`, add the three `COMMUTE_*` values to its `.env`,
   `docker compose up -d`, validate. Install the fail2ban filter and jail, `sudo systemctl reload
   fail2ban`, and check `sudo fail2ban-client status caddy-auth`.
6. Open the page, sign in, confirm live trains and Tube status; check `/healthz`; record fresh
   fixtures from the server.

**Rollback:** automatic for unhealthy images. By hand: pin an older digest in
`/srv/commute-helper/.env` and `docker compose up -d --wait web`. To take the app off the server
entirely: remove the Caddy block and reload, then `docker compose down` in `/srv/commute-helper`.
To remove the ban rule: delete the jail file and reload fail2ban.

## Open Questions


- Exact pinned RTT `Version` value: read from `/api/info` on the box when the first fixtures are
  recorded during implementation. Doesn't change the approach.
