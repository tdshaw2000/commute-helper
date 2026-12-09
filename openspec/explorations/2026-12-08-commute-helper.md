# Exploration: personal commute helper

Date: 2026-12-08, updated 2026-12-09 with the owner's decisions (§0). Status: **exploration only, awaiting owner review.** No proposal, no code.

Goal: one page, for one user, showing live Chiltern trains between Aylesbury (AYS) and London
Marylebone (MYB) next to TfL Tube status, served by a small proxy that holds the API keys.

---

## 0. Decisions so far (owner, 2026-12-08/09)

These override the options and recommendations further down (§4, §6, §7, §8 are kept as the
options that were considered).

| Topic | Decision |
|---|---|
| Server | OCI A1.Flex (2 OCPU, 12 GB), Ubuntu 24.04, **aarch64**, Always Free. Shared with the owner's other apps. |
| Stack | **Python**: FastAPI + uvicorn, one Jinja page, a small plain-JavaScript file that polls JSON. Same tooling as wca-records-analyser (uv, ruff, pytest). No front-end framework or build step. |
| Deploy | **Copy the owner's existing pattern** (puzzle-trainer / wca-records-analyser): CI on GitHub-hosted runners → multi-arch image to public GHCR → deploy job SSHes with a key forced to `~/apps/commute-helper/deploy-launcher.sh` → `deploy/run_deploy.sh` → `pull_deploy.py` (pin digest in `/srv/commute-helper/.env`, wait for `/healthz`, roll back on failure). No self-hosted runner, because the repo will be public. **Docker, not systemd.** |
| Caddy | A site block in the shared Caddyfile in scramble-challenge's `edge/`, app reached as `commute-helper:8000` on the `scramble-challenge-edge` network; reference copy kept in this repo at `deploy/caddy/commute-helper.caddy`. |
| Address | `commute.tds-hub.duckdns.org` (DuckDNS wildcard under an existing name; verified it resolves to the box). |
| Access | **Caddy basic auth**, public. The box already blocks repeated bad requests. The bcrypt hash comes from `~/apps/caddy/.env`, not the public Caddyfile. |
| Secrets | `RTT_REFRESH_TOKEN`, `TFL_APP_KEY` in `/srv/commute-helper/.env` (0600, never committed, never sent to the browser). |
| RTT token | Owner holds a **refresh token** (verified). The app exchanges it at `/api/get_access_token`; access tokens last ~20 min, so it renews before `validUntil`. |
| Trains | Up to **6** trains in the **next 2 hours** (`timeWindow=120`, verified to work on the free tier). Fewer is normal: 08:08–10:08 had only 4. |
| Direction | London time 00:00–10:59 AYS→MYB, 11:00–23:59 MYB→AYS, every day including weekends and bank holidays. Empty window shows "No trains in the next 2 hours". |
| Toggle | Manual override lasts **until the next automatic change** (next 11:00 or midnight), on that device. |
| Tube lines | Default Hammersmith & City, Circle, Metropolitan, Central, Jubilee; a server config option shows/hides any tube line. |
| Tube panel | Good Service lines in **one compact row** of coloured line names with a tick; each disrupted line gets its own row with its status, tap to read the reason. |
| Attribution | "Powered by TfL Open Data", linked to TfL. |
| Look | One clean, high-contrast style (no theme picker); dark mode follows the device. **Compact**: readability over looks, as little scrolling as possible. |
| Repo | Owner will make it public. |

### What real RTT data showed (AYS→MYB, 2026-12-09 08:08, free tier)

- `timeWindow=120` accepted; `systemStatus` both `OK`.
- **Service times carry no UTC offset** (`"2026-12-09T08:14:00"`), although the spec says UTC or offset
  and `query.timeFrom` does have one. They are London local time and must be parsed as
  `Europe/London`, or every time is an hour out in summer.
- `locationMetadata.platform` was `{"planned": "3", "forecast": "3"}` with no `actual`, even 6 minutes
  before departure. The spec says `forecast` is "not currently used"; it is populated.
