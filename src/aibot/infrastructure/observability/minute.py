"""The listener's minute loop: a live database check, a Telegram pulse with a timeout, one ping.

Decision 0008.11c. The loop runs with or without a ping key; the key only decides whether pings
are sent. The ping uses the same readiness as /ready (health.is_ready), so both agree.
"""

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable

from aibot.infrastructure.observability import health
from aibot.infrastructure.observability.heartbeat import ping

DB_TIMEOUT_S = 2.0
PULSE_TIMEOUT_S = 10.0
INTERVAL_S = 60.0
SLUG = "aibot-listener"

log = logging.getLogger(__name__)

Send = Callable[..., bool]


async def _db_ok(db_check: Callable[[], bool]) -> bool:
    try:
        async with asyncio.timeout(DB_TIMEOUT_S):
            return bool(await asyncio.to_thread(db_check))
    except Exception:  # includes the timeout
        return False


async def tick(
    key: str | None,
    slug: str,
    *,
    db_check: Callable[[], bool],
    pulse: Callable[[], Awaitable[object]],
    send: Send = ping,
) -> None:
    """One minute: the database check, then the Telegram pulse, then one ping."""
    db_ok = await _db_ok(db_check)
    try:
        async with asyncio.timeout(PULSE_TIMEOUT_S):
            await pulse()
        health.mark_telegram_ok()
    except Exception as error:  # a failed pulse leaves the Telegram timestamp stale
        log.warning("minute pulse failed: %s", type(error).__name__)
    if key:
        ready = health.is_ready(db_ok)
        await asyncio.to_thread(send, key, "" if ready else "/fail", slug)


async def run(
    db_check: Callable[[], bool],
    pulse: Callable[[], Awaitable[object]],
    *,
    interval: float = INTERVAL_S,
    send: Send = ping,
) -> None:
    """The loop: `/start` once when a key is set, then a tick per interval, forever."""
    key = os.environ.get("HC_PING_KEY") or None
    if key:
        await asyncio.to_thread(send, key, "/start", SLUG)
    while True:
        await tick(key, SLUG, db_check=db_check, pulse=pulse, send=send)
        await asyncio.sleep(interval)
