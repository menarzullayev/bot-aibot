"""SQLAlchemy implementation of the persona port (0008.45)."""

from typing import Any

from sqlalchemy import delete, func, select, update

from aibot.infrastructure import dbsync
from aibot.infrastructure.schema import metadata, persona


class SqlPersonaStore:
    def create_schema(self) -> None:
        dbsync.create_all(metadata)

    def insert(self, chat_id: int, ts: int, my_text: str, ctx: str) -> None:
        values = {"chat_id": chat_id, "ts": ts, "my_text": my_text, "ctx": ctx, "emb": None}
        dbsync.execute(lambda _d: persona.insert().values(**values))

    def delete_all(self) -> None:
        dbsync.execute(lambda _d: delete(persona))

    def count(self) -> int:
        r = dbsync.fetch_one(select(func.count()).select_from(persona))
        return int(r[0]) if r else 0

    def rows_without_embedding(self) -> list[tuple[int, str]]:
        return dbsync.fetch(select(persona.c.id, persona.c.my_text).where(persona.c.emb.is_(None)))

    def set_embeddings(self, pairs: list[tuple[int, bytes]]) -> None:
        def set_one(rid: int, blob: bytes) -> Any:
            return lambda _d: update(persona).where(persona.c.id == rid).values(emb=blob)

        dbsync.transaction([set_one(rid, blob) for rid, blob in pairs])

    def rows_with_embedding(self) -> list[tuple[int, str, str, bytes]]:
        return dbsync.fetch(
            select(persona.c.id, persona.c.my_text, persona.c.ctx, persona.c.emb).where(
                persona.c.emb.is_not(None)
            )
        )

    def all_texts(self) -> list[tuple[str, str]]:
        return dbsync.fetch(select(persona.c.my_text, persona.c.ctx))

    def latest_texts(self, limit: int) -> list[str]:
        rows = dbsync.fetch(select(persona.c.my_text).order_by(persona.c.id.desc()).limit(limit))
        return [r[0] for r in rows]
