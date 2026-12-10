"""The managed-database login tool creates a login that is subject to row-level security,
re-keys it on a second run, and refuses unsafe role names."""

import uuid

import asyncpg
import pytest

from app.ops.create_app_role import RoleError, api_url, create_app_role, main
from tests.conftest import TEST_MIGRATION_DATABASE_URL, owner_conn, plain_url, requires_db


def test_the_api_url_keeps_host_port_database_and_options() -> None:
    url = api_url("postgresql://owner:pw@db.internal:6543/cairn?sslmode=require", "cairn_api", "s3")
    assert url == "postgresql://cairn_api:s3@db.internal:6543/cairn?sslmode=require"
    assert (
        api_url("postgresql+asyncpg://o:p@[::1]/c", "a", "b") == "postgresql+asyncpg://a:b@[::1]/c"
    )


async def test_unsafe_role_names_are_refused() -> None:
    with pytest.raises(RoleError, match="invalid role name"):
        await create_app_role("postgresql://o:p@db/c", "x; DROP TABLE users")


def test_it_needs_the_owner_url(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("MIGRATION_DATABASE_URL", "")
    get_settings.cache_clear()
    try:
        assert main([]) == 2
    finally:
        get_settings.cache_clear()


@pytest.mark.integration
@requires_db
async def test_the_login_is_subject_to_row_level_security_and_can_be_rekeyed(
    migrated: None,
) -> None:
    login = f"cairn_api_t{uuid.uuid4().hex[:8]}"
    first = await create_app_role(TEST_MIGRATION_DATABASE_URL or "", login)
    try:
        conn = await asyncpg.connect(plain_url(first))
        try:
            row = await conn.fetchrow(
                "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb,"
                " pg_has_role(current_user, 'cairn_app', 'member') AS member"
                " FROM pg_roles WHERE rolname = current_user"
            )
            assert dict(row) == {
                "rolsuper": False,
                "rolbypassrls": False,
                "rolcreaterole": False,
                "rolcreatedb": False,
                "member": True,
            }
            # Granted through cairn_app, and filtered by RLS: no organization context, no rows.
            assert await conn.fetchval("SELECT count(*) FROM organizations") == 0
        finally:
            await conn.close()

        second = await create_app_role(TEST_MIGRATION_DATABASE_URL or "", login)
        assert second != first
        with pytest.raises(asyncpg.InvalidPasswordError):
            await asyncpg.connect(plain_url(first))
        conn = await asyncpg.connect(plain_url(second))
        await conn.close()
    finally:
        owner = await owner_conn()
        try:
            await owner.execute(f"DROP ROLE IF EXISTS {login}")
        finally:
            await owner.close()


@pytest.mark.integration
@requires_db
def test_main_prints_the_url_once(
    migrated: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio

    from app.core.config import get_settings

    login = f"cairn_api_t{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("MIGRATION_DATABASE_URL", TEST_MIGRATION_DATABASE_URL or "")
    get_settings.cache_clear()
    try:
        assert main(["--login", login]) == 0
    finally:
        get_settings.cache_clear()

        async def drop() -> None:
            owner = await owner_conn()
            try:
                await owner.execute(f"DROP ROLE IF EXISTS {login}")
            finally:
                await owner.close()

        asyncio.run(drop())
    out = capsys.readouterr().out
    assert out.count(f"postgresql+asyncpg://{login}:") == 1
