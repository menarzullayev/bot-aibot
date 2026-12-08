"""aibot holati va doimiy ma'lumotlar (SQLite) — barcha 12-qaror modullari uchun.

Jadvallar: kv (bayroqlar), blocklist, vip, chat_off, takeover, history (doimiy
suhbat), contacts (kontakt xulosasi), escalations (handoff jurnali), daily (stats).
Tezkor narsalar (rate-limit, takror-dedup) main.py'da xotirada (RAMda) saqlanadi.
"""

import sqlite3
import time
from typing import Any

from aibot.config import DB_PATH


def db() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH)


def init() -> None:
    c = db()
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS blocklist(uid INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS vip(uid INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS chat_off(chat_id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS takeover(chat_id INTEGER PRIMARY KEY, until_ts INTEGER);
        CREATE TABLE IF NOT EXISTS history(
            chat_id INTEGER, role TEXT, content TEXT, ts INTEGER);
        CREATE INDEX IF NOT EXISTS ix_history ON history(chat_id, ts);
        CREATE TABLE IF NOT EXISTS contacts(
            chat_id INTEGER PRIMARY KEY, name TEXT, summary TEXT,
            msg_count INTEGER DEFAULT 0, updated_ts INTEGER);
        CREATE TABLE IF NOT EXISTS escalations(
            id INTEGER PRIMARY KEY, chat_id INTEGER, uid INTEGER, who TEXT,
            text TEXT, cats TEXT, ts INTEGER, done INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS daily(
            day TEXT, k TEXT, v INTEGER, PRIMARY KEY(day, k));
        """
    )
    c.commit()
    c.close()


# ----------------------- kv bayroqlar -----------------------
def kv_get(k: str, default: str = "") -> str:
    c = db()
    r = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    c.close()
    return r[0] if r else default


def kv_set(k: str, v: str) -> None:
    c = db()
    c.execute("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)", (k, v))
    c.commit()
    c.close()


def paused() -> bool:
    return kv_get("global_pause", "0") == "1"


# ----------------------- to'plamlar (block/vip/chat_off) -----------------------
def _add(table: str, col: str, val: int) -> None:
    c = db()
    c.execute(f"INSERT OR IGNORE INTO {table}({col}) VALUES(?)", (val,))
    c.commit()
    c.close()


def _del(table: str, col: str, val: int) -> None:
    c = db()
    c.execute(f"DELETE FROM {table} WHERE {col}=?", (val,))  # noqa: S608 - table and column names are internal constants, values are bound
    c.commit()
    c.close()


def _all(table: str, col: str) -> set[int]:
    c = db()
    r = {x[0] for x in c.execute(f"SELECT {col} FROM {table}")}  # noqa: S608 - table and column names are internal constants, values are bound
    c.close()
    return r


def block(uid: int) -> None:
    _add("blocklist", "uid", uid)


def unblock(uid: int) -> None:
    _del("blocklist", "uid", uid)


def blocked() -> set[int]:
    return _all("blocklist", "uid")


def vip_add(uid: int) -> None:
    _add("vip", "uid", uid)


def vip_del(uid: int) -> None:
    _del("vip", "uid", uid)


def vips() -> set[int]:
    return _all("vip", "uid")


def chat_off(chat_id: int) -> None:
    _add("chat_off", "chat_id", chat_id)


def chat_on(chat_id: int) -> None:
    _del("chat_off", "chat_id", chat_id)


def chats_off() -> set[int]:
    return _all("chat_off", "chat_id")


# ----------------------- takeover (owner yozsa vaqtincha jim) -----------------------
def takeover_set(chat_id: int, minutes: int) -> None:
    c = db()
    c.execute(
        "INSERT OR REPLACE INTO takeover(chat_id, until_ts) VALUES(?,?)",
        (chat_id, int(time.time()) + minutes * 60),
    )
    c.commit()
    c.close()


def takeover_active(chat_id: int) -> bool:
    c = db()
    r = c.execute("SELECT until_ts FROM takeover WHERE chat_id=?", (chat_id,)).fetchone()
    c.close()
    return bool(r and r[0] > int(time.time()))


# ----------------------- doimiy suhbat tarixi -----------------------
def hist_add(chat_id: int, role: str, content: str) -> None:
    c = db()
    c.execute(
        "INSERT INTO history(chat_id, role, content, ts) VALUES(?,?,?,?)",
        (chat_id, role, content, int(time.time())),
    )
    c.commit()
    c.close()


def hist_recent(chat_id: int, limit: int) -> list[dict[str, Any]]:
    c = db()
    rows = c.execute(
        "SELECT role, content FROM history WHERE chat_id=? ORDER BY ts DESC LIMIT ?",
        (chat_id, limit),
    ).fetchall()
    c.close()
    return [{"role": r[0], "content": r[1]} for r in reversed(rows)]


# ----------------------- kontakt xulosasi -----------------------
def contact_get(chat_id: int) -> tuple[str, int]:
    c = db()
    r = c.execute("SELECT summary, msg_count FROM contacts WHERE chat_id=?", (chat_id,)).fetchone()
    c.close()
    return (r[0] or "", r[1] or 0) if r else ("", 0)


def contact_bump(chat_id: int, name: str) -> int:
    c = db()
    c.execute(
        "INSERT INTO contacts(chat_id, name, msg_count, updated_ts) VALUES(?,?,1,?) "
        "ON CONFLICT(chat_id) DO UPDATE SET msg_count=msg_count+1, name=?, updated_ts=?",
        (chat_id, name, int(time.time()), name, int(time.time())),
    )
    c.commit()
    r = c.execute("SELECT msg_count FROM contacts WHERE chat_id=?", (chat_id,)).fetchone()
    c.close()
    return r[0] if r else 1


def contact_set_summary(chat_id: int, summary: str) -> None:
    c = db()
    c.execute(
        "UPDATE contacts SET summary=?, updated_ts=? WHERE chat_id=?",
        (summary, int(time.time()), chat_id),
    )
    c.commit()
    c.close()


# ----------------------- eskalatsiya jurnali -----------------------
def esc_add(chat_id: int, uid: int, who: str, text: str, cats: str) -> None:
    c = db()
    c.execute(
        "INSERT INTO escalations(chat_id, uid, who, text, cats, ts) VALUES(?,?,?,?,?,?)",
        (chat_id, uid, who, text[:500], cats, int(time.time())),
    )
    c.commit()
    c.close()


def esc_open() -> list[tuple[Any, ...]]:
    c = db()
    r = c.execute(
        "SELECT id, who, cats, text, ts FROM escalations WHERE done=0 ORDER BY ts DESC"
    ).fetchall()
    c.close()
    return r


def esc_done(eid: int) -> None:
    c = db()
    c.execute("UPDATE escalations SET done=1 WHERE id=?", (eid,))
    c.commit()
    c.close()


# ----------------------- kunlik statistika -----------------------
def day_str(ts: int | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts if ts else int(time.time())))


def stat_inc(k: str, n: int = 1) -> None:
    c = db()
    c.execute(
        "INSERT INTO daily(day, k, v) VALUES(?,?,?) ON CONFLICT(day, k) DO UPDATE SET v=v+?",
        (day_str(), k, n, n),
    )
    c.commit()
    c.close()


def stat_today() -> dict[str, int]:
    c = db()
    rows = c.execute("SELECT k, v FROM daily WHERE day=?", (day_str(),)).fetchall()
    c.close()
    return dict(rows)


def stat_range(days: int) -> dict[str, int]:
    cutoff = day_str(int(time.time()) - days * 86400)
    c = db()
    rows = c.execute("SELECT k, SUM(v) FROM daily WHERE day>=? GROUP BY k", (cutoff,)).fetchall()
    c.close()
    return dict(rows)
