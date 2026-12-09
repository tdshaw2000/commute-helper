"""A fake RTT + TfL for web tests, local runs and Playwright: serves the fixtures."""

import copy
from datetime import timedelta

import httpx

from commute_helper.clock import Clock
from tests.fixtures import load

ACCESS_TOKEN = "fake-access-token-not-secret"


class FakeUpstream:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.calls: list[httpx.Request] = []
        self.departures = {
            ("AYS", "MYB"): load("rtt/location-busy.json"),
            ("MYB", "AYS"): load("rtt/location-delayed.json"),
        }
        self.tube = load("tfl/recorded-2026-12-09.json")
        self.fail_rtt = False
        self.fail_tfl = False

    def rtt_calls(self) -> list[httpx.Request]:
        return [r for r in self.calls if r.url.host == "data.rtt.io"]

    def tfl_calls(self) -> list[httpx.Request]:
        return [r for r in self.calls if r.url.host == "api.tfl.gov.uk"]

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if request.url.host == "api.tfl.gov.uk":
            if self.fail_tfl:
                return httpx.Response(503)
            return httpx.Response(200, json=copy.deepcopy(self.tube))
        if self.fail_rtt:
            return httpx.Response(503)
        path = request.url.path
        if path == "/api/get_access_token":
            until = (self.clock.now() + timedelta(minutes=20)).isoformat()
            return httpx.Response(200, json={"token": ACCESS_TOKEN, "validUntil": until})
        if path == "/gb-nr/location":
            key = (request.url.params["code"], request.url.params["filterTo"])
            body = self.departures.get(key)
            return httpx.Response(204) if body is None else httpx.Response(200, json=body)
        if path == "/gb-nr/service":
            name = f"rtt/service-{request.url.params['identity']}.json"
            try:
                return httpx.Response(200, json=load(name))
            except FileNotFoundError:
                return httpx.Response(404)
        return httpx.Response(404)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
