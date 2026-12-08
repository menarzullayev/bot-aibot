"""Test setup: every test uses a throwaway database (0008.45). Never the owner's aibot.db."""

import os
import tempfile

import pytest

os.environ.setdefault("AIBOT_DB", os.path.join(tempfile.mkdtemp(prefix="aibot-tests-"), "aibot.db"))


@pytest.fixture(autouse=True)
def _fresh_database():
    """DATABASE_URL (db-matrix) may point at a shared, non-empty database: start each test empty."""
    from aibot.infrastructure import dbsync
    from aibot.infrastructure.schema import metadata

    if os.environ.get("DATABASE_URL"):
        dbsync.drop_all(metadata)
    dbsync.create_all(metadata)
    yield
    dbsync.reset_engines()
