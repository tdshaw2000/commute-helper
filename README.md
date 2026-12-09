# Commute Helper

One phone-sized page for the Aylesbury ⇄ London Marylebone commute: the next trains from
[Realtime Trains](https://www.realtimetrains.co.uk/) (direction switches at 11:00 London time, with a
manual override) and the status of the Tube lines that matter, from TfL Open Data.

The behaviour is specified in `openspec/` (OpenSpec); `CLAUDE.md` holds the review loop and checks.

## Development

Needs [uv](https://docs.astral.sh/uv/). Python 3.12 is pinned in `.python-version`.

    uv sync --frozen                                    # install
    uv run ruff check . && uv run ruff format --check . # lint
    uv run playwright install chromium                  # once, for the page tests
    uv run pytest                                       # all tests, offline

All tests run on recorded and hand-made fixtures (`tests/fixtures/`); nothing calls RTT or TfL.

## Running locally with fixtures

    uv run python -m tests.fake_server --port 8001 --tube recorded   # or all-good, multi

Then open <http://127.0.0.1:8001>. This is the real app talking to a fake RTT and TfL that serve
the fixtures. The fake's clock starts at 2026-12-09 08:05 UTC, when the fixture trains run, so a
browser on today's date marks both panels stale after a minute; the layout is what this is for.

## Running locally with real keys

Needs a machine that can reach `data.rtt.io` and `api.tfl.gov.uk`.

    cp .env.example .env      # then fill in RTT_REFRESH_TOKEN (and TFL_APP_KEY)
    docker compose up --build

or without Docker:

    set -a; . ./.env; set +a
    uv run uvicorn --factory commute_helper.web:create_app_from_env --port 8000

Then open <http://127.0.0.1:8000>. `/healthz` shows when each API last answered.

| Variable | Required | Meaning |
|---|---|---|
| `RTT_REFRESH_TOKEN` | yes | Realtime Trains refresh token; the app refuses to start without it |
| `TFL_APP_KEY` | no | TfL app key; without it TfL is called anonymously |
| `TUBE_LINES` | no | Comma-separated TfL line ids shown on devices with no saved choice; each device can choose its own lines with the Lines button. Lines always show in a fixed order (default `hammersmith-city,circle,metropolitan,central,jubilee`) |
| `RTT_API_VERSION` | no | Pinned RTT API version sent as the `Version` header |

Secrets live only in `.env` (git-ignored) locally and in `/srv/commute-helper/.env` on the server.
The server runs one worker on purpose: the cache and the RTT request budget (6 requests a minute,
under the free tier's 10) live in that process.

Tube data: Powered by TfL Open Data.
