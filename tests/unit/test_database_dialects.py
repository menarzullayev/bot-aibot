"""Per-dialect upserts (0008.45): compiled, not executed, so every branch runs on every leg."""

from typing import Any

import pytest
from aibot.infrastructure import dbsync
from aibot.infrastructure.schema import daily, kv
from sqlalchemy.dialects import mysql, postgresql, sqlite


def _compile(dialect: str, stmt: Any) -> str:
    module = {"mysql": mysql, "postgresql": postgresql, "sqlite": sqlite}[dialect]
    return str(stmt.compile(dialect=module.dialect()))


@pytest.mark.parametrize(
    ("kwargs", "marker"),
    [
        ({"ignore": True}, "ON CONFLICT (k) DO NOTHING"),
        ({"replace": True}, "ON CONFLICT (k) DO UPDATE SET v = excluded.v"),
    ],
)
@pytest.mark.parametrize("dialect", ["sqlite", "postgresql"])
def test_on_conflict_shapes(dialect: str, kwargs: dict[str, Any], marker: str) -> None:
    stmt = dbsync.upsert(dialect, kv, {"k": "a", "v": "1"}, ("k",), **kwargs)
    assert marker in _compile(dialect, stmt)


@pytest.mark.parametrize("dialect", ["sqlite", "postgresql"])
def test_counter_adds_on_conflict(dialect: str) -> None:
    stmt = dbsync.upsert(dialect, daily, {"day": "d", "k": "x", "v": 1}, ("day", "k"), add="v")
    assert "ON CONFLICT (day, k) DO UPDATE SET v = (daily.v + " in _compile(dialect, stmt)


@pytest.mark.parametrize("dialect", ["mysql", "mariadb"])
def test_mysql_shapes(dialect: str) -> None:
    ignored = dbsync.upsert(dialect, kv, {"k": "a", "v": "1"}, ("k",), ignore=True)
    assert "INSERT IGNORE" in _compile("mysql", ignored)
    replaced = dbsync.upsert(dialect, kv, {"k": "a", "v": "1"}, ("k",), replace=True)
    assert "ON DUPLICATE KEY UPDATE v = VALUES(v)" in _compile("mysql", replaced)
    added = dbsync.upsert(dialect, daily, {"day": "d", "k": "x", "v": 1}, ("day", "k"), add="v")
    assert "ON DUPLICATE KEY UPDATE v = (daily.v + " in _compile("mysql", added)


def test_unknown_dialect_is_refused() -> None:
    with pytest.raises(RuntimeError, match="unsupported database dialect"):
        dbsync.upsert("oracle", kv, {"k": "a", "v": "1"}, ("k",), ignore=True)