- **Confirmed at Marylebone (MYB→AYS, 2026-12-09 09:00 and 09:19):** before the train is in,
  platform is `{"planned": "5", "forecast": "5"}`; once it is at the platform it becomes
  `{"planned": "5", "actual": "5"}` (`forecast` disappears) and `temporalData.status` is `AT_PLATFORM`.
  Rule: `actual` present = **confirmed**; else `forecast` or `planned` = **not yet confirmed**;
  none = **unknown**. Trains wait at Marylebone a long time, so the 09:56 was confirmed 37 minutes out.
- `filterTo=AYS` includes trains running on to Aylesbury Vale Parkway, which is correct: they call
  at Aylesbury. The page shows the train's real destination.
- The raw response is saved on the box (`~/rtt-sample.json`, `~/rtt-sample-myb.json`) for use as a recorded fixture.

## 1. Realtime Trains (RTT) API — what the spec actually says

Source read: `realtimetrains/api-specification`, `specification/main.yml` (OpenAPI 3.1.1, info
version "2.0"; CHANGELOG latest entry 2026-12-02), plus the README and RTT's developer pricing page.

**Server and auth**

- Base URL: `https://data.rtt.io`. The old `api.rtt.io` is closed. The legacy
  `secure.realtimetrains.co.uk` no-cost access is switched off on **31 Dec 2026**, so we must use
  the new API from day one.
- Auth is `Authorization: Bearer <token>`. Signup at https://api-portal.rtt.io gives *either* a
  long-life access token *or* a long-life refresh token. With a refresh token the proxy must call
  `GET /api/get_access_token` (refresh token as bearer) and use the returned `token` until
  `validUntil`. The proxy should support both; which one you get decides how much of that we build.
- RTT's terms say tokens must never be in a distributable/user-side app and must be proxied
  server-side, or they will be revoked. That matches your proxy plan.
- `GET /api/info` returns the API version and the token's entitlements. Useful as a startup /
  health check.
- **Versioning:** the API serves the *latest* version unless you send a `Version: YYYY-MM-DD`
  header (or `version` query param). We should pin a version so the response shape can't drift
  under the contract tests.

**Free tier (confirmed on realtimetrains.co.uk/about/developer)**: £0, up to **10 requests/min**,
"Simple mode" only (no `detailed`), 14 days history, non-commercial. Every response carries
`X-RateLimit-Limit-<Minute|Hour|Day|Week>` and `X-RateLimit-Remaining-<...>`; going over returns
`429` with `Retry-After`.

**Departures AYS -> MYB**

Endpoint: `GET /gb-nr/location` (Network Rail flavour; the generic `/rtt/location` is the same
but needs namespaced codes like `gb-nr:AYS`).

```
GET /gb-nr/location?code=AYS&filterTo=MYB&timeWindow=180      (before 11:00)
GET /gb-nr/location?code=MYB&filterTo=AYS&timeWindow=180      (from 11:00)
```

- `filterTo` = "trains subsequently calling at" a location; `filterFrom` also exists. This picks up
  trains via both routes (Amersham and High Wycombe).
- Time window: `timeFrom` defaults to now and the window defaults to **60 minutes**. Off-peak
  Aylesbury has only a couple of London trains an hour, so 60 minutes will often give fewer than
  5–6 trains. We need `timeWindow` (e.g. 180) or `timeTo`. The spec warns time-window features
  "may be limited by your authorisation token", so this must be verified with a real free token.
- `timeFrom` without an offset is taken as the location's local time (London). We should send
  explicit offsets anyway.
- `200` with `services[]`, **`204` when there are none** (late night), `400` for a bad query.
- Top-level `systemStatus` (`realtimeNetworkRail`: OK / REALTIME_DATA_LIMITED / REALTIME_DATA_NONE;
  `rttCore`: OK / REALTIME_DEGRADED / SCHEDULE_ONLY) tells us when live data is degraded. Worth
  showing as a warning.

**How the fields map to what you want on screen** (per service in `services[]`):

