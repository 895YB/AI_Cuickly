"""Google: Vertex AI / Gemini cost from the customer's Cloud Billing export in BigQuery, and the
Google Workspace directory. Both sign in with a service account key. BETA: neither is tested
against a real Google account yet.

Sign-in (developers.google.com, OAuth 2.0 for service accounts, checked 2026-12-09): an RS256
JWT with iss (the service account email), scope, aud https://oauth2.googleapis.com/token, iat,
exp (at most an hour later) and, for Workspace, sub (the admin to act for), exchanged at the
token endpoint with grant_type urn:ietf:params:oauth:grant-type:jwt-bearer.

Vertex billing: the standard usage cost export table gcp_billing_export_v1_<ACCOUNT> with
service.description, sku.description, usage_start_time, project.id, cost, currency, credits
and usage.amount/unit. Net cost = cost + the sum of credits (credits are negative), as in
Google's own example queries. Data usually arrives within a day. Queries go through BigQuery
jobs.query (GoogleSQL, named parameters) and getQueryResults for further pages. The service
names Vertex AI and Gemini appear under are not stated in the docs, so they are editable.
Amounts in a currency other than USD are held out, never converted.

Workspace directory: Admin SDK Directory API users.list (customer=my_customer) with the
read-only scope admin.directory.user.readonly, through domain-wide delegation.
"""

from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.integrations.connectors.base import (
    AuthFailed,
    ConnectorError,
    DiscoveredEntity,
    FactRow,
    InvalidResponse,
    RawRow,
)
from app.integrations.connectors.http import Http, need

TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - a URL, not a secret
BIGQUERY = "https://bigquery.googleapis.com/bigquery/v2"
DIRECTORY = "https://admin.googleapis.com/admin/directory/v1/users"
BQ_SCOPE = "https://www.googleapis.com/auth/bigquery.readonly"
DIRECTORY_SCOPE = "https://www.googleapis.com/auth/admin.directory.user.readonly"
DEFAULT_SERVICES = ("Vertex AI", "Gemini API")
TABLE = re.compile(
    r"^(?P<project>[a-z][a-z0-9-]{4,28}[a-z0-9])\.[A-Za-z0-9_]{1,1024}\."
    r"gcp_billing_export_v1_[A-Za-z0-9_]{6,64}$"
)
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}$")
PAGE_SIZE = 100
JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,1024}")
LOCATION = re.compile(r"[A-Za-z0-9-]{1,64}")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


@dataclass(frozen=True)
class ServiceAccount:
    email: str
    key_id: str
    private_key: rsa.RSAPrivateKey


def parse_service_account(secret: str) -> ServiceAccount:
    try:
        data = json.loads(secret)
    except ValueError as exc:
        raise ConnectorError("Paste the service account's JSON key file.") from exc
    if not isinstance(data, dict) or data.get("type") != "service_account":
        raise ConnectorError("Paste the service account's JSON key file.")
    email, key_id, pem = (
        data.get("client_email"),
        data.get("private_key_id"),
        data.get("private_key"),
    )
    if not isinstance(email, str) or not isinstance(pem, str) or not EMAIL.match(email):
        raise ConnectorError("The JSON key is missing client_email or private_key.")
    try:
        key = serialization.load_pem_private_key(pem.encode(), password=None)
    except (ValueError, TypeError) as exc:
        raise ConnectorError("The private key in the JSON file could not be read.") from exc
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ConnectorError("The service account key must be an RSA key.")
    return ServiceAccount(email, str(key_id or ""), key)


def assertion(account: ServiceAccount, scope: str, subject: str | None, now: float) -> str:
    header = {"alg": "RS256", "typ": "JWT", **({"kid": account.key_id} if account.key_id else {})}
    claims: dict[str, Any] = {
        "iss": account.email,
        "scope": scope,
        "aud": TOKEN_URL,
        "iat": int(now),
        "exp": int(now) + 3600,
    }
    if subject:
        claims["sub"] = subject
    signing_input = (
        f"{_b64(json.dumps(header, separators=(',', ':')).encode())}."
        f"{_b64(json.dumps(claims, separators=(',', ':')).encode())}"
    )
    signature = account.private_key.sign(
        signing_input.encode(), padding.PKCS1v15(), hashes.SHA256()
    )
    return f"{signing_input}.{_b64(signature)}"


class _GoogleBase:
    scope = ""

    def __init__(
        self,
        secret: str,
        *,
        subject: str | None,
        transport: httpx.AsyncBaseTransport | None,
    ) -> None:
        self._account = parse_service_account(secret)
        self._subject = subject
        pem = json.loads(secret).get("private_key", "")
        self._http = Http("Google", secrets=[pem], transport=transport)
        self._token: str | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _bearer(self) -> dict[str, str]:
        if not self._token:
            response = await self._http.send(
                "POST",
                TOKEN_URL,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion(self._account, self.scope, self._subject, time.time()),
                },
            )
            if response.status_code in (400, 401):
                raise AuthFailed(
                    "Google did not accept the service account. Check that the key is current"
                    + (
                        " and that domain-wide delegation grants it the read-only directory "
                        "scope for that admin."
                        if self._subject
                        else "."
                    )
                    + f" {self._http.said(response)}".rstrip()
                )
            self._http.check(response, "a token")
            token = need(response.json(), dict, "the token response").get("access_token")
            self._token = need(token, str, "access_token")
            self._http.secrets.append(self._token)
        return {"Authorization": f"Bearer {self._token}"}


