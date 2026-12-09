"""TfL client and Tube panel logic (tasks 5.1, 5.2; specs/tube-status/spec.md)."""

import copy
import logging

import httpx
import pytest

from commute_helper.errors import UpstreamError
from commute_helper.tfl.client import TflClient
from commute_helper.tfl.models import (
    DEFAULT_LINES,
    LINE_ORDER,
    LINES,
    SEVERITY_ORDER,
    TubeStatusBuilder,
    parse_line_ids,
    parse_requested_lines,
    severity_rank,
)
from tests.fixtures import load


def client_for(handler, app_key=None):
    return TflClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)), app_key)


async def test_app_key_sent_as_query_parameter():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=load("tfl/recorded-2026-12-09.json"))

    body = await client_for(handler, "key-123").tube_status()
    assert len(body) == 11
    assert seen[0].url.path == "/Line/Mode/tube/Status"
    assert dict(seen[0].url.params) == {"app_key": "key-123"}


async def test_works_without_app_key():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[])

    assert await client_for(handler).tube_status() == []
    assert "app_key" not in seen[0].url.params


@pytest.mark.parametrize(
    "response",
    [httpx.Response(503), httpx.Response(200, text="nope"), httpx.Response(200, json={"a": 1})],
)
async def test_bad_responses(response):
    with pytest.raises(UpstreamError):
        await client_for(lambda r: response).tube_status()


async def test_timeout():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(UpstreamError, match="unreachable"):
        await client_for(handler, "key-123").tube_status()


async def test_app_key_never_logged(caplog):
    caplog.set_level(logging.DEBUG)
    from commute_helper.web import quiet_http_logs

    quiet_http_logs()
    await client_for(lambda r: httpx.Response(200, json=[]), "secret-key-xyz").tube_status()
    assert "secret-key-xyz" not in caplog.text


# --- configuration -----------------------------------------------------------------------------


def test_default_lines():
    assert parse_line_ids(None) == parse_line_ids("") == parse_line_ids("  ") == DEFAULT_LINES
    view = TubeStatusBuilder(DEFAULT_LINES).build(load("tfl/recorded-2026-12-09.json"))
    names = [line.name for line in view.good + view.disrupted]
    assert sorted(names) == sorted(
        ["Hammersmith & City", "Circle", "Metropolitan", "Central", "Jubilee"]
    )


def test_configured_order_and_extra_line():
    ids = parse_line_ids(" jubilee, Bakerloo ,jubilee,")
    assert ids == ("jubilee", "bakerloo")
    view = TubeStatusBuilder(ids).build(load("tfl/recorded-2026-12-09.json"))
    assert [line.id for line in view.good] == ["jubilee", "bakerloo"]


def test_unknown_line_warns_once_and_others_show(caplog):
    builder = TubeStatusBuilder(("circle", "crossrail-3"))
    with caplog.at_level(logging.WARNING):
        view = builder.build(load("tfl/recorded-2026-12-09.json"))
        builder.build(load("tfl/recorded-2026-12-09.json"))
    assert [line.id for line in view.good] == ["circle"]
    assert caplog.text.count("crossrail-3") == 1


# --- grouping and order ------------------------------------------------------------------------


def test_all_good_is_one_compact_group():
    data = copy.deepcopy(load("tfl/recorded-2026-12-09.json"))
    view = TubeStatusBuilder(("hammersmith-city", "circle", "metropolitan", "jubilee")).build(data)
    assert [line.id for line in view.good] == [
        "hammersmith-city",
        "circle",
        "metropolitan",
        "jubilee",
    ]
    assert view.disrupted == []


def test_recorded_disruption():
    view = TubeStatusBuilder(DEFAULT_LINES).build(load("tfl/recorded-2026-12-09.json"))
    assert [line.id for line in view.disrupted] == ["central"]
    (status,) = view.disrupted[0].statuses
    assert status.description == "Minor Delays"
    assert status.reason.startswith("Central Line: Minor delays")
    assert len(view.good) == 4


def test_one_line_disrupted_and_several_statuses_worst_first():
    view = TubeStatusBuilder(DEFAULT_LINES).build(load("tfl/multi-status.json"))
    assert [line.id for line in view.good] == ["hammersmith-city", "circle"]
    # Disrupted rows keep the configured order (central has the recorded Minor Delays).
    assert [line.id for line in view.disrupted] == ["metropolitan", "central", "jubilee"]
    metropolitan = view.disrupted[0]
    assert [s.description for s in metropolitan.statuses] == ["Part Suspended", "Severe Delays"]
    assert view.disrupted[2].statuses[0].description == "Severe Delays"


