"""Routes (task 7.1; specs/dashboard-page, specs/upstream-access)."""

import json
import logging
import re
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from commute_helper.clock import FixedClock
from commute_helper.config import load_settings
from commute_helper.tfl.models import DEFAULT_LINES, LINE_ORDER
from commute_helper.web import SECURITY_HEADERS, create_app, create_app_from_env
from tests.fake_upstream import ACCESS_TOKEN, FakeUpstream
from tests.fixtures import load

REFRESH = "rtt-refresh-secret"
TFL_KEY = "tfl-key-secret"
MORNING = datetime(2026, 12, 9, 8, 5, tzinfo=UTC)
EVENING = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)


@pytest.fixture
def clock():
    return FixedClock(MORNING)


@pytest.fixture
def upstream(clock):
    return FakeUpstream(clock)


@pytest.fixture
def client(clock, upstream):
    settings = load_settings({"RTT_REFRESH_TOKEN": REFRESH, "TFL_APP_KEY": TFL_KEY})
    app = create_app(settings, clock=clock, transport=upstream.transport())
    with TestClient(app) as test_client:
        yield test_client


def test_departures_morning(client):
    body = client.get("/api/departures").json()
    assert body["direction"] == body["automaticDirection"] == "AYS-MYB"
    assert body["directionLabel"] == "Aylesbury to Marylebone"
    assert body["otherDirection"] == "MYB-AYS"
    assert body["nextChange"] == "2026-12-09T11:00:00+00:00"
    assert body["nextChangeLabel"] == "11:00"
    assert [t["scheduled"] for t in body["trains"]] == [
        "08:14",
        "08:29",
        "08:44",
        "08:59",
        "09:14",
        "09:29",
    ]
    first = body["trains"][0]
    assert first["status"] == "On time"
    assert first["platform"] == "3" and first["platformState"] == "unconfirmed"
    assert first["id"] == "C10001:2026-12-09"
    assert first["destination"] == "London Marylebone"
    assert first["destinationShort"] == "Marylebone"
    assert body["fetchedAt"] == MORNING.isoformat()
    assert body["updated"] == "08:05:00"
    assert body["stale"] is False and body["error"] is None


def test_departures_override_direction(client):
    body = client.get("/api/departures?direction=MYB-AYS").json()
    assert body["direction"] == "MYB-AYS"
    assert body["automaticDirection"] == "AYS-MYB"
    assert body["directionLabel"] == "Marylebone to Aylesbury"
    assert body["otherDirection"] == "AYS-MYB"
    assert body["trains"] == []  # the fixture's 17:27 is beyond 2 hours from 08:05


def test_departures_evening_delayed_train(client, clock):
    clock.set(EVENING)
    body = client.get("/api/departures").json()
    (train,) = body["trains"]
    assert (train["scheduled"], train["expected"], train["status"]) == ("17:27", "17:35", "+8 min")
    assert train["destination"] == "Aylesbury Vale Parkway"
    assert train["destinationShort"] == "Aylesbury VP"


def test_bad_direction_rejected(client):
    assert client.get("/api/departures?direction=AYS-XYZ").status_code == 422


def test_evening_direction(client, clock):
    clock.set(EVENING)
    body = client.get("/api/departures").json()
    assert body["direction"] == "MYB-AYS"
    assert body["nextChange"] == "2026-12-10T00:00:00+00:00"


def test_no_trains(client, upstream):
    upstream.departures[("AYS", "MYB")] = None
    body = client.get("/api/departures").json()
    assert body["trains"] == []
    assert body["error"] is None


def test_three_tabs_one_upstream_call(client, upstream, clock):
    for _ in range(3):
        client.get("/api/departures")
        clock.advance(seconds=9)
    assert len([r for r in upstream.rtt_calls() if r.url.path == "/gb-nr/location"]) == 1


def test_first_call_fails_gives_error_state(client, upstream):
    upstream.fail_rtt = True
    body = client.get("/api/departures").json()
    assert body["trains"] is None
    assert body["error"].startswith("Train times are unavailable")
    assert body["stale"] is True


def test_failure_keeps_last_good_data(client, upstream, clock):
    client.get("/api/departures")
    clock.advance(seconds=45)
    upstream.fail_rtt = True
    body = client.get("/api/departures").json()
    assert len(body["trains"]) == 6
    assert body["stale"] is True
    assert body["fetchedAt"] == MORNING.isoformat()


