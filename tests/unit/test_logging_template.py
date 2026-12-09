"""Tests of the logging template (decisions 0008.75-0008.79) for the copied `logging.py` and
`context_kurigram.py`."""

import io
import json
import logging
from types import SimpleNamespace
from typing import Any

import pytest
import structlog
from aibot.infrastructure.observability.logging import MASK, configure_logging
from aibot.observability.context_kurigram import log_context

# Built at run time so no token-shaped literal sits in the source (secret scanners).
FAKE_BOT_TOKEN = "12345678" + ":" + "fake" * 9
FAKE_SECRET = "not-a-real-secret-" + "value"


@pytest.fixture
def buf(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    monkeypatch.delenv("LOG_FORMAT", raising=False)
    structlog.contextvars.clear_contextvars()
    out = io.StringIO()
    configure_logging(stream=out)
    return out


def lines(out: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]


def test_structlog_line_is_json_with_required_keys(buf: io.StringIO) -> None:
    structlog.get_logger("app").info("started", workers=2)
    (line,) = lines(buf)
    assert line["event"] == "started"
    assert line["level"] == "info"
    assert line["logger"] == "app"
    assert line["workers"] == 2
    assert line["timestamp"].endswith("Z")


def test_secret_keys_and_bot_tokens_are_masked(buf: io.StringIO) -> None:
    structlog.get_logger("app").info(
        f"connecting with {FAKE_BOT_TOKEN}",
        token=FAKE_SECRET,
        db={"dsn": FAKE_SECRET, "host": "db"},
        phone_number=FAKE_SECRET,
        user_id=42,
    )
    raw = buf.getvalue()
    assert FAKE_SECRET not in raw
    assert FAKE_BOT_TOKEN not in raw
    (line,) = lines(buf)
    assert line["token"] == MASK
    assert line["db"] == {"dsn": MASK, "host": "db"}
    assert line["user_id"] == 42  # numeric ids are not secrets (0008.76)


def test_exception_text_is_masked(buf: io.StringIO) -> None:
    try:
        raise RuntimeError(f"bad token {FAKE_BOT_TOKEN}")
    except RuntimeError:
        logging.getLogger("app").exception("send failed")
    assert FAKE_BOT_TOKEN not in buf.getvalue()
    assert "RuntimeError" in lines(buf)[0]["exception"]


def test_console_format_only_on_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_FORMAT", "console")
    out = io.StringIO()
    configure_logging(stream=out)
    structlog.get_logger("app").info("hello", token=FAKE_SECRET)
    text = out.getvalue()
    assert "hello" in text
    assert FAKE_SECRET not in text
    with pytest.raises(json.JSONDecodeError):
        json.loads(text.splitlines()[0])


def test_unknown_log_format_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_FORMAT", "xml")
    with pytest.raises(ValueError, match="LOG_FORMAT"):
        configure_logging(stream=io.StringIO())


async def test_kurigram_wrapper_binds_ids_and_handler() -> None:
    seen: dict[str, Any] = {}

    @log_context
    async def on_callback(_client: Any, _update: Any) -> str:
        seen.update(structlog.contextvars.get_contextvars())
        return "ok"

    query = SimpleNamespace(
        id=3,
        from_user=SimpleNamespace(id=7),
        message=SimpleNamespace(chat=SimpleNamespace(id=9)),
    )
    assert await on_callback(object(), query) == "ok"
    assert (seen["update_id"], seen["user_id"], seen["chat_id"]) == (3, 7, 9)
    assert seen["handler"].endswith("on_callback")
    assert structlog.contextvars.get_contextvars() == {}


def test_known_log_level_is_applied() -> None:
    configure_logging("debug", stream=io.StringIO())
    assert logging.getLogger().level == logging.DEBUG


def test_unknown_log_level_falls_back_to_info_with_one_warning() -> None:
    out = io.StringIO()
    configure_logging("verbose", stream=out)
    assert logging.getLogger().level == logging.INFO
    warned = [line for line in lines(out) if line["event"] == "log_level_invalid"]
    assert len(warned) == 1
    assert warned[0]["given"] == "verbose"
    assert warned[0]["level"] == "warning"
