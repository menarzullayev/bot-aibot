#!/usr/bin/env python3
"""aibot uchun ALOHIDA session yaratadi (modbot session bilan to'qnashmasligi uchun).

Bir akkauntda bir nechta avtorizatsiya bo'lishi mumkin — bu modbot'ni buzmaydi.
Telefon raqami + Telegram kodi (+ kerak bo'lsa 2FA parol) so'raladi.
Natija session.txt ga yoziladi (uni hech kimga bermang, repo'ga qo'shmang).
"""

import asyncio
from typing import Any

from pyrogram import Client

from aibot import config


async def main() -> Any:
    async with Client(
        "aibot_login", api_id=config.API_ID, api_hash=config.API_HASH, in_memory=True
    ) as app:
        s = await app.export_session_string()
    with open("session.txt", "w") as f:  # noqa: ASYNC230 - one-off login script, not on the event-loop hot path
        f.write(s)
    print(
        "\n✅ session.txt yozildi. Endi: export ANTHROPIC_API_KEY=... && "
        "python -m aibot.runtime.build_persona"
    )


if __name__ == "__main__":
    asyncio.run(main())
