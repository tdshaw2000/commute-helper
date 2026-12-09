"""Scenarios from specs/commute-direction/spec.md (tasks 3.1, 3.2)."""

from datetime import UTC, datetime, timedelta

import pytest

from commute_helper.clock import LONDON, FixedClock
from commute_helper.direction import Direction, direction_at, next_change_after

OUT, RET = Direction.OUTBOUND, Direction.RETURN


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def london(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=LONDON)


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        ("2026-12-09T10:59:59", OUT),  # morning in winter (GMT)
        ("2026-12-09T11:00:00", RET),  # switch in winter
        ("2026-07-01T09:59:59", OUT),  # 10:59:59 BST
        ("2026-07-01T10:00:00", RET),  # 11:00:00 BST
        ("2026-03-29T09:59:59", OUT),  # clocks went forward that night
        ("2026-03-29T10:00:00", RET),
        ("2026-10-25T10:59:59", OUT),  # clocks went back that night
        ("2026-10-25T11:00:00", RET),
        ("2026-12-09T23:59:59", RET),
        ("2026-12-10T00:00:00", OUT),
    ],
)
def test_direction_follows_london_time(when, expected):
    assert direction_at(utc(when)) is expected


def test_after_midnight_in_summer():
    assert direction_at(london("2026-07-02T00:30:00")) is OUT
    assert direction_at(utc("2026-07-01T23:30:00")) is OUT  # 00:30 BST on the 2nd


def test_weekend():
    saturday = london("2026-12-12T09:00:00")
    assert saturday.weekday() == 5
    assert direction_at(saturday) is OUT


def test_naive_datetime_refused():
    with pytest.raises(ValueError):
        direction_at(datetime(2026, 12, 9, 9, 0))
    with pytest.raises(ValueError):
        next_change_after(datetime(2026, 12, 9, 9, 0))


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Morning override at 10:30 lasts until 11:00 London.
        ("2026-12-09T10:30:00+00:00", "2026-12-09T11:00:00+00:00"),
        ("2026-07-01T10:30:00+01:00", "2026-07-01T10:00:00+00:00"),
        # Evening override lasts until midnight London.
        ("2026-12-09T18:00:00+00:00", "2026-12-10T00:00:00+00:00"),
        ("2026-07-01T18:00:00+01:00", "2026-07-01T23:00:00+00:00"),
        # Exactly at a change point, the next one is the following change.
        ("2026-12-09T11:00:00+00:00", "2026-12-10T00:00:00+00:00"),
        ("2026-12-10T00:00:00+00:00", "2026-12-10T11:00:00+00:00"),
        # Day the clocks go forward (29 March 2026): 00:00 GMT then 11:00 BST.
        ("2026-03-28T20:00:00+00:00", "2026-03-29T00:00:00+00:00"),
        ("2026-03-29T00:30:00+00:00", "2026-03-29T10:00:00+00:00"),
        # Day the clocks go back (25 October 2026): 00:00 BST then 11:00 GMT.
        ("2026-10-24T20:00:00+01:00", "2026-10-24T23:00:00+00:00"),
        ("2026-10-25T00:30:00+01:00", "2026-10-25T11:00:00+00:00"),
        ("2026-10-25T01:30:00+00:00", "2026-10-25T11:00:00+00:00"),  # the repeated hour, GMT side
        ("2026-10-25T12:00:00+00:00", "2026-10-26T00:00:00+00:00"),
    ],
)
def test_next_change_after(now, expected):
    got = next_change_after(datetime.fromisoformat(now))
    assert got == datetime.fromisoformat(expected)
    assert got.tzinfo is UTC
    assert got > datetime.fromisoformat(now)


def test_next_change_is_always_eleven_or_midnight_in_london():
    clock = FixedClock(utc("2026-03-27T00:00:00"))
    for _ in range(24 * 4 * 10):  # every 15 minutes for 10 days across the March change
        change = next_change_after(clock.now()).astimezone(LONDON)
        assert (change.hour, change.minute, change.second) in {(11, 0, 0), (0, 0, 0)}
        assert change.astimezone(UTC) - clock.now() <= timedelta(hours=13)
        clock.advance(minutes=15)


def test_direction_properties():
    assert (OUT.origin, OUT.destination, OUT.other) == ("AYS", "MYB", RET)
    assert (RET.origin, RET.destination, RET.other) == ("MYB", "AYS", OUT)
