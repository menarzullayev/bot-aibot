"""Initial schema: the tables the sqlite3 code created (0008.45).

Frozen on purpose: no application models are imported. Every table is created only if it is
missing, so a database made by the old sqlite3 code (no alembic_version table yet) is adopted in
place and keeps its rows. Columns that the old code added later with ALTER TABLE (arc_msgs
from_id, reply_to) are added to an existing arc_msgs without a default, as the bot does at startup.

Revision ID: 0001
Revises:
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ID = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
_KEY = sa.String(255).with_variant(sa.Text(), "sqlite")
_BIG = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _pk(name: str, type_: sa.types.TypeEngine) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, type_, primary_key=True, autoincrement=False)


def _create(name: str, *columns: sa.Column, index: tuple[str, ...] | None = None) -> None:  # type: ignore[type-arg]
    if sa.inspect(op.get_bind()).has_table(name):
        return
    op.create_table(name, *columns)
    if index is not None:
        op.create_index(f"ix_{name}", name, list(index), unique=False)


def upgrade() -> None:
    _create("kv", _pk("k", _KEY), sa.Column("v", sa.Text))
    _create("blocklist", _pk("uid", _ID))
    _create("vip", _pk("uid", _ID))
    _create("chat_off", _pk("chat_id", _ID))
    _create("takeover", _pk("chat_id", _ID), sa.Column("until_ts", sa.Integer))
    _create(
        "history",
        sa.Column("chat_id", _ID),
        sa.Column("role", sa.Text),
        sa.Column("content", sa.Text),
        sa.Column("ts", _BIG),
        index=("chat_id", "ts"),
    )
    _create(
        "contacts",
        _pk("chat_id", _ID),
        sa.Column("name", sa.Text),
        sa.Column("summary", sa.Text),
        sa.Column("msg_count", sa.Integer, server_default=sa.text("0")),
        sa.Column("updated_ts", sa.Integer),
    )
    _create(
        "escalations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("chat_id", _ID),
        sa.Column("uid", _ID),
        sa.Column("who", sa.Text),
        sa.Column("text", sa.Text),
        sa.Column("cats", sa.Text),
        sa.Column("ts", sa.Integer),
        sa.Column("done", sa.Integer, server_default=sa.text("0")),
    )
    _create(
        "daily",
        _pk("day", sa.String(10).with_variant(sa.Text(), "sqlite")),
        _pk("k", _KEY),
        sa.Column("v", sa.Integer),
    )
    _create(
        "arc_msgs",
        _pk("msg_id", _ID),
        sa.Column("chat_id", _ID, nullable=False),
        sa.Column("date", sa.Integer, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("text", sa.Text),
        sa.Column("ttl", sa.Integer),
        sa.Column("grp_msg_id", _ID),
        sa.Column("method", sa.Text),
        sa.Column("stt", sa.Text),
        sa.Column("deleted_at", sa.Integer),
        sa.Column("from_id", _ID),
        sa.Column("reply_to", _ID),
        index=("chat_id", "msg_id"),
    )
    if sa.inspect(op.get_bind()).has_table("arc_msgs"):
        present = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("arc_msgs")}
        if "from_id" not in present:
            op.add_column("arc_msgs", sa.Column("from_id", _ID))
        if "reply_to" not in present:
            op.add_column("arc_msgs", sa.Column("reply_to", _ID))
    _create(
        "arc_edits",
        sa.Column("msg_id", _ID, nullable=False),
        sa.Column("ts", sa.Integer, nullable=False),
        sa.Column("old_text", sa.Text),
        index=("msg_id",),
    )
    _create(
        "persona",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("chat_id", _ID),
        sa.Column("ts", sa.Integer),
        sa.Column("my_text", sa.Text),
        sa.Column("ctx", sa.Text),
        sa.Column("emb", sa.LargeBinary),
    )


def downgrade() -> None:
    # Drops the data too: a rollback to an empty schema, as for any first revision.
    for name in (
        "persona",
        "arc_edits",
        "arc_msgs",
        "daily",
        "escalations",
        "contacts",
        "history",
        "takeover",
        "chat_off",
        "vip",
        "blocklist",
        "kv",
    ):
        op.drop_table(name)
