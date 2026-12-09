"""Integration tests against a real PostgreSQL.

Skipped unless TEST_DATABASE_URL is set (CI provides one via a service container).
"""

import os

import pytest

from tests.conftest import requires_db, run_alembic

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = [pytest.mark.integration, requires_db]


@pytest.fixture
def real_db(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    from app.core.config import get_settings
    from app.core.db import get_engine, get_sessionmaker

    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL or "")
    for cached in (get_settings, get_engine, get_sessionmaker):
        cached.cache_clear()
    yield
    for cached in (get_settings, get_engine, get_sessionmaker):
        cached.cache_clear()


def _alembic(*args: str) -> None:
    run_alembic(*args)


async def test_migrations_upgrade_and_downgrade_cleanly(real_db) -> None:  # type: ignore[no-untyped-def]
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")


async def test_database_check_passes_after_migration(real_db) -> None:  # type: ignore[no-untyped-def]
    from app.api.health import check_database
    from app.core.db import get_engine

    _alembic("upgrade", "head")
    try:
        assert await check_database() is None
    finally:
        await get_engine().dispose()


async def test_database_check_reports_pending_migrations(real_db) -> None:  # type: ignore[no-untyped-def]
    from app.api.health import check_database
    from app.core.db import get_engine

    _alembic("downgrade", "base")
    try:
        assert await check_database() is not None
    finally:
        await get_engine().dispose()
        _alembic("upgrade", "head")
