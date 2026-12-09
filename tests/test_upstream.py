"""Shared cache, single-flight and RTT budget (tasks 6.1, 6.2; specs/upstream-access)."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from commute_helper.clock import FixedClock
from commute_helper.errors import BudgetSpent, UpstreamError
from commute_helper.upstream import (
    CALLING_POINTS_TTL,
    DEPARTURES_TTL,
    TUBE_TTL,
    RequestBudget,
    UpstreamCache,
)

T0 = datetime(2026, 12, 9, 8, 0, tzinfo=UTC)


@pytest.fixture
def clock():
    return FixedClock(T0)


def test_ttls_match_spec():
    assert DEPARTURES_TTL == timedelta(seconds=30)
    assert TUBE_TTL == timedelta(seconds=60)
    assert CALLING_POINTS_TTL == timedelta(minutes=2)


class Counter:
    def __init__(self, value="data", delay=0.0):
        self.calls = 0
        self.value = value
        self.delay = delay
        self.fail: Exception | None = None

    async def __call__(self):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise self.fail
        return f"{self.value}-{self.calls}"


async def test_many_simultaneous_requests_make_one_call(clock):
    cache, fetch = UpstreamCache(clock), Counter(delay=0.05)
    results = await asyncio.gather(*(cache.get("tube", TUBE_TTL, fetch) for _ in range(20)))
    assert fetch.calls == 1
    assert {r.value for r in results} == {"data-1"}
    assert not any(r.stale for r in results)


async def test_fresh_entry_served_from_cache(clock):
    cache, fetch = UpstreamCache(clock), Counter()
    first = await cache.get("departures:AYS:MYB", DEPARTURES_TTL, fetch)
    clock.advance(seconds=10)
    again = await cache.get("departures:AYS:MYB", DEPARTURES_TTL, fetch)
    assert fetch.calls == 1
    assert again.fetched_at == first.fetched_at == T0
    clock.advance(seconds=20)
    refreshed = await cache.get("departures:AYS:MYB", DEPARTURES_TTL, fetch)
    assert fetch.calls == 2
    assert refreshed.value == "data-2"
    assert refreshed.fetched_at == T0 + timedelta(seconds=30)


async def test_keys_are_independent(clock):
    cache, fetch = UpstreamCache(clock), Counter()
    await cache.get("departures:AYS:MYB", DEPARTURES_TTL, fetch)
    await cache.get("departures:MYB:AYS", DEPARTURES_TTL, fetch)
    assert fetch.calls == 2


async def test_failure_returns_last_good_value_marked_stale(clock):
    cache, fetch = UpstreamCache(clock), Counter()
    await cache.get("tube", TUBE_TTL, fetch)
    clock.advance(minutes=3)
    fetch.fail = UpstreamError("TfL unreachable (ReadTimeout)")
    result = await cache.get("tube", TUBE_TTL, fetch)
    assert (result.value, result.fetched_at, result.stale) == ("data-1", T0, True)
    assert result.error == "TfL unreachable (ReadTimeout)"


async def test_failure_is_not_retried_within_ttl(clock):
    cache, fetch = UpstreamCache(clock), Counter()
    fetch.fail = UpstreamError("down")
    await cache.get("tube", TUBE_TTL, fetch)
    clock.advance(seconds=30)
    result = await cache.get("tube", TUBE_TTL, fetch)
    assert fetch.calls == 1
    assert result.stale and result.error == "down"


async def test_recovery_clears_stale(clock):
    cache, fetch = UpstreamCache(clock), Counter()
    fetch.fail = UpstreamError("down")
    await cache.get("tube", TUBE_TTL, fetch)
    clock.advance(seconds=60)
    fetch.fail = None
    result = await cache.get("tube", TUBE_TTL, fetch)
    assert (result.value, result.stale, result.error) == ("data-2", False, None)


async def test_first_call_fails_gives_error_state(clock):
    cache, fetch = UpstreamCache(clock), Counter()
    fetch.fail = UpstreamError("Realtime Trains returned 503")
    result = await cache.get("departures:AYS:MYB", DEPARTURES_TTL, fetch)
    assert result.value is None and result.fetched_at is None
    assert result.stale and result.error


async def test_budget_spent_serves_stale_and_retries_next_request(clock):
    cache, fetch = UpstreamCache(clock), Counter()
    await cache.get("departures:AYS:MYB", DEPARTURES_TTL, fetch)
    clock.advance(seconds=31)
    fetch.fail = BudgetSpent()
    result = await cache.get("departures:AYS:MYB", DEPARTURES_TTL, fetch)
    assert (result.value, result.stale) == ("data-1", True)
    fetch.fail = None
    clock.advance(seconds=1)
    result = await cache.get("departures:AYS:MYB", DEPARTURES_TTL, fetch)
    assert (result.value, result.stale) == ("data-3", False)


async def test_cache_is_bounded(clock):
    cache, fetch = UpstreamCache(clock, max_entries=3), Counter()
    for i in range(5):
        clock.advance(seconds=1)
        await cache.get(f"calling:{i}", CALLING_POINTS_TTL, fetch)
    assert len(cache._entries) == 3
    assert set(cache._entries) == {"calling:2", "calling:3", "calling:4"}


def test_seventh_request_in_a_minute_is_refused(clock):
    budget = RequestBudget(clock)
    for _ in range(6):
        budget.acquire()
        clock.advance(seconds=5)
    with pytest.raises(BudgetSpent):
        budget.acquire()
    clock.advance(seconds=30)  # first request was 60 s ago now
    budget.acquire()


def test_refusal_spends_nothing(clock):
    budget = RequestBudget(clock, limit=1)
    budget.acquire()
    for _ in range(5):
        with pytest.raises(BudgetSpent):
            budget.acquire()
    clock.advance(seconds=60)
    budget.acquire()


def test_never_more_than_six_in_any_sixty_seconds(clock):
    budget = RequestBudget(clock)
    sent = []
    for _ in range(600):
        try:
            budget.acquire()
            sent.append(clock.now())
        except BudgetSpent:
            pass
        clock.advance(seconds=1)
    for i, start in enumerate(sent):
        assert sum(1 for t in sent[i:] if t - start < timedelta(seconds=60)) <= 6


def test_hold_off(clock):
    budget = RequestBudget(clock)
    budget.hold_off(20)
    clock.advance(seconds=19)
    with pytest.raises(BudgetSpent):
        budget.acquire()
    clock.advance(seconds=1)
    budget.acquire()


async def test_cache_is_bounded_when_calls_fail(clock):
    cache, fetch = UpstreamCache(clock, max_entries=3), Counter()
    fetch.fail = UpstreamError("down")
    for i in range(5):
        clock.advance(seconds=1)
        await cache.get(f"calling:{i}", CALLING_POINTS_TTL, fetch)
    assert len(cache._entries) == 3
    assert len(cache._locks) <= 3
