"""Shared cache, single-flight refreshes and the RTT request budget (design §7)."""

import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from commute_helper.clock import Clock
from commute_helper.errors import BudgetSpent, UpstreamError

log = logging.getLogger(__name__)

DEPARTURES_TTL = timedelta(seconds=30)
TUBE_TTL = timedelta(seconds=60)
CALLING_POINTS_TTL = timedelta(minutes=2)

RTT_BUDGET = 6
RTT_WINDOW = timedelta(seconds=60)


class RequestBudget:
    """At most `limit` requests in any sliding `window`, plus a hold-off after a 429."""

    def __init__(self, clock: Clock, limit: int = RTT_BUDGET, window: timedelta = RTT_WINDOW):
        self._clock = clock
        self._limit = limit
        self._window = window
        self._sent: deque[datetime] = deque()
        self._hold_until: datetime | None = None

    def acquire(self) -> None:
        """Spend one request, or raise BudgetSpent without spending anything."""
        now = self._clock.now()
        if self._hold_until is not None and now < self._hold_until:
            raise BudgetSpent()
        while self._sent and now - self._sent[0] >= self._window:
            self._sent.popleft()
        if len(self._sent) >= self._limit:
            raise BudgetSpent()
        self._sent.append(now)

    def hold_off(self, seconds: float) -> None:
        until = self._clock.now() + timedelta(seconds=max(seconds, 0))
        if self._hold_until is None or until > self._hold_until:
            self._hold_until = until


@dataclass(frozen=True)
class Result:
    """What a cache lookup gives the web layer. `value` is None only when nothing good was ever
    fetched; then `error` says why."""

    value: Any
    fetched_at: datetime | None
    stale: bool
    error: str | None


@dataclass
class _Entry:
    value: Any = None
    fetched_at: datetime | None = None
    attempted_at: datetime | None = None
    error: str | None = None
    has_value: bool = False


class UpstreamCache:
    """Per-key cache. A fresh entry is returned as is; otherwise one shared refresh runs (other
    callers wait for it), and on failure the last good value comes back marked stale."""

    def __init__(self, clock: Clock, max_entries: int = 200) -> None:
        self._clock = clock
        self._entries: dict[str, _Entry] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._max_entries = max_entries

    def _result(self, entry: _Entry, stale: bool) -> Result:
        return Result(
            value=entry.value if entry.has_value else None,
            fetched_at=entry.fetched_at,
            stale=stale or not entry.has_value,
            error=entry.error,
        )

    def _fresh(self, entry: _Entry, ttl: timedelta) -> bool:
        now = self._clock.now()
        return entry.attempted_at is not None and now - entry.attempted_at < ttl

    async def get(self, key: str, ttl: timedelta, fetch: Callable[[], Awaitable[Any]]) -> Result:
        entry = self._entries.get(key)
        if entry is not None and self._fresh(entry, ttl):
            return self._result(entry, stale=entry.error is not None)
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            entry = self._entries.setdefault(key, _Entry())
            if self._fresh(entry, ttl):  # someone else refreshed while we waited
                return self._result(entry, stale=entry.error is not None)
            started = self._clock.now()
            try:
                value = await fetch()
            except UpstreamError as error:
                entry.error = str(error)
                if not isinstance(error, BudgetSpent):
                    # Set only once the attempt is over, so callers that arrive meanwhile
                    # queue on the lock instead of taking the half-finished entry.
                    entry.attempted_at = started
                    log.warning("upstream call for %s failed: %s", key.split(":")[0], error)
                # A refused budget called nothing, so the next request may try again.
                self._trim()
                return self._result(entry, stale=True)
            entry.value, entry.has_value = value, True
            entry.attempted_at = entry.fetched_at = started
            entry.error = None
            self._trim()
            return self._result(entry, stale=False)

    def _age_key(self, key: str) -> float:
        when = self._entries[key].attempted_at
        return when.timestamp() if when else float("-inf")

    def _trim(self) -> None:
        while len(self._entries) > self._max_entries:
            oldest = min(self._entries, key=self._age_key)
            del self._entries[oldest]
            self._locks.pop(oldest, None)