def test_calling_points(client):
    body = client.get("/api/calling-points/C10001:2026-12-09").json()
    names = [p["name"] for p in body["callingPoints"]]
    assert names[0] == "Aylesbury" and names[-1] == "London Marylebone"
    assert body["callingPoints"][1] == {
        "name": "Amersham",
        "scheduled": "08:29",
        "expected": "08:30",
        "noReport": False,
        "cancelled": False,
    }
    assert body["stale"] is False


def test_calling_points_unavailable(client):
    body = client.get("/api/calling-points/C99999:2026-12-09").json()
    assert body["callingPoints"] is None
    assert body["error"] == "Calling points unavailable"


@pytest.mark.parametrize("bad", ["x", "C1:2026-1-1", "../etc:2026-12-09", "C1:2026-12-09:x"])
def test_calling_points_rejects_bad_ids(client, upstream, bad):
    assert client.get(f"/api/calling-points/{bad}").status_code == 404
    assert upstream.rtt_calls() == []


def test_tube(client):
    body = client.get("/api/tube").json()
    assert [line["id"] for line in body["good"]] == [
        "hammersmith-city",
        "circle",
        "metropolitan",
        "jubilee",
    ]
    (central,) = body["disrupted"]
    assert central["statuses"][0]["description"] == "Minor Delays"
    assert central["colour"] == "#E32017"
    assert body["stale"] is False


def test_tube_cached_for_a_minute(client, upstream, clock):
    client.get("/api/tube")
    clock.advance(seconds=59)
    client.get("/api/tube")
    assert len(upstream.tfl_calls()) == 1
    clock.advance(seconds=1)
    client.get("/api/tube")
    assert len(upstream.tfl_calls()) == 2


def test_tube_down_serves_old_status(client, upstream, clock):
    client.get("/api/tube")
    clock.advance(minutes=3)
    upstream.fail_tfl = True
    body = client.get("/api/tube").json()
    assert body["stale"] is True
    assert body["fetchedAt"] == MORNING.isoformat()
    assert body["good"]


def test_tube_first_call_fails(client, upstream):
    upstream.fail_tfl = True
    body = client.get("/api/tube").json()
    assert body["good"] is None and body["error"].startswith("Tube status is unavailable")


def test_healthz_makes_no_upstream_call_and_reports_last_success(client, upstream, clock):
    body = client.get("/healthz").json()
    assert body == {"status": "ok", "lastSuccess": {"rtt": None, "tfl": None}}
    assert upstream.calls == []
    client.get("/api/departures")
    clock.advance(seconds=5)
    client.get("/api/tube")
    calls = len(upstream.calls)
    body = client.get("/healthz").json()
    assert len(upstream.calls) == calls
    assert body["lastSuccess"] == {
        "rtt": MORNING.isoformat(),
        "tfl": "2026-12-09T08:05:05+00:00",
    }


def test_no_upstream_calls_without_page_requests(client, upstream, clock):
    client.get("/")
    clock.advance(minutes=5)
    client.get("/healthz")
    assert upstream.calls == []


def test_page(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert 'href="https://tfl.gov.uk/info-for/open-data-users/"' in html
    assert "Powered by TfL Open Data" in html
    assert "/static/app.js" in html
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]


def test_no_credentials_in_any_response(client, clock):
    bodies = [client.get(path) for path in ("/", "/static/app.js", "/static/app.css")]
    for _ in range(2):
        bodies += [
            client.get("/api/departures"),
            client.get("/api/departures?direction=MYB-AYS"),
            client.get("/api/calling-points/C10001:2026-12-09"),
            client.get("/api/tube"),
            client.get("/healthz"),
        ]
        clock.advance(minutes=3)
    for response in bodies:
        text = response.text + str(response.headers)
        for secret in (REFRESH, TFL_KEY, ACCESS_TOKEN):
            assert secret not in text


def test_api_responses_not_cached_by_browsers(client):
    assert client.get("/api/tube").headers["Cache-Control"] == "no-store"


def test_refuses_to_start_without_rtt_token(monkeypatch, capsys):
    monkeypatch.delenv("RTT_REFRESH_TOKEN", raising=False)
    monkeypatch.setenv("TFL_APP_KEY", TFL_KEY)
    with pytest.raises(SystemExit) as caught:
        create_app_from_env()
    assert caught.value.code == 2
    err = capsys.readouterr().err
    assert "RTT_REFRESH_TOKEN" in err
    assert TFL_KEY not in err


