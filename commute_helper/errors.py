"""Errors raised by the upstream clients. Messages are short and safe to show in the page."""


class UpstreamError(Exception):
    """An upstream call failed (network error, timeout, 5xx, malformed response, ...)."""


class RateLimited(UpstreamError):
    """The upstream answered 429; no calls until `retry_after` seconds have passed."""

    def __init__(self, retry_after: float) -> None:
        super().__init__("Rate limited by Realtime Trains")
        self.retry_after = retry_after


class BudgetSpent(UpstreamError):
    """Our own RTT request budget is spent for now, so no call was made."""

    def __init__(self) -> None:
        super().__init__("Request budget spent; showing the last data")
