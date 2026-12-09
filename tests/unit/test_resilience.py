"""Tests of the copied retry policy (decisions 0008.81, 0008.84, 0008.85).
Limiter tests are kept only in projects that copy limiter.py.
"""

from typing import Any

import pytest
from aibot.resilience.retry import (
    MAX_BACKOFF,
    MAX_FLOOD_WAIT,
    external_retry,
    flood_wait_seconds,
    is_transient,
)
from hypothesis import given
from hypothesis import strategies as st


class TelegramRetryAfterError(Exception):  # shaped like aiogram's
    def __init__(self, retry_after: int) -> None:
        super().__init__(f"Flood control exceeded. Retry in {retry_after} seconds")
        self.retry_after = retry_after


class FloodWaitError(Exception):  # shaped like Kurigram's
    def __init__(self, value: int) -> None:
        super().__init__(f"A wait of {value} seconds is required")
        self.value = value


class TelegramBadRequestError(Exception):
    pass


class ClientResponseError(Exception):  # shaped like aiohttp's
    def __init__(self, status: int) -> None:
        super().__init__(status)
        self.status = status


class ServerDisconnectedError(Exception):
    pass


def flaky(failures: list[BaseException], result: str = "ok") -> Any:
    calls = {"n": 0}

    async def call() -> str:
        calls["n"] += 1
        if failures:
            raise failures.pop(0)
        return result

    return call, calls


@pytest.fixture
def slept() -> list[float]:
    return []


def fake_sleep(slept: list[float]) -> Any:
    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    return sleep


async def test_transient_errors_are_retried_until_success(slept: list[float]) -> None:
    call, calls = flaky([ServerDisconnectedError(), TimeoutError(), ClientResponseError(503)])
    assert await external_retry(sleep=fake_sleep(slept))(call)() == "ok"
    assert calls["n"] == 4
    assert len(slept) == 3
    assert all(0 < s <= MAX_BACKOFF + 0.5 for s in slept)


async def test_permanent_errors_fail_at_once(slept: list[float]) -> None:
    for exc in (
        TelegramBadRequestError("chat not found"),
        ClientResponseError(400),
        ValueError("bad input"),
    ):
        call, calls = flaky([exc])
        with pytest.raises(type(exc)):
            await external_retry(sleep=fake_sleep(slept))(call)()
        assert calls["n"] == 1
    assert slept == []


async def test_flood_wait_is_honoured(slept: list[float]) -> None:
    call, _ = flaky([TelegramRetryAfterError(3), FloodWaitError(7)])
    assert await external_retry(sleep=fake_sleep(slept))(call)() == "ok"
    assert slept == [3.5, 7.5]


async def test_long_flood_wait_goes_back_to_the_caller(slept: list[float]) -> None:
    call, calls = flaky([TelegramRetryAfterError(int(MAX_FLOOD_WAIT) + 1)])
    with pytest.raises(TelegramRetryAfterError):
        await external_retry(sleep=fake_sleep(slept))(call)()
    assert calls["n"] == 1


async def test_attempts_are_bounded_and_last_error_reraised(slept: list[float]) -> None:
    call, calls = flaky([ServerDisconnectedError() for _ in range(10)])
    with pytest.raises(ServerDisconnectedError):
        await external_retry(attempts=3, sleep=fake_sleep(slept))(call)()
    assert calls["n"] == 3


@given(st.integers(min_value=-5, max_value=10_000))
def test_flood_wait_parsing_never_invents_a_wait(seconds: int) -> None:
    parsed = flood_wait_seconds(TelegramRetryAfterError(seconds))
    assert parsed == (float(seconds) if seconds >= 0 else None)
    assert flood_wait_seconds(ValueError(seconds)) is None


@given(st.integers(min_value=100, max_value=599))
def test_only_listed_http_statuses_are_transient(status: int) -> None:
    assert is_transient(ClientResponseError(status)) == (
        status in {408, 425, 429, 500, 502, 503, 504}
    )