def test_short_destinations_for_the_recorded_boards(client, upstream, clock):
    upstream.departures[("AYS", "MYB")] = load("rtt/location-recorded-ays-2026-12-09.json")
    upstream.departures[("MYB", "AYS")] = load("rtt/location-recorded-myb-2026-12-09.json")
    clock.set(datetime(2026, 12, 9, 8, 8, tzinfo=UTC))
    morning = client.get("/api/departures").json()["trains"]
    assert {(t["destination"], t["destinationShort"]) for t in morning} == {
        ("London Marylebone", "Marylebone")
    }
    clock.set(datetime(2026, 12, 9, 9, 19, tzinfo=UTC))
    evening = client.get("/api/departures?direction=MYB-AYS").json()["trains"]
    assert [(t["destination"], t["destinationShort"]) for t in evening] == [
        ("Aylesbury", "Aylesbury"),
        ("Aylesbury Vale Parkway", "Aylesbury VP"),
        ("Aylesbury", "Aylesbury"),
        ("Aylesbury Vale Parkway", "Aylesbury VP"),
    ]


# --- chosen lines (openspec/changes/choose-tube-lines-in-app) ----------------------------------


def _ids(body):
    return [line["id"] for line in body["good"] + body["disrupted"]]


def test_tube_chosen_lines_in_fixed_order(client):
    body = client.get("/api/tube?lines=victoria,bakerloo,circle").json()
    assert [line["id"] for line in body["good"]] == ["circle", "bakerloo", "victoria"]
    assert body["disrupted"] == []


def test_tube_chosen_lines_unknown_ids_ignored_silently(client, caplog):
    with caplog.at_level(logging.DEBUG, logger="commute_helper"):
        body = client.get("/api/tube?lines=crossrail-3,piccadilly,central").json()
    assert body["good"] == []
    assert [line["id"] for line in body["disrupted"]] == ["central", "piccadilly"]  # fixed order
    assert "crossrail-3" not in caplog.text


def test_tube_empty_lines_means_none(client):
    body = client.get("/api/tube?lines=").json()
    assert body["good"] == [] and body["disrupted"] == []
    assert "error" not in body or body["error"] is None


def test_tube_without_lines_uses_server_default(client):
    assert _ids(client.get("/api/tube").json()) == [
        "hammersmith-city",
        "circle",
        "metropolitan",
        "jubilee",
        "central",
    ]


def test_tube_one_tfl_call_whatever_lines_are_asked_for(client, upstream):
    for query in ("", "?lines=", "?lines=northern", "?lines=central,jubilee", "?lines=bogus"):
        client.get("/api/tube" + query)
    assert len(upstream.tfl_calls()) == 1


def test_tube_server_default_from_tube_lines_sorted(clock, upstream):
    settings = load_settings(
        {"RTT_REFRESH_TOKEN": REFRESH, "TFL_APP_KEY": TFL_KEY, "TUBE_LINES": "bakerloo,central"}
    )
    app = create_app(settings, clock=clock, transport=upstream.transport())
    with TestClient(app) as client:
        assert _ids(client.get("/api/tube").json()) == ["bakerloo", "central"]
        assert [line["id"] for line in client.get("/api/tube").json()["good"]] == ["bakerloo"]
        config = _page_config(client.get("/").text)
    assert config["defaults"] == ["central", "bakerloo"]


def test_tube_overlong_lines_rejected(client):
    assert client.get("/api/tube?lines=" + "a" * 1000).status_code == 422


def _page_config(html):
    match = re.search(
        r'<script type="application/json" id="tube-config">(.*?)</script>', html, re.S
    )
    assert match, "tube-config element missing"
    return json.loads(match.group(1))


def test_page_carries_line_list_and_defaults(client):
    response = client.get("/")
    config = _page_config(response.text)
    assert [line["id"] for line in config["lines"]] == list(LINE_ORDER)
    northern = next(line for line in config["lines"] if line["id"] == "northern")
    assert northern == {
        "id": "northern",
        "name": "Northern",
        "colour": "#000000",
        "textColour": "#FFFFFF",
    }
    assert config["defaults"] == list(DEFAULT_LINES)
    assert (
        response.headers["Content-Security-Policy"] == SECURITY_HEADERS["Content-Security-Policy"]
    )
    assert "script-src 'self';" in response.headers["Content-Security-Policy"]