# ---------------------------------------------------------------- Vertex AI billing


class GoogleVertexConnector(_GoogleBase):
    provider = "google_vertex"
    includes_today = False
    scope = BQ_SCOPE

    def __init__(
        self,
        secret: str,
        *,
        config: dict[str, str],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(secret, subject=None, transport=transport)
        table = str(config.get("table") or "").strip().strip("`")
        match = TABLE.match(table)
        if not match:
            raise ConnectorError(
                "Enter the export table as project.dataset.gcp_billing_export_v1_<account ID>."
            )
        self.table = table
        self.project = str(config.get("project") or match.group("project")).strip()
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", self.project):
            raise ConnectorError("Enter the Google Cloud project to run queries in.")
        services = [s.strip() for s in str(config.get("services") or "").split(",") if s.strip()]
        self.services = services or list(DEFAULT_SERVICES)
        self.location = str(config.get("location") or "").strip() or None

    async def _query(self, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        def param(name: str, value: Any) -> dict[str, Any]:
            if isinstance(value, list):
                return {
                    "name": name,
                    "parameterType": {"type": "ARRAY", "arrayType": {"type": "STRING"}},
                    "parameterValue": {"arrayValues": [{"value": v} for v in value]},
                }
            return {
                "name": name,
                "parameterType": {"type": "TIMESTAMP"},
                "parameterValue": {"value": value},
            }

        body: dict[str, Any] = {
            "query": sql,
            "useLegacySql": False,
            "parameterMode": "NAMED",
            "queryParameters": [param(k, v) for k, v in params.items()],
            "timeoutMs": 60_000,
            "maxResults": 10_000,
        }
        if self.location:
            body["location"] = self.location
        hint = (
            "Give the service account BigQuery Data Viewer on the export dataset and BigQuery "
            "Job User on the project."
        )
        data = need(
            await self._http.json(
                "POST",
                f"{BIGQUERY}/projects/{self.project}/queries",
                "the billing export",
                access_hint=hint,
                json=body,
                headers=await self._bearer(),
            ),
            dict,
            "the response",
        )
        rows: list[dict[str, Any]] = []
        for _ in range(10_000):
            done = data.get("jobComplete") is not False
            if done:  # rows arrive only once the job is complete
                names = [f.get("name") for f in (data.get("schema") or {}).get("fields") or []]
                for row in data.get("rows") or []:
                    values = [cell.get("v") for cell in row.get("f") or []]
                    rows.append(dict(zip(names, values, strict=False)))
                if not data.get("pageToken"):
                    return rows
            job = need(data.get("jobReference"), dict, "jobReference")
            # The job ID and location go into the URL: accept only what BigQuery issues.
            if not JOB_ID.fullmatch(str(job.get("jobId") or "")) or not LOCATION.fullmatch(
                str(job.get("location") or "US")
            ):
                raise InvalidResponse("BigQuery returned a job reference Cairn could not use.")
            params_: dict[str, Any] = {"timeoutMs": 60_000, "maxResults": 10_000}
            if done:
                params_["pageToken"] = data["pageToken"]
            if job.get("location"):
                params_["location"] = job["location"]
            data = need(
                await self._http.json(
                    "GET",
                    f"{BIGQUERY}/projects/{self.project}/queries/{job.get('jobId')}",
                    "the query results",
                    access_hint=hint,
                    params=params_,
                    headers=await self._bearer(),
                ),
                dict,
                "the response",
            )
        raise InvalidResponse("BigQuery kept returning more pages; stopping.")

    def _window(self, start: date, end: date) -> dict[str, Any]:
        return {
            "start": f"{start.isoformat()} 00:00:00 UTC",
            "end": f"{(end + timedelta(1)).isoformat()} 00:00:00 UTC",
            "services": self.services,
        }

    async def validate(self) -> None:
        today = datetime.now(UTC).date()
        await self._query(
            f"SELECT COUNT(*) AS n FROM `{self.table}` "  # noqa: S608 - table name validated
            "WHERE usage_start_time >= @start AND usage_start_time < @end "
            "AND service.description IN UNNEST(@services)",
            self._window(today - timedelta(7), today - timedelta(1)),
        )

    async def discover(self) -> list[DiscoveredEntity]:
        return []

    async def seats(self) -> None:
        return None

    async def fetch(self, start: date, end: date) -> AsyncIterator[RawRow]:
        last = min(end, datetime.now(UTC).date() - timedelta(1))
        if last < start:
            return
        sql = (
            # The table name is checked against a strict pattern; values are bound parameters.
            "SELECT DATE(usage_start_time) AS day, service.description AS service, "  # noqa: S608
            "sku.description AS sku, project.id AS project, currency, SUM(cost) AS cost, "
            "SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0)) AS credits, "
            "SUM(usage.amount) AS usage_amount, ANY_VALUE(usage.unit) AS usage_unit "
            f"FROM `{self.table}` "
            "WHERE usage_start_time >= @start AND usage_start_time < @end "
            "AND service.description IN UNNEST(@services) "
            "GROUP BY day, service, sku, project, currency"
        )
        for row in await self._query(sql, self._window(start, last)):
            day = date.fromisoformat(str(row["day"])[:10])
            yield RawRow(
                kind="cost",
                day=day,
                key=(row.get("service"), row.get("sku"), row.get("project"), row.get("currency")),
                payload=row,
            )

    async def provider_total(self, start: date, end: date) -> Decimal | None:
        last = min(end, datetime.now(UTC).date() - timedelta(1))
        if last < start:
            return Decimal(0)
        rows = await self._query(
            "SELECT SUM(cost) + SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0)) "  # noqa: S608
            f"AS net FROM `{self.table}` "
            "WHERE usage_start_time >= @start AND usage_start_time < @end "
            "AND service.description IN UNNEST(@services) AND currency = 'USD'",
            self._window(start, last),
        )
        return _decimal(rows[0].get("net")) if rows else Decimal(0)


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value)) if value not in (None, "") else Decimal(0)
    except InvalidOperation:
        return Decimal(0)


