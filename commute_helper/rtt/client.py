"""Realtime Trains HTTP calls (design §4). Thin: parsing lives in rtt/models.py."""

import asyncio
import logging
from datetime import datetime, timedelta

import httpx

from commute_helper.clock import Clock
from commute_helper.errors import RateLimited, UpstreamError
from commute_helper.timeutil import parse_upstream_time
from commute_helper.upstream import RequestBudget

log = logging.getLogger(__name__)

BASE_URL = "https://data.rtt.io"
RENEW_BEFORE = timedelta(minutes=2)
TIMEOUT = httpx.Timeout(10.0)
DEFAULT_RETRY_AFTER = 60.0


def _retry_after(response: httpx.Response) -> float:
    try:
        return max(float(response.headers.get("Retry-After", "")), 0.0)
    except ValueError:
        return DEFAULT_RETRY_AFTER


class RttClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        refresh_token: str,
        api_version: str,
        clock: Clock,
        budget: RequestBudget,
        base_url: str = BASE_URL,
    ) -> None:
        self._http = http
        self._refresh_token = refresh_token
        self._version = api_version
        self._clock = clock
        self._budget = budget
        self._base = base_url.rstrip("/")
        self._renew_lock = asyncio.Lock()  # one token exchange at a time
        self._access_token: str | None = None
        self._valid_until: datetime | None = None

    async def _send(self, path: str, token: str, params: dict | None = None) -> httpx.Response:
        self._budget.acquire()
        try:
            response = await self._http.get(
                f"{self._base}{path}",
                params=params,
                headers={"Authorization": f"Bearer {token}", "Version": self._version},
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as error:
            raise UpstreamError(f"Realtime Trains unreachable ({type(error).__name__})") from None
        if response.status_code == 429:
            retry_after = _retry_after(response)
            self._budget.hold_off(retry_after)
            raise RateLimited(retry_after)
        return response

    async def _renew(self) -> str:
        response = await self._send("/api/get_access_token", self._refresh_token)
        if response.status_code != 200:
            raise UpstreamError(f"Realtime Trains token exchange failed ({response.status_code})")
        try:
            body = response.json()
            token = body["token"]
            valid_until = parse_upstream_time(body.get("validUntil"))
        except (ValueError, KeyError, TypeError):
            raise UpstreamError("Realtime Trains token response was malformed") from None
        if not isinstance(token, str) or not token:
            raise UpstreamError("Realtime Trains token response was malformed")
        self._access_token = token
        # Without an expiry, assume the short life RTT documents and renew early.
        self._valid_until = valid_until or self._clock.now() + timedelta(minutes=10)
        log.info("obtained RTT access token valid until %s", self._valid_until.isoformat())
        return token

    async def _token(self, rejected: str | None = None) -> str:
        """A usable access token, renewing it if needed. Callers that arrive during a
        renewal wait for it and reuse its token. `rejected` is a token RTT just refused."""
        async with self._renew_lock:
            if (
                self._access_token is not None
                and self._access_token != rejected
                and self._valid_until is not None
                and self._valid_until - self._clock.now() >= RENEW_BEFORE
            ):
                return self._access_token
            return await self._renew()

    async def _get(self, path: str, params: dict) -> httpx.Response:
        token = await self._token()
        response = await self._send(path, token, params)
        if response.status_code == 401:
            response = await self._send(path, await self._token(rejected=token), params)
        if response.status_code in (200, 204):
            return response
        raise UpstreamError(f"Realtime Trains returned {response.status_code}")

    @staticmethod
    def _json(response: httpx.Response) -> dict | None:
        if response.status_code == 204:
            return None
        try:
            body = response.json()
        except ValueError:
            raise UpstreamError("Realtime Trains sent a malformed response") from None
        if not isinstance(body, dict):
            raise UpstreamError("Realtime Trains sent a malformed response")
        return body

    async def departures(self, origin: str, destination: str) -> dict | None:
        """The /gb-nr/location line-up for the next 2 hours; None when RTT answers 204."""
        params = {"code": origin, "filterTo": destination, "timeWindow": "120"}
        return self._json(await self._get("/gb-nr/location", params))

    async def service(self, identity: str, departure_date: str) -> dict:
        params = {"identity": identity, "departureDate": departure_date}
        body = self._json(await self._get("/gb-nr/service", params))
        if body is None:
            raise UpstreamError("Realtime Trains has no details for this train")
        return body
