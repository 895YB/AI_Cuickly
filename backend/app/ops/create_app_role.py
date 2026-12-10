"""Create (or re-key) the API's least-privilege database login on a managed Postgres.

docker-compose.prod.yml creates this login in infra/postgres/01-init.sh. On a managed
database (the Render demo, docs/operations/demo-deployment.md) there is no init script, so the
owner runs this once, from a shell that can reach the database privately:

    python -m app.ops.create_app_role            # login "cairn_api"

It connects as the schema owner (MIGRATION_DATABASE_URL), makes sure the NOLOGIN group
`cairn_app` exists (migrations grant table privileges to it), creates the login as a member of
that group with NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS, so row-level security applies
to every query the API makes, and gives it a new random password. Run again, it only replaces
the password. It prints the DATABASE_URL for the API once: put it straight into the hosting
provider's secret settings, never into chat, tickets or the repository.
"""

import argparse
import asyncio
import re
import secrets
import sys
from urllib.parse import urlsplit, urlunsplit

import asyncpg  # type: ignore[import-untyped]  # no stubs; the app itself uses it via SQLAlchemy

from app.core.config import get_settings

ROLE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class RoleError(RuntimeError):
    pass


def _plain(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def api_url(owner_url: str, login: str, password: str) -> str:
    """The owner's URL with the login's credentials (same host, port, database, options)."""
    parts = urlsplit(owner_url)
    host = parts.hostname or ""
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    netloc = f"{login}:{password}@{host}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


async def create_app_role(owner_url: str, login: str = "cairn_api") -> str:
    """Create or re-key `login`; return the API's DATABASE_URL."""
    if not ROLE_NAME.match(login):
        raise RoleError(f"invalid role name: {login!r}")
    password = secrets.token_urlsafe(32)  # [A-Za-z0-9_-] only: safe inside the quotes below
    conn = await asyncpg.connect(_plain(owner_url))
    try:
        can = await conn.fetchrow(
            "SELECT rolcreaterole OR rolsuper AS ok FROM pg_roles WHERE rolname = current_user"
        )
        if not (can and can["ok"]):
            raise RoleError(
                "the owner role cannot create roles (no CREATEROLE): ask the database provider"
                " to enable it, or use a database that allows it"
            )
        async with conn.transaction():
            if not await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = 'cairn_app'"):
                await conn.execute("CREATE ROLE cairn_app NOLOGIN")
            exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", login)
            verb = "ALTER" if exists else "CREATE"
            await conn.execute(
                f"{verb} ROLE {login} LOGIN PASSWORD '{password}'"
                " NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
            )
            await conn.execute(f"GRANT cairn_app TO {login}")
    finally:
        await conn.close()
    return api_url(owner_url, login, password)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--login", default="cairn_api", help="login role name")
    args = parser.parse_args(argv)
    owner_url = get_settings().migration_database_url
    if not owner_url:
        print("MIGRATION_DATABASE_URL is not set (the schema owner's URL).", file=sys.stderr)
        return 2
    try:
        url = asyncio.run(create_app_role(owner_url, args.login))
    except RoleError as exc:
        print(f"Not done: {exc}", file=sys.stderr)
        return 1
    print(
        f"Login {args.login} is ready (member of cairn_app, row-level security applies).\n"
        "Set this as DATABASE_URL on the API, worker and beat, then clear this screen:\n\n"
        f"{url}\n"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
