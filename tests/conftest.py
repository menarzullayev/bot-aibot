"""Test setup: every test uses a throwaway database (0008.45). Never the owner's aibot.db."""

import os
import tempfile

import pytest
from hypothesis import HealthCheck, settings

os.environ.setdefault("AIBOT_DB", os.path.join(tempfile.mkdtemp(prefix="aibot-tests-"), "aibot.db"))


@pytest.fixture(autouse=True)
def _fresh_database():
    """DATABASE_URL (db-matrix) may point at a shared, non-empty database: start each test empty."""
    from aibot.infrastructure import dbsync
    from aibot.infrastructure.archive_store import SqlArchiveStore
    from aibot.infrastructure.persona_store import SqlPersonaStore
    from aibot.infrastructure.schema import metadata
    from aibot.modules.archive.application import archive
    from aibot.modules.persona.application import persona

    archive.use_store(SqlArchiveStore())
    persona.use_store(SqlPersonaStore())
    if os.environ.get("DATABASE_URL"):
        dbsync.drop_all(metadata)
    dbsync.create_all(metadata)
    yield
    dbsync.reset_engines()


settings.register_profile(
    "ci",
    max_examples=50,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))
