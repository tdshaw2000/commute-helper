"""Which way the commute runs: AYS -> MYB before 11:00 London time, MYB -> AYS from 11:00."""

from datetime import UTC, datetime, time, timedelta
from enum import StrEnum

from commute_helper.clock import LONDON

SWITCH = time(11, 0)


class Direction(StrEnum):
    OUTBOUND = "AYS-MYB"
    RETURN = "MYB-AYS"

    @property
    def origin(self) -> str:
        return self.value.split("-")[0]

    @property
    def destination(self) -> str:
        return self.value.split("-")[1]

    @property
    def other(self) -> "Direction":
        return Direction.RETURN if self is Direction.OUTBOUND else Direction.OUTBOUND


STATION_NAMES = {"AYS": "Aylesbury", "MYB": "Marylebone"}


def _require_aware(now: datetime) -> None:
    if now.tzinfo is None:
        raise ValueError("direction functions need a timezone-aware datetime")


def direction_at(now: datetime) -> Direction:
    _require_aware(now)
    local = now.astimezone(LONDON)
    return Direction.OUTBOUND if local.time() < SWITCH else Direction.RETURN


def next_change_after(now: datetime) -> datetime:
    """The next automatic change point (11:00 or 00:00 London), strictly after `now`, in UTC."""
    _require_aware(now)
    local = now.astimezone(LONDON)
    today = local.date()
    switch = datetime.combine(today, SWITCH, tzinfo=LONDON)
    if local < switch:
        return switch.astimezone(UTC)
    midnight = datetime.combine(today + timedelta(days=1), time(0, 0), tzinfo=LONDON)
    return midnight.astimezone(UTC)
