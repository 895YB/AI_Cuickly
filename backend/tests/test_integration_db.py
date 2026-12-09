"""Integration tests against a real PostgreSQL.

Skipped unless TEST_DATABASE_URL is set (CI provides one via a service container).
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set"),
]

BACKEND_DIR = Path(__file__).resolve().parents[1]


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
    env = {**os.environ, "DATABASE_URL": TEST_DATABASE_URL or ""}
    subprocess.run(  # noqa: S603 - fixed argv, no shell
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND_DIR, env=env, check=True
    )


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
