"""Phase 11 connectors: Cursor, Azure OpenAI, AWS Bedrock, Google Vertex AI, Google Workspace.

Unit tests drive each connector against a fake shaped like the provider's documented API;
database tests connect through the API and sync end to end.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.integrations import tasks
from app.integrations.connectors import TRANSPORTS, http
from app.integrations.connectors.aws_bedrock import AwsBedrockConnector, external_id
from app.integrations.connectors.aws_bedrock import normalize as aws_normalize
from app.integrations.connectors.azure_openai import AzureOpenAIConnector
from app.integrations.connectors.azure_openai import normalize as azure_normalize
from app.integrations.connectors.base import AuthFailed, ConnectorError, MissingPermission
from app.integrations.connectors.cursor import CursorConnector
from app.integrations.connectors.cursor import normalize as cursor_normalize
from app.integrations.connectors.google import (
    GoogleVertexConnector,
    GoogleWorkspaceConnector,
    normalize_vertex,
)
from app.integrations.connectors.sigv4 import AwsCredentials, sign
from tests.conftest import LoginFn, create_org, requires_db
from tests.fakes_more import (
    AWS_ROLE,
    AZURE_CLIENT,
    AZURE_SECRET,
    AZURE_SUB,
    AZURE_TENANT,
    CURSOR_KEY,
    TODAY,
    FakeAws,
    FakeAzure,
    FakeCursor,
    FakeGoogle,
    service_account_json,
    workspace_user,
)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(http, "_sleep", fake_sleep)
    return waits


@pytest.fixture
def aws_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    from pydantic import SecretStr

    settings = get_settings()
    monkeypatch.setattr(settings, "aws_access_key_id", "AKIDEXAMPLE")
    monkeypatch.setattr(settings, "aws_secret_access_key", SecretStr("cairn-own-secret-test"))
    monkeypatch.setattr(settings, "aws_principal_arn", "arn:aws:iam::999999999999:root")


AZURE_CONFIG = {
    "tenant_id": AZURE_TENANT,
    "client_id": AZURE_CLIENT,
    "scope": f"subscriptions/{AZURE_SUB}",
}
VERTEX_TABLE = "acme-billing.billing_export.gcp_billing_export_v1_0A1B2C_3D4E5F_6A7B8C"


async def _collect(connector: Any, days: int = 10) -> list[Any]:
    return [r async for r in connector.fetch(TODAY - timedelta(days=days), TODAY)]


# ---------------------------------------------------------------- Cursor


async def test_cursor_rejects_a_bad_key_without_echoing_it() -> None:
    connector = CursorConnector("key_wrong_0000000000", transport=FakeCursor().transport())
    with pytest.raises(AuthFailed) as err:
        await connector.validate()
    assert "key_wrong" not in err.value.message


async def test_cursor_seats_use_email_and_last_activity() -> None:
    connector = CursorConnector(CURSOR_KEY, transport=FakeCursor().transport())
    seats = {s.external_user_id: s for s in await connector.seats()}
    assert set(seats) == {"alice@cursor.example", "bob@cursor.example", "carol@cursor.example"}
    assert seats["alice@cursor.example"].last_activity_at is not None
    bob = seats["bob@cursor.example"].last_activity_at
    assert bob is not None and (TODAY - bob.date()).days == 40
    assert seats["carol@cursor.example"].last_activity_at is None  # dave was removed


async def test_cursor_respects_range_limits_paging_and_retry_after(no_sleep: list[float]) -> None:
    fake = FakeCursor(throttle_once=True)
    connector = CursorConnector(CURSOR_KEY, transport=fake.transport())
    rows = await _collect(connector, days=70)  # spans several 30- and 31-day windows
    assert no_sleep == [60.0]  # waited as Retry-After asked
    users = [r for r in rows if r.kind == "user_day"]
    costs = [r for r in rows if r.kind == "cost"]
    assert {r.day for r in users} == {TODAY - timedelta(days=d) for d in range(1, 71)}
    assert len(users) == 70 * 3
    assert all(r.day < TODAY for r in rows)  # today is never half-counted
    assert any(r.payload["items"] == 2 for r in costs)  # two on-demand items merged per day


async def test_cursor_counts_only_on_demand_and_adjustments() -> None:
    connector = CursorConnector(CURSOR_KEY, transport=FakeCursor().transport())
    rows = [r for r in await _collect(connector, days=3) if r.kind == "cost"]
    facts = [cursor_normalize("cost", r.day, r.payload) for r in rows]
    by_type: dict[str, Decimal] = {}
    for f in facts:
        by_type[f.line_item or ""] = by_type.get(f.line_item or "", Decimal(0)) + (f.cost_usd or 0)
    assert by_type["agent, on_demand"] == Decimal("5.00")  # 3 days x 2.00, less a 1.00 adjustment
    assert by_type["agent, included"] == 0 and by_type["agent, credits"] == 0
    included = next(f for f in facts if f.line_item == "agent, included")
    assert included.extra["not_charged_usd"] == "3.00" and included.input_tokens == 5000
    total = sum((f.cost_usd or Decimal(0)) for f in facts)
    assert total == Decimal("2.00") * 3 - Decimal("1.00")  # 3 days on demand, one adjustment


# ---------------------------------------------------------------- Azure


async def test_azure_rejects_a_bad_secret_without_echoing_it() -> None:
    connector = AzureOpenAIConnector(
        "not-the-secret-value", config=AZURE_CONFIG, transport=FakeAzure().transport()
    )
    with pytest.raises(AuthFailed) as err:
        await connector.validate()
    assert "not-the-secret" not in err.value.message and "AADSTS7000215" in err.value.message


async def test_azure_settings_are_checked_before_any_request() -> None:
    with pytest.raises(ConnectorError):
        AzureOpenAIConnector(AZURE_SECRET, config={**AZURE_CONFIG, "scope": "subscriptions/x/../y"})
    with pytest.raises(ConnectorError):
        AzureOpenAIConnector(AZURE_SECRET, config={**AZURE_CONFIG, "client_id": "nope"})


async def test_azure_pages_and_holds_out_other_currencies() -> None:
    fake = FakeAzure()
    connector = AzureOpenAIConnector(AZURE_SECRET, config=AZURE_CONFIG, transport=fake.transport())
    rows = await _collect(connector, days=40)
    assert fake.token_requests == 1  # one token per sync
    assert len(fake.queries) >= 3  # 40 days need two windows, the first has a second page
    facts = [azure_normalize("cost", r.day, r.payload) for r in rows]
    assert len(facts) == 2 * 40
    eur = [f for f in facts if not f.usd]
    assert len(eur) == 2 and all(f.day == TODAY - timedelta(days=3) for f in eur)
    assert {f.line_item for f in facts} == {"resource group rg-prod", "resource group rg-dev"}
    total = await connector.provider_total(TODAY - timedelta(days=40), TODAY)
    assert total == Decimal("6.0") * 39  # the EUR day is not added in


async def test_azure_explains_missing_access() -> None:
    other = {**AZURE_CONFIG, "scope": "subscriptions/ffffffff-bbbb-cccc-dddd-eeeeeeeeeeee"}
    connector = AzureOpenAIConnector(AZURE_SECRET, config=other, transport=FakeAzure().transport())
    with pytest.raises(MissingPermission) as err:
        await connector.validate()
    assert "Cost Management Reader" in err.value.message


# ---------------------------------------------------------------- AWS


def test_sigv4_matches_the_aws_published_example() -> None:
    headers = sign(
        method="GET",
        host="iam.amazonaws.com",
        path="/",
        query="Action=ListUsers&Version=2010-05-08",
        headers={"Content-Type": "application/x-www-form-urlencoded; charset=utf-8"},
        body=b"",
        region="us-east-1",
        service="iam",
        credentials=AwsCredentials("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"),
        now=datetime(2015, 8, 30, 12, 36, tzinfo=UTC),
    )
    assert headers["Authorization"].endswith(
        "Signature=5d672d79c15b13162d9279b0855cfba6789a8edb4c82c400e06b5924a6f2b5d7"
    )


async def test_aws_needs_an_installation_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "aws_access_key_id", None)
    with pytest.raises(ConnectorError) as err:
        AwsBedrockConnector(AWS_ROLE, org_id="o")
    assert "no AWS identity" in err.value.message


async def test_aws_assumes_the_role_with_the_org_external_id(aws_identity: None) -> None:
    org = str(uuid.uuid4())
    fake = FakeAws()
    connector = AwsBedrockConnector(AWS_ROLE, org_id=org, transport=fake.transport())
    rows = await _collect(connector, days=5)
    assert fake.external_ids == [external_id(org)]  # assumed once, with this org's ID
    assert fake.targets[0].endswith("GetDimensionValues")  # service name looked up, not assumed
    facts = [aws_normalize("cost", r.day, r.payload) for r in rows]
    assert len(facts) == 10 and sum(f.cost_usd or 0 for f in facts) == Decimal("16.25")
    assert any(f.extra.get("estimated_by_aws") for f in facts)
    assert await connector.provider_total(TODAY - timedelta(days=5), TODAY) == Decimal("16.25")


async def test_aws_wrong_external_id_is_explained(aws_identity: None) -> None:
    fake = FakeAws(trust_external_id="cairn-someone-else")
    connector = AwsBedrockConnector(AWS_ROLE, org_id="o", transport=fake.transport())
    with pytest.raises(MissingPermission) as err:
        await connector.validate()
    assert "external ID" in err.value.message and "cairn-own-secret" not in err.value.message


async def test_aws_role_arn_is_checked(aws_identity: None) -> None:
    with pytest.raises(ConnectorError):
        AwsBedrockConnector("arn:aws:iam::123:role/x", org_id="o")


# ---------------------------------------------------------------- Google


async def test_vertex_signs_a_valid_jwt_and_waits_for_the_job() -> None:
    secret, key = service_account_json()
    fake = FakeGoogle(key)
    connector = GoogleVertexConnector(
        secret, config={"table": VERTEX_TABLE}, transport=fake.transport()
    )
    rows = await _collect(connector, days=4)
    claims = fake.claims[0]
    assert claims["iss"].endswith(".iam.gserviceaccount.com") and "sub" not in claims
    assert claims["scope"] == "https://www.googleapis.com/auth/bigquery.readonly"
    assert f"`{VERTEX_TABLE}`" in fake.sql[0] and "@start" in fake.sql[0]
    facts = [normalize_vertex("cost", r.day, r.payload) for r in rows]
    usd = [f for f in facts if f.usd]
    assert len(usd) == 4 and all(f.cost_usd == Decimal("9.0") for f in usd)  # net of credits
    assert len([f for f in facts if not f.usd]) == 4  # JPY rows held out, not converted


async def test_vertex_table_name_is_strict() -> None:
    secret, _ = service_account_json()
    for table in ("x.y.z", f"{VERTEX_TABLE}` WHERE 1=1 --", "acme.ds.other_table"):
        with pytest.raises(ConnectorError):
            GoogleVertexConnector(secret, config={"table": table})


async def test_google_rejects_a_key_it_did_not_issue() -> None:
    secret, _ = service_account_json()
    _, other_key = service_account_json()
    connector = GoogleVertexConnector(
        secret, config={"table": VERTEX_TABLE}, transport=FakeGoogle(other_key).transport()
    )
    with pytest.raises(AuthFailed) as err:
        await connector.validate()
    assert "PRIVATE KEY" not in err.value.message


async def test_workspace_reads_every_page_and_acts_for_the_admin() -> None:
    secret, key = service_account_json()
    fake = FakeGoogle(
        key,
        users=[
            workspace_user("ana@acme.example", "Ana Lima", "Engineering", title="Engineer"),
            workspace_user("ben@acme.example", "Ben Ode", "Sales"),
            workspace_user("cy@acme.example", "Cy Park", None, suspended=True),
        ],
    )
    connector = GoogleWorkspaceConnector(
        secret, config={"admin_email": "admin@acme.example"}, transport=fake.transport()
    )
    rows = await connector.directory()
    assert fake.claims[0]["sub"] == "admin@acme.example"
    assert [r.email for r in rows] == ["ana@acme.example", "ben@acme.example", "cy@acme.example"]
    assert rows[0].department == "Engineering" and rows[0].title == "Engineer"
    assert rows[2].active is False and rows[2].department is None


# ---------------------------------------------------------------- end to end (database)


@pytest.fixture
def no_enqueue(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tasks, "enqueue_sync", lambda *a: None)


async def _sync(org_id: str, integration_id: str) -> Any:
    from app.core.db import get_sessionmaker
    from app.integrations.sync import run_sync

    async with get_sessionmaker()() as session:
        return await run_sync(session, uuid.UUID(org_id), uuid.UUID(integration_id), "initial")


@requires_db
async def test_cursor_end_to_end(
    login: LoginFn, monkeypatch: pytest.MonkeyPatch, no_enqueue: None
) -> None:
    monkeypatch.setitem(TRANSPORTS, "cursor", FakeCursor().transport())
    owner = await login("owner@cursor-e2e.example")
    org = await create_org(owner, "Cursor Co")
    response = await owner.post(
        "/api/v1/integrations",
        json={"provider": "cursor", "name": "Cursor", "api_key": CURSOR_KEY, "backfill_days": 14},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["provider_status"] == "beta" and body["credential_hint"].endswith("cdef")
    run = await _sync(org, body["id"])
    assert run.status == "succeeded", run.error_message
    assert run.provider_total_usd is None  # Cursor has no independent total
    item = (await owner.get("/api/v1/integrations")).json()[0]
    assert item["seats"] == 3
    # 13 complete days of on-demand charges plus one adjustment; included usage costs nothing.
    assert Decimal(item["spend_30d"]) == Decimal("2.00") * 13 - Decimal("1.00")
    start, end = str(TODAY - timedelta(days=6)), str(TODAY)
    adoption = (await owner.get("/api/v1/adoption", params={"start": start, "end": end})).json()
    assert adoption["seats"]["total"] == 3 and adoption["active_users"]["current"] == 1


@requires_db
async def test_create_checks_provider_settings(login: LoginFn, no_enqueue: None) -> None:
    owner = await login("owner@settings-e2e.example")
    await create_org(owner, "Settings Co")
    base = {"provider": "azure_openai", "name": "Azure", "api_key": AZURE_SECRET}
    missing = await owner.post(
        "/api/v1/integrations", json={**base, "config": {"tenant_id": AZURE_TENANT}}
    )
    assert missing.status_code == 422 and "Missing settings" in missing.text
    unknown = await owner.post(
        "/api/v1/integrations", json={**base, "config": {**AZURE_CONFIG, "password": "x"}}
    )
    assert unknown.status_code == 422 and "Unknown settings" in unknown.text
    providers = {
        p["provider"]: p for p in (await owner.get("/api/v1/integrations/providers")).json()
    }
    # Nothing is validated on a real account with non-zero spend yet, so every connector is beta.
    assert {p["status"] for p in providers.values()} == {"beta"}
    assert providers["aws_bedrock"]["setup"]["external_id"].startswith("cairn-")


@requires_db
async def test_workspace_directory_sync_never_overrides_manual_teams(
    login: LoginFn, monkeypatch: pytest.MonkeyPatch, no_enqueue: None
) -> None:
    secret, key = service_account_json()
    fake = FakeGoogle(
        key,
        users=[
            workspace_user("ana@ws.example", "Ana Lima", "Engineering"),
            workspace_user("ben@ws.example", "Ben Ode", "Engineering"),
            workspace_user("cy@ws.example", "Cy Park", "Sales", suspended=True),
        ],
    )
    monkeypatch.setitem(TRANSPORTS, "google_workspace", fake.transport())
    owner = await login("owner@ws-e2e.example")
    org = await create_org(owner, "Workspace Co")
    team = (await owner.post("/api/v1/teams", json={"name": "Platform"})).json()
    ben = await owner.post(
        "/api/v1/people", json={"email": "ben@ws.example", "team_id": team["id"]}
    )
    assert ben.status_code == 201, ben.text
    response = await owner.post(
        "/api/v1/integrations",
        json={
            "provider": "google_workspace",
            "name": "Workspace",
            "api_key": secret,
            "config": {"admin_email": "admin@ws.example"},
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["credential_hint"] == "abcd"  # from the key ID, never the key
    run = await _sync(org, response.json()["id"])
    assert run.status == "succeeded", run.error_message
    people = {p["email"]: p for p in (await owner.get("/api/v1/people")).json()}
    teams = {t["id"]: t["name"] for t in (await owner.get("/api/v1/teams")).json()}
    assert teams[people["ana@ws.example"]["team_id"]] == "Engineering (Google Workspace)"
    assert people["ben@ws.example"]["team_id"] == team["id"]  # chosen by hand: kept
    assert people["ben@ws.example"]["full_name"] == "Ben Ode"
    assert people["cy@ws.example"]["status"] == "inactive"
    # A second sync changes nothing and duplicates nothing.
    await _sync(org, response.json()["id"])
    assert len((await owner.get("/api/v1/people")).json()) == 3
    assert (
        sum(1 for n in (await owner.get("/api/v1/teams")).json() if "Workspace" in n["name"]) == 2
    )


# ---------------------------------------------------------------- hardening (Phase 12)


async def test_azure_never_follows_a_next_link_off_azure() -> None:
    from app.integrations.connectors.base import InvalidResponse

    fake = FakeAzure()
    inner = fake.transport()

    async def handler(request: httpx.Request) -> httpx.Response:
        response = await inner.handle_async_request(request)
        await response.aread()
        if request.url.host == "management.azure.com":
            body = json.loads(response.content)
            if body["properties"].get("nextLink"):
                body["properties"]["nextLink"] = "https://attacker.example/steal?api-version=1"
                return httpx.Response(200, json=body)
        return response

    connector = AzureOpenAIConnector(
        AZURE_SECRET, config=AZURE_CONFIG, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(InvalidResponse):
        await _collect(connector, days=10)


async def test_bigquery_job_ids_are_validated_before_use() -> None:
    from app.integrations.connectors.base import InvalidResponse

    secret, key = service_account_json()
    fake = FakeGoogle(key)
    inner = fake.transport()

    async def handler(request: httpx.Request) -> httpx.Response:
        response = await inner.handle_async_request(request)
        await response.aread()
        if request.url.host == "bigquery.googleapis.com" and request.method == "POST":
            body = json.loads(response.content)
            if body.get("jobComplete") is False:
                body["jobReference"]["jobId"] = "../../projects/other/queries/x"
                return httpx.Response(200, json=body)
        return response

    connector = GoogleVertexConnector(
        secret, config={"table": VERTEX_TABLE}, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(InvalidResponse):
        await _collect(connector, days=3)
