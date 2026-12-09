"""Every fixture must match the vendored schema of the endpoint it stands in for (tasks 2.1-2.4)."""

import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest
import yaml
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT4, DRAFT202012

from tests.fixtures import FIXTURES, load, names

VENDOR = Path(__file__).resolve().parents[1] / "vendor"
RTT_URI = "urn:rtt-openapi"
TFL_URI = "urn:tfl-swagger"


def _rtt_doc():
    return yaml.safe_load((VENDOR / "rtt-openapi.yml").read_text())


def _tfl_doc():
    return json.loads((VENDOR / "tfl-swagger.json").read_text())


def _pointer(*parts: str) -> str:
    return "/".join(p.replace("~", "~0").replace("/", "~1") for p in parts)


def _rtt_validator(path: str):
    registry = Registry().with_resource(RTT_URI, Resource(_rtt_doc(), DRAFT202012))
    ref = _pointer(
        "paths", path, "get", "responses", "200", "content", "application/json", "schema"
    )
    return jsonschema.Draft202012Validator({"$ref": f"{RTT_URI}#/{ref}"}, registry=registry)


def _tfl_validator(path: str):
    registry = Registry().with_resource(TFL_URI, Resource(_tfl_doc(), DRAFT4))
    ref = _pointer("paths", path, "get", "responses", "200", "schema")
    return jsonschema.Draft4Validator({"$ref": f"{TFL_URI}#/{ref}"}, registry=registry)


RTT_LOCATION = _rtt_validator("/gb-nr/location")
RTT_SERVICE = _rtt_validator("/gb-nr/service")
TFL_STATUS = _tfl_validator("/Line/Mode/{modes}/Status")
TFL_SEVERITY = _tfl_validator("/Line/Meta/Severity")


def test_vendored_files_load():
    assert _rtt_doc()["openapi"].startswith("3.1")
    assert _tfl_doc()["swagger"] == "2.0"


@pytest.mark.parametrize("name", names("rtt", "location-"))
def test_rtt_location_fixture_matches_schema(name):
    RTT_LOCATION.validate(load(f"rtt/{name}"))


@pytest.mark.parametrize("name", names("rtt", "service-"))
def test_rtt_service_fixture_matches_schema(name):
    RTT_SERVICE.validate(load(f"rtt/{name}"))


@pytest.mark.parametrize("name", [n for n in names("tfl") if not n.startswith("severity-")])
def test_tfl_status_fixture_matches_schema(name):
    TFL_STATUS.validate(load(f"tfl/{name}"))


@pytest.mark.parametrize("name", names("tfl", "severity-"))
def test_tfl_severity_fixture_matches_schema(name):
    TFL_SEVERITY.validate(load(f"tfl/{name}"))


def test_every_fixture_is_covered_by_a_contract():
    covered = set(names("rtt", "location-")) | set(names("rtt", "service-"))
    assert covered == set(names("rtt"))


def test_broken_rtt_fixture_fails():
    broken = copy.deepcopy(load("rtt/location-busy.json"))
    broken["services"][0]["scheduleMetadata"]["modeType"] = "HOVERCRAFT"
    with pytest.raises(jsonschema.ValidationError):
        RTT_LOCATION.validate(broken)
    broken = copy.deepcopy(load("rtt/location-busy.json"))
    broken["services"] = {"not": "a list"}
    with pytest.raises(jsonschema.ValidationError):
        RTT_LOCATION.validate(broken)


def test_broken_tfl_fixture_fails():
    broken = copy.deepcopy(load("tfl/recorded-2026-12-09.json"))
    broken[0]["lineStatuses"][0]["statusSeverity"] = "ten"
    with pytest.raises(jsonschema.ValidationError):
        TFL_STATUS.validate(broken)


TOKEN_LIKE = re.compile(r"[A-Za-z0-9_\-=+/]{32,}")


@pytest.mark.parametrize("path", sorted(FIXTURES.rglob("*.json")), ids=lambda p: p.name)
def test_fixture_holds_no_credentials(path):
    text = path.read_text()
    assert "bearer" not in text.lower()
    assert "app_key" not in text.lower()
    assert not TOKEN_LIKE.findall(text), "token-like string in fixture"


def test_credential_check_catches_a_token():
    for planted in (
        '{"token": "9f2c4e1ab7d84f0c9e3a5b6d7c8e9f0a1b2c3d4e"}',
        '{"t": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyIiwiZXhwIjoxNzAwMDAwMDAwfQ.c2lnbmF0dXJl"}',
    ):
        assert TOKEN_LIKE.findall(planted)
