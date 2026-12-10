"""WorkOS AuthKit (User Management) client: hosted sign-in, then a code exchange.

Flow: our /auth/login redirects to WorkOS's hosted login (sign-in or sign-up screen). The
hosted page does the email checks: it always verifies a new account's email with a code before
returning, and with Magic Auth enabled in the WorkOS dashboard (Authentication) it signs people
in with a six-digit code emailed to them, valid for 10 minutes. WorkOS redirects back to
/auth/callback with a one-time code, which we exchange server-side (with our API key) for the
user's verified profile. We then issue our own session; WorkOS tokens are not stored.

Status: implemented against WorkOS's documented User Management API, verified with mocked
HTTP only. It must be tested against a real WorkOS environment before being called working.
"""

from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlencode

import httpx

AUTHORIZE_URL = "https://api.workos.com/user_management/authorize"
AUTHENTICATE_URL = "https://api.workos.com/user_management/authenticate"

Screen = Literal["sign-in", "sign-up"]


class WorkOSError(Exception):
    """The code exchange failed. The message is safe to log (never contains secrets)."""


@dataclass(frozen=True)
class WorkOSUser:
    id: str
    email: str
    first_name: str | None
    last_name: str | None
    email_verified: bool

    @property
    def full_name(self) -> str | None:
        name = " ".join(part for part in (self.first_name, self.last_name) if part)
        return name or None


class WorkOSClient:
    def __init__(self, client_id: str, api_key: str, http: httpx.AsyncClient | None = None) -> None:
        self._client_id = client_id
        self._api_key = api_key
        self._http = http

    def authorization_url(
        self, *, redirect_uri: str, state: str, screen: Screen = "sign-in"
    ) -> str:
        query = urlencode(
            {
                "client_id": self._client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "provider": "authkit",
                # Which AuthKit screen opens first; both offer the other one.
                "screen_hint": screen,
                "state": state,
            }
        )
        return f"{AUTHORIZE_URL}?{query}"

    async def authenticate_with_code(self, code: str) -> WorkOSUser:
        payload = {
            "client_id": self._client_id,
            "client_secret": self._api_key,
            "grant_type": "authorization_code",
            "code": code,
        }
        http = self._http or httpx.AsyncClient(timeout=10)
        try:
            response = await http.post(AUTHENTICATE_URL, json=payload)
        except httpx.HTTPError as exc:
            raise WorkOSError(f"network error: {type(exc).__name__}") from exc
        finally:
            if self._http is None:
                await http.aclose()
        if response.status_code != 200:
            raise WorkOSError(f"code exchange rejected with status {response.status_code}")
        try:
            user = response.json()["user"]
            return WorkOSUser(
                id=str(user["id"]),
                email=str(user["email"]),
                first_name=user.get("first_name"),
                last_name=user.get("last_name"),
                email_verified=bool(user.get("email_verified", False)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise WorkOSError("unexpected response shape") from exc
