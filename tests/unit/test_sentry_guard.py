"""Sentry: a logged error arrives as one event, without frame variables, user data or message text.

Decision 0008.76. The event comes through LoggingIntegration; the test goes through the project's
own loggers, not only through capture_exception.
"""

import io
import logging
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
import sentry_sdk
import structlog
from sentry_sdk import Transport
from sentry_sdk.envelope import Envelope

from aibot.infrastructure.observability import errors
from aibot.infrastructure.observability.logging import configure_logging

DSN = "https://public@o0.ingest.sentry.io/1"
stdlib_log = logging.getLogger("aibot.sentry_guard_test")
structlog_log = structlog.get_logger("aibot.sentry_guard_test")


class _Capture(Transport):
    def __init__(self) -> None:
        super().__init__()
        self.envelopes: list[Envelope] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        self.envelopes.append(envelope)


@pytest.fixture
def capture(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Capture]:
    configure_logging(stream=io.StringIO())
    transport = _Capture()
    real_init = sentry_sdk.init

    def init_with_capture(**kwargs: Any) -> None:
        kwargs["transport"] = transport
        real_init(**kwargs)

    monkeypatch.setattr(sentry_sdk, "init", init_with_capture)
    assert errors.init_error_reporting(DSN) is True
    yield transport
    sentry_sdk.get_client().close()


def _handler(message_text: str, user_name: str, token: str) -> None:
    # The locals hold the private values; sentry-sdk 3 used to send them with the frame.
    if message_text and user_name and token:
        raise ValueError("handler failed")


def _run_handler(on_error: Callable[[], object]) -> tuple[str, str, str]:
    # Values are built at run time so no secret-shaped literal sits in the source.
    text = f"private-message-{uuid.uuid4().hex}"
    name = f"user-name-{uuid.uuid4().hex}"
    token = f"{uuid.uuid4().int % 10**9}:{uuid.uuid4().hex}"
    try:
        _handler(text, name, token)
    except ValueError:
        on_error()
    return text, name, token


def _assert_one_clean_error_event(capture: _Capture, private: tuple[str, str, str]) -> None:
    sentry_sdk.flush(timeout=5)
    events = [item for env in capture.envelopes for item in env.items if item.type == "event"]
    assert len(events) == 1, f"expected exactly one event, got {len(events)}"
    data = b"".join(env.serialize() for env in capture.envelopes).decode("utf-8", "replace")
    assert "ValueError" in data
    for value in private:
        assert value not in data


def test_stdlib_logged_error_sends_one_clean_event(capture: _Capture) -> None:
    private = _run_handler(lambda: stdlib_log.exception("handler_failed"))
    _assert_one_clean_error_event(capture, private)


def test_structlog_logged_error_sends_one_clean_event(capture: _Capture) -> None:
    private = _run_handler(lambda: structlog_log.exception("handler_failed"))
    _assert_one_clean_error_event(capture, private)
