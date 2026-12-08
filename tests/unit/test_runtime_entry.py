"""The bot's entry point keeps its behaviour through run_cli: a clean run exits 0."""

from typing import Any

import pytest
from aibot.infrastructure.observability import cli
from aibot.runtime import main as runtime_main


@pytest.fixture(autouse=True)
def _no_env_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("HC_PING_KEY", raising=False)
    monkeypatch.delenv("SENTRY_DSN", raising=False)


def test_cli_runs_main_and_returns_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    async def fake_main() -> None:
        seen["ran"] = True

    monkeypatch.setattr(runtime_main, "main", fake_main)

    assert runtime_main._cli([]) == 0
    assert seen == {"ran": True}
