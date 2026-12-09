"""FastAPI app: the page, three JSON endpoints and /healthz (design §1, §8)."""

import logging
import re
import sys
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from commute_helper.clock import Clock, SystemClock
from commute_helper.config import ConfigError, Settings, load_settings
from commute_helper.direction import STATION_NAMES, Direction, direction_at, next_change_after
from commute_helper.errors import BudgetSpent
from commute_helper.rtt.client import RttClient
from commute_helper.rtt.models import (
    CallingPoint,
    Departure,
    parse_board,
    parse_calling_points,
    select_departures,
)
from commute_helper.stations import short_name
from commute_helper.tfl.client import TflClient
from commute_helper.tfl.models import (
    LINE_ORDER,
    LINES,
    LineView,
    TubeStatusBuilder,
    parse_requested_lines,
)
from commute_helper.timeutil import london_hhmm, london_hhmmss
from commute_helper.upstream import (
    CALLING_POINTS_TTL,
    DEPARTURES_TTL,
    TUBE_TTL,
    RequestBudget,
    Result,
    UpstreamCache,
)

log = logging.getLogger(__name__)

HERE = Path(__file__).parent
SERVICE_ID = re.compile(r"^([A-Za-z0-9]{1,12}):(\d{4}-\d{2}-\d{2})$")
TFL_OPEN_DATA = "https://tfl.gov.uk/info-for/open-data-users/"

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def quiet_http_logs() -> None:
    """httpx logs every request URL at INFO, which would include TfL's app_key."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


@dataclass
class Health:
    last_success: dict[str, datetime | None] = field(
        default_factory=lambda: {"rtt": None, "tfl": None}
    )


def _iso(when: datetime | None) -> str | None:
    return when.isoformat() if when else None


def _freshness(result: Result) -> dict[str, Any]:
    return {
        "fetchedAt": _iso(result.fetched_at),
        "updated": london_hhmmss(result.fetched_at),
        "stale": result.stale,
        "error": result.error,
    }


def _status_text(train: Departure) -> str:
    if train.cancelled:
        return "Cancelled"
    if train.no_report:
        return "No report"
    delay = train.delay_minutes
    if delay is None or delay == 0:
        return "On time"
    if delay > 0:
        return f"+{delay} min"
    return f"{-delay} min early"


def train_json(train: Departure) -> dict[str, Any]:
    return {
        "id": train.service_id,
        "scheduled": london_hhmm(train.scheduled),
        "expected": london_hhmm(train.expected),
        "status": _status_text(train),
        "delayMinutes": train.delay_minutes,
        "platform": train.platform,
        "platformState": train.platform_state.value,
        "platformChangedFrom": train.platform_changed_from,
        "cancelled": train.cancelled,
        "altered": train.altered,
        "notCallingDestination": train.not_calling_destination,
        "bus": train.bus,
        "destination": train.destination,
        "destinationShort": short_name(train.destination),
        "reasons": train.reasons,
    }


def calling_point_json(point: CallingPoint) -> dict[str, Any]:
    return {
        "name": point.name,
        "scheduled": london_hhmm(point.scheduled),
        "expected": london_hhmm(point.expected),
        "noReport": point.no_report,
        "cancelled": point.cancelled,
    }


def line_json(line: LineView) -> dict[str, Any]:
    return {
        "id": line.id,
        "name": line.name,
        "colour": line.colour,
        "textColour": line.text_colour,
        "statuses": [{"description": s.description, "reason": s.reason} for s in line.statuses],
    }


def label(direction: Direction) -> str:
    return f"{STATION_NAMES[direction.origin]} to {STATION_NAMES[direction.destination]}"


def create_app(
    settings: Settings,
    clock: Clock | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    rtt_base_url: str | None = None,
    tfl_base_url: str | None = None,
) -> FastAPI:
    """The app. Tests pass a fixed clock and a mock transport; production passes neither."""
    clock = clock or SystemClock()
    quiet_http_logs()
    http = httpx.AsyncClient(transport=transport, follow_redirects=False)
    budget = RequestBudget(clock)
    rtt_kwargs = {"base_url": rtt_base_url} if rtt_base_url else {}
    tfl_kwargs = {"base_url": tfl_base_url} if tfl_base_url else {}
    rtt = RttClient(
        http, settings.rtt_refresh_token, settings.rtt_api_version, clock, budget, **rtt_kwargs
    )
    tfl = TflClient(http, settings.tfl_app_key, **tfl_kwargs)
    tube = TubeStatusBuilder(settings.tube_lines)
    cache = UpstreamCache(clock)
    health = Health()
    # Rendered into the page for the line picker: every line in display order, and the default
    # set a device with no saved choice shows.
    tube_config = {
        "lines": [
            {"id": i, "name": LINES[i].name, "colour": LINES[i].colour, "textColour": LINES[i].text}
            for i in LINE_ORDER
        ],
        "defaults": [i for i in tube.line_ids if i in LINES],
    }

    def recording(name: str, fetch: Callable) -> Callable:
        async def wrapped():
            value = await fetch()
            health.last_success[name] = clock.now()
            return value

        return wrapped

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await http.aclose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cache = cache
    app.state.health = health
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if request.url.path.startswith("/api/") or request.url.path == "/healthz":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", response_class=HTMLResponse)
    async def page(request: Request):
        return templates.TemplateResponse(
            request,
            "index.html",
            {"tfl_open_data": TFL_OPEN_DATA, "tube_config": tube_config},
        )

    @app.get("/api/departures")
    async def departures(direction: Direction | None = None):
        now = clock.now()
        automatic = direction_at(now)
        chosen = direction or automatic

        async def fetch():
            return await rtt.departures(chosen.origin, chosen.destination)

        key = f"departures:{chosen.origin}:{chosen.destination}"
        result = await cache.get(key, DEPARTURES_TTL, recording("rtt", fetch))
        body: dict[str, Any] = {
            "direction": chosen.value,
            "directionLabel": label(chosen),
            "otherDirection": chosen.other.value,
            "automaticDirection": automatic.value,
            "nextChange": _iso(next_change_after(now)),
            "nextChangeLabel": london_hhmm(next_change_after(now)),
            "trains": None,
            "degraded": False,
            **_freshness(result),
        }
        if result.value is None and result.fetched_at is None:
            body["error"] = f"Train times are unavailable ({result.error})"
            return body
        board = parse_board(result.value, chosen)
        body["trains"] = [train_json(t) for t in select_departures(board.departures, now)]
        body["degraded"] = board.degraded
        return body

    @app.get("/api/calling-points/{service_id}")
    async def calling_points(service_id: str):
        match = SERVICE_ID.match(service_id)
        if not match:
            raise HTTPException(status_code=404, detail="Unknown train")
        identity, date = match.groups()

        async def fetch():
            return await rtt.service(identity, date)

        result = await cache.get(
            f"calling:{service_id}", CALLING_POINTS_TTL, recording("rtt", fetch)
        )
        body: dict[str, Any] = {"callingPoints": None, **_freshness(result)}
        if result.fetched_at is None:
            busy = result.error == str(BudgetSpent())
            body["error"] = (
                "Calling points unavailable right now; try again shortly"
                if busy
                else "Calling points unavailable"
            )
            return body
        body["callingPoints"] = [calling_point_json(p) for p in parse_calling_points(result.value)]
        return body

    @app.get("/api/tube")
    async def tube_status(lines: str | None = Query(default=None, max_length=300)):
        result = await cache.get("tube", TUBE_TTL, recording("tfl", tfl.tube_status))
        body: dict[str, Any] = {"good": None, "disrupted": None, **_freshness(result)}
        if result.fetched_at is None:
            body["error"] = f"Tube status is unavailable ({result.error})"
            return body
        chosen = None if lines is None else parse_requested_lines(lines)
        view = tube.build(result.value, chosen)
        body["good"] = [line_json(line) for line in view.good]
        body["disrupted"] = [line_json(line) for line in view.disrupted]
        return body

    @app.get("/healthz")
    async def healthz():
        return JSONResponse(
            {
                "status": "ok",
                "lastSuccess": {k: _iso(v) for k, v in health.last_success.items()},
            }
        )

    return app


def create_app_from_env() -> FastAPI:
    """Entry point for uvicorn --factory. Refuses to start without the RTT refresh token."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        settings = load_settings()
    except ConfigError as error:
        print(f"commute-helper: {error}", file=sys.stderr)
        raise SystemExit(2) from None
    return create_app(settings)
