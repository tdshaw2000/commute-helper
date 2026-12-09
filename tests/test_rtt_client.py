"""RTT client with httpx.MockTransport (task 4.5)."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from commute_helper.clock import FixedClock
from commute_helper.errors import BudgetSpent, RateLimited, UpstreamError
from commute_helper.rtt.client import RttClient
from commute_helper.upstream import RequestBudget
from tests.fixtures import load

REFRESH = "refresh-secret-value"
VERSION = "2026-01-18"


class FakeRtt:
    """Records requests; issues access tokens; answers data calls from a queue or a default."""

    def __init__(self, clock, token_life=timedelta(minutes=20)):
        self.clock = clock
        self.token_life = token_life
        self.requests: list[httpx.Request] = []
        self.issued = 0
        self.data_responses: list[httpx.Response] = []
        self.default = httpx.Response(200, json=load("rtt/location-busy.json"))

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/api/get_access_token":
            assert request.headers["Authorization"] == f"Bearer {REFRESH}"
            self.issued += 1
            until = (self.clock.now() + self.token_life).isoformat()
            return httpx.Response(200, json={"token": f"access-{self.issued}", "validUntil": until})
        if self.data_responses:
            return self.data_responses.pop(0)
        return self.default

    def data_requests(self):
        return [r for r in self.requests if r.url.path != "/api/get_access_token"]


@pytest.fixture
def clock():
    return FixedClock(datetime(2026, 12, 9, 8, 5, tzinfo=UTC))


@pytest.fixture
def fake(clock):
    return FakeRtt(clock)


def make_client(fake, clock, budget=None):
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    budget = budget or RequestBudget(clock, limit=100)
    return RttClient(http, REFRESH, VERSION, clock, budget)


async def test_departures_query_and_headers(fake, clock):
    body = await make_client(fake, clock).departures("AYS", "MYB")
    assert body["services"]
    token_request, data_request = fake.requests
    assert token_request.headers["Version"] == VERSION
    assert data_request.url.path == "/gb-nr/location"
    assert dict(data_request.url.params) == {"code": "AYS", "filterTo": "MYB", "timeWindow": "120"}
    assert data_request.headers["Authorization"] == "Bearer access-1"
    assert data_request.headers["Version"] == VERSION


async def test_token_is_reused_until_two_minutes_before_expiry(fake, clock):
    client = make_client(fake, clock)
    await client.departures("AYS", "MYB")
    clock.advance(minutes=17, seconds=59)  # 2 min 1 s left
    await client.departures("AYS", "MYB")
    assert fake.issued == 1
    clock.advance(seconds=2)  # 1 min 59 s left
    await client.departures("AYS", "MYB")
    assert fake.issued == 2
    assert fake.data_requests()[-1].headers["Authorization"] == "Bearer access-2"


async def test_expiry_without_offset_is_london_time(fake, clock):
    def handler(request):
        if request.url.path == "/api/get_access_token":
            # 08:25 London, given without an offset; in December that is 08:25 UTC.
            return httpx.Response(200, json={"token": "t1", "validUntil": "2026-12-09T08:25:00"})
        return httpx.Response(204)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = RttClient(http, REFRESH, VERSION, clock, RequestBudget(clock, limit=100))
    await client.departures("AYS", "MYB")
    assert client._valid_until == datetime(2026, 12, 9, 8, 25, tzinfo=UTC)


async def test_rejected_token_renews_once_and_retries_once(fake, clock):
    fake.data_responses = [httpx.Response(401)]
    body = await make_client(fake, clock).departures("AYS", "MYB")
    assert body["services"]
    assert fake.issued == 2
    assert [r.headers["Authorization"] for r in fake.data_requests()] == [
        "Bearer access-1",
        "Bearer access-2",
    ]


async def test_second_401_is_an_error_not_a_loop(fake, clock):
    fake.data_responses = [httpx.Response(401), httpx.Response(401)]
    with pytest.raises(UpstreamError):
        await make_client(fake, clock).departures("AYS", "MYB")
    assert len(fake.data_requests()) == 2


async def test_204_means_no_trains(fake, clock):
    fake.default = httpx.Response(204)
    assert await make_client(fake, clock).departures("AYS", "MYB") is None


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500),
        httpx.Response(400),
        httpx.Response(200, text="<html>oops</html>"),
        httpx.Response(200, json=["not", "an", "object"]),
    ],
)
async def test_bad_responses_raise_upstream_error(fake, clock, response):
    fake.default = response
    with pytest.raises(UpstreamError):
        await make_client(fake, clock).departures("AYS", "MYB")


async def test_network_error_raises_upstream_error(clock):
    def handler(request):
        raise httpx.ConnectTimeout("timed out", request=request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = RttClient(http, REFRESH, VERSION, clock, RequestBudget(clock, limit=100))
    with pytest.raises(UpstreamError, match="unreachable"):
        await client.departures("AYS", "MYB")


async def test_failed_token_exchange(clock):
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    client = RttClient(http, REFRESH, VERSION, clock, RequestBudget(clock, limit=100))
    with pytest.raises(UpstreamError, match="token exchange failed"):
        await client.departures("AYS", "MYB")


async def test_429_holds_off_for_retry_after(fake, clock):
    budget = RequestBudget(clock, limit=100)
    client = make_client(fake, clock, budget)
    fake.data_responses = [httpx.Response(429, headers={"Retry-After": "20"})]
    with pytest.raises(RateLimited) as caught:
        await client.departures("AYS", "MYB")
    assert caught.value.retry_after == 20
    sent = len(fake.requests)
    clock.advance(seconds=19)
    with pytest.raises(BudgetSpent):
        await client.departures("AYS", "MYB")
    assert len(fake.requests) == sent
    clock.advance(seconds=1)
    assert await client.departures("AYS", "MYB")


async def test_token_exchange_counts_against_the_budget(fake, clock):
    client = make_client(fake, clock, RequestBudget(clock, limit=2))
    await client.departures("AYS", "MYB")  # token + data = 2
    with pytest.raises(BudgetSpent):
        await client.departures("AYS", "MYB")
    assert len(fake.requests) == 2


async def test_service_query(fake, clock):
    fake.default = httpx.Response(200, json=load("rtt/service-C10001.json"))
    body = await make_client(fake, clock).service("C10001", "2026-12-09")
    assert body["service"]["locations"]
    request = fake.data_requests()[0]
    assert request.url.path == "/gb-nr/service"
    assert dict(request.url.params) == {"identity": "C10001", "departureDate": "2026-12-09"}


async def test_no_token_in_logs(fake, clock, caplog):
    caplog.set_level(logging.DEBUG)
    client = make_client(fake, clock)
    fake.data_responses = [httpx.Response(401)]
    await client.departures("AYS", "MYB")
    fake.default = httpx.Response(500)
    with pytest.raises(UpstreamError) as caught:
        await client.departures("AYS", "MYB")
    text = caplog.text + str(caught.value)
    assert REFRESH not in text
    assert "access-1" not in text and "access-2" not in text


async def test_simultaneous_requests_share_one_token_exchange(fake, clock):
    async def slow_handler(request):
        if request.url.path == "/api/get_access_token":
            await asyncio.sleep(0.02)  # let the other callers arrive mid-exchange
        return fake.handler(request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(slow_handler))
    client = RttClient(http, REFRESH, VERSION, clock, RequestBudget(clock, limit=100))
    await asyncio.gather(*(client.departures("AYS", "MYB") for _ in range(3)))
    assert fake.issued == 1