| You want | Where it is |
|---|---|
| Scheduled time | `temporalData.departure.scheduleAdvertised` (public timetable). `scheduleInternal` is the working timetable, not for display. |
| Expected time | `temporalData.departure.realtimeForecast`; once departed, `realtimeActual`. `realtimeEstimate` needs a paid entitlement, so not on free tier. `realtimeNoReport: true` means no live report yet. |
| Delay | `realtimeAdvertisedLateness` is **null until there is an actual time**, so for future trains we compute delay = forecast − scheduleAdvertised ourselves. |
| Platform | `locationMetadata.platform.{planned, actual}` (strings). `forecast` is documented as "not currently used". |
| "Platform not yet confirmed" | Best reading: `planned` set but `actual` empty = provisional; neither set = unknown. **Needs checking against real data**, see open questions. |
| Cancelled | `temporalData.departure.isCancelled`, `cancellationReasonCode`, and `temporalData.displayAs = CANCELLED`. |
| Altered | `displayAs` = `STARTS` / `TERMINATES` / `DIVERTED`; `destination[]` differs from the planned one; `reasons[]` (`type` DELAY/CANCEL, `shortText`, `longText`). |
| Destination | `destination[]` (array: a train can have more than one), each with `location.description`. |
| Bus replacement | `scheduleMetadata.modeType` = `REPLACEMENT_BUS`. Worth flagging. |
| Train id for calling points | `scheduleMetadata.uniqueIdentity` (e.g. `L01525:2025-10-26` style) |
| Live position | `temporalData.status` (APPROACHING, AT_PLATFORM, DEPARTING...) — optional extra. |

The spec says all times are ISO 8601 / RFC 3339 with UTC or an offset. **Real data disagrees for service times** (no offset, London local); see §0.

**Calling points:** the location line-up only carries origin and destination. Full calling points
need `GET /gb-nr/service?uniqueIdentity=...` — **one extra request per train**. On a 10/min budget
we can't prefetch them for 6 trains every 30 s, so they should be fetched only when you expand a
row, and cached.

**Not in the spec:** anything about attribution/branding requirements for RTT data. Worth a look at
RTT's T&Cs (https://www.realtimetrains.co.uk/legal/) before we ship.

## 2. TfL Unified API — confirmed against the live API

Read live today (anonymously) from `https://api.tfl.gov.uk/Line/Mode/tube/Status` and the Swagger
doc at `/swagger/docs/v1`.

- Operation `Line_StatusByMode`: `GET /Line/Mode/{modes}/Status`, optional `detail` (bool) and
  `severityLevel`. Returns an array of `Line`. There's also `/Line/{ids}/Status` if we only want some
  lines, but fetching all 11 tube lines and filtering in our proxy is simpler and costs the same.
- **Auth:** Swagger still declares *both* `app_key` and `app_id` as query-param API keys. As you
  said, we send only `app_key`. Anonymous calls also work (I made them), but the key gets the
  documented limit of 500 calls/min per feed.
- **Response shape** (trimmed):

```
Line          { id: "bakerloo", name: "Bakerloo", modeName: "tube",
                lineStatuses: [LineStatus], disruptions: [], created, modified, ... }
LineStatus    { statusSeverity: 6, statusSeverityDescription: "Severe Delays",
                reason?: "Bakerloo Line: No service between ...",
                validityPeriods: [{ fromDate, toDate, isNow }],
                disruption?: { category, categoryDescription, description, ... } }
```

- Gotchas seen in today's real data:
  - A line can have **more than one** `lineStatuses` entry at once (Bakerloo had "Severe Delays"
    *and* "Part Suspended"). The UI must show all of them, worst first.
  - `reason` is absent for "Good Service"; `lineId` is also missing on Good Service entries.
  - Every object carries .NET `$type` fields; ignore them.
  - Severity numbers aren't a clean scale (10 = Good Service, 9 Minor Delays, 6 Severe Delays,
    3 Part Suspended, ...). Use `/Line/Meta/Severity` as the reference when we write the ordering.
- **Line colours** aren't in the API. They come from TfL's design standards and get hard-coded.
- **Attribution — this conflicts with your brief.** TfL's current Transport Data Service terms
  (tfl.gov.uk/corporate/terms-and-conditions/transport-data-service) ask for the statement
  **"Powered by TfL Open Data"**, not "Information supplied by Transport for London". They also ask
  for an Ordnance Survey statement; that's about map/geographic data, which a status panel doesn't
  use, but you may want to include it anyway. See open questions.

