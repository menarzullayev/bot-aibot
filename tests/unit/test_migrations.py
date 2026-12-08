"""Alembic (0008.45): a database made by the old sqlite3 code keeps its rows, and the migration
round trip works on whatever DATABASE_URL names (db-matrix: SQLite, PostgreSQL, MySQL)."""

import os
import sqlite3
from pathlib import Path

import pytest
from aibot.infrastructure import dbsync, store
from aibot.infrastructure.schema import arc_msgs, metadata, persona
from alembic.config import Config

from alembic import command

ROOT = Path(__file__).resolve().parents[2]

# The tables the sqlite3 code created before 0008.45 (store.init, archive.init, persona.init).
# arc_msgs has no from_id / reply_to yet: the old code added them later with ALTER TABLE.
LEGACY_DDL = """
CREATE TABLE kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE blocklist(uid INTEGER PRIMARY KEY);
CREATE TABLE vip(uid INTEGER PRIMARY KEY);
CREATE TABLE chat_off(chat_id INTEGER PRIMARY KEY);
CREATE TABLE takeover(chat_id INTEGER PRIMARY KEY, until_ts INTEGER);
CREATE TABLE history(chat_id INTEGER, role TEXT, content TEXT, ts INTEGER);
CREATE INDEX ix_history ON history(chat_id, ts);
CREATE TABLE contacts(chat_id INTEGER PRIMARY KEY, name TEXT, summary TEXT,
    msg_count INTEGER DEFAULT 0, updated_ts INTEGER);
CREATE TABLE escalations(id INTEGER PRIMARY KEY, chat_id INTEGER, uid INTEGER, who TEXT,
    text TEXT, cats TEXT, ts INTEGER, done INTEGER DEFAULT 0);
CREATE TABLE daily(day TEXT, k TEXT, v INTEGER, PRIMARY KEY(day, k));
CREATE TABLE arc_msgs(
    msg_id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, date INTEGER NOT NULL,
    kind TEXT NOT NULL, text TEXT DEFAULT '', ttl INTEGER DEFAULT 0, grp_msg_id INTEGER,
    method TEXT, stt TEXT DEFAULT '', deleted_at INTEGER);
CREATE INDEX ix_arc_chat ON arc_msgs(chat_id, msg_id);
CREATE TABLE arc_edits(msg_id INTEGER NOT NULL, ts INTEGER NOT NULL, old_text TEXT);
CREATE INDEX ix_arc_edits ON arc_edits(msg_id);
CREATE TABLE persona(id INTEGER PRIMARY KEY, chat_id INTEGER, ts INTEGER,
    my_text TEXT, ctx TEXT, emb BLOB);
"""


@pytest.fixture
def alembic_cfg() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    return cfg


def test_existing_sqlite3_database_keeps_rows_and_gains_the_new_columns(
    tmp_path: Path, alembic_cfg: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = tmp_path / "aibot.db"
    con = sqlite3.connect(old)
    con.executescript(LEGACY_DDL)
    con.execute("INSERT INTO kv VALUES ('global_pause', '1')")
    # Two turns of one reply, written in the same second: their order must survive the rebuild.
    con.execute("INSERT INTO history VALUES (-100, 'user', 'savol', 500)")
    con.execute("INSERT INTO history VALUES (-100, 'assistant', 'javob', 500)")
    con.execute("INSERT INTO blocklist VALUES (5)")
    con.execute("INSERT INTO contacts VALUES (-100, 'Ali', 'do''st', 3, 1)")
    con.execute(
        "INSERT INTO arc_msgs(msg_id, chat_id, date, kind, text) "
        "VALUES (10, -100, 1, 'text', 'salom')"
    )
    con.commit()
    con.close()
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{old}")

    command.upgrade(alembic_cfg, "head")

    con = sqlite3.connect(old)
    assert con.execute("SELECT v FROM kv WHERE k='global_pause'").fetchone() == ("1",)
    assert con.execute("SELECT msg_count FROM contacts").fetchone() == (3,)
    assert con.execute("SELECT text, from_id FROM arc_msgs").fetchone() == ("salom", None)
    assert con.execute("SELECT version_num FROM alembic_version").fetchone() == ("0001",)
    con.close()

    # The bot's own startup on the adopted database.
    store.init()
    assert store.paused() is True
    assert store.blocked() == {5}
    assert store.hist_recent(-100, 10) == [
        {"role": "user", "content": "savol"},
        {"role": "assistant", "content": "javob"},
    ]
    dbsync.reset_engines()


def test_migration_round_trip_on_configured_engine(
    alembic_cfg: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL",
        os.environ.get("DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path / 'round.db'}",
    )
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    store.init()
    store.block(7)
    assert store.blocked() == {7}
    assert "persona" in metadata.tables
    assert persona.name == "persona"
    assert arc_msgs.name == "arc_msgs"
    dbsync.reset_engines()