def normalize_vertex(kind: str, day: date, payload: dict[str, Any]) -> FactRow:
    gross = _decimal(payload.get("cost"))
    credits = _decimal(payload.get("credits"))
    sku = payload.get("sku") or payload.get("service") or "Vertex AI"
    return FactRow(
        kind="cost",
        day=day,
        line_item=str(sku),
        cost_usd=gross + credits,  # net of credits, as Google computes it
        usd=payload.get("currency") in (None, "USD"),
        extra={
            "service": str(payload.get("service") or ""),
            "project": str(payload.get("project") or ""),
            "gross": str(gross),
            "credits": str(credits),
        },
    )


# ---------------------------------------------------------------- Workspace directory


@dataclass(frozen=True)
class DirectoryRow:
    email: str
    full_name: str | None
    title: str | None
    department: str | None
    active: bool
    external_id: str | None


class GoogleWorkspaceConnector(_GoogleBase):
    provider = "google_workspace"
    includes_today = True
    scope = DIRECTORY_SCOPE

    def __init__(
        self,
        secret: str,
        *,
        config: dict[str, str],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        admin = str(config.get("admin_email") or "").strip()
        if not EMAIL.match(admin):
            raise ConnectorError("Enter the email of a Workspace admin for Cairn to act for.")
        super().__init__(secret, subject=admin, transport=transport)

    async def _page(self, token: str | None) -> dict[str, Any]:
        params: dict[str, Any] = {
            "customer": "my_customer",
            "maxResults": PAGE_SIZE,
            "projection": "full",
            "orderBy": "email",
        }
        if token:
            params["pageToken"] = token
        return need(  # type: ignore[no-any-return]
            await self._http.json(
                "GET",
                DIRECTORY,
                "the user directory",
                access_hint="The admin needs permission to read users.",
                params=params,
                headers=await self._bearer(),
            ),
            dict,
            "the response",
        )

    async def validate(self) -> None:
        await self._page(None)

    async def discover(self) -> list[DiscoveredEntity]:
        return []

    async def seats(self) -> None:
        return None

    async def directory(self) -> list[DirectoryRow]:
        out: list[DirectoryRow] = []
        token: str | None = None
        for _ in range(100_000):
            body = await self._page(token)
            for user in body.get("users") or []:
                if not isinstance(user, dict) or not user.get("primaryEmail"):
                    continue
                orgs = [o for o in user.get("organizations") or [] if isinstance(o, dict)]
                primary = next((o for o in orgs if o.get("primary")), orgs[0] if orgs else {})
                name: dict[str, Any] = user["name"] if isinstance(user.get("name"), dict) else {}
                out.append(
                    DirectoryRow(
                        email=str(user["primaryEmail"]).lower(),
                        full_name=(name.get("fullName") or None),
                        title=(primary.get("title") or None),
                        department=(str(primary.get("department")).strip() or None)
                        if primary.get("department")
                        else None,
                        active=not (user.get("suspended") or user.get("archived")),
                        external_id=str(user["id"]) if user.get("id") else None,
                    )
                )
            token = body.get("nextPageToken")
            if not token:
                return out
        raise InvalidResponse("Google kept returning more pages; stopping.")

    async def fetch(self, start: date, end: date) -> AsyncIterator[RawRow]:
        return
        yield  # pragma: no cover - a directory has no cost or usage rows

    async def provider_total(self, start: date, end: date) -> Decimal | None:
        return None
