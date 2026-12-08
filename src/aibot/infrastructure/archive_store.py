"""SQLAlchemy implementation of the archive port (0008.45)."""

from typing import Any

from sqlalchemy import select, update

from aibot.infrastructure import dbsync
from aibot.infrastructure.schema import arc_edits, arc_msgs, metadata


class SqlArchiveStore:
    def create_schema(self) -> None:
        dbsync.create_all(metadata)
        # Old databases lack the reply/sender columns: add them, the rows stay as they are.
        dbsync.ensure_columns(arc_msgs)

    def insert_ignore(self, row: dict[str, Any]) -> None:
        dbsync.execute(lambda d: dbsync.upsert(d, arc_msgs, row, ("msg_id",), ignore=True))

    def update_msg(self, msg_id: int, values: dict[str, Any]) -> None:
        dbsync.execute(
            lambda _d: update(arc_msgs).where(arc_msgs.c.msg_id == msg_id).values(**values)
        )

    def fill_meta(self, msg_id: int, from_id: int, reply_to: int | None) -> None:
        from sqlalchemy import or_

        dbsync.execute(
            lambda _d: (
                update(arc_msgs)
                .where(
                    arc_msgs.c.msg_id == msg_id,
                    or_(arc_msgs.c.from_id.is_(None), arc_msgs.c.from_id == 0),
                )
                .values(from_id=from_id, reply_to=reply_to)
            )
        )

    def get_msg(self, msg_id: int) -> dict[str, Any] | None:
        names = [c.name for c in arc_msgs.c]
        rows = dbsync.fetch(select(arc_msgs).where(arc_msgs.c.msg_id == msg_id))
        return dict(zip(names, rows[0], strict=False)) if rows else None

    def add_edit(self, msg_id: int, ts: int, old_text: str) -> None:
        values = {"msg_id": msg_id, "ts": ts, "old_text": old_text}
        dbsync.execute(lambda _d: arc_edits.insert().values(**values))

    def max_msg_id(self, chat_id: int) -> int:
        from sqlalchemy import func

        r = dbsync.fetch_one(
            select(func.max(arc_msgs.c.msg_id)).where(arc_msgs.c.chat_id == chat_id)
        )
        return int((r[0] if r else 0) or 0)
