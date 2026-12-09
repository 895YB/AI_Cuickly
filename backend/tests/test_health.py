import asyncio

import httpx

from app.api.health import alembic_head, get_readiness_checks


async def test_healthz_is_ok_without_dependencies(client: httpx.AsyncClient) -> None:
    response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_request_id_is_generated_and_echoed(client: httpx.AsyncClient) -> None:
    generated = await client.get("/healthz")
    assert len(generated.headers["X-Request-ID"]) == 32

    echoed = await client.get("/healthz", headers={"X-Request-ID": "abc12345-trace"})
    assert echoed.headers["X-Request-ID"] == "abc12345-trace"


async def test_readyz_ready_when_all_checks_pass(app, client: httpx.AsyncClient) -> None:  # type: ignore[no-untyped-def]
    async def ok() -> None:
        return None

    app.dependency_overrides[get_readiness_checks] = lambda: {"database": ok, "redis": ok}
    response = await client.get("/readyz")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert set(body["checks"]) == {"database", "redis"}
    assert all(c["status"] == "ok" for c in body["checks"].values())


async def test_readyz_503_with_detail_when_a_check_fails(app, client: httpx.AsyncClient) -> None:  # type: ignore[no-untyped-def]
    async def ok() -> None:
        return None

    async def down() -> None:
        raise ConnectionRefusedError("postgresql://user:secret@db/x")  # must not leak

    app.dependency_overrides[get_readiness_checks] = lambda: {"database": down, "redis": ok}
    response = await client.get("/readyz")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"] == {
        "status": "fail",
        "latency_ms": body["checks"]["database"]["latency_ms"],
        "detail": "error: ConnectionRefusedError",
    }
    assert "secret" not in response.text


async def test_readyz_times_out_slow_checks(app, client: httpx.AsyncClient) -> None:  # type: ignore[no-untyped-def]
    async def slow() -> None:
        await asyncio.sleep(10)

    from app.core.config import Settings, get_settings

    app.dependency_overrides[get_settings] = lambda: Settings(readiness_timeout_s=0.05)
    app.dependency_overrides[get_readiness_checks] = lambda: {"redis": slow}
    response = await client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["checks"]["redis"]["detail"].startswith("timed out")


async def test_meta_reports_usd(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/meta")
    assert response.status_code == 200
    assert response.json()["currency"] == "USD"
    assert response.json()["environment"] == "test"


def test_alembic_head_is_resolvable() -> None:
    assert alembic_head() == "0008"


async def test_openapi_is_served(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    assert "/readyz" in response.json()["paths"]
