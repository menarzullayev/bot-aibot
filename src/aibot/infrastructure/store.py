"""aibot holati va doimiy ma'lumotlar — barcha 12-qaror modullari uchun (0008.45: SQLAlchemy).

Jadvallar: kv (bayroqlar), blocklist, vip, chat_off, takeover, history (doimiy
suhbat), contacts (kontakt xulosasi), escalations (handoff jurnali), daily (stats).
Tezkor narsalar (rate-limit, takror-dedup) main.py'da xotirada (RAMda) saqlanadi.
Funksiyalar sinxron qoladi; SQL SQLAlchemy orqali SQLite, PostgreSQL va MySQL'da ishlaydi.
"""

import time
from typing import Any

from sqlalchemy import delete, desc, func, select, text, update

from aibot.infrastructure import dbsync
from aibot.infrastructure.schema import (
    blocklist,
    contacts,
    daily,
    escalations,
    history,
    kv,
    metadata,
    takeover,
)
from aibot.infrastructure.schema import (
    chat_off as chat_off_t,
)
from aibot.infrastructure.schema import (
    vip as vip_t,
)


def init() -> None:
    dbsync.create_all(metadata)
    dbsync.ensure_history_id(history)


def ping() -> None:
    """Raises if the database does not answer (used by /health and /ready)."""
    dbsync.fetch(text("SELECT 1"))


# ----------------------- kv bayroqlar -----------------------
def kv_get(k: str, default: str = "") -> str:
    r = dbsync.fetch_one(select(kv.c.v).where(kv.c.k == k))
    return r[0] if r else default


def kv_set(k: str, v: str) -> None:
    dbsync.execute(lambda d: dbsync.upsert(d, kv, {"k": k, "v": v}, ("k",), replace=True))


def paused() -> bool:
    return kv_get("global_pause", "0") == "1"


# ----------------------- to'plamlar (block/vip/chat_off) -----------------------
def _add(table: Any, col: str, val: int) -> None:
    dbsync.execute(lambda d: dbsync.upsert(d, table, {col: val}, (col,), ignore=True))


def _del(table: Any, col: str, val: int) -> None:
    dbsync.execute(lambda _d: delete(table).where(table.c[col] == val))


def _all(table: Any, col: str) -> set[int]:
    return {r[0] for r in dbsync.fetch(select(table.c[col]))}


def block(uid: int) -> None:
    _add(blocklist, "uid", uid)


def unblock(uid: int) -> None:
    _del(blocklist, "uid", uid)


def blocked() -> set[int]:
    return _all(blocklist, "uid")


def vip_add(uid: int) -> None:
    _add(vip_t, "uid", uid)


def vip_del(uid: int) -> None:
    _del(vip_t, "uid", uid)


def vips() -> set[int]:
    return _all(vip_t, "uid")


def chat_off(chat_id: int) -> None:
    _add(chat_off_t, "chat_id", chat_id)


def chat_on(chat_id: int) -> None:
    _del(chat_off_t, "chat_id", chat_id)


def chats_off() -> set[int]:
    return _all(chat_off_t, "chat_id")


# ----------------------- takeover (owner yozsa vaqtincha jim) -----------------------
def takeover_set(chat_id: int, minutes: int) -> None:
    values = {"chat_id": chat_id, "until_ts": int(time.time()) + minutes * 60}
    dbsync.execute(lambda d: dbsync.upsert(d, takeover, values, ("chat_id",), replace=True))


def takeover_active(chat_id: int) -> bool:
    r = dbsync.fetch_one(select(takeover.c.until_ts).where(takeover.c.chat_id == chat_id))
    return bool(r and r[0] > int(time.time()))


# ----------------------- doimiy suhbat tarixi -----------------------
def hist_add(chat_id: int, role: str, content: str) -> None:
    values = {"chat_id": chat_id, "role": role, "content": content, "ts": int(time.time())}
    dbsync.execute(lambda _d: history.insert().values(**values))


def hist_recent(chat_id: int, limit: int) -> list[dict[str, Any]]:
    rows = dbsync.fetch(
        select(history.c.role, history.c.content)
        .where(history.c.chat_id == chat_id)
        .order_by(desc(history.c.ts), desc(history.c.id))
        .limit(limit)
    )
    return [{"role": r[0], "content": r[1]} for r in reversed(rows)]


# ----------------------- kontakt xulosasi -----------------------
def contact_get(chat_id: int) -> tuple[str, int]:
    r = dbsync.fetch_one(
        select(contacts.c.summary, contacts.c.msg_count).where(contacts.c.chat_id == chat_id)
    )
    return (r[0] or "", r[1] or 0) if r else ("", 0)


def contact_bump(chat_id: int, name: str) -> int:
    now = int(time.time())
    values = {"chat_id": chat_id, "name": name, "msg_count": 1, "updated_ts": now}

    def add(d: str) -> Any:
        return dbsync.upsert(d, contacts, values, ("chat_id",), add="msg_count")

    def refresh(_d: str) -> Any:
        return (
            update(contacts).where(contacts.c.chat_id == chat_id).values(name=name, updated_ts=now)
        )

    dbsync.transaction([add, refresh])
    r = dbsync.fetch_one(select(contacts.c.msg_count).where(contacts.c.chat_id == chat_id))
    return r[0] if r else 1


def contact_set_summary(chat_id: int, summary: str) -> None:
    dbsync.execute(
        lambda _d: (
            update(contacts)
            .where(contacts.c.chat_id == chat_id)
            .values(summary=summary, updated_ts=int(time.time()))
        )
    )


# ----------------------- eskalatsiya jurnali -----------------------
def esc_add(chat_id: int, uid: int, who: str, text: str, cats: str) -> None:
    values = {
        "chat_id": chat_id,
        "uid": uid,
        "who": who,
        "text": text[:500],
        "cats": cats,
        "ts": int(time.time()),
    }
    dbsync.execute(lambda _d: escalations.insert().values(**values))


def esc_open() -> list[tuple[Any, ...]]:
    return dbsync.fetch(
        select(
            escalations.c.id,
            escalations.c.who,
            escalations.c.cats,
            escalations.c.text,
            escalations.c.ts,
        )
        .where(escalations.c.done == 0)
        .order_by(desc(escalations.c.ts))
    )


def esc_done(eid: int) -> None:
    dbsync.execute(lambda _d: update(escalations).where(escalations.c.id == eid).values(done=1))


# ----------------------- kunlik statistika -----------------------
def day_str(ts: int | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts if ts else int(time.time())))


def stat_inc(k: str, n: int = 1) -> None:
    values = {"day": day_str(), "k": k, "v": n}
    dbsync.execute(lambda d: dbsync.upsert(d, daily, values, ("day", "k"), add="v"))


def stat_today() -> dict[str, int]:
    rows = dbsync.fetch(select(daily.c.k, daily.c.v).where(daily.c.day == day_str()))
    return {k: int(v) for k, v in rows}


def stat_range(days: int) -> dict[str, int]:
    cutoff = day_str(int(time.time()) - days * 86400)
    rows = dbsync.fetch(
        select(daily.c.k, func.sum(daily.c.v)).where(daily.c.day >= cutoff).group_by(daily.c.k)
    )
    return {k: int(v) for k, v in rows}