## 3. What this cloud environment can and can't reach

| Target | From the cloud container | Notes |
|---|---|---|
| `raw.githubusercontent.com` | ✅ | How I read the RTT spec. |
| `github.com` pages, `codeload` | ❌ 403 | Only raw files work for other repos. |
| npm, PyPI, Go module proxy | ✅ | Building and testing with dependencies works. |
| `data.rtt.io`, `api-portal.rtt.io` | ❌ | No RTT calls possible from the cloud. |
| `api.tfl.gov.uk`, `tfl.gov.uk` | ❌ | No TfL calls possible from the cloud. |
| Your computer's Claude browser | ✅ TfL | I read live TfL data and the Swagger through it. I did **not** use it for RTT, because a token must never go into a browser. |

**Your plan (mocks/fixtures behind an interface, contract tests from the specs, real calls verified on
OCI after deploy) is right.** I'd add five things:

1. **Vendor the specs** (RTT `main.yml`, TfL Swagger) into the repo at a known date and run the
   contract tests against those copies, so a spec change shows up as a deliberate diff.
2. **Pin the RTT `Version` header** to the version the fixtures were recorded with.
3. **Hand-made edge-case fixtures.** A recorded morning won't contain a cancellation, a terminates-short,
   a bus replacement, a `204`, a `429` or a degraded `systemStatus`. We write those by hand from the spec.
4. **Record real fixtures from the box.** A small `record-fixtures` command run once on the OCI VM
   (where the token lives) captures real RTT responses; we review them and commit them. TfL fixtures can
   be captured the same way, or through your browser as I did today.
5. **Post-deploy smoke check.** A `/healthz` that reports when each upstream last succeeded, so
   "deployed" means "talking to RTT and TfL", not just "process running".

## 4. Stack options (options considered; see §0 for the decision)

The backend is small: two upstream adapters, a cache, a rate limiter, a clock, and one JSON endpoint
per panel. The front end is one page that polls and renders. No database.

| | A. Go + vanilla JS | B. Node/TypeScript + vanilla TS | C. Python (Starlette/FastAPI) + htmx |
|---|---|---|---|
| Runtime on box | None: one static binary (cross-compile for arm64 or amd64) | Node 22 must be installed and kept patched | Python + venv on the box |
| Deps | Stdlib covers HTTP, JSON, time zones, embedding static files | Fastify or `node:http`, esbuild, vitest | Starlette/FastAPI, httpx, uvicorn, pytest |
| Contract tests | `kin-openapi` (OpenAPI 3.1 support is partial; may need to convert or validate with JSON Schema) | `ajv` + an OpenAPI loader; good 3.1 support | `openapi-core` / `jsonschema` |
| Time zones / injectable clock | `time.LoadLocation("Europe/London")` with embedded tzdata; pass a `func() time.Time` | `Intl` + a small helper, or a library like Luxon; inject a `now()` | `zoneinfo`; inject `now()` |
| One language front and back | No (Go + JS) | **Yes** | No (htmx means almost no JS) |
| Deploy story | Copy one file, restart | Ship `dist/` + `node_modules` or bundle | Ship code + lock file, build venv |

**Recommendation: A (Go + plain HTML/CSS/JS, no front-end build step).** For a personal tool on a
small VM, a single binary with the page embedded is the simplest thing to deploy, update and roll
back, and it needs nothing installed on the box. The front end is thin because the proxy returns
data already shaped for the screen (times formatted, delay computed, platform state decided), so
the JS just renders and polls. B is a close second if you'd rather have one language everywhere and
better OpenAPI 3.1 tooling.

**Clock and the 11:00 switch (any stack):** inject the clock; compute "London wall time" from it;
direction = AYS→MYB if London time < 11:00 else MYB→AYS. DST changes happen at 01:00/02:00, so
11:00 is never ambiguous, but the UTC instant of the switch moves (11:00Z in GMT, 10:00Z in BST).
Tests should cover 10:59:59 / 11:00:00 on both sides of the 29 Mar 2026 and 25 Oct 2026 changes,
plus the clocks-change days themselves.

