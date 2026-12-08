"""Healthchecks.io heartbeat for the CLI run: `/start`, then a plain ping on success or `/fail`.

Every ping carries `?create=1` so the check exists after its first ping. The period (2 min) and
grace (3 min) are set in the Healthchecks.io UI; a ping key cannot set them.
"""

import logging
import urllib.error
import urllib.request

SLUG = "bot-aibot-bot"
PING_HOST = "https://hc-ping.com"
TIMEOUT_S = 10

log = logging.getLogger(__name__)


def ping_url(key: str, slug: str, signal: str = "") -> str:
    if signal not in ("", "/start", "/fail"):
        raise ValueError(f"unknown heartbeat signal: {signal!r}")
    return f"{PING_HOST}/{key}/{slug}{signal}?create=1"


def ping(key: str | None, signal: str = "", slug: str = SLUG) -> bool:
    """Send one ping. No key means monitoring is off and nothing is sent."""
    if not key:
        return False
    try:
        # https only: PING_HOST is a constant above.
        with urllib.request.urlopen(  # noqa: S310
            ping_url(key, slug, signal), timeout=TIMEOUT_S
        ) as response:
            return bool(response.status == 200)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        # The URL holds the ping key: log the error type only.
        log.warning("heartbeat ping failed: %s", type(error).__name__)
        return False
