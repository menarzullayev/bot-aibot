"""Dildora arxivi — @Perlsun xabarlarini kuzatadi.

Nima uchun: u javob kechikkanda xabarni o'chirib yuborishi mumkin. Telegram
o'chirish yangilanishida faqat xabar ID'sini beradi, mazmunini emas — shuning
uchun mazmun OLDINDAN bazaga yozilishi shart.

Guruhga faqat **o'chirilgan** yoki **tahrirlangan** xabarlar yuboriladi.
Oddiy xabarlar faqat bazada saqlanadi (guruh shovqin qilmaydi).

Media forward EMAS, balki download → resend yo'li bilan ko'chiriladi (tahrir
paytida hali Telegram'da mavjud bo'lsa). Katta fayllar (>MAX_MB) uchun forward.

Bu modul aibot'ning qolgan qismidan mustaqil: VOICE_ONLY rejimida ham ishlaydi.
`AIBOT_ARCHIVE_FROM` bo'sh bo'lsa butunlay o'chadi.

Dizayn: docs/superpowers/specs/2026-08-09-dildora-archive-design.md
"""

import asyncio
import contextlib
import os
import sqlite3
import time
from typing import Any

from pyrogram import filters
from pyrogram.errors import FloodWait
from pyrogram.handlers import (
    DeletedMessagesHandler,
    EditedMessageHandler,
    MessageHandler,
)

from aibot import config  # .env ni yuklaydi va DB_PATH beradi
from aibot.modules.voice.application import voicecmd  # STT uchun (lokal kurigram-audio socket)

# --------------------------- konfiguratsiya ---------------------------

ARCHIVE_FROM: set[int] = {
    int(x) for x in os.getenv("AIBOT_ARCHIVE_FROM", "").replace(" ", "").split(",") if x
}
GROUP_ID = int(os.getenv("AIBOT_ARCHIVE_GROUP", "0") or 0)
TMP_DIR = os.getenv("AIBOT_ARCHIVE_TMP", "/data/tmp/aibot-archive")
MAX_MB = int(os.getenv("AIBOT_ARCHIVE_MAXMB", "300"))
USE_STT = os.getenv("AIBOT_ARCHIVE_STT", "1").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

# Media turlari — tekshirish tartibi muhim: `document` eng oxirida, chunki u
# eng umumiy tur (animatsiya/ovoz o'zining aniq maydoniga tushadi).
MEDIA_KINDS = (
    "photo",
    "video",
    "animation",
    "voice",
    "video_note",
    "audio",
    "document",
)

# Faqat shu turlarda "bir martalik" (TTL) bo'lishi mumkin.
TTL_KINDS = ("photo", "video", "voice", "video_note")


# ------------------------------- baza -------------------------------


def _db() -> sqlite3.Connection:
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def db_exec(sql: str, args: tuple[Any, ...] = ()) -> None:
    c = _db()
    c.execute(sql, args)
    c.commit()
    c.close()


