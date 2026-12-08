"""Wrap a command-line entry point: load `.env`, turn monitoring on, report failures."""

import os
import sys
from collections.abc import Callable

from dotenv import load_dotenv

from aibot.i18n import load
from aibot.infrastructure.observability.errors import init_error_reporting
from aibot.infrastructure.observability.heartbeat import ping


def run_cli(main: Callable[[list[str]], int], argv: list[str]) -> int:
    load_dotenv()
    key = os.environ.get("HC_PING_KEY") or None
    dsn = os.environ.get("SENTRY_DSN") or None
    on = init_error_reporting(dsn)
    messages = load(os.environ.get("AIBOT_LANG", "uz"))
    status = "monitoring-on" if (key or on) else "monitoring-off"
    # stderr: the CLI's stdout stays as it was.
    print(messages.format_value(status), file=sys.stderr)
    ping(key, "/start")
    try:
        code = main(argv)
    except BaseException:
        ping(key, "/fail")
        raise
    if code == 0:
        ping(key)
    else:
        ping(key, "/fail")
    return code
