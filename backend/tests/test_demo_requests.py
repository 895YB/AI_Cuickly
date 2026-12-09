import asyncpg
import httpx
import pytest

from tests.conftest import app_conn, owner_conn, requires_db

pytestmark = requires_db

VALID = {
    "name": "Pat Lee",
    "email": "Pat@Company.example.com",
    "company": "Company",
    "role": "VP Engineering",
    "monthly_ai_spend": "10k_50k",
}


@pytest.fixture
async def clean() -> None:
    conn = await owner_conn()
    try:
        await conn.execute("TRUNCATE demo_requests")
    finally:
        await conn.close()


async def _rows() -> list[asyncpg.Record]:
    conn = await owner_conn()
    try:
        return await conn.fetch("SELECT email, monthly_ai_spend FROM demo_requests")
    finally:
        await conn.close()


async def test_stores_a_valid_request(client: httpx.AsyncClient, db: None, clean: None) -> None:
    response = await client.post("/api/v1/demo-requests", json=VALID)
    assert response.status_code == 202
    rows = await _rows()
    assert [(r["email"], r["monthly_ai_spend"]) for r in rows] == [
        ("pat@company.example.com", "10k_50k")
    ]


@pytest.mark.parametrize(
    "patch", [{"email": "not-an-email"}, {"monthly_ai_spend": "a lot"}, {"name": ""}]
)
async def test_rejects_invalid_input(
    client: httpx.AsyncClient, db: None, clean: None, patch: dict[str, str]
) -> None:
    response = await client.post("/api/v1/demo-requests", json={**VALID, **patch})
    assert response.status_code == 422
    assert await _rows() == []


async def test_honeypot_is_accepted_but_not_stored(
    client: httpx.AsyncClient, db: None, clean: None
) -> None:
    response = await client.post("/api/v1/demo-requests", json={**VALID, "website": "spam.example"})
    assert response.status_code == 202
    assert await _rows() == []


async def test_rate_limited(client: httpx.AsyncClient, db: None, clean: None) -> None:
    codes = [(await client.post("/api/v1/demo-requests", json=VALID)).status_code for _ in range(6)]
    assert codes == [202] * 5 + [429]


async def test_cross_site_posts_are_blocked(app, db: None, clean: None) -> None:  # type: ignore[no-untyped-def]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Origin": "https://evil.example.com"},
    ) as c:
        assert (await c.post("/api/v1/demo-requests", json=VALID)).status_code == 403


async def test_api_role_cannot_read_requests(migrated: None) -> None:
    conn = await app_conn()
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.fetch("SELECT * FROM demo_requests")
    finally:
        await conn.close()
