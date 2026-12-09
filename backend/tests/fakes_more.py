"""Fakes for the Phase 11 connectors, shaped like each provider's documented API.

They also enforce what the real APIs enforce (authentication, maximum ranges, paging) so a
connector that breaks a documented rule fails here rather than against a customer's account.
All credentials below are invented test values.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

CURSOR_KEY = "key_test_cursor_0123456789abcdef"  # gitleaks:allow - invented test value
AZURE_SECRET = "azure-test-client-secret-value"  # noqa: S105 - invented test value
AZURE_TENANT = "11111111-2222-3333-4444-555555555555"
AZURE_CLIENT = "66666666-7777-8888-9999-000000000000"
AZURE_SUB = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
AWS_ROLE = "arn:aws:iam::123456789012:role/CairnCostReader"

TODAY = datetime.now(UTC).date()


def _ms_day(ms: int) -> date:
    return datetime.fromtimestamp(ms / 1000, UTC).date()


# ---------------------------------------------------------------- Cursor


@dataclass
class FakeCursor:
    """Team: alice (active most days), bob (active 40 days ago), carol (never active),
    dave (removed). Billing: alice on-demand and included usage, a credit, an adjustment."""

    calls: list[str] = field(default_factory=list)
    throttle_once: bool = False
    daily_page_size_seen: list[int] = field(default_factory=list)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(f"{request.method} {request.url.path}")
        expected = "Basic " + base64.b64encode(f"{CURSOR_KEY}:".encode()).decode()
        if request.headers.get("authorization") != expected:
            return httpx.Response(401, json={"error": "Unauthorized"})
        if self.throttle_once:
            self.throttle_once = False
            return httpx.Response(429, headers={"Retry-After": "60"}, json={"error": "Too Many"})
        if request.url.path == "/teams/members":
            return httpx.Response(200, json={"teamMembers": self._members()})
        if request.url.path == "/teams/daily-usage-data" and request.method == "POST":
            return self._daily(json.loads(request.content))
        if request.url.path == "/v2/teams/billing-items":
            return self._billing(request.url.params)
        return httpx.Response(404, json={"error": "Not Found"})

    @staticmethod
    def _members() -> list[dict[str, Any]]:
        def m(i: int, name: str, role: str = "member", removed: bool = False) -> dict[str, Any]:
            return {
                "id": f"user_{i:04d}",
                "email": f"{name}@cursor.example",
                "name": name.title(),
                "role": role,
                "isRemoved": removed,
            }

        return [m(1, "alice", "owner"), m(2, "bob"), m(3, "carol"), m(4, "dave", removed=True)]

    def _daily(self, body: dict[str, Any]) -> httpx.Response:
        start, end = _ms_day(body["startDate"]), _ms_day(body["endDate"])
        if (end - start).days > 30:
            return httpx.Response(400, json={"error": "Date range cannot exceed 30 days"})
        page, size = int(body.get("page", 1)), int(body.get("pageSize", 100))
        self.daily_page_size_seen.append(size)
        rows = []
        day = start
        while day <= end:
            for uid, name in ((1, "alice"), (2, "bob"), (3, "carol")):
                active = (name == "alice" and (TODAY - day).days % 7 != 0) or (
                    name == "bob" and (TODAY - day).days == 40
                )
                rows.append(
                    {
                        "userId": uid,
                        "day": day.isoformat(),
                        "date": int(
                            datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000
                        ),
                        "email": f"{name}@cursor.example",
                        "isActive": active,
                        "totalLinesAdded": 120 if active else 0,
                        "acceptedLinesAdded": 80 if active else 0,
                        "totalApplies": 3 if active else 0,
                        "totalAccepts": 2 if active else 0,
                        "totalTabsShown": 40 if active else 0,
                        "totalTabsAccepted": 25 if active else 0,
                        "composerRequests": 1 if active else 0,
                        "chatRequests": 4 if active else 0,
                        "agentRequests": 2 if active else 0,
                        "cmdkUsages": 1 if active else 0,
                        "bugbotUsages": 0,
                        "mostUsedModel": "claude-sonnet-5-5" if active else "",
                        "clientVersion": "3.1.0",
                    }
                )
            day += timedelta(days=1)
        chunk = rows[(page - 1) * size : page * size]
        return httpx.Response(
            200,
            json={
                "data": chunk,
                "period": {"startDate": body["startDate"], "endDate": body["endDate"]},
                "pagination": {
                    "page": page,
                    "pageSize": size,
                    "totalUsers": 3,
                    "totalPages": -(-len(rows) // size),
                    "hasNextPage": page * size < len(rows),
                    "hasPreviousPage": page > 1,
                },
            },
        )

    def _billing(self, params: httpx.QueryParams) -> httpx.Response:
        start = datetime.fromisoformat(params["startTime"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(params["endTime"].replace("Z", "+00:00"))
        if end - start > timedelta(days=31):
            return httpx.Response(400, json={"error": "Range cannot exceed 31 days"})
        items: list[dict[str, Any]] = []
        day = start.date()
        while datetime(day.year, day.month, day.day, tzinfo=UTC) < end:
            if day < TODAY:
                stamp = f"{day.isoformat()}T10:00:00Z"
                items += [
                    _item(stamp, "usage", "on_demand", "1.25", 1000, 200),
                    _item(stamp, "usage", "on_demand", "0.75", 600, 100),
                    _item(stamp, "usage", "included", "3.00", 5000, 900),
                    _item(stamp, "credit", "credits", "-0.50", 0, 0),
                ]
                if day == TODAY - timedelta(days=2):
                    items.append(_item(stamp, "adjustment", "on_demand", "-1.00", 0, 0))
            day += timedelta(days=1)
        offset = int(params.get("cursor", "0"))
        size = int(params.get("pageSize", "50"))
        page = items[offset : offset + size]
        more = offset + size < len(items)
        return httpx.Response(
            200,
            json={
                "data": page,
                "pagination": {"nextCursor": str(offset + size) if more else None, "hasMore": more},
            },
        )


def _item(
    when: str, category: str, usage_type: str, usd: str, inp: int, out: int
) -> dict[str, Any]:
    return {
        "billingItemId": f"bi_{when}_{category}_{usd}",
        "eventTime": when,
        "product": "agent",
        "chargeCategory": category,
        "usageType": usage_type,
        "principal": {"type": "user", "userId": "user_0001"},
        "usage": {"inputTokens": str(inp), "outputTokens": str(out), "requests": "1"},
        "pricing": {"currency": "USD", "contracted": usd},
        "displayExtras": {"model": "claude-sonnet-5-5", "userEmail": "alice@cursor.example"},
    }


# ---------------------------------------------------------------- Azure


@dataclass
class FakeAzure:
    """One subscription. Two resource groups of Azure OpenAI cost each day; one day reported
    in EUR (held out). The first page of a grouped query links to a second."""

    token_requests: int = 0
    queries: list[dict[str, Any]] = field(default_factory=list)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "login.microsoftonline.com":
            form = parse_qs(request.content.decode())
            self.token_requests += 1
            ok = (
                request.url.path == f"/{AZURE_TENANT}/oauth2/v2.0/token"
                and form.get("client_id") == [AZURE_CLIENT]
                and form.get("client_secret") == [AZURE_SECRET]
                and form.get("grant_type") == ["client_credentials"]
                and form.get("scope") == ["https://management.azure.com/.default"]
            )
            if not ok:
                return httpx.Response(
                    401,
                    json={
                        "error": "invalid_client",
                        "error_description": "AADSTS7000215: Invalid client secret provided.",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "token_type": "Bearer",
                    "access_token": "azure-access-token-xyz",
                    "expires_in": 3599,
                },
            )
        if request.headers.get("authorization") != "Bearer azure-access-token-xyz":
            return httpx.Response(401, json={"error": {"code": "InvalidAuthenticationToken"}})
        if not request.url.path.startswith(f"/subscriptions/{AZURE_SUB}/"):
            return httpx.Response(
                403, json={"error": {"code": "AuthorizationFailed", "message": "No access."}}
            )
        body = json.loads(request.content)
        self.queries.append(body)
        assert body["type"] == "Usage" and body["timeframe"] == "Custom"
        assert body["dataset"]["filter"]["dimensions"]["name"] == "ResourceType"
        start = date.fromisoformat(body["timePeriod"]["from"][:10])
        end = date.fromisoformat(body["timePeriod"]["to"][:10])
        assert (end - start).days < 31
        grouped = bool(body["dataset"].get("grouping"))
        rows: list[list[Any]] = []
        day = start
        while day <= end:
            n = int(day.strftime("%Y%m%d"))
            currency = "EUR" if day == TODAY - timedelta(days=3) else "USD"
            if grouped:
                rows += [[4.5, n, "rg-prod", currency], [1.5, n, "rg-dev", currency]]
            else:
                rows.append([6.0, n, currency])
            day += timedelta(days=1)
        columns = [
            {"name": "PreTaxCost", "type": "Number"},
            {"name": "UsageDate", "type": "Number"},
        ]
        if grouped:
            columns.append({"name": "ResourceGroup", "type": "String"})
        columns.append({"name": "Currency", "type": "String"})
        page = request.url.params.get("page")
        if grouped and page is None and len(rows) > 2:
            first, rest = rows[:2], rows[2:]
            self._rest = rest
            link = f"{request.url.copy_with(query=None)}?api-version=2025-03-01&page=2"
            return httpx.Response(
                200, json={"properties": {"columns": columns, "rows": first, "nextLink": link}}
            )
        if page == "2":
            rows = self._rest
        return httpx.Response(
            200, json={"properties": {"columns": columns, "rows": rows, "nextLink": None}}
        )


# ---------------------------------------------------------------- AWS


@dataclass
class FakeAws:
    """STS AssumeRole (XML) and Cost Explorer (JSON 1.1) for the Bedrock service."""

    external_ids: list[str] = field(default_factory=list)
    targets: list[str] = field(default_factory=list)
    trust_external_id: str | None = None  # None: accept any

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        if (
            not auth.startswith("AWS4-HMAC-SHA256 Credential=")
            or "x-amz-date" not in request.headers
        ):
            return httpx.Response(403, text="<Error><Message>Missing signature</Message></Error>")
        if request.url.host == "sts.amazonaws.com":
            form = parse_qs(request.content.decode())
            self.external_ids.append(form["ExternalId"][0])
            assert form["Action"] == ["AssumeRole"] and form["RoleArn"] == [AWS_ROLE]
            if self.trust_external_id and form["ExternalId"][0] != self.trust_external_id:
                return httpx.Response(
                    403,
                    text=(
                        "<ErrorResponse><Error><Code>AccessDenied</Code><Message>User is not "
                        "authorized to perform: sts:AssumeRole</Message></Error></ErrorResponse>"
                    ),
                )
            return httpx.Response(
                200,
                text=(
                    '<AssumeRoleResponse xmlns="https://sts.amazonaws.com/doc/2011-06-15/">'
                    "<AssumeRoleResult><Credentials><AccessKeyId>ASIATESTROLE</AccessKeyId>"
                    "<SecretAccessKey>role-secret-test-value</SecretAccessKey>"
                    "<SessionToken>role-session-token-test</SessionToken>"
                    "<Expiration>2030-01-01T00:00:00Z</Expiration></Credentials>"
                    "</AssumeRoleResult></AssumeRoleResponse>"
                ),
            )
        assert request.url.host == "ce.us-east-1.amazonaws.com"
        assert "ASIATESTROLE/" in auth and request.headers.get("x-amz-security-token")
        target = request.headers["x-amz-target"]
        self.targets.append(target)
        body = json.loads(request.content)
        if target.endswith("GetDimensionValues"):
            assert body["Dimension"] == "SERVICE"
            return httpx.Response(
                200,
                json={
                    "DimensionValues": [{"Value": "Amazon Bedrock", "Attributes": {}}],
                    "ReturnSize": 1,
                    "TotalSize": 1,
                },
            )
        assert body["Filter"]["Dimensions"]["Values"] == ["Amazon Bedrock"]
        start = date.fromisoformat(body["TimePeriod"]["Start"])
        end = date.fromisoformat(body["TimePeriod"]["End"])  # exclusive
        results = []
        if body["Granularity"] == "MONTHLY":
            days = (end - start).days
            results.append(
                {
                    "TimePeriod": {"Start": start.isoformat(), "End": end.isoformat()},
                    "Total": {"UnblendedCost": {"Amount": str(3.25 * days), "Unit": "USD"}},
                    "Groups": [],
                    "Estimated": False,
                }
            )
            return httpx.Response(200, json={"ResultsByTime": results})
        day = start
        while day < end:
            results.append(
                {
                    "TimePeriod": {
                        "Start": day.isoformat(),
                        "End": (day + timedelta(1)).isoformat(),
                    },
                    "Total": {},
                    "Groups": [
                        {
                            "Keys": ["USE1-ClaudeSonnet-input-tokens", "123456789012"],
                            "Metrics": {
                                "UnblendedCost": {"Amount": "2.5", "Unit": "USD"},
                                "UsageQuantity": {"Amount": "800", "Unit": "N/A"},
                            },
                        },
                        {
                            "Keys": ["USE1-ClaudeSonnet-output-tokens", "123456789012"],
                            "Metrics": {
                                "UnblendedCost": {"Amount": "0.75", "Unit": "USD"},
                                "UsageQuantity": {"Amount": "50", "Unit": "N/A"},
                            },
                        },
                    ],
                    "Estimated": day >= TODAY - timedelta(days=2),
                }
            )
            day += timedelta(1)
        return httpx.Response(200, json={"ResultsByTime": results})


# ---------------------------------------------------------------- Google


def service_account_json(
    email: str = "cairn-reader@acme-billing.iam.gserviceaccount.com",
) -> tuple[str, rsa.RSAPrivateKey]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    data = {
        "type": "service_account",
        "project_id": "acme-billing",
        "private_key_id": "0123456789abcdef0123456789abcdef1234abcd",
        "private_key": pem,
        "client_email": email,
        "client_id": "100000000000000000001",
        "token_uri": "https://oauth2.googleapis.com/token",
    }
    return json.dumps(data), key


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@dataclass
class FakeGoogle:
    """Token endpoint (verifies the JWT signature), BigQuery jobs.query / getQueryResults and
    the Admin SDK users.list."""

    key: rsa.RSAPrivateKey
    claims: list[dict[str, Any]] = field(default_factory=list)
    sql: list[str] = field(default_factory=list)
    slow_job: bool = True
    users: list[dict[str, Any]] = field(default_factory=list)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            form = parse_qs(request.content.decode())
            assert form["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
            head, body, sig = form["assertion"][0].split(".")
            try:
                self.key.public_key().verify(
                    _b64d(sig), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256()
                )
            except Exception:
                return httpx.Response(
                    400,
                    json={"error": "invalid_grant", "error_description": "Invalid JWT Signature."},
                )
            claims = json.loads(_b64d(body))
            self.claims.append(claims)
            assert claims["aud"] == "https://oauth2.googleapis.com/token"
            assert claims["exp"] - claims["iat"] <= 3600
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.test-token",
                    "expires_in": 3599,
                    "token_type": "Bearer",
                },
            )
        if request.headers.get("authorization") != "Bearer ya29.test-token":
            return httpx.Response(
                401, json={"error": {"code": 401, "message": "Invalid Credentials"}}
            )
        if request.url.host == "admin.googleapis.com":
            assert request.url.params["customer"] == "my_customer"
            token = request.url.params.get("pageToken")
            first, second = self.users[:2], self.users[2:]
            if token is None and second:
                return httpx.Response(200, json={"users": first, "nextPageToken": "p2"})
            return httpx.Response(200, json={"users": second if token else first})
        assert request.url.host == "bigquery.googleapis.com"
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["useLegacySql"] is False and body["parameterMode"] == "NAMED"
            self.sql.append(body["query"])
            self._params = {p["name"]: p["parameterValue"] for p in body["queryParameters"]}
            if self.slow_job and "COUNT(*)" not in body["query"]:
                return httpx.Response(
                    200,
                    json={
                        "kind": "bigquery#queryResponse",
                        "jobComplete": False,
                        "jobReference": {
                            "projectId": "acme-billing",
                            "jobId": "job_1",
                            "location": "US",
                        },
                    },
                )
        return self._results()

    def _results(self) -> httpx.Response:
        query = self.sql[-1]
        ref = {"projectId": "acme-billing", "jobId": "job_1", "location": "US"}
        if "COUNT(*)" in query:
            return httpx.Response(
                200,
                json={
                    "jobComplete": True,
                    "jobReference": ref,
                    "schema": {"fields": [{"name": "n"}]},
                    "rows": [{"f": [{"v": "12"}]}],
                },
            )
        start = date.fromisoformat(self._params["start"]["value"][:10])
        end = date.fromisoformat(self._params["end"]["value"][:10])
        if "AS net" in query:
            days = (end - start).days
            return httpx.Response(
                200,
                json={
                    "jobComplete": True,
                    "jobReference": ref,
                    "schema": {"fields": [{"name": "net"}]},
                    "rows": [{"f": [{"v": str(9.0 * days)}]}],
                },
            )
        fields = [
            {"name": n}
            for n in (
                "day",
                "service",
                "sku",
                "project",
                "currency",
                "cost",
                "credits",
                "usage_amount",
                "usage_unit",
            )
        ]
        rows = []
        day = start
        while day < end:
            rows.append(
                {
                    "f": [
                        {"v": v}
                        for v in (
                            day.isoformat(),
                            "Vertex AI",
                            "Gemini 3 Pro input tokens",
                            "acme-ml",
                            "USD",
                            "10.0",
                            "-1.0",
                            "2000000",
                            "count",
                        )
                    ]
                }
            )
            rows.append(
                {
                    "f": [
                        {"v": v}
                        for v in (
                            day.isoformat(),
                            "Vertex AI",
                            "Gemini 3 Pro output tokens",
                            "acme-ml",
                            "JPY",
                            "150",
                            "0",
                            "1000",
                            "count",
                        )
                    ]
                }
            )
            day += timedelta(1)
        return httpx.Response(
            200,
            json={
                "jobComplete": True,
                "jobReference": ref,
                "schema": {"fields": fields},
                "rows": rows,
                "totalRows": str(len(rows)),
            },
        )


def workspace_user(
    email: str,
    name: str,
    department: str | None,
    *,
    suspended: bool = False,
    title: str | None = None,
) -> dict[str, Any]:
    user: dict[str, Any] = {
        "kind": "admin#directory#user",
        "id": str(abs(hash(email)) % 10**20),
        "primaryEmail": email,
        "name": {"givenName": name.split()[0], "familyName": name.split()[-1], "fullName": name},
        "suspended": suspended,
        "archived": False,
        "orgUnitPath": "/",
    }
    if department or title:
        user["organizations"] = [{"department": department, "title": title, "primary": True}]
    return user
