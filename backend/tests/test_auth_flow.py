import httpx
import pytest
from pydantic import SecretStr

from app.auth.router import get_workos_client
from app.auth.workos import WorkOSClient
from app.core.config import Settings, get_settings
from tests.conftest import ORIGIN, LoginFn, requires_db

pytestmark = [pytest.mark.integration, requires_db]


async def test_me_requires_a_session(client: httpx.AsyncClient, db: None) -> None:
    response = await client.get("/api/v1/me")
    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["title"] == "Not authenticated"


async def test_dev_login_creates_user_and_secure_cookie(
    client: httpx.AsyncClient, db: None
) -> None:
    response = await client.post(
        "/api/v1/auth/dev-login", json={"email": "Ada@Example.com", "name": "Ada"}
    )
    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    assert "cairn_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    me = (await client.get("/api/v1/me")).json()
    assert me["email"] == "Ada@example.com" and me["name"] == "Ada" and me["memberships"] == []


async def test_same_email_any_case_is_the_same_user(login: LoginFn) -> None:
    first = await login("grace@example.com")
    second = await login("GRACE@example.com")
    assert (await first.get("/api/v1/me")).json()["id"] == (await second.get("/api/v1/me")).json()[
        "id"
    ]


async def test_logout_revokes_the_session_server_side(login: LoginFn) -> None:
    c = await login("ada@example.com")
    stolen = c.cookies.get("cairn_session")
    assert (await c.post("/api/v1/auth/logout")).status_code == 204
    c.cookies.set("cairn_session", stolen or "")
    replay = await c.get("/api/v1/me")
    assert replay.status_code == 401


async def test_garbage_session_cookie_is_rejected(client: httpx.AsyncClient, db: None) -> None:
    client.cookies.set("cairn_session", "forged")
    response = await client.get("/api/v1/me")
    assert response.status_code == 401


@pytest.mark.parametrize(
    "headers", [{}, {"Origin": "https://evil.example"}, {"Referer": "https://evil.example/x"}]
)
async def test_cross_site_writes_are_blocked(app, db: None, headers: dict[str, str]) -> None:  # type: ignore[no-untyped-def]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        response = await c.post(
            "/api/v1/auth/dev-login", json={"email": "a@example.com"}, headers=headers
        )
    assert response.status_code == 403
    assert response.json()["detail"] == "Cross-site request blocked."


async def test_dev_login_rate_limited(client: httpx.AsyncClient, db: None) -> None:
    statuses = [
        (
            await client.post("/api/v1/auth/dev-login", json={"email": f"u{i}@example.com"})
        ).status_code
        for i in range(61)
    ]
    assert statuses[:60] == [204] * 60 and statuses[60] == 429


# ---------- WorkOS flow (HTTP to WorkOS is mocked) ----------


def workos_settings() -> Settings:
    return Settings(
        _env_file=None,
        auth_provider="workos",
        workos_client_id="client_123",
        workos_api_key=SecretStr("sk_test"),
        session_secret=SecretStr("w" * 48),
        frontend_url="http://localhost:5173",
    )


def fake_workos(email_verified: bool = True) -> WorkOSClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "user": {
                    "id": "user_01W",
                    "email": "lin@example.com",
                    "first_name": "Lin",
                    "last_name": "Wu",
                    "email_verified": email_verified,
                }
            },
        )

    return WorkOSClient(
        "client_123", "sk_test", http=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


@pytest.fixture
def workos_app(app, db: None):  # type: ignore[no-untyped-def]
    settings = workos_settings()
    app.dependency_overrides[get_settings] = lambda: settings
    return app


async def _start_login(c: httpx.AsyncClient, return_to: str = "/app/settings") -> str:
    response = await c.get("/api/v1/auth/login", params={"return_to": return_to})
    assert response.status_code == 302
    assert response.headers["location"].startswith(
        "https://api.workos.com/user_management/authorize?"
    )
    return str(httpx.URL(response.headers["location"]).params["state"])


async def test_workos_login_opens_the_requested_screen(workos_app) -> None:  # type: ignore[no-untyped-def]
    workos_app.dependency_overrides[get_workos_client] = lambda: fake_workos()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=workos_app), base_url="http://test", headers=ORIGIN
    ) as c:
        signup = await c.get("/api/v1/auth/login", params={"screen": "sign-up"})
        assert httpx.URL(signup.headers["location"]).params["screen_hint"] == "sign-up"
        signin = await c.get("/api/v1/auth/login")
        assert httpx.URL(signin.headers["location"]).params["screen_hint"] == "sign-in"
        bad = await c.get("/api/v1/auth/login", params={"screen": "https://evil.example"})
        assert bad.status_code == 422


async def test_workos_login_and_callback(workos_app) -> None:  # type: ignore[no-untyped-def]
    workos_app.dependency_overrides[get_workos_client] = lambda: fake_workos()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=workos_app), base_url="http://test", headers=ORIGIN
    ) as c:
        state = await _start_login(c)
        callback = await c.get("/api/v1/auth/callback", params={"code": "c1", "state": state})
        assert callback.status_code == 302
        assert callback.headers["location"] == "http://localhost:5173/app/settings"
        me = (await c.get("/api/v1/me")).json()
        assert (me["email"], me["name"]) == ("lin@example.com", "Lin Wu")
        # dev login is disabled when WorkOS is the provider
        assert (
            await c.post("/api/v1/auth/dev-login", json={"email": "x@example.com"})
        ).status_code == 404


async def test_callback_rejects_wrong_state(workos_app) -> None:  # type: ignore[no-untyped-def]
    workos_app.dependency_overrides[get_workos_client] = lambda: fake_workos()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=workos_app), base_url="http://test"
    ) as c:
        await _start_login(c)
        response = await c.get("/api/v1/auth/callback", params={"code": "c1", "state": "attacker"})
        assert response.status_code == 400
        assert (await c.get("/api/v1/me")).status_code == 401


async def test_callback_requires_verified_email(workos_app) -> None:  # type: ignore[no-untyped-def]
    workos_app.dependency_overrides[get_workos_client] = lambda: fake_workos(email_verified=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=workos_app), base_url="http://test"
    ) as c:
        state = await _start_login(c)
        response = await c.get("/api/v1/auth/callback", params={"code": "c1", "state": state})
        assert response.status_code == 403


@pytest.mark.parametrize("target", ["//evil.example/x", "https://evil.example", "/\\evil.example"])
async def test_open_redirects_are_neutralised(workos_app, target: str) -> None:  # type: ignore[no-untyped-def]
    workos_app.dependency_overrides[get_workos_client] = lambda: fake_workos()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=workos_app), base_url="http://test"
    ) as c:
        state = await _start_login(c, return_to=target)
        callback = await c.get("/api/v1/auth/callback", params={"code": "c1", "state": state})
        assert callback.headers["location"] == "http://localhost:5173/app"
