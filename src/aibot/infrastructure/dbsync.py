"""Synchronous facade over SQLAlchemy 2 async (0008.43, 0008.45).

The bot's storage functions are synchronous (they were sqlite3 calls); they keep that shape. Every
statement runs on one background event loop, so the async engines are used from one loop only.
The URL is DATABASE_URL when set (db-matrix), else the SQLite file config.DB_PATH.
"""

import asyncio
import threading
from collections.abc import Callable, Coroutine
from typing import Any

from sqlalchemy import MetaData, Table, inspect, text
from sqlalchemy.dialects import mysql, postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.schema import CreateColumn

from aibot import config
from aibot.infrastructure import schema

_LOOP = asyncio.new_event_loop()
_THREAD = threading.Thread(target=_LOOP.run_forever, name="db-loop", daemon=True)
_THREAD.start()
_ENGINES: dict[str, AsyncEngine] = {}


def database_url() -> str:
    return schema.database_url(config.DB_PATH)


def _engine() -> AsyncEngine:
    url = database_url()
    engine = _ENGINES.get(url)
    if engine is None:
        engine = create_async_engine(url)
        _ENGINES[url] = engine
    return engine


def _run[R](coro: Coroutine[Any, Any, R]) -> R:
    return asyncio.run_coroutine_threadsafe(coro, _LOOP).result()


def reset_engines() -> None:
    """Forget cached engines (tests switch the URL). Pooled connections are dropped unclosed."""
    for engine in _ENGINES.values():
        engine.sync_engine.dispose(close=False)
    _ENGINES.clear()


async def _create(metadata: MetaData) -> None:
    async with _engine().begin() as conn:
        await conn.run_sync(metadata.create_all)


def create_all(metadata: MetaData) -> None:
    """Create-if-missing bootstrap; existing tables and rows are kept."""
    _run(_create(metadata))


def ensure_columns(table: Table) -> None:
    """Adds the columns of `table` that an existing database lacks (the old ALTER TABLE migration).

    Added columns have no DEFAULT in the database; rows written before are NULL, which the
    code treats the same way it treated the old zero default (see archive.fill_meta).
    """

    def add_missing(sync_conn: Any) -> None:
        present = {c["name"] for c in inspect(sync_conn).get_columns(table.name)}
        for column in table.columns:
            if column.name not in present:
                spec = CreateColumn(column).compile(dialect=sync_conn.dialect)
                sync_conn.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {spec}"))

    async def run() -> None:
        async with _engine().begin() as conn:
            await conn.run_sync(add_missing)

    _run(run())


async def _fetch(stmt: Any) -> list[tuple[Any, ...]]:
    async with _engine().connect() as conn:
        return [tuple(r) for r in (await conn.execute(stmt)).all()]


def fetch(stmt: Any) -> list[tuple[Any, ...]]:
    return _run(_fetch(stmt))


def fetch_one(stmt: Any) -> tuple[Any, ...] | None:
    rows = fetch(stmt)
    return rows[0] if rows else None


async def _execute(builders: list[Callable[[str], Any]]) -> None:
    async with _engine().begin() as conn:
        for build in builders:
            await conn.execute(build(conn.dialect.name))


def execute(build: Callable[[str], Any]) -> None:
    """One statement; `build` receives the dialect name ("sqlite", "postgresql", "mysql")."""
    _run(_execute([build]))


def transaction(builders: list[Callable[[str], Any]]) -> None:
    """Several statements in one transaction."""
    _run(_execute(builders))


def upsert(
    dialect: str,
    table: Table,
    values: dict[str, Any],
    keys: tuple[str, ...],
    *,
    ignore: bool = False,
    replace: bool = False,
    add: str = "",
) -> Any:
    """Portable insert-or-ignore / insert-or-replace / insert-and-add (counters).

    MySQL "ignore" is INSERT IGNORE, which also skips other row errors (no foreign keys here).
    """
    others = [c for c in values if c not in keys]
    if dialect in ("mysql", "mariadb"):
        my = mysql.insert(table).values(values)
        if ignore:
            return my.prefix_with("IGNORE")
        if replace:
            return my.on_duplicate_key_update({c: my.inserted[c] for c in others})
        return my.on_duplicate_key_update({add: table.c[add] + values[add]})
    if dialect in ("sqlite", "postgresql"):
        ins = sqlite.insert if dialect == "sqlite" else postgresql.insert
        st = ins(table).values(values)
        if ignore:
            return st.on_conflict_do_nothing(index_elements=list(keys))
        if replace:
            return st.on_conflict_do_update(
                index_elements=list(keys), set_={c: st.excluded[c] for c in others}
            )
        return st.on_conflict_do_update(
            index_elements=list(keys), set_={add: table.c[add] + values[add]}
        )
    raise RuntimeError(f"unsupported database dialect: {dialect}")


def drop_all(metadata: MetaData) -> None:
    """Test helper: drops every table of `metadata` in the configured database."""

    async def drop() -> None:
        async with _engine().begin() as conn:
            await conn.run_sync(metadata.drop_all)

    _run(drop())


def ensure_history_id(table: Table) -> None:
    """Old `history` tables have no id. Rebuild them with one, keeping rows in their insert order.

    New rows get ids in insert order, so ORDER BY (ts, id) is the reply order, also for rows
    written in the same second. Runs once: a table that has the id is left alone.
    """

    def rebuild(sync_conn: Any) -> None:
        insp = inspect(sync_conn)
        if not insp.has_table(table.name):
            return
        if "id" in {c["name"] for c in insp.get_columns(table.name)}:
            return
        sqlite = sync_conn.dialect.name == "sqlite"
        if sqlite:  # the old index name would clash with the new table's index
            sync_conn.execute(text(f"DROP INDEX IF EXISTS ix_{table.name}"))
        sync_conn.execute(text(f"ALTER TABLE {table.name} RENAME TO {table.name}_legacy"))
        table.create(sync_conn)
        order = "ORDER BY ts, rowid" if sqlite else "ORDER BY ts"
        cols = "chat_id, role, content, ts"
        copy = f"INSERT INTO {table.name} ({cols}) SELECT {cols} FROM {table.name}_legacy {order}"  # noqa: S608  # fixed names
        sync_conn.execute(text(copy))
        sync_conn.execute(text(f"DROP TABLE {table.name}_legacy"))

    async def run() -> None:
        async with _engine().begin() as conn:
            await conn.run_sync(rebuild)

    _run(run())