def init() -> None:
    c = _db()
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS arc_msgs(
            msg_id     INTEGER PRIMARY KEY,
            chat_id    INTEGER NOT NULL,
            date       INTEGER NOT NULL,
            kind       TEXT NOT NULL,
            text       TEXT DEFAULT '',
            ttl        INTEGER DEFAULT 0,
            grp_msg_id INTEGER,
            method     TEXT,
            stt        TEXT DEFAULT '',
            deleted_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS arc_edits(
            msg_id INTEGER NOT NULL, ts INTEGER NOT NULL, old_text TEXT);
        CREATE INDEX IF NOT EXISTS ix_arc_edits ON arc_edits(msg_id);
        """
    )
    # Migratsiya: twin (dialog dataseti) uchun kim yozgani va nimaga javob
    # ekani kerak. Oddiy ADD COLUMN — mavjud ma'lumotga tegmaydi.
    have = {r["name"] for r in c.execute("PRAGMA table_info(arc_msgs)")}
    if "from_id" not in have:
        c.execute("ALTER TABLE arc_msgs ADD COLUMN from_id INTEGER DEFAULT 0")
    if "reply_to" not in have:
        c.execute("ALTER TABLE arc_msgs ADD COLUMN reply_to INTEGER")
    c.execute("CREATE INDEX IF NOT EXISTS ix_arc_chat ON arc_msgs(chat_id, msg_id)")
    c.commit()
    c.close()


def save_msg(
    msg_id: int,
    chat_id: int,
    date: int,
    kind: str,
    text: str,
    ttl: int,
    from_id: int = 0,
    reply_to: int | None = None,
) -> None:
    """Xabarni bazaga yozadi. Takroriy chaqiruv mavjud yozuvni O'ZGARTIRMAYDI."""
    db_exec(
        "INSERT OR IGNORE INTO arc_msgs"
        "(msg_id, chat_id, date, kind, text, ttl, from_id, reply_to) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (msg_id, chat_id, date, kind, text, ttl, from_id, reply_to),
    )


def set_copy(msg_id: int, grp_msg_id: int, method: str) -> None:
    db_exec(
        "UPDATE arc_msgs SET grp_msg_id=?, method=? WHERE msg_id=?",
        (grp_msg_id, method, msg_id),
    )


def fill_meta(msg_id: int, from_id: int, reply_to: int | None) -> None:
    """Eski yozuvlarga yuboruvchi/reply ma'lumotini to'ldiradi.

    `save_msg` ataylab INSERT OR IGNORE — mavjud yozuvni ustidan yozmaydi
    (jonli tahrirlar yo'qolmasligi uchun). Shuning uchun `from_id`/`reply_to`
    ustunlari qo'shilishidan oldin yozilgan qatorlar bo'sh qoladi; backfill
    ularni shu funksiya bilan to'ldiradi. `grp_msg_id` va boshqa maydonlarga
    tegilmaydi.
    """
    db_exec(
        "UPDATE arc_msgs SET from_id=?, reply_to=? "
        "WHERE msg_id=? AND (from_id IS NULL OR from_id=0)",
        (from_id, reply_to, msg_id),
    )


def set_stt(msg_id: int, stt: str) -> None:
    db_exec("UPDATE arc_msgs SET stt=? WHERE msg_id=?", (stt, msg_id))


def get_msg(msg_id: int) -> dict[str, Any] | None:
    c = _db()
    row = c.execute("SELECT * FROM arc_msgs WHERE msg_id=?", (msg_id,)).fetchone()
    c.close()
    return dict(row) if row else None


def mark_deleted(msg_id: int, ts: int) -> dict[str, Any] | None:
    """O'chirilgan deb belgilaydi. Yozuv topilmasa None — bizga tegishli emas."""
    row = get_msg(msg_id)
    if not row:
        return None
    db_exec("UPDATE arc_msgs SET deleted_at=? WHERE msg_id=?", (ts, msg_id))
    return row


def add_edit(msg_id: int, ts: int, old_text: str) -> None:
    db_exec(
        "INSERT INTO arc_edits(msg_id, ts, old_text) VALUES(?,?,?)",
        (msg_id, ts, old_text),
    )


# --------------------------- sof funksiyalar ---------------------------


def kind_of(message: Any) -> str:
    """Xabar turini aniqlaydi. Media caption bilan kelsa ham media deb tanladi."""
    for k in MEDIA_KINDS:
        if getattr(message, k, None):
            return k
    if getattr(message, "text", None):
        return "text"
    return "other"


def ttl_of(message: Any) -> int:
    """1 = "bir martalik" (view-once / TTL) media, aks holda 0."""
    for k in TTL_KINDS:
        media = getattr(message, k, None)
        if media is not None and getattr(media, "ttl_seconds", None):
            return 1
    return 0


def size_of(message: Any) -> int:
    """Media hajmi (bayt). Noma'lum bo'lsa 0 — masalan photo'da odatda yo'q."""
    for k in MEDIA_KINDS:
        media = getattr(message, k, None)
        if media is not None:
            return int(getattr(media, "file_size", 0) or 0)
    return 0


def plan_for(kind: str, ttl: int, size: int, max_mb: int) -> str:
    """Ko'chirish usulini tanlaydi: resend | forward.

    TTL media har doim resend — forward Telegram tomonidan taqiqlangan.
    Katta oddiy fayl forward bilan ketadi: disk va vaqt tejaladi.
    """
    if ttl:
        return "resend"
    if kind in MEDIA_KINDS and size > max_mb * 1024 * 1024:
        return "forward"
    return "resend"


def should_archive(message: Any) -> bool:
    """Xabar kuzatilayotgan suhbatga tegishlimi.

    Twin (dialog dataseti) uchun suhbatning IKKALA tomoni ham bazaga yoziladi,
    shuning uchun tekshiruv yuboruvchi emas, CHAT bo'yicha. Guruhga ko'chirish
    esa alohida qaror — `_on_message` da `outgoing` bo'yicha ajratiladi.
    """
    chat = getattr(message, "chat", None)
    return bool(chat and chat.id in ARCHIVE_FROM)


def reply_to_of(message: Any) -> int | None:
    """Javob berilgan xabar id'si (bo'lmasa None) — dialog strukturasi uchun."""
    rid = getattr(message, "reply_to_message_id", None)
    if rid:
        return int(rid)
    r = getattr(message, "reply_to_message", None)
    return int(r.id) if r else None


def from_id_of(message: Any) -> int:
    u = getattr(message, "from_user", None)
    return int(u.id) if u else 0


def header(name: str, ts: int, ttl: int = 0, body: str = "", stt: str = "") -> str:
    """Guruhdagi nusxa uchun sarlavha."""
    line = f"👤 {name} · {time.strftime('%d.%m %H:%M', time.localtime(ts))}"
    if ttl:
        line += " · 🔥 bir martalik"
    parts = [line]
    if stt:
        parts.append(f"🎙 {stt}")
    if body:
        parts.append(body)
    return "\n".join(parts)


# --------------------------- ko'chirish qatlami ---------------------------

# Telegram chegaralari (Premium yo'q). Kesilgan matn bazada to'liq qoladi.
CAPTION_MAX = 1000
TEXT_MAX = 4000

_EXT = {
    "photo": ".jpg",
    "video": ".mp4",
    "animation": ".mp4",
    "voice": ".ogg",
    "video_note": ".mp4",
    "audio": ".mp3",
}


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + " …[qisqartirildi — to'lig'i bazada]"


def _snapshot_note(row: dict[str, Any], prefix: str) -> str:
    """Bazadagi yozuvdan guruh xabari matni."""
    parts = [prefix]
    if row.get("stt"):
        parts.append(f"🎙 {row['stt']}")
    body = row.get("text") or ""
    if body:
        parts.append(body)
    elif row.get("kind") not in (None, "", "text"):
        parts.append(f"({row['kind']})")
    if row.get("ttl"):
        parts[0] += " · 🔥 bir martalik"
    return _clip("\n".join(parts), TEXT_MAX)


def _sender_name(message: Any) -> str:
    u = getattr(message, "from_user", None)
    if not u:
        return "?"
    return " ".join(x for x in (u.first_name, u.last_name) if x) or f"id{u.id}"


def _tmp_path(message: Any, kind: str) -> str:
    media = getattr(message, kind, None)
    name = getattr(media, "file_name", None)
    if name:
        name = os.path.basename(str(name)).replace("/", "_")
    else:
        name = f"{kind}{_EXT.get(kind, '.bin')}"
    return os.path.join(TMP_DIR, f"{message.id}_{name}")


async def _send_media(client: Any, kind: str, path: str, caption: str) -> Any:
    """Yuklab olingan faylni guruhga yuboradi. video_note caption qabul qilmaydi."""
    if kind == "photo":
        return await client.send_photo(GROUP_ID, path, caption=caption)
    if kind == "video":
        return await client.send_video(GROUP_ID, path, caption=caption)
    if kind == "animation":
        return await client.send_animation(GROUP_ID, path, caption=caption)
    if kind == "voice":
        return await client.send_voice(GROUP_ID, path, caption=caption)
    if kind == "audio":
        return await client.send_audio(GROUP_ID, path, caption=caption)
    if kind == "video_note":
        await client.send_message(GROUP_ID, caption)
        return await client.send_video_note(GROUP_ID, path)
    return await client.send_document(GROUP_ID, path, caption=caption)


async def _with_floodwait(make_coro: Any, what: str) -> Any:
    """FloodWait'da kutib 3 martagacha qayta uradi. Boshqa xatoda None."""
    for attempt in range(3):
        try:
            return await make_coro()
        except FloodWait as e:
            wait = int(getattr(e, "value", 5)) + 1
            print(f"arxiv: FloodWait {wait}s ({what}, urinish {attempt + 1})", flush=True)
            await asyncio.sleep(wait)
        except Exception as e:
            print(f"arxiv: {what} xato: {e}", flush=True)
            return None
    return None


async def copy_to_group(
    client: Any, message: Any, kind: str, ttl: int, method: str, stt: str = ""
) -> int | None:
    """Xabarni arxiv guruhiga ko'chiradi. Guruhdagi nusxa id'sini qaytaradi."""
    if method == "forward":
        res = await _with_floodwait(lambda: message.forward(GROUP_ID), "forward")
        return getattr(res, "id", None)

    body = message.text or message.caption or ""
    ts = int(message.date.timestamp()) if message.date else int(time.time())
    head = header(_sender_name(message), ts, ttl, body, stt)

    if kind in ("text", "other"):
        res = await _with_floodwait(
            lambda: client.send_message(GROUP_ID, _clip(head, TEXT_MAX)), "matn"
        )
        return getattr(res, "id", None)

    path = None
    try:
        path = await message.download(file_name=_tmp_path(message, kind))
    except Exception as e:
        print(f"arxiv: yuklab bo'lmadi (id={message.id}, {kind}): {e}", flush=True)
        return None
    if not path:
        print(f"arxiv: yuklash bo'sh qaytdi (id={message.id})", flush=True)
        return None

    cap = _clip(head, CAPTION_MAX)
    res = await _with_floodwait(lambda: _send_media(client, kind, path, cap), f"{kind} yuborish")
    if res is None:
        # Yuborilmadi — faylni QOLDIRAMIZ, keyin qo'lda tiklash mumkin.
        print(f"arxiv: fayl saqlanib qoldi: {path}", flush=True)
        return None
    _unlink(path)
    return getattr(res, "id", None)


def _unlink(path: str) -> None:
    with contextlib.suppress(OSError):
        os.remove(path)


async def _try_stt(message: Any) -> str:
    """Ovozli xabarni matnga o'giradi. Xato bo'lsa bo'sh satr (arxiv to'xtamaydi)."""
    path = None
    try:
        path = await message.download(file_name=os.path.join(TMP_DIR, f"stt_{message.id}.ogg"))
        if not path:
            return ""
        res = await voicecmd._post("/stt/aisha", {"path": path})
        return (res.get("text") or "").strip()
    except Exception as e:
        print(f"arxiv: STT xato (id={message.id}): {e}", flush=True)
        return ""
    finally:
        if path:
            _unlink(path)


# ------------------------------ handlerlar ------------------------------


async def _on_message(client: Any, message: Any) -> None:
    try:
        kind = kind_of(message)
        ttl = ttl_of(message)
        text = message.text or message.caption or ""
        ts = int(message.date.timestamp()) if message.date else int(time.time())

        # AVVAL bazaga — o'chirish paytida mazmun shu yerdan olinadi.
        # Suhbatning IKKALA tomoni yoziladi (twin uchun dialog dataseti).
        save_msg(
            message.id,
            message.chat.id,
            ts,
            kind,
            text,
            ttl,
            from_id_of(message),
            reply_to_of(message),
        )

        # O'z xabarlarimiz faqat bazaga — guruh "Dildora nima yozdi va nimani
        # o'chirdi" oynasi bo'lib qolishi uchun ularni u yerga ko'chirmaymiz.
        if getattr(message, "outgoing", False):
            return

        stt = ""
        if kind == "voice" and USE_STT:
            stt = await _try_stt(message)
            if stt:
                set_stt(message.id, stt)

        flag = " 🔥" if ttl else ""
        print(f"arxiv: saqlandi {kind}{flag} (id={message.id})", flush=True)
    except Exception as e:
        print(f"arxiv: _on_message xato: {e}", flush=True)


async def _on_edit(client: Any, message: Any) -> None:
    try:
        old = get_msg(message.id)
        new_text = message.text or message.caption or ""
        if not old or old["text"] == new_text:
            return
        add_edit(message.id, int(time.time()), old["text"])
        db_exec("UPDATE arc_msgs SET text=? WHERE msg_id=?", (new_text, message.id))
        if getattr(message, "outgoing", False):
            return  # o'z tahririmiz — faqat bazaga

        ts = time.strftime("%d.%m %H:%M")
        old_show = old["text"] or f"({old['kind']})"
        new_show = new_text or f"({kind_of(message)})"
        note = _clip(
            f"✏️ tahrirladi · {ts}\nOldin: {old_show}\nHozir: {new_show}",
            TEXT_MAX,
        )
        await _with_floodwait(
            lambda: client.send_message(GROUP_ID, note),
            "tahrir xabari",
        )

        kind = kind_of(message)
        if kind in MEDIA_KINDS:
            ttl = ttl_of(message)
            stt = old.get("stt") or ""
            method = plan_for(kind, ttl, size_of(message), MAX_MB)
            gid = await copy_to_group(client, message, kind, ttl, method, stt)
            if gid:
                set_copy(message.id, gid, method)
        print(f"arxiv: ✏️ tahrir (id={message.id})", flush=True)
    except Exception as e:
        print(f"arxiv: _on_edit xato: {e}", flush=True)


async def _on_delete(client: Any, messages: Any) -> None:
    """O'chirilgan xabarlarni belgilaydi.

    MUHIM: bu handler filtrsiz ishlaydi va HAMMA chatdagi o'chirishni eshitadi.
    Shaxsiy chat o'chirishida Pyrogram `chat` ni bermaydi (None), kanal/superguruh
    o'chirishida esa to'ldiradi — shuning uchun `chat` bor bo'lganlarini
    o'tkazib yuboramiz, aks holda arxiv guruhidagi o'chirish tasodifan
    shaxsiy chat ID'siga to'g'ri kelib, noto'g'ri belgi qo'yishi mumkin.
    """
    for m in messages:
        try:
            if getattr(m, "chat", None) is not None:
                continue
            row = mark_deleted(m.id, int(time.time()))
            if not row:
                continue  # bizga tegishli emas — jim
            ts = time.strftime("%d.%m %H:%M")
            note = _snapshot_note(row, f"🗑 o'chirdi · {ts}")
            await _with_floodwait(
                lambda n=note: client.send_message(GROUP_ID, n),
                "o'chirish xabari",
            )
            print(f"arxiv: 🗑 o'chirildi (id={m.id})", flush=True)
        except Exception as e:
            print(f"arxiv: _on_delete xato: {e}", flush=True)


# ------------------------------ ro'yxatga olish ------------------------------


def register(app: Any) -> bool:
    """Handlerlarni ro'yxatga oladi. Yoqilgan bo'lsa True."""
    if not ARCHIVE_FROM or not GROUP_ID:
        return False
    os.makedirs(TMP_DIR, exist_ok=True)
    init()
    # CHAT bo'yicha — suhbatning ikkala tomoni ham bazaga tushishi uchun
    # (`filters.incoming` bo'lsa o'z xabarlarimiz yo'qolardi, twin uchun esa
    # ular kerak). Guruhga faqat tahrir/o'chirish `_on_edit` / `_on_delete` da.
    base = filters.private & filters.chat(list(ARCHIVE_FROM)) & ~filters.service
    app.add_handler(MessageHandler(_on_message, base), group=3)
    app.add_handler(EditedMessageHandler(_on_edit, base), group=3)
    # O'chirish yangilanishi filtr qabul qilmaydi — tekshiruv handler ichida.
    app.add_handler(DeletedMessagesHandler(_on_delete), group=3)
    return True


async def backfill(app: Any) -> None:
    """Bir martalik: suhbatning eski tarixini bazaga yozadi (twin dataseti).

    `AIBOT_ARCHIVE_BACKFILL` env bilan boshqariladi: son (nechta xabar) yoki
    `all`. Bo'sh bo'lsa ishlamaydi. Faqat BAZAGA yozadi — guruhga hech narsa
    ko'chirilmaydi va STT ishlatilmaydi (eski ovozlarni qayta ishlash uzoq
    va bu yerda kerak emas).

    Ishlatish: `.env` ga `AIBOT_ARCHIVE_BACKFILL=all` qo'shib restart, tugagach
    qatorni olib tashlab yana restart.
    """
    raw = os.getenv("AIBOT_ARCHIVE_BACKFILL", "").strip().lower()
    if not raw:
        return
    limit = 0 if raw in ("all", "hammasi") else int(raw)
    for uid in ARCHIVE_FROM:
        n = saved = 0
        try:
            async for m in app.get_chat_history(uid, limit=limit):
                n += 1
                if getattr(m, "service", None):
                    continue
                kind = kind_of(m)
                if kind == "other" and not (m.text or m.caption):
                    continue
                ts = int(m.date.timestamp()) if m.date else 0
                fid, rid = from_id_of(m), reply_to_of(m)
                save_msg(m.id, uid, ts, kind, m.text or m.caption or "", ttl_of(m), fid, rid)
                # Ustun qo'shilishidan oldin yozilgan qatorlarni to'ldiradi.
                if fid:
                    fill_meta(m.id, fid, rid)
                saved += 1
                if n % 50 == 0:
                    await asyncio.sleep(1)  # yumshoq temp — FloodWait'dan saqlanish
            print(f"arxiv: backfill {uid} — {n} ko'rildi, {saved} yozildi", flush=True)
        except Exception as e:
            print(f"arxiv: backfill xato ({uid}): {e}", flush=True)


async def catchup(app: Any) -> None:
    """Servis o'chiq turgan paytda kelgan xabarlarni qo'lga oladi.

    Birinchi ishga tushishda faqat boshlang'ich chiziq belgilanadi — eski
    tarix arxiv guruhiga to'kilib ketmasligi uchun.
    """
    await backfill(app)  # yoqilgan bo'lsa — eski tarixni bazaga to'ldiradi
    c = _db()
    for uid in ARCHIVE_FROM:
        try:
            row = c.execute(
                "SELECT MAX(msg_id) AS m FROM arc_msgs WHERE chat_id=?", (uid,)
            ).fetchone()
            last = (row["m"] if row else 0) or 0
            missed = []
            newest = 0
            async for m in app.get_chat_history(uid, limit=100):
                newest = max(newest, m.id)
                if m.id <= last:
                    break
                if not should_archive(m):
                    continue
                missed.append(m)
            if not last:
                if newest:
                    save_msg(newest, uid, int(time.time()), "baseline", "", 0)
                    print(f"arxiv: {uid} boshlang'ich chiziq = {newest}", flush=True)
                continue
            for m in reversed(missed):
                await _on_message(app, m)
                await asyncio.sleep(1)  # yumshoq temp
            if missed:
                print(
                    f"arxiv: {uid} dan {len(missed)} ta o'tkazib yuborilgani qo'lga olindi",
                    flush=True,
                )
        except Exception as e:
            print(f"arxiv: catchup xato ({uid}):", e, flush=True)
    c.close()
