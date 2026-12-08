"""HTTP probes on 127.0.0.1: /health (liveness), /ready (DB and a recent Telegram call), /metrics.

The Telegram call is not made per request: the watchdog records the time of the last
successful call, and /ready only reads that value (0008.22).
"""

import os
import time
from collections.abc import Callable

from aiohttp import web

from aibot.infrastructure.observability import metrics

DEFAULT_PORT = 8081
READY_WINDOW_S = 300.0
HOST = "127.0.0.1"

_last_telegram_ok: float | None = None


def mark_telegram_ok(now: float | None = None) -> None:
    global _last_telegram_ok
    _last_telegram_ok = time.time() if now is None else now
    metrics.LAST_TELEGRAM_OK.set(_last_telegram_ok)


def telegram_ok_age(now: float | None = None) -> float | None:
    if _last_telegram_ok is None:
        return None
    return (time.time() if now is None else now) - _last_telegram_ok


def is_ready(db_ok: bool, now: float | None = None) -> bool:
    age = telegram_ok_age(now)
    return db_ok and age is not None and age < READY_WINDOW_S


def port_from_env() -> int:
    raw = os.environ.get("AIBOT_HEALTH_PORT", "")
    return int(raw) if raw.strip() else DEFAULT_PORT


def build_app(db_check: Callable[[], bool]) -> web.Application:
    async def health(_: web.Request) -> web.Response:
        return web.json_response({"status": "ok"})

    async def ready(_: web.Request) -> web.Response:
        db_ok = bool(db_check())
        ok = is_ready(db_ok)
        body = {
            "status": "ready" if ok else "not_ready",
            "db": db_ok,
            "telegram_ok_age_s": telegram_ok_age(),
        }
        return web.json_response(body, status=200 if ok else 503)

    async def prom(_: web.Request) -> web.Response:
        payload, content_type = metrics.render()
        return web.Response(body=payload, content_type=content_type.split(";")[0])

    app = web.Application()
    app.router.add_get("/health", health)
    app.router.add_get("/ready", ready)
    app.router.add_get("/metrics", prom)
    return app


async def start_server(db_check: Callable[[], bool], port: int | None = None) -> web.AppRunner:
    runner = web.AppRunner(build_app(db_check))
    await runner.setup()
    site = web.TCPSite(runner, HOST, port_from_env() if port is None else port)
    await site.start()
    return runner
