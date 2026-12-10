import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.auth.workos import AUTHENTICATE_URL, WorkOSClient, WorkOSError


def test_authorization_url() -> None:
    url = WorkOSClient("client_123", "sk_test").authorization_url(
        redirect_uri="http://localhost:5173/api/v1/auth/callback", state="abc"
    )
    parsed = urlparse(url)
    assert parsed.netloc == "api.workos.com"
    query = parse_qs(parsed.query)
    assert query == {
        "client_id": ["client_123"],
        "redirect_uri": ["http://localhost:5173/api/v1/auth/callback"],
        "response_type": ["code"],
        "provider": ["authkit"],
        "screen_hint": ["sign-in"],
        "state": ["abc"],
    }
    assert "sk_test" not in url


def test_authorization_url_sign_up_screen() -> None:
    url = WorkOSClient("client_123", "sk_test").authorization_url(
        redirect_uri="http://localhost:5173/api/v1/auth/callback", state="abc", screen="sign-up"
    )
    assert parse_qs(urlparse(url).query)["screen_hint"] == ["sign-up"]


def _client(handler) -> WorkOSClient:  # type: ignore[no-untyped-def]
    return WorkOSClient(
        "client_123", "sk_test", http=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


async def test_code_exchange_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == AUTHENTICATE_URL
        body = json.loads(request.content)
        assert body == {
            "client_id": "client_123",
            "client_secret": "sk_test",
            "grant_type": "authorization_code",
            "code": "code_1",
        }
        return httpx.Response(
            200,
            json={
                "user": {
                    "id": "user_01",
                    "email": "ada@example.com",
                    "first_name": "Ada",
                    "last_name": "Lovelace",
                    "email_verified": True,
                },
                "access_token": "x",
            },
        )

    user = await _client(handler).authenticate_with_code("code_1")
    assert (user.id, user.email, user.full_name, user.email_verified) == (
        "user_01",
        "ada@example.com",
        "Ada Lovelace",
        True,
    )


@pytest.mark.parametrize(
    "response",
    [httpx.Response(400, json={"error": "invalid_grant"}), httpx.Response(200, json={"nope": 1})],
)
async def test_code_exchange_failures(response: httpx.Response) -> None:
    with pytest.raises(WorkOSError) as exc:
        await _client(lambda request: response).authenticate_with_code("bad")
    assert "sk_test" not in str(exc.value)


async def test_network_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(WorkOSError, match="network error"):
        await _client(handler).authenticate_with_code("c")
