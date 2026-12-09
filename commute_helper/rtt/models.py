"""Pure parsing of Realtime Trains responses into what the train panel shows (design §5).

Parsing is tolerant: a missing or odd field makes that item unknown, never an exception."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from commute_helper.direction import Direction
from commute_helper.timeutil import parse_upstream_time

MAX_TRAINS = 6
WINDOW = timedelta(hours=2)

# Stops at or beyond each commute destination, by CRS code and by name. A train whose destination
# list has none of these no longer reaches the commute destination.
REACHES = {
    "MYB": ({"MYB"}, {"london marylebone"}),
    "AYS": ({"AYS", "AVP"}, {"aylesbury", "aylesbury vale parkway"}),
}


class PlatformState(StrEnum):
    CONFIRMED = "confirmed"
    UNCONFIRMED = "unconfirmed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Departure:
    service_id: str | None
    scheduled: datetime | None
    expected: datetime | None
    no_report: bool
    platform: str | None
    platform_state: PlatformState
    platform_changed_from: str | None
    cancelled: bool
    altered: str | None
    not_calling_destination: bool
    bus: bool
    destination: str
    reasons: list[str] = field(default_factory=list)

    @property
    def delay_minutes(self) -> int | None:
        if self.scheduled is None or self.expected is None:
            return None
        return int((self.expected - self.scheduled) / timedelta(minutes=1))


@dataclass(frozen=True)
class DepartureBoard:
    departures: list[Departure]
    degraded: bool


@dataclass(frozen=True)
class CallingPoint:
    name: str
    scheduled: datetime | None
    expected: datetime | None
    no_report: bool
    cancelled: bool


def _obj(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def is_degraded(payload: dict) -> bool:
    status = _obj(payload.get("systemStatus"))
    return status.get("realtimeNetworkRail", "OK") != "OK" or status.get("rttCore", "OK") != "OK"


def _platform(meta: dict) -> tuple[str | None, PlatformState, str | None]:
    platform = _obj(meta.get("platform"))
    planned = _text(platform.get("planned"))
    actual = _text(platform.get("actual"))
    forecast = _text(platform.get("forecast"))
    if actual:
        shown, state = actual, PlatformState.CONFIRMED
    elif forecast or planned:
        shown, state = forecast or planned, PlatformState.UNCONFIRMED
    else:
        return None, PlatformState.UNKNOWN, None
    changed_from = planned if planned and planned != shown else None
    return shown, state, changed_from


def _reasons(service: dict) -> list[str]:
    out = []
    for reason in _list(service.get("reasons")):
        reason = _obj(reason)
        text = _text(reason.get("longText")) or _text(reason.get("shortText"))
        if text and text not in out:
            out.append(text)
    return out


def _destinations(service: dict) -> list[dict]:
    return [_obj(_obj(d).get("location")) for d in _list(service.get("destination"))]


def _reaches(locations: list[dict], destination: str) -> bool:
    codes, names = REACHES[destination]
    for loc in locations:
        if codes & {c for c in _list(loc.get("shortCodes")) if isinstance(c, str)}:
            return True
        if (_text(loc.get("description")) or "").lower() in names:
            return True
    return False


def service_id(meta: dict) -> str | None:
    """`identity:departureDate`, the id the browser uses to ask for calling points."""
    identity, date = _text(meta.get("identity")), _text(meta.get("departureDate"))
    return f"{identity}:{date}" if identity and date else None


def parse_departure(service: dict, direction: Direction) -> Departure:
    service = _obj(service)
    meta = _obj(service.get("scheduleMetadata"))
    temporal = _obj(service.get("temporalData"))
    departure = _obj(temporal.get("departure"))
    display = temporal.get("displayAs")

    scheduled = parse_upstream_time(departure.get("scheduleAdvertised"))
    expected = parse_upstream_time(departure.get("realtimeActual")) or parse_upstream_time(
        departure.get("realtimeForecast")
    )
    platform, state, changed_from = _platform(_obj(service.get("locationMetadata")))
    cancelled = bool(departure.get("isCancelled")) or display == "CANCELLED"

    destinations = _destinations(service)
    names = [n for n in (_text(d.get("description")) for d in destinations) if n]
    destination = " & ".join(names) or "Unknown destination"
    reaches = _reaches(destinations, direction.destination) if destinations else True

    altered = None
    if display == "DIVERTED":
        altered = "Altered: diverted"
    elif display == "TERMINATES":
        altered = "Altered: terminates here"
        reaches = False
    elif display == "STARTS":
        altered = "Altered: now starts here"
    if not reaches and display != "TERMINATES":
        altered = f"Altered: terminates at {destination}"

    return Departure(
        service_id=service_id(meta),
        scheduled=scheduled,
        expected=expected,
        no_report=expected is None,
        platform=platform,
        platform_state=state,
        platform_changed_from=changed_from,
        cancelled=cancelled,
        altered=altered,
        not_calling_destination=not reaches,
        bus=meta.get("modeType") == "REPLACEMENT_BUS",
        destination=destination,
        reasons=_reasons(service),
    )


def parse_board(payload: dict | None, direction: Direction) -> DepartureBoard:
    """A /gb-nr/location response (None for a 204) to a board, in RTT's order."""
    payload = _obj(payload)
    departures = [parse_departure(s, direction) for s in _list(payload.get("services"))]
    return DepartureBoard(departures=departures, degraded=is_degraded(payload))


DEPARTED_GRACE = timedelta(minutes=2)


def select_departures(departures: list[Departure], now: datetime) -> list[Departure]:
    """Up to 6 trains, in order of scheduled departure, departing within the next 2 hours.

    A train is dropped once its expected (else scheduled) departure is more than
    DEPARTED_GRACE in the past, since RTT keeps listing it for a while after it has left.
    """
    horizon = now + WINDOW
    gone_before = now - DEPARTED_GRACE
    timed = [
        d
        for d in departures
        if d.scheduled is not None
        and d.scheduled <= horizon
        and (d.expected or d.scheduled) >= gone_before
    ]
    timed.sort(key=lambda d: d.scheduled)
    return timed[:MAX_TRAINS]


def parse_calling_points(payload: dict | None) -> list[CallingPoint]:
    """Public stops of a /gb-nr/service response, in order, with scheduled and expected times."""
    service = _obj(_obj(payload).get("service"))
    points = []
    for location in _list(service.get("locations")):
        location = _obj(location)
        temporal = _obj(location.get("temporalData"))
        display = temporal.get("displayAs")
        if display in (None, "PASS"):
            continue
        # Departure time where the train leaves; arrival time at the end of the run.
        times = _obj(temporal.get("departure")) or _obj(temporal.get("arrival"))
        scheduled = parse_upstream_time(times.get("scheduleAdvertised"))
        if scheduled is None:
            continue
        expected = parse_upstream_time(times.get("realtimeActual")) or parse_upstream_time(
            times.get("realtimeForecast")
        )
        name = _text(_obj(location.get("location")).get("description")) or "Unknown stop"
        points.append(
            CallingPoint(
                name=name,
                scheduled=scheduled,
                expected=expected,
                no_report=expected is None,
                cancelled=display == "CANCELLED" or bool(times.get("isCancelled")),
            )
        )
    return points
