"""Scenarios from specs/train-departures/spec.md (tasks 4.1-4.4), on fixtures."""

import copy
import dataclasses
from datetime import UTC, datetime

import pytest

from commute_helper.clock import LONDON
from commute_helper.direction import Direction
from commute_helper.rtt.models import (
    PlatformState,
    parse_board,
    parse_calling_points,
    parse_departure,
    select_departures,
)
from commute_helper.timeutil import london_hhmm, parse_upstream_time
from tests.fixtures import load

OUT, RET = Direction.OUTBOUND, Direction.RETURN


def board(name, direction=OUT):
    return parse_board(load(f"rtt/{name}"), direction)


def only(name, direction=OUT):
    (departure,) = board(name, direction).departures
    return departure


# --- 4.1 time parsing -------------------------------------------------------------------------


def test_time_without_offset_is_london_local_in_summer():
    when = parse_upstream_time("2026-07-01T08:14:00")
    assert when == datetime(2026, 7, 1, 7, 14, tzinfo=UTC)
    assert london_hhmm(when) == "08:14"


def test_time_without_offset_in_winter():
    assert parse_upstream_time("2026-12-09T08:14:00") == datetime(2026, 12, 9, 8, 14, tzinfo=UTC)


@pytest.mark.parametrize(
    "text", ["2026-07-01T07:14:00Z", "2026-07-01T07:14:00+00:00", "2026-07-01T08:14:00+01:00"]
)
def test_time_with_offset_uses_it(text):
    assert parse_upstream_time(text) == datetime(2026, 7, 1, 7, 14, tzinfo=UTC)


@pytest.mark.parametrize("text", [None, "", "soon", 1234])
def test_unparseable_time_is_none(text):
    assert parse_upstream_time(text) is None


def test_bst_fixture_shows_local_time():
    departure = only("location-bst-no-offset.json")
    assert london_hhmm(departure.scheduled) == "08:14"
    assert departure.scheduled == datetime(2026, 7, 1, 7, 14, tzinfo=UTC)


# --- 4.2 departure display rules ---------------------------------------------------------------


def test_on_time():
    departure = board("location-busy.json").departures[1]
    assert london_hhmm(departure.scheduled) == "08:14"
    assert departure.expected == departure.scheduled
    assert departure.delay_minutes == 0
    assert not departure.no_report


def test_delayed_with_reason():
    departure = only("location-delayed.json", RET)
    assert london_hhmm(departure.scheduled) == "17:27"
    assert london_hhmm(departure.expected) == "17:35"
    assert departure.delay_minutes == 8
    assert departure.reasons == ["Earlier signalling problems"]


def test_departed_uses_actual_time():
    departure = only("location-departed.json")
    assert london_hhmm(departure.expected) == "08:16"
    assert departure.delay_minutes == 2


def test_no_report():
    departure = only("location-degraded.json")
    assert departure.no_report
    assert departure.expected is None
    assert departure.delay_minutes is None


def test_platform_not_yet_confirmed():
    departure = board("location-busy.json").departures[0]
    assert (departure.platform, departure.platform_state) == ("3", PlatformState.UNCONFIRMED)
    assert departure.platform_changed_from is None


def test_platform_confirmed():
    departure = only("location-departed.json")
    assert (departure.platform, departure.platform_state) == ("3", PlatformState.CONFIRMED)


def test_platform_changed():
    departure = only("location-platform-changed.json")
    assert (departure.platform, departure.platform_state) == ("2", PlatformState.CONFIRMED)
    assert departure.platform_changed_from == "4"


def test_planned_platform_only_is_not_confirmed():
    departure = only("location-degraded.json")
    assert (departure.platform, departure.platform_state) == ("3", PlatformState.UNCONFIRMED)


def test_platform_unknown():
    departure = only("location-bus.json")
    assert (departure.platform, departure.platform_state) == (None, PlatformState.UNKNOWN)


def test_cancelled_with_reason():
    departure = only("location-cancelled.json")
    assert departure.cancelled
    assert departure.reasons == ["Shortage of train crew"]


def test_terminates_short():
    departure = only("location-terminates-short.json", RET)
    assert departure.altered == "Altered: terminates at Amersham"
    assert departure.not_calling_destination
    assert departure.destination == "Amersham"
    assert departure.reasons == ["This train has been altered because of a points failure"]


def test_diverted():
    departure = only("location-diverted.json")
    assert departure.altered == "Altered: diverted"


def test_terminates_here_does_not_reach_destination():
    data = copy.deepcopy(load("rtt/location-diverted.json"))
    data["services"][0]["temporalData"]["displayAs"] = "TERMINATES"
    departure = parse_board(data, OUT).departures[0]
    assert departure.altered
    assert departure.not_calling_destination


def test_train_beyond_aylesbury_keeps_its_real_destination():
    departure = only("location-delayed.json", RET)
    assert departure.destination == "Aylesbury Vale Parkway"
    assert departure.altered is None
    assert not departure.not_calling_destination


