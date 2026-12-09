"""Azure OpenAI / AI Foundry: daily cost by resource group from Azure Cost Management, read
with a service principal. BETA: not yet tested against a real Azure subscription.

How it connects (Microsoft Learn, checked 2026-12-09):
  Token: POST https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token with client_id,
  client_secret, grant_type=client_credentials and scope=https://management.azure.com/.default
  Query: POST https://management.azure.com/{scope}/providers/Microsoft.CostManagement/query
  with type "Usage", timeframe "Custom", Daily granularity, Sum of PreTaxCost, grouped by
  ResourceGroup and filtered on ResourceType. Rows come back as columns + rows, with
  UsageDate as a YYYYMMDD number and a Currency column; nextLink pages.

Not stated in the docs, so left to the customer to confirm: which resource type or meter Azure
OpenAI costs appear under (default: microsoft.cognitiveservices/accounts, editable), the RBAC
role needed (Cost Management Reader is the usual one), and the maximum range per query (Cairn
asks for at most 31 days at a time). Amounts in another currency are held out, never converted.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.integrations.connectors.base import (
    AuthFailed,
    ConnectorError,
    DiscoveredEntity,
    FactRow,
    InvalidResponse,
    RawRow,
    chunks,
)
from app.integrations.connectors.http import Http, need

LOGIN = "https://login.microsoftonline.com"
ARM = "https://management.azure.com"
API_VERSION = "2025-03-01"
MAX_DAYS = 31
DEFAULT_RESOURCE_TYPE = "microsoft.cognitiveservices/accounts"
GUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
SCOPE = re.compile(rf"^subscriptions/{GUID}(/resourceGroups/[\w.()-]{{1,90}})?$")
TENANT = re.compile(rf"^({GUID}|[A-Za-z0-9.-]{{3,253}})$")
ACCESS_HINT = "Give the app registration the Cost Management Reader role on that scope."


def parse_app(secret: str, config: dict[str, str]) -> dict[str, str]:
    """The app registration: tenant and client IDs from the settings, the secret encrypted."""
    out = {
        "tenant_id": str(config.get("tenant_id") or "").strip(),
        "client_id": str(config.get("client_id") or "").strip(),
        "client_secret": secret.strip(),
    }
    if not TENANT.match(out["tenant_id"]) or not re.fullmatch(GUID, out["client_id"]):
        raise ConnectorError("Enter the directory (tenant) ID and the application (client) ID.")
    if len(out["client_secret"]) < 8:
        raise ConnectorError("Enter the client secret value (not its ID).")
    return out


class AzureOpenAIConnector:
    provider = "azure_openai"
    includes_today = False

    def __init__(
        self,
        secret: str,
        *,
        config: dict[str, str],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._creds = parse_app(secret, config)
        scope = str(config.get("scope") or "").strip().strip("/")
        if not SCOPE.match(scope):
            raise ConnectorError(
                "Enter the scope as subscriptions/<subscription ID>, optionally followed by "
                "/resourceGroups/<name>."
            )
        self.scope = scope
        self.resource_type = (config.get("resource_type") or DEFAULT_RESOURCE_TYPE).strip().lower()
        self._http = Http("Azure", secrets=[self._creds["client_secret"]], transport=transport)
        self._token: str | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _bearer(self) -> str:
        if self._token:
            return self._token
        response = await self._http.send(
            "POST",
            f"{LOGIN}/{self._creds['tenant_id']}/oauth2/v2.0/token",
            data={
                "client_id": self._creds["client_id"],
                "client_secret": self._creds["client_secret"],
                "grant_type": "client_credentials",
                "scope": f"{ARM}/.default",
            },
        )
        if response.status_code in (400, 401):
            raise AuthFailed(
                "Microsoft Entra ID rejected the app credentials. Check the tenant ID, client ID "
                "and secret, and that the secret has not expired. " + self._http.said(response)
            )
        self._http.check(response, "a token")
        token = need(response.json(), dict, "the token response").get("access_token")
        self._token = need(token, str, "access_token")
        self._http.secrets.append(self._token)
        return self._token

    def _body(self, start: date, end: date, grouped: bool) -> dict[str, Any]:
        dataset: dict[str, Any] = {
            "granularity": "Daily",
            "aggregation": {"totalCost": {"name": "PreTaxCost", "function": "Sum"}},
            "filter": {
                "dimensions": {
                    "name": "ResourceType",
                    "operator": "In",
                    "values": [self.resource_type],
                }
            },
        }
        if grouped:
            dataset["grouping"] = [{"type": "Dimension", "name": "ResourceGroup"}]
        return {
            "type": "Usage",
            "timeframe": "Custom",
            "timePeriod": {
                "from": f"{start.isoformat()}T00:00:00+00:00",
                "to": f"{end.isoformat()}T23:59:59+00:00",
            },
            "dataset": dataset,
        }

    async def _query(self, start: date, end: date, grouped: bool) -> AsyncIterator[dict[str, Any]]:
        url: str | None = (
            f"{ARM}/{self.scope}/providers/Microsoft.CostManagement/query?api-version={API_VERSION}"
        )
        body = self._body(start, end, grouped)
        pages = 0
        while url:
            data = await self._http.json(
                "POST",
                url,
                "cost data for that scope",
                access_hint=ACCESS_HINT,
                json=body,
                headers={"Authorization": f"Bearer {await self._bearer()}"},
            )
            if data is None:  # 204: nothing to report
                return
            props = need(need(data, dict, "the response").get("properties"), dict, "properties")
            columns = [c.get("name") for c in need(props.get("columns"), list, "columns")]
            for row in need(props.get("rows"), list, "rows"):
                if isinstance(row, list) and len(row) == len(columns):
                    yield dict(zip(columns, row, strict=True))
            url = props.get("nextLink") or None
            # The bearer token goes wherever nextLink points, so only ever to Azure's own host.
            if url is not None and not (
                isinstance(url, str) and url.startswith(f"{ARM}/") and "@" not in url.split("?")[0]
            ):
                raise InvalidResponse("Azure returned a next-page link to an unexpected host.")
            pages += 1
            if pages > 1000:
                raise InvalidResponse("Azure kept returning more pages; stopping.")

    async def validate(self) -> None:
        today = datetime.now(UTC).date()
        async for _ in self._query(today - timedelta(7), today - timedelta(1), grouped=False):
            break

    async def discover(self) -> list[DiscoveredEntity]:
        return []

    async def seats(self) -> None:
        return None

    async def fetch(self, start: date, end: date) -> AsyncIterator[RawRow]:
        last = min(end, datetime.now(UTC).date() - timedelta(1))
        for a, b in chunks(start, last, MAX_DAYS):
            async for row in self._query(a, b, grouped=True):
                day = _usage_date(row.get("UsageDate"))
                if day is None:
                    raise InvalidResponse("Azure returned a row without a usage date.")
                group = row.get("ResourceGroup") or None
                currency = row.get("Currency")
                yield RawRow(
                    kind="cost",
                    day=day,
                    key=(str(group) if group else None, str(currency) if currency else None),
                    payload={
                        "resource_group": group,
                        "cost": str(row.get("PreTaxCost")),
                        "currency": currency,
                        "resource_type": self.resource_type,
                    },
                )

    async def provider_total(self, start: date, end: date) -> Decimal | None:
        last = min(end, datetime.now(UTC).date() - timedelta(1))
        total = Decimal(0)
        for a, b in chunks(start, last, MAX_DAYS):
            async for row in self._query(a, b, grouped=False):
                if row.get("Currency") in (None, "USD"):
                    total += _decimal(row.get("PreTaxCost"))
        return total


def _usage_date(value: Any) -> date | None:
    text = str(value or "")
    if re.fullmatch(r"\d{8}", text):
        return date(int(text[:4]), int(text[4:6]), int(text[6:]))
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value)) if value is not None else Decimal(0)
    except InvalidOperation:
        return Decimal(0)


def normalize(kind: str, day: date, payload: dict[str, Any]) -> FactRow:
    group = payload.get("resource_group")
    return FactRow(
        kind="cost",
        day=day,
        line_item=f"resource group {group}" if group else "Azure OpenAI",
        cost_usd=_decimal(payload.get("cost")),
        usd=payload.get("currency") in (None, "USD"),
        extra={"resource_type": str(payload.get("resource_type") or "")},
    )
