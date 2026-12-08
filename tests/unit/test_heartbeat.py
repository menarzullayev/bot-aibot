"""Healthchecks.io heartbeat: URLs, create=1, monitoring off without a key (0008.11)."""

import logging
import urllib.error
import urllib.request
from typing import Any

import pytest
from aibot.infrastructure.observability import heartbeat

KEY = "secret-ping-key"


@pytest.mark.parametrize(
    ("signal", "suffix"),
    [("", ""), ("/start", "/start"), ("/fail", "/fail")],
)
def test_every_ping_url_creates_the_check(signal: str, suffix: str) -> None:
    url = heartbeat.ping_url(KEY, "bot-aibot-bot", signal)

    assert url == f"https://hc-ping.com/{KEY}/bot-aibot-bot{suffix}?create=1"


def test_unknown_signal_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown heartbeat signal"):
        heartbeat.ping_url(KEY, "bot-aibot-bot", "/ok")


def test_no_key_means_no_request(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("no request without a key")

    monkeypatch.setattr(urllib.request, "urlopen", fail)

    assert heartbeat.ping(None, "/start") is False
    assert heartbeat.ping("", "") is False


class _Response:
    status = 200

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


def test_ping_requests_the_exact_url(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fake_urlopen(url: str, timeout: float) -> _Response:
        seen.append(url)
        return _Response()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    assert heartbeat.ping(KEY, "/fail") is True
    assert seen == [f"https://hc-ping.com/{KEY}/bot-aibot-bot/fail?create=1"]


def test_failed_ping_logs_the_error_type_only_and_not_the_key(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def boom(url: str, timeout: float) -> None:
        raise urllib.error.URLError(f"dns failed for {url}")

    monkeypatch.setattr(urllib.request, "urlopen", boom)

    with caplog.at_level(logging.WARNING):
        assert heartbeat.ping(KEY) is False

    assert "URLError" in caplog.text
    assert KEY not in caplog.text
