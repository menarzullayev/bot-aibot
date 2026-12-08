"""The bot's observability wiring: DB check, Telegram watchdog, escalation metrics, probe server."""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from aibot.infrastructure import store
from aibot.infrastructure.observability import health
from aibot.runtime import main as runtime_main
from prometheus_client import REGISTRY


def test_db_check_is_true_for_a_working_database(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("aibot.config.DB_PATH", str(tmp_path / "aibot.db"))

    assert runtime_main._db_ok() is True


def test_db_check_is_false_when_the_database_cannot_open(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "sqlite+aiosqlite:///" + str(tmp_path / "missing-dir" / "x" / "aibot.db")
    )

    assert runtime_main._db_ok() is False


def test_watchdog_records_a_successful_telegram_call(monkeypatch) -> None:
    health._last_telegram_ok = None
    calls: list[str] = []

    class FakeApp:
        async def get_me(self) -> None:
            calls.append("get_me")

    async def fake_sleep(_seconds: float) -> None:
        if calls:
            raise asyncio.CancelledError
        return None

    monkeypatch.setattr(runtime_main, "app", FakeApp())
    monkeypatch.setattr(runtime_main.asyncio, "sleep", fake_sleep)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(runtime_main._telegram_watchdog())

    assert calls == ["get_me"]
    assert health.telegram_ok_age() is not None


def test_escalation_is_counted_per_reason(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("aibot.config.DB_PATH", str(tmp_path / "aibot.db"))
    store.init()
    sent: list[str] = []

    class FakeApp:
        async def send_message(self, *args: Any, **kwargs: Any) -> None:
            sent.append("sent")

    message = SimpleNamespace(
        from_user=SimpleNamespace(id=5, username="someone", first_name="Some"),
        chat=SimpleNamespace(id=-100),
    )
    before = REGISTRY.get_sample_value("aibot_escalations_total", {"reason": "pul/moliya"}) or 0
    monkeypatch.setattr(runtime_main, "app", FakeApp())

    asyncio.run(runtime_main.notify_owner(message, "narx?", {"pul/moliya"}, "GUARDRAIL"))

    after = REGISTRY.get_sample_value("aibot_escalations_total", {"reason": "pul/moliya"})
    assert after == before + 1
    assert sent == ["sent"]


def test_probe_server_starts_and_stops_on_a_free_port() -> None:
    async def run() -> None:
        runner = await health.start_server(lambda: True, port=0)
        await runner.cleanup()

    asyncio.run(run())