def test_unknown_severity_is_shown_as_disrupted():
    view = TubeStatusBuilder(DEFAULT_LINES).build(load("tfl/unknown-severity.json"))
    assert [line.id for line in view.disrupted] == ["central"]
    assert view.disrupted[0].statuses[0].description == "Something New"


def test_severity_ranks():
    assert severity_rank(3) < severity_rank(6) < severity_rank(7) < severity_rank(9)
    assert severity_rank(1) < severity_rank(3)
    assert severity_rank(9) < severity_rank(42) < severity_rank(10)


def test_rank_table_covers_every_tube_severity():
    levels = {s["severityLevel"] for s in load("tfl/severity-2026-12-09.json")}
    assert levels - {10} == set(SEVERITY_ORDER)


def test_malformed_lines_are_ignored():
    builder = TubeStatusBuilder(("circle",))
    view = builder.build(["x", {"id": 5}, {"id": "circle", "lineStatuses": ["?", {}]}])
    assert view.good == []
    assert [line.id for line in view.disrupted] == ["circle"]


# --- colours -----------------------------------------------------------------------------------


def _luminance(hex_colour):
    def channel(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("line_id", sorted(LINES))
def test_line_text_meets_wcag_aa(line_id):
    style = LINES[line_id]
    assert contrast(style.colour, style.text) >= 4.5, (line_id, contrast(style.colour, style.text))


def test_circle_uses_dark_text():
    assert LINES["circle"].text == "#000000"


def test_every_tube_line_has_a_colour():
    ids = {line["id"] for line in load("tfl/recorded-2026-12-09.json")}
    assert ids <= set(LINES)


def test_line_without_any_status_says_status_unknown():
    data = copy.deepcopy(load("tfl/recorded-2026-12-09.json"))
    for line in data:
        if line["id"] == "jubilee":
            line["lineStatuses"] = []
    view = TubeStatusBuilder(DEFAULT_LINES).build(data)
    jubilee = next(line for line in view.disrupted if line.id == "jubilee")
    assert [s.description for s in jubilee.statuses] == ["Status unknown"]


# --- chosen lines (openspec/changes/choose-tube-lines-in-app) ----------------------------------


def test_line_order_is_defaults_then_the_rest_a_to_z():
    assert LINE_ORDER == (
        "hammersmith-city",
        "circle",
        "metropolitan",
        "central",
        "jubilee",
        "bakerloo",
        "district",
        "northern",
        "piccadilly",
        "victoria",
        "waterloo-city",
    )
    assert set(LINE_ORDER) == set(LINES)


def test_chosen_lines_shown_in_the_fixed_order():
    builder = TubeStatusBuilder(DEFAULT_LINES)
    view = builder.build(load("tfl/recorded-2026-12-09.json"), ("victoria", "bakerloo", "circle"))
    assert [line.id for line in view.good] == ["circle", "bakerloo", "victoria"]


def test_configured_set_is_sorted_into_the_fixed_order():
    builder = TubeStatusBuilder(parse_line_ids("victoria,bakerloo,circle"))
    assert builder.line_ids == ("circle", "bakerloo", "victoria")
    view = builder.build(load("tfl/recorded-2026-12-09.json"))
    assert [line.id for line in view.good] == ["circle", "bakerloo", "victoria"]


def test_default_set_order_unchanged():
    assert TubeStatusBuilder(DEFAULT_LINES).line_ids == DEFAULT_LINES


def test_unknown_configured_line_stays_last_and_still_warns(caplog):
    builder = TubeStatusBuilder(("crossrail-3", "victoria", "circle"))
    assert builder.line_ids == ("circle", "victoria", "crossrail-3")
    with caplog.at_level(logging.WARNING):
        builder.build(load("tfl/recorded-2026-12-09.json"))
    assert "crossrail-3" in caplog.text


def test_chosen_lines_never_log(caplog):
    data = [line for line in load("tfl/recorded-2026-12-09.json") if line["id"] != "northern"]
    builder = TubeStatusBuilder(DEFAULT_LINES)
    with caplog.at_level(logging.DEBUG):
        view = builder.build(data, ("northern", "circle"))
    assert [line.id for line in view.good] == ["circle"]
    assert caplog.text == ""


def test_no_chosen_lines_gives_an_empty_view():
    view = TubeStatusBuilder(DEFAULT_LINES).build(load("tfl/recorded-2026-12-09.json"), ())
    assert view.good == [] and view.disrupted == []


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ()),
        ("  ", ()),
        (",", ()),
        ("central", ("central",)),
        (" Jubilee , central,jubilee,", ("central", "jubilee")),
        ("victoria,bakerloo,circle", ("circle", "bakerloo", "victoria")),
        ("crossrail-3,central,<script>", ("central",)),
    ],
)
def test_parse_requested_lines(raw, expected):
    assert parse_requested_lines(raw) == expected
