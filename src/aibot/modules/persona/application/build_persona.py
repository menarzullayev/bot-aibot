#!/usr/bin/env python3
"""Persona korpusini yig'ish (bir martalik / vaqti-vaqti bilan).

SIZ yozgan xabarlarni (+ oldidagi xabar = kontekst, qaror #6) guruh va DM'lardan
to'playdi. Faqat oldinga falsafasi emas — bu BIR MARTALIK tarixiy yig'ish (boshlang'ich
persona uchun). Keyin xohlasangiz qayta ishga tushirib yangilaysiz.

CHATS bo'sh bo'lsa — barcha dialoglardan. Aniq guruhlarni cheklash uchun ID qo'shing.
"""

import asyncio
import os
import sys
from typing import Any

from pyrogram import Client
from pyrogram.enums import ChatType
from sqlalchemy import select

from aibot import config
from aibot.infrastructure import dbsync
from aibot.infrastructure.schema import persona as persona_t
from aibot.modules.persona.application import persona

# Qamrov (qaror): guruhlar + shaxsiy DM'lar. Kanal va botlar CHIQARILADI (shovqin).
ALLOWED_TYPES = {ChatType.PRIVATE, ChatType.GROUP, ChatType.SUPERGROUP}
CHATS: list[int] = []  # bo'sh = ALLOWED_TYPES bo'yicha avtomatik; aniq cheklash: [-100123...]
MIN_LEN = 2  # juda qisqa ("ok", "+") xabarlarni o'tkazib yuborish chegarasi

# Sozlash (env yoki --test):
#   AIBOT_MINE     — har chatdan to'planadigan MENING xabarlarim soni (default 500)
#   AIBOT_SCANCAP  — har chatda ko'rib chiqiladigan max xabar (0 = butun chat tarixi)
#   AIBOT_MAXCHATS — nechta chat (0 = cheksiz)
#   AIBOT_CHATS    — aniq chat ID'lari (vergul bilan), masalan "-1001189280641"
#   --test         — tezkor sinov: 3 chat, 20 mening xabarim, ≤2000 scan
TEST = "--test" in sys.argv
MINE_TARGET = int(os.getenv("AIBOT_MINE", "500"))
SCAN_CAP = int(os.getenv("AIBOT_SCANCAP", "0"))  # 0 = butun chatni ko'rib chiqadi
MAX_CHATS = int(os.getenv("AIBOT_MAXCHATS", "0"))
_ENV_CHATS = [int(x) for x in os.getenv("AIBOT_CHATS", "").replace(" ", "").split(",") if x]
if TEST:
    MINE_TARGET = min(MINE_TARGET, 20)
    SCAN_CAP = SCAN_CAP or 2000
    MAX_CHATS = MAX_CHATS or 3


def _mine(m: Any, my_id: Any) -> bool:
    txt = m.text or m.caption
    return bool(m.from_user and m.from_user.id == my_id and txt and len(txt) >= MIN_LEN)


async def collect_chat(app: Any, cid: Any, my_id: Any) -> int:
    """Chatni yangidan eskiga qarab o'qiydi va MENING xabarlarimni yig'adi.

    To'xtash sharti: MINE_TARGET ta xabarim to'plandi YOKI chat tarixi tugadi.
    Har bir xabarimga undan oldingi (eskiroq) xabar kontekst (ctx) bo'ladi.
    """
    n = 0
    pending = None  # (ts, my_text) — kontekstini kutayotgan xabarim
    async for m in app.get_chat_history(cid, limit=SCAN_CAP):
        # yangidan->eskiga: pending bo'lsa, joriy m = undan oldingi (eski) xabar = ctx
        if pending is not None:
            ts, my_text = pending
            persona.add(cid, ts, my_text, m.text or m.caption or "")
            n += 1
            pending = None
            if n >= MINE_TARGET:
                return n
        if _mine(m, my_id):
            ts = int(m.date.timestamp()) if m.date else 0
            pending = (ts, m.text or m.caption)
    if pending is not None:  # eng eski xabarim — konteksti yo'q
        ts, my_text = pending
        persona.add(cid, ts, my_text, "")
        n += 1
    return n


async def targets_of(app: Any) -> list[int]:
    if _ENV_CHATS:
        out = list(_ENV_CHATS)
    elif CHATS:
        out = list(CHATS)
    else:
        out = [
            d.chat.id async for d in app.get_dialogs() if d.chat and d.chat.type in ALLOWED_TYPES
        ]
    return out[:MAX_CHATS] if MAX_CHATS else out


def _preview(limit: int = 6) -> None:
    rows = dbsync.fetch(select(persona_t.c.my_text).order_by(persona_t.c.id.desc()).limit(limit))
    print("\n— Namuna (yig'ilgan oxirgi xabarlaringiz):")
    for (t,) in rows:
        print(f"  • {t[:90]}")


async def main() -> Any:
    if TEST:
        print(
            f"🧪 TEST rejimi: {MAX_CHATS} chat, har biridan ≤{MINE_TARGET} mening "
            f"xabarim (scan ≤{SCAN_CAP}). Baza: {config.DB_PATH}\n"
            "   (haqiqiy korpusga tegmaslik uchun: "
            "AIBOT_DB=/tmp/aibot_test.db ... --test)\n",
            flush=True,
        )
    persona.init()
    persona.clear()  # to'liq qayta-qurish (takror yozilmasligi uchun)
    async with Client(
        "aibot_build",
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        session_string=config.SESSION_STRING,
        in_memory=True,
    ) as app:
        me = await app.get_me()
        targets = await targets_of(app)
        print(f"Yig'iladigan chatlar (guruh+DM): {len(targets)} ta", flush=True)
        total = 0
        for cid in targets:
            try:
                n = await collect_chat(app, cid, me.id)
            except Exception as e:
                print(f"skip {cid}: {e}", flush=True)
                continue
            total += n
            if n:
                why = "maqsadga yetdi" if n >= MINE_TARGET else "chat tugadi"
                print(f"chat {cid}: +{n} ({why}) | jami={total}", flush=True)
        print(f"\nJami yig'ildi: {total} ta xabar. Embedding hisoblanmoqda...", flush=True)

    done = persona.build_embeddings()
    print(f"✅ Tayyor. Embedding: {done}. Korpus: {persona.count()}.")
    if TEST:
        _preview()


if __name__ == "__main__":
    asyncio.run(main())
