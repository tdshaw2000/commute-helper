"""TfL Unified API call for Tube line status."""

import httpx

from commute_helper.errors import UpstreamError

BASE_URL = "https://api.tfl.gov.uk"
TIMEOUT = httpx.Timeout(10.0)


class TflClient:
    def __init__(self, http: httpx.AsyncClient, app_key: str | None, base_url: str = BASE_URL):
        self._http = http
        self._app_key = app_key or None
        self._base = base_url.rstrip("/")

    async def tube_status(self) -> list:
        params = {"app_key": self._app_key} if self._app_key else None
        try:
            response = await self._http.get(
                f"{self._base}/Line/Mode/tube/Status", params=params, timeout=TIMEOUT
            )
        except httpx.HTTPError as error:
            raise UpstreamError(f"TfL unreachable ({type(error).__name__})") from None
        if response.status_code != 200:
            raise UpstreamError(f"TfL returned {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise UpstreamError("TfL sent a malformed response") from None
        if not isinstance(body, list):
            raise UpstreamError("TfL sent a malformed response")
        return body
