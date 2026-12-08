"""Sentry: off without a DSN, scrub keeps only the template and redacts tokens (0008.11e)."""

from typing import Any

import pytest
import sentry_sdk
from aibot.infrastructure.observability import errors
from sentry_sdk.integrations.logging import LoggingIntegration

TOKEN = "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"


def test_no_dsn_means_no_sentry(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(**_kwargs: Any) -> None:
        raise AssertionError("sentry must not start without a DSN")

    monkeypatch.setattr(sentry_sdk, "init", fail)

    assert errors.init_error_reporting(None) is False
    assert errors.init_error_reporting("") is False


def test_dsn_starts_sentry_with_scrub_and_error_only_logging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **kwargs: captured.update(kwargs))

    assert errors.init_error_reporting("https://k@o.ingest.sentry.io/1") is True

    assert captured["before_send"] is errors.scrub
    (integration,) = captured["integrations"]
    assert isinstance(integration, LoggingIntegration)


def test_scrub_keeps_only_the_template_and_redacts_tokens() -> None:
    event: dict[str, Any] = {
        "logentry": {"message": f"fetch failed {TOKEN} for user 42", "params": [42]},
        "extra": {"user_id": 42, "chat_id": -100},
        "exception": {"values": [{"value": f"https://api.telegram.org/bot{TOKEN}/getMe"}]},
    }

    out = errors.scrub(event, {})  # type: ignore[arg-type]  # hint unused

    assert out["logentry"] == {"message": "fetch failed [token] for user 42"}
    assert "extra" not in out
    assert TOKEN not in str(out)
