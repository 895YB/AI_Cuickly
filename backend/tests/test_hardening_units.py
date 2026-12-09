"""Phase 12: the error, retry and delivery paths that ordinary flows rarely reach."""

import smtplib
import uuid
from typing import Any, ClassVar

import httpx
import pytest
from pydantic import SecretStr
from redis.asyncio import Redis

from app.core import email
from app.core.config import get_settings
from app.integrations import tasks
from app.integrations.connectors import TRANSPORTS, http
from app.integrations.connectors.base import (
    AuthFailed,
    BadRequest,
    ConnectorError,
    InvalidResponse,
    MissingPermission,
    ProviderUnavailable,
    RateLimited,
)
from tests.conftest import LoginFn, create_org, requires_db
from tests.fakes_more import CURSOR_KEY, FakeCursor

SECRET = "super-secret-credential-value"  # noqa: S105 - invented test value


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(http, "_sleep", fake_sleep)
    return waits


def _client(*responses: Any) -> tuple[http.Http, list[int]]:
    queue = list(responses)
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item

    return http.Http(
        "Acme", secrets=[SECRET, "", "second-secret-value"], transport=httpx.MockTransport(handler)
    ), calls


# ---------------------------------------------------------------- shared HTTP helper


async def test_transport_errors_are_retried_then_reported(no_sleep: list[float]) -> None:
    client, calls = _client(httpx.ConnectError("down"))
    with pytest.raises(ProviderUnavailable):
        await client.send("GET", "https://acme.example/x")
    assert len(calls) == http.MAX_ATTEMPTS and no_sleep == [1, 2, 4, 8]


async def test_server_errors_recover_when_the_provider_does() -> None:
    client, calls = _client(
        httpx.Response(503), httpx.Response(502), httpx.Response(200, json={"ok": 1})
    )
    assert await client.json("GET", "https://acme.example/x", "x") == {"ok": 1}
    assert len(calls) == 3


async def test_rate_limits_honour_the_provider_and_are_capped(no_sleep: list[float]) -> None:
    client, _ = _client(
        httpx.Response(429, headers={"x-ms-ratelimit-microsoft.consumption-retry-after": "7"})
    )
    with pytest.raises(RateLimited):
        await client.send("GET", "https://acme.example/x")
    assert no_sleep == [7.0] * 4
    huge, _ = _client(httpx.Response(429, headers={"retry-after": "86400"}))
    no_sleep.clear()
    with pytest.raises(RateLimited):
        await huge.send("GET", "https://acme.example/x")
    assert max(no_sleep) == http.MAX_RETRY_WAIT_S


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, AuthFailed),
        (403, MissingPermission),
        (404, ConnectorError),
        (400, BadRequest),
        (418, ConnectorError),
    ],
)
async def test_errors_map_to_actionable_types_without_secrets(status: int, error: type) -> None:
    body = {"error": {"message": f"key {SECRET} and second-secret-value are wrong"}}
    client, _ = _client(httpx.Response(status, json=body))
    with pytest.raises(error) as err:
        await client.json("GET", "https://acme.example/x", "the thing")
    assert SECRET not in err.value.message and "second-secret-value" not in err.value.message


async def test_unreadable_bodies_are_invalid_responses() -> None:
    client, _ = _client(httpx.Response(200, text="<html>not json</html>"))
    with pytest.raises(InvalidResponse):
        await client.json("GET", "https://acme.example/x", "x")
    empty, _ = _client(httpx.Response(204))
    assert await empty.json("GET", "https://acme.example/x", "x") is None
    with pytest.raises(InvalidResponse):
        http.need(None, dict, "data")


# ---------------------------------------------------------------- alert email


class FakeSMTP:
    sent: ClassVar[list[Any]] = []
    fail = False

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.events = [("connect", host, port)]

    def __enter__(self) -> "FakeSMTP":
        if FakeSMTP.fail:
            raise smtplib.SMTPConnectError(421, "busy")
        return self

    def __exit__(self, *a: Any) -> None:
        FakeSMTP.sent.append(self.events)

    def starttls(self) -> None:
        self.events.append(("starttls",))

    def login(self, user: str, password: str) -> None:
        self.events.append(("login", user, password))

    def send_message(self, message: Any) -> None:
        self.events.append(("send", message["To"], message["Bcc"], message["Subject"]))


async def test_alert_email_hides_recipients_from_each_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(email.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example")
    monkeypatch.setattr(settings, "smtp_starttls", True)
    monkeypatch.setattr(settings, "smtp_user", "cairn")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("pw"))
    FakeSMTP.sent.clear()
    FakeSMTP.fail = False
    assert await email.send_email(["a@x.example", "b@x.example"], "Budget", "Over") == "sent"
    events = FakeSMTP.sent[0]
    assert ("starttls",) in events and ("login", "cairn", "pw") in events
    send = next(e for e in events if e[0] == "send")
    assert send[1] == settings.smtp_from and send[2] == "a@x.example, b@x.example"
    assert await email.send_email([], "Budget", "Over") == "no_recipients"
    FakeSMTP.fail = True
    assert await email.send_email(["a@x.example"], "Budget", "Over") == "failed"
    monkeypatch.setattr(settings, "smtp_host", "")
    assert await email.send_email(["a@x.example"], "Budget", "Over") == "not_configured"


# ---------------------------------------------------------------- background syncs


@requires_db
async def test_due_syncs_cross_orgs_by_id_only_and_never_overlap(
    login: LoginFn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(TRANSPORTS, "cursor", FakeCursor().transport())
    monkeypatch.setattr(tasks, "enqueue_sync", lambda *a: None)
    ids = []
    for name in ("one", "two"):
        owner = await login(f"owner@{name}-due.example")
        org = await create_org(owner, f"Due {name}")
        made = await owner.post(
            "/api/v1/integrations",
            json={
                "provider": "cursor",
                "name": "Cursor",
                "api_key": CURSOR_KEY,
                "backfill_days": 3,
            },
        )
        assert made.status_code == 201, made.text
        ids.append((org, made.json()["id"]))
    due = await tasks._due()  # runs as the app role, with no organization context
    assert set(ids) <= set(due)

    org, integration = ids[0]
    redis = Redis.from_url(get_settings().redis_url)
    try:
        await redis.set(f"cairn:sync-lock:{integration}", "1", ex=60)
        assert await tasks._sync(org, integration, "manual") == "skipped: already running"
    finally:
        await redis.delete(f"cairn:sync-lock:{integration}")
        await redis.aclose()
    assert await tasks._sync(org, integration, "manual") == "succeeded"
    assert await tasks._sync(org, str(uuid.uuid4()), "manual") == "skipped: not active"
