"""HTTP probes: /health, /ready (DB and a recent Telegram call, no call per request), /metrics."""

import io
import json

import pytest
from aibot.infrastructure.observability import health, metrics
from aiohttp.test_utils import TestClient, TestServer


@pytest.fixture(autouse=True)
def _reset_telegram_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "_last_telegram_ok", None)


async def _client(db_ok: bool) -> TestClient:
    client = TestClient(TestServer(health.build_app(lambda: db_ok)))
    await client.start_server()
    return client


async def test_health_is_live_even_when_the_database_is_down() -> None:
    client = await _client(db_ok=False)
    try:
        response = await client.get("/health")
        assert response.status == 200
        assert await response.json() == {"status": "ok"}
    finally:
        await client.close()


async def test_ready_is_503_before_any_telegram_call() -> None:
    client = await _client(db_ok=True)
    try:
        response = await client.get("/ready")
        assert response.status == 503
        assert (await response.json())["status"] == "not_ready"
    finally:
        await client.close()


async def test_ready_is_200_after_a_recent_telegram_call() -> None:
    health.mark_telegram_ok()
    client = await _client(db_ok=True)
    try:
        response = await client.get("/ready")
        assert response.status == 200
        assert (await response.json())["db"] is True
    finally:
        await client.close()


async def test_ready_is_503_when_the_database_fails() -> None:
    health.mark_telegram_ok()
    client = await _client(db_ok=False)
    try:
        response = await client.get("/ready")
        assert response.status == 503
        assert (await response.json())["db"] is False
    finally:
        await client.close()


async def test_ready_is_503_when_the_last_telegram_call_is_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    health.mark_telegram_ok(now=1_000.0)
    monkeypatch.setattr(health.time, "time", lambda: 1_000.0 + health.READY_WINDOW_S + 1)
    client = await _client(db_ok=True)
    try:
        response = await client.get("/ready")
        assert response.status == 503
    finally:
        await client.close()


async def test_ready_does_not_call_telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    health.mark_telegram_ok()
    calls: list[str] = []
    monkeypatch.setattr(health, "mark_telegram_ok", lambda now=None: calls.append("mark"))
    client = await _client(db_ok=True)
    try:
        await client.get("/ready")
        await client.get("/ready")
        assert calls == []
    finally:
        await client.close()


async def test_metrics_have_no_user_or_chat_labels() -> None:
    metrics.MESSAGES.labels(kind="text").inc()
    metrics.ESCALATIONS.labels(reason="pul/moliya").inc()
    client = await _client(db_ok=True)
    try:
        response = await client.get("/metrics")
        body = await response.text()
        assert response.status == 200
        assert "aibot_messages_total" in body
        assert "aibot_escalations_total" in body
        assert "user_id" not in body
        assert "chat_id" not in body
    finally:
        await client.close()


def test_port_defaults_and_reads_the_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AIBOT_HEALTH_PORT", raising=False)
    assert health.port_from_env() == health.DEFAULT_PORT
    monkeypatch.setenv("AIBOT_HEALTH_PORT", "9123")
    assert health.port_from_env() == 9123


def test_logs_are_json_through_structlog() -> None:
    import logging

    from aibot.infrastructure.observability.logging import configure_logging

    stream = io.StringIO()
    configure_logging(stream=stream)
    logging.getLogger("aibot.test").warning("probe-check")
    line = stream.getvalue().strip().splitlines()[-1]
    record = json.loads(line)
    assert record["event"] == "probe-check"
    assert record["level"] == "warning"
    assert record["logger"] == "aibot.test"