def test_unaltered_train_to_marylebone():
    departure = board("location-busy.json").departures[0]
    assert departure.destination == "London Marylebone"
    assert departure.altered is None
    assert not departure.cancelled
    assert not departure.bus


def test_replacement_bus():
    assert only("location-bus.json").bus


def test_degraded_system_status():
    assert board("location-degraded.json").degraded
    assert not board("location-busy.json").degraded


@pytest.mark.parametrize(
    "status",
    [
        {"realtimeNetworkRail": "REALTIME_DATA_NONE", "rttCore": "OK"},
        {"realtimeNetworkRail": "OK", "rttCore": "REALTIME_DEGRADED"},
        {"realtimeNetworkRail": "OK", "rttCore": "SCHEDULE_ONLY"},
    ],
)
def test_other_degraded_states(status):
    assert parse_board({"systemStatus": status, "services": []}, OUT).degraded


def test_service_id_for_calling_points():
    assert board("location-busy.json").departures[1].service_id == "C10001:2026-12-09"


@pytest.mark.parametrize(
    "service",
    [{}, {"temporalData": None}, {"locationMetadata": {"platform": "7"}}, {"destination": "x"}],
)
def test_malformed_service_does_not_crash(service):
    departure = parse_departure(service, OUT)
    assert departure.scheduled is None
    assert departure.platform_state is PlatformState.UNKNOWN


# --- 4.3 selection ----------------------------------------------------------------------------


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=LONDON)


def test_busy_period_shows_first_six_by_departure():
    chosen = select_departures(board("location-busy.json").departures, at("2026-12-09T08:05"))
    assert [london_hhmm(d.scheduled) for d in chosen] == [
        "08:14",
        "08:29",
        "08:44",
        "08:59",
        "09:14",
        "09:29",
    ]


def test_quiet_period_shows_all_within_two_hours():
    departures = board("location-busy.json").departures
    chosen = select_departures(departures, at("2026-12-09T07:00"))
    assert [london_hhmm(d.scheduled) for d in chosen] == ["08:14", "08:29", "08:44", "08:59"]


def test_no_trains_from_204():
    assert parse_board(None, OUT).departures == []
    assert select_departures([], at("2026-12-09T08:05")) == []


def test_trains_well_past_departure_are_dropped():
    departures = board("location-busy.json").departures
    first = min(departures, key=lambda d: d.scheduled)  # the 08:14
    late = dataclasses.replace(first, expected=at("2026-12-09T08:30"))
    others = [d for d in departures if d is not first]
    # 08:17: the on-time 08:14 left over 2 minutes ago, so it goes.
    chosen = select_departures(departures, at("2026-12-09T08:17"))
    assert london_hhmm(chosen[0].scheduled) == "08:29"
    # 08:15: within 2 minutes of departure, so it stays (it may still be at the platform).
    chosen = select_departures(departures, at("2026-12-09T08:15"))
    assert london_hhmm(chosen[0].scheduled) == "08:14"
    # A delayed train is judged by its expected time, not its scheduled one.
    chosen = select_departures([late, *others], at("2026-12-09T08:20"))
    assert london_hhmm(chosen[0].scheduled) == "08:14"


# --- 4.4 calling points -----------------------------------------------------------------------


def test_calling_points_in_order_with_times():
    points = parse_calling_points(load("rtt/service-C10001.json"))
    assert [p.name for p in points] == [
        "Aylesbury",
        "Amersham",
        "Harrow-on-the-Hill",
        "London Marylebone",
    ]
    amersham = points[1]
    assert (london_hhmm(amersham.scheduled), london_hhmm(amersham.expected)) == ("08:29", "08:30")
    assert points[2].no_report
    assert london_hhmm(points[3].scheduled) == "09:02"  # arrival time at the end


def test_calling_points_of_empty_response():
    assert parse_calling_points(None) == []
    assert parse_calling_points({"service": {"locations": "nope"}}) == []


# --- real replies recorded from the server (task 2.2) ------------------------------------------


def test_recorded_aylesbury_morning():
    """08:08 at Aylesbury: four trains to Marylebone, platforms planned or forecast only."""
    chosen = select_departures(
        board("location-recorded-ays-2026-12-09.json").departures, at("2026-12-09T08:08")
    )
    assert [london_hhmm(d.scheduled) for d in chosen] == ["08:14", "08:44", "09:18", "09:45"]
    assert {d.platform_state for d in chosen} == {PlatformState.UNCONFIRMED}
    assert {d.destination for d in chosen} == {"London Marylebone"}


def test_recorded_marylebone_platform_actual_is_confirmed():
    """09:19 at Marylebone: trains already at the platform report it as actual."""
    chosen = select_departures(
        board("location-recorded-myb-2026-12-09.json", RET).departures, at("2026-12-09T09:19")
    )
    assert [(london_hhmm(d.scheduled), d.platform, d.platform_state) for d in chosen] == [
        ("09:27", "5", PlatformState.CONFIRMED),
        ("09:56", "1", PlatformState.CONFIRMED),
        ("10:27", "4", PlatformState.UNCONFIRMED),
        ("10:57", "5", PlatformState.UNCONFIRMED),
    ]