## 5. Proxy, caching and the RTT budget

Requests to upstreams are driven by a cache, never by the number of open tabs:

- One in-flight upstream request per key (single-flight). Every browser reads the cache.
- Departures: TTL ~30 s → at most **2 RTT calls/min** for the active direction.
- Calling points: fetched only on expand, cached per train for ~2 min.
- A global RTT token bucket of **6/min** (leaving 4/min headroom under 10). If it's empty, serve the
  cached value marked stale instead of calling RTT.
- On `429`, obey `Retry-After` and serve stale. Track `X-RateLimit-Remaining-Minute`.
- Only poll upstream while a browser has asked recently (e.g. in the last 2 min), so a closed laptop
  costs nothing.
- Every response to the browser carries `fetchedAt` and `stale: true/false`; the page shows
  "last updated" and turns the panel amber when data is older than ~2× its refresh interval.
- TfL: TTL 60–90 s. Way under its limits.
- Keys come from the environment (see §7) and are only ever used server-side. The page never sees them.

## 6. Deployment to OCI (options considered; see §0 for the decision)

**Getting the build onto the box**

| | GitHub Actions deploys over SSH | Box pulls GitHub Releases | GitHub Actions deploys over Tailscale SSH |
|---|---|---|---|
| Inbound access | Port 22 open to GitHub's (large, changing) runner IP ranges | None | None (runner joins your tailnet as an ephemeral node) |
| Secrets in GitHub | SSH deploy key + host key | None, but the box needs a read-only token for a private repo | Tailscale OAuth client secret |
| Visible deploy result | Yes, the Actions run | No; needs its own reporting | Yes, the Actions run |
| Rollback | Re-run old workflow or keep previous binary | Point the symlink back | Same as SSH |

**Recommendation: build in GitHub Actions, deploy over Tailscale SSH** if you choose Tailscale for
access (§8). You get a visible, green-or-red deploy run (which the repo's review loop expects to
follow after merge), with no public SSH port. If you choose basic auth instead, I'd go with the
pull model so SSH stays closed to the internet.

On the box, either way: `/opt/commute-helper/releases/<version>/` with a `current` symlink, so
rollback is one command.

**systemd:** a `commute-helper.service` running as a dedicated unprivileged user, bound to
`127.0.0.1:<port>`, `Restart=on-failure`, plus hardening (`NoNewPrivileges`, `ProtectSystem=strict`,
`ProtectHome`, `PrivateTmp`, `DynamicUser` or a fixed user).

**Caddy:** reverse proxy to `127.0.0.1:<port>`.

- Public + basic auth: Caddy gets a Let's Encrypt certificate for your domain. Needs a domain/DNS
  name and ports 80 and 443 open.
- Tailscale: Caddy can fetch the `*.ts.net` certificate from the local Tailscale daemon
  automatically (needs MagicDNS and HTTPS enabled in the tailnet). `tailscale serve` can do the same
  job without Caddy; we'd keep Caddy because you asked for it and it keeps the option to go public later.

**OCI gotchas**

- **Two firewalls.** The VCN security list (or an NSG) must allow ingress, *and* the OS firewall must too.
- **Ubuntu images** ship iptables rules in `/etc/iptables/rules.v4` that end the INPUT chain with a
  REJECT. A new ACCEPT for 80/443 must be **inserted before** that REJECT, not appended, then saved with
  `netfilter-persistent save`. Don't turn on `ufw` on top of it.
- **Oracle Linux images** use `firewalld` instead (`firewall-cmd --permanent --add-service=https`).
- With **Tailscale only**, you open *nothing* for the app. Optionally allow UDP 41641 for direct
  (non-relayed) connections.
- **Always Free reclaim:** Oracle may reclaim Always Free instances it considers idle (CPU, network and,
  on A1, memory use below about 20% over 7 days; check the linked page for the exact rule). A commute app won't keep a VM busy. If this is a free-tier box,
  worth knowing; upgrading the account to Pay As You Go avoids it.
