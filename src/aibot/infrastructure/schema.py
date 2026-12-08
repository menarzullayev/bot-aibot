"""aibot tables (0008.45), declared once for the bot and for Alembic.

Imports no bot settings, so `alembic upgrade` runs without the Telegram or Anthropic keys.
"""

from sqlalchemy import (
    BigInteger,
    Column,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    text,
)

_ID = BigInteger().with_variant(Integer(), "sqlite")  # Telegram ids: 64-bit on every engine
_BIG = BigInteger().with_variant(Integer(), "sqlite")  # 64-bit timestamps where INTEGER is 32-bit
_KEY = String(255).with_variant(Text(), "sqlite")  # text primary keys; MySQL needs a length

metadata = MetaData()

kv = Table(
    "kv",
    metadata,
    Column("k", _KEY, primary_key=True, autoincrement=False),
    Column("v", Text),
)
blocklist = Table("blocklist", metadata, Column("uid", _ID, primary_key=True, autoincrement=False))
vip = Table("vip", metadata, Column("uid", _ID, primary_key=True, autoincrement=False))
chat_off = Table(
    "chat_off", metadata, Column("chat_id", _ID, primary_key=True, autoincrement=False)
)
takeover = Table(
    "takeover",
    metadata,
    Column("chat_id", _ID, primary_key=True, autoincrement=False),
    Column("until_ts", Integer),
)
history = Table(
    "history",
    metadata,
    Column("chat_id", _ID),
    Column("role", Text),
    Column("content", Text),
    # Nanoseconds since 1970 for new rows (old rows: seconds, so they sort first). Seconds tied
    # the user and assistant turn of one reply and their order was arbitrary.
    Column("ts", _BIG),
    Index("ix_history", "chat_id", "ts"),
)
contacts = Table(
    "contacts",
    metadata,
    Column("chat_id", _ID, primary_key=True, autoincrement=False),
    Column("name", Text),
    Column("summary", Text),
    Column("msg_count", Integer, server_default=text("0")),
    Column("updated_ts", Integer),
)
escalations = Table(
    "escalations",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("chat_id", _ID),
    Column("uid", _ID),
    Column("who", Text),
    Column("text", Text),
    Column("cats", Text),
    Column("ts", Integer),
    Column("done", Integer, server_default=text("0")),
)
daily = Table(
    "daily",
    metadata,
    Column(
        "day",
        String(10).with_variant(Text(), "sqlite"),
        primary_key=True,
        autoincrement=False,
    ),
    Column("k", _KEY, primary_key=True, autoincrement=False),
    Column("v", Integer),
)
arc_msgs = Table(
    "arc_msgs",
    metadata,
    Column("msg_id", _ID, primary_key=True, autoincrement=False),
    Column("chat_id", _ID, nullable=False),
    Column("date", Integer, nullable=False),
    Column("kind", Text, nullable=False),
    Column("text", Text, default=""),
    Column("ttl", Integer, default=0),
    Column("grp_msg_id", _ID),
    Column("method", Text),
    Column("stt", Text, default=""),
    Column("deleted_at", Integer),
    Column("from_id", _ID, default=0),
    Column("reply_to", _ID),
    Index("ix_arc_chat", "chat_id", "msg_id"),
)
arc_edits = Table(
    "arc_edits",
    metadata,
    Column("msg_id", _ID, nullable=False),
    Column("ts", Integer, nullable=False),
    Column("old_text", Text),
    Index("ix_arc_edits", "msg_id"),
)
persona = Table(
    "persona",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("chat_id", _ID),
    Column("ts", Integer),
    Column("my_text", Text),
    Column("ctx", Text),
    Column("emb", LargeBinary),
)


def database_url(db_path: str) -> str:
    """DATABASE_URL when set (db-matrix), else the SQLite file the bot always used."""
    import os

    return os.environ.get("DATABASE_URL") or f"sqlite+aiosqlite:///{db_path}"


def default_db_path() -> str:
    """Same default as config.DB_PATH, without importing the bot settings."""
    import os

    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
    return os.getenv("AIBOT_DB", os.path.join(root, "aibot.db"))
