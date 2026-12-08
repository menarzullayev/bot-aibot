"""Prometheus metrics. Labels are a fixed, low-cardinality vocabulary: never user_id or chat_id."""

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest

MESSAGES = Counter("aibot_messages_total", "Incoming messages handled, by kind", ["kind"])
REPLIES = Counter("aibot_replies_total", "Replies sent by the persona")
ESCALATIONS = Counter(
    "aibot_escalations_total", "Messages handed to the owner, by reason", ["reason"]
)
ERRORS = Counter("aibot_errors_total", "Errors caught in the handlers, by kind", ["kind"])
LAST_TELEGRAM_OK = Gauge(
    "aibot_last_telegram_ok_timestamp_seconds", "Unix time of the last successful Telegram call"
)


def render() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
