"""Test setup: every test uses a throwaway database (0008.45). Never the owner's aibot.db.

Schema: created once per session; before each test every table is emptied in reverse foreign-key
order (decision 0008.97, variant B: the store is a synchronous facade, so no per-test transaction).
"""

import os
import tempfile
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from hypothesis import HealthCheck, settings
from sqlalchemy import Table

os.environ.setdefault("AIBOT_DB", os.path.join(tempfile.mkdtemp(prefix="aibot-tests-"), "aibot.db"))


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Iterator[None]:
    """One schema per session; a shared DATABASE_URL (db-matrix) starts from a dropped schema."""
    from aibot.infrastructure import dbsync
    from aibot.infrastructure.schema import metadata

    if os.environ.get("DATABASE_URL"):
        dbsync.drop_all(metadata)
    dbsync.create_all(metadata)
    yield
    dbsync.reset_engines()


@pytest.fixture(autouse=True)
def _fresh_database(_schema: None) -> Iterator[None]:
    """Every table empty at the start of each test (reverse FK order)."""
    from aibot.infrastructure import dbsync
    from aibot.infrastructure.archive_store import SqlArchiveStore
    from aibot.infrastructure.persona_store import SqlPersonaStore
    from aibot.infrastructure.schema import metadata
    from aibot.modules.archive.application import archive
    from aibot.modules.persona.application import persona

    archive.use_store(SqlArchiveStore())
    persona.use_store(SqlPersonaStore())
    dbsync.transaction([_delete(table) for table in reversed(metadata.sorted_tables)])
    yield
    dbsync.reset_engines()


def _delete(table: Table) -> Callable[[str], Any]:
    def build(_dialect: str) -> Any:
        return table.delete()

    return build


settings.register_profile(
    "ci",
    max_examples=50,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))
