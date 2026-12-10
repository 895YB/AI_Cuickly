"""Phase 13: tenant isolation and integrity under concurrent requests.

The API reuses pooled connections across organizations, and row-level security depends on a
transaction-local setting applied at the start of every transaction. These tests squeeze the
pool to two connections so that requests from different organizations constantly take over
each other's connections, then check that no response ever contains the other's rows.
"""

import asyncio

import httpx
import pytest

from tests.conftest import LoginFn, create_org, requires_db

pytestmark = [pytest.mark.integration, requires_db]


@pytest.fixture
async def tiny_pool(db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings
    from app.core.db import get_engine, get_sessionmaker

    await get_engine().dispose()
    monkeypatch.setenv("DB_POOL_SIZE", "2")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "0")
    for cached in (get_settings, get_engine, get_sessionmaker):
        cached.cache_clear()


async def test_concurrent_requests_never_see_another_orgs_rows(
    tiny_pool: None, login: LoginFn
) -> None:
    alice = await login("alice@a.example")
    await create_org(alice, "Org A")
    bob = await login("bob@b.example")
    await create_org(bob, "Org B")
    for client, prefix in ((alice, "A"), (bob, "B")):
        for i in range(3):
            created = await client.post("/api/v1/departments", json={"name": f"{prefix}-dept-{i}"})
            assert created.status_code == 201, created.text

    async def names(client: httpx.AsyncClient) -> set[str]:
        response = await client.get("/api/v1/departments")
        assert response.status_code == 200, response.text
        return {d["name"] for d in response.json()}

    # 60 interleaved reads over two pooled connections.
    clients = [alice, bob] * 30
    results = await asyncio.gather(*(names(c) for c in clients))
    for client, seen in zip(clients, results, strict=True):
        own = "A" if client is alice else "B"
        assert seen == {f"{own}-dept-{i}" for i in range(3)}, seen


async def test_double_submitted_create_makes_one_record(login: LoginFn) -> None:
    owner = await login("owner@a.example")
    await create_org(owner, "Org A")
    body = {
        "name": "Team chat",
        "vendor": "Example vendor",
        "unit_price": "30.00",
        "quantity": 10,
        "start_date": "2026-11-01",
    }
    responses = await asyncio.gather(
        *(owner.post("/api/v1/subscriptions", json=body) for _ in range(5))
    )
    codes = sorted(r.status_code for r in responses)
    # One wins; the rest are told it already exists (never a 500).
    assert codes == [201, 409, 409, 409, 409], [r.text for r in responses]
    listed = (await owner.get("/api/v1/subscriptions")).json()
    assert [s["name"] for s in listed] == ["Team chat"]
