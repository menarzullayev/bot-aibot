"""run_cli: heartbeat order and failure reporting around a command (no network)."""

import pytest
from aibot.infrastructure.observability import cli


@pytest.fixture
def pings(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str | None, str]]:
    calls: list[tuple[str | None, str]] = []
    monkeypatch.setattr(cli, "ping", lambda key, signal="", *a, **k: calls.append((key, signal)))
    monkeypatch.setattr(cli, "init_error_reporting", lambda dsn: False)
    monkeypatch.setattr(cli, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("HC_PING_KEY", raising=False)
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    return calls


def test_success_pings_start_then_plain(pings: list[tuple[str | None, str]]) -> None:
    assert cli.run_cli(lambda argv: 0, []) == 0
    assert pings == [(None, "/start"), (None, "")]


def test_nonzero_exit_pings_fail(pings: list[tuple[str | None, str]]) -> None:
    assert cli.run_cli(lambda argv: 3, []) == 3
    assert pings[-1] == (None, "/fail")


def test_exception_pings_fail_and_propagates(pings: list[tuple[str | None, str]]) -> None:
    def boom(argv: list[str]) -> int:
        raise RuntimeError("x")

    with pytest.raises(RuntimeError):
        cli.run_cli(boom, [])
    assert pings[-1] == (None, "/fail")


def test_key_from_env_is_used(
    monkeypatch: pytest.MonkeyPatch, pings: list[tuple[str | None, str]]
) -> None:
    monkeypatch.setenv("HC_PING_KEY", "k")
    cli.run_cli(lambda argv: 0, [])
    assert pings[0] == ("k", "/start")