- **CPU architecture:** Ampere A1 shapes are arm64; E2 micro shapes are amd64. Affects the build
  target only.

## 7. Secrets (options considered; see §0 for the decision)

- Keys (`RTT_TOKEN`, `TFL_APP_KEY`) live on the box in `/etc/commute-helper/env`, `root:root 0600`,
  loaded with systemd `EnvironmentFile=` — or better, systemd `LoadCredential=` so they aren't in
  the process environment. Never in the repo, never in GitHub, never in the page.
- `.gitignore` covers `.env*`. A CI check can grep for anything that looks like a key.
- Basic-auth password (if chosen) is stored only as a bcrypt hash in the Caddyfile.

## 8. Access control (options considered; see §0 for the decision)

| | Caddy basic auth (public) | Tailscale, no public port |
|---|---|---|
| Exposure | Login prompt on the public internet; bots will find it | Nothing listening publicly |
| Devices | Any browser, anywhere | Each device needs the Tailscale app and to be signed in |
| Needs | Domain name, ports 80/443 open, strong password | Tailscale account (free tier is fine), MagicDNS + HTTPS |
| Phone use | Works; browser may forget the credentials | Works well once the app is installed |
| Work laptop | Works | May be blocked by employer policy |

**Recommendation: Tailscale**, unless one of the devices you'll check it on can't run Tailscale
(e.g. a locked-down work laptop). It removes the whole public attack surface and also solves deploy
access (§6).

## 9. Suggested capability breakdown

Each becomes a spec under `openspec/specs/<name>/`:

1. **`commute-direction`**: London-time 11:00 switch from an injected clock; manual override until the
   next automatic change; DST behaviour (tests either side of the March and October changes).
2. **`train-departures`**: RTT adapter (refresh-token exchange, pinned `Version`, London-local time
   parsing) and the display model: up to 6 trains in 2 hours, scheduled/expected/delay, platform
   confirmed / not yet confirmed / unknown, cancelled/altered/bus-replacement flags, reasons,
   on-demand calling points, degraded-data warning, empty state.
3. **`tube-status`**: TfL adapter, configurable lines, multiple statuses per line, severity order,
   line colours, compact good-service row, expandable reasons, attribution.
4. **`upstream-proxy`**: caching, single-flight, RTT rate budget (well under 10/min), 429 handling,
   stale serving, demand-driven polling, `/healthz`, secrets never leaving the server.
5. **`dashboard-ui`**: one compact high-contrast page, refresh cadence, "last updated", stale
   indicator, direction toggle, phone-first.
6. **`deployment`**: Docker image, GHCR publish, forced-command SSH deploy, pull deploy with
   health check and rollback, Caddy site block with basic auth, secrets on the box.

Basic auth is small enough to live inside `deployment` rather than its own spec.

Suggested order of changes: first change = 1–5 (a working app against fixtures, runnable locally);
second change = 6 (getting it onto the box, then recording more real fixtures there).

## 10. Open items

1. **Always Free reclaim:** the box hosts several apps; owner to confirm it has never been flagged
   as idle. Not a design question for this app.
2. **RTT attribution:** check RTT's legal page for any attribution requirement before shipping.

## Sources

- RTT spec: https://raw.githubusercontent.com/realtimetrains/api-specification/main/specification/main.yml
  and README/CHANGELOG in the same repo
- RTT tiers: https://www.realtimetrains.co.uk/about/developer/
- TfL live status: https://api.tfl.gov.uk/Line/Mode/tube/Status ; Swagger: https://api.tfl.gov.uk/swagger/docs/v1 ;
  severities: https://api.tfl.gov.uk/Line/Meta/Severity
- TfL terms: https://tfl.gov.uk/corporate/terms-and-conditions/transport-data-service
- OCI Ubuntu iptables: https://blogs.oracle.com/developers/post/enabling-network-traffic-to-ubuntu-images-in-oracle-cloud-infrastructure
- OCI Always Free reclaim: https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm
- Caddy + Tailscale certs: https://tailscale.com/kb/1190/caddy-certificates
