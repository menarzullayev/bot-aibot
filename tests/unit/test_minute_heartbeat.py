"""The listener's minute loop: a live database check, a Telegram pulse with a timeout, one ping.

Decision 0008.11c. The loop runs with or without a ping key; the key only decides whether pings
are sent. /ready and the ping follow the same readiness, never a flag set once at start-up.
"""

import asyncio
import time
from typing import Any

from aibot.infrastructure.observability import health, minute


class _Sends:
    def __init__(self) -> None:
        self.signals: list[str] = []

    def __call__(self, key: str | None, signal: str = "", slug: str = "") -> bool:
        self.signals.append(signal)
        return True


async def _run_ticks(db: list[bool], pulse: Any, sends: _Sends, key: str | None = "KEY") -> None:
    states = list(db)

    def db_check() -> bool:  # synchronous, like aibot's _db_ok
        return states.pop(0) if len(states) > 1 else states[0]

    for _ in range(len(db)):
        await minute.tick(key, "aibot-listener", db_check=db_check, pulse=pulse, send=sends)


async def _ok_pulse() -> None:
    return None


async def test_database_down_pings_fail_and_recovery_pings_plain(monkeypatch) -> None:
    health._last_telegram_ok = None
    sends = _Sends()
    calls = 0

    async def pulse() -> None:
        nonlocal calls
        calls += 1

    monkeypatch.setattr(minute, "DB_TIMEOUT_S", 2.0)
    await _run_ticks([True, False, True], pulse, sends)

    assert sends.signals == ["", "/fail", ""]
    assert calls == 3


async def test_a_hung_database_check_times_out_and_pings_fail(monkeypatch) -> None:
    health._last_telegram_ok = None
    monkeypatch.setattr(minute, "DB_TIMEOUT_S", 0.05)
    sends = _Sends()

    def hung() -> bool:
        time.sleep(0.5)  # a blocking check; the thread outlives the timeout, the loop does not
        return True

    await minute.tick("KEY", "aibot-listener", db_check=hung, pulse=_ok_pulse, send=sends)

    assert sends.signals == ["/fail"]


async def test_a_hung_pulse_times_out_and_is_not_recorded(monkeypatch) -> None:
    health._last_telegram_ok = None
    monkeypatch.setattr(minute, "PULSE_TIMEOUT_S", 0.05)
    sends = _Sends()

    async def hung_pulse() -> None:
        await asyncio.sleep(3600)

    def db_ok() -> bool:
        return True

    await minute.tick("KEY", "aibot-listener", db_check=db_ok, pulse=hung_pulse, send=sends)

    assert health.telegram_ok_age() is None
    assert sends.signals == ["/fail"]


async def test_without_a_key_the_pulse_runs_and_nothing_is_sent() -> None:
    health._last_telegram_ok = None
    sends = _Sends()
    pulses: list[int] = []

    async def pulse() -> None:
        pulses.append(1)

    def db_ok() -> bool:
        return True

    await minute.tick(None, "aibot-listener", db_check=db_ok, pulse=pulse, send=sends)

    assert pulses == [1]
    assert sends.signals == []
