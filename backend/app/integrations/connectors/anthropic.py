"""Anthropic connector: the Usage and Cost Analytics API (beta), read with an Admin API key.

Uses the official SDK (`client.beta.organization.analytics.usage|cost.list`), which sends the
`analytics-usage-cost-2026-08-24` beta header and pages through results. Documented limits
(platform.claude.com/docs/en/manage-claude/usage-cost-analytics-api, checked 2026-12-09):
- `starting_at` on or after 2026-01-01 and within the last 365 days; at most 31 days per request;
  `ending_at` is required with `time_bucket_width`.
- Cost `amount` is a decimal string in **cents** ("41280.000000" is $412.80).
- Data typically lands within 4 hours and can take up to 24; `data_refreshed_at` marks the end
  of complete data.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import anthropic
import httpx2
from anthropic import AsyncAnthropic

from app.core.config import get_settings
from app.integrations.connectors.base import (
    AuthFailed,
    ConnectorError,
    DiscoveredEntity,
    FactRow,
    InvalidResponse,
    MissingPermission,
    ProviderUnavailable,
    RateLimited,
    RawRow,
    chunks,
    day_start,
    provider_detail,
    to_int,
    with_detail,
)
from app.integrations.normalize import canonical_model

EARLIEST = date(2026, 1, 1)
LOOKBACK_DAYS = 364
COST_GROUPS: list[Any] = ["workspace_id", "api_key_id", "model", "cost_type", "token_type"]
USAGE_GROUPS: list[Any] = ["workspace_id", "api_key_id", "model"]
CENTS = Decimal(100)


def _usd_from_cents(value: Any) -> Decimal:
    try:
        return Decimal(str(value)) / CENTS
    except (InvalidOperation, ValueError) as exc:
        raise InvalidResponse(
            f"Anthropic returned an amount Cairn could not read: {value!r}"
        ) from exc


class AnthropicConnector:
    provider = "anthropic"
    includes_today = False

    def __init__(self, api_key: str, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._secret = api_key  # only for scrubbing provider error messages
        http_client = httpx2.AsyncClient(transport=transport) if transport else None
        self._client = AsyncAnthropic(
            api_key=api_key,
            base_url=get_settings().anthropic_base_url,
            max_retries=4,
            timeout=30.0,
            http_client=http_client,
            default_headers={"User-Agent": "Cairn/0.1"},
        )
        self.data_refreshed_at: datetime | None = None

    async def aclose(self) -> None:
        await self._client.close()

    def _translate(self, exc: Exception) -> ConnectorError:
        detail = ""
        if isinstance(exc, anthropic.APIStatusError):
            detail = provider_detail(exc.body, self._secret)
            detail = f"Anthropic said: {detail}" if detail else ""
        if isinstance(exc, anthropic.AuthenticationError):
            return AuthFailed(
                with_detail(
                    "Anthropic rejected the key. Check that it is an Admin key (sk-ant-admin…) "
                    "and that it has not been revoked or expired.",
                    detail,
                )
            )
        if isinstance(exc, anthropic.PermissionDeniedError):
            return MissingPermission(
                with_detail(
                    "The key cannot read usage and cost. Anthropic requires an Admin API key "
                    "for a Claude Console organization.",
                    detail,
                )
            )
        if isinstance(exc, anthropic.RateLimitError):
            return RateLimited("Anthropic is rate limiting requests. Cairn will retry.")
        if isinstance(exc, anthropic.APIConnectionError):
            return ProviderUnavailable("Could not reach Anthropic. Try again shortly.")
        if isinstance(exc, anthropic.APIStatusError):
            if exc.status_code >= 500:
                return ProviderUnavailable(
                    f"Anthropic returned an error ({exc.status_code}). Cairn will retry."
                )
            return ConnectorError(
                with_detail(f"Anthropic rejected the request ({exc.status_code}).", detail)
            )
        return InvalidResponse("Anthropic returned a response Cairn could not read.")

    @staticmethod
    def _bounds(first: date, last: date) -> tuple[datetime, datetime] | None:
        """Request bounds for whole UTC days. Daily buckets round `ending_at` down to midnight,
        so every request (grouped or not) ends at the last midnight: reconciliation then
        compares exactly the days the facts cover. Today's partial day is read tomorrow."""
        today = datetime.now(UTC).date()
        floor = max(EARLIEST, today - timedelta(days=LOOKBACK_DAYS))
        start = day_start(max(first, floor))
        end = min(day_start(last + timedelta(days=1)), day_start(today))
        return (start, end) if end > start else None

    async def validate(self) -> None:
        now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        try:
            async for _ in self._client.beta.organization.analytics.cost.list(
                starting_at=now - timedelta(days=1), ending_at=now, limit=1
            ):
                break
        except anthropic.AnthropicError as exc:
            raise self._translate(exc) from exc

    async def discover(self) -> list[DiscoveredEntity]:
        entities: list[DiscoveredEntity] = []
        org = self._client.beta.organization
        try:
            async for ws in org.workspaces.list(include_archived=True, include_default=True):
                entities.append(
                    DiscoveredEntity(
                        kind="workspace",
                        external_id=ws.id,
                        name=ws.name or ws.id,
                        status="archived" if getattr(ws, "archived_at", None) else "active",
                    )
                )
            async for key in org.api_keys.list(limit=100):
                scope = key.scope
                parent = getattr(scope, "workspace_id", None)
                entities.append(
                    DiscoveredEntity(
                        kind="api_key",
                        external_id=key.id,
                        name=key.name or key.id,
                        parent_external_id=parent,
                        status=key.status,
                        hint=(key.partial_key_hint or "")[-4:] or None,
                    )
                )
        except anthropic.AnthropicError as exc:
            raise self._translate(exc) from exc
        return entities

    def _note_refresh(self, page: Any) -> None:
        refreshed = getattr(page, "data_refreshed_at", None)
        if isinstance(refreshed, datetime):
            if self.data_refreshed_at is None or refreshed < self.data_refreshed_at:
                self.data_refreshed_at = refreshed

    async def fetch(self, start: date, end: date) -> AsyncIterator[RawRow]:
        analytics = self._client.beta.organization.analytics
        for first, last in chunks(start, end):
            bounds = self._bounds(first, last)
            if bounds is None:
                continue
            starting_at, ending_at = bounds
            try:
                cost_pages = await analytics.cost.list(
                    starting_at=starting_at,
                    ending_at=ending_at,
                    time_bucket_width="1d",
                    group_by=COST_GROUPS,
                    limit=1000,
                )
                async for page in cost_pages.iter_pages():
                    self._note_refresh(page)
                    for item in page.data:
                        payload = item.model_dump(mode="json")
                        group = payload.get("group") or {}
                        yield RawRow(
                            kind="cost",
                            day=item.starting_at.astimezone(UTC).date(),
                            key=tuple(group.get(g) for g in COST_GROUPS),
                            payload=payload,
                        )
                usage_pages = await analytics.usage.list(
                    starting_at=starting_at,
                    ending_at=ending_at,
                    time_bucket_width="1d",
                    group_by=USAGE_GROUPS,
                    limit=1000,
                )
                async for usage_page in usage_pages.iter_pages():
                    self._note_refresh(usage_page)
                    for usage_item in usage_page.data:
                        payload = usage_item.model_dump(mode="json")
                        group = payload.get("group") or {}
                        yield RawRow(
                            kind="usage",
                            day=usage_item.starting_at.astimezone(UTC).date(),
                            key=tuple(group.get(g) for g in USAGE_GROUPS),
                            payload=payload,
                        )
            except anthropic.AnthropicError as exc:
                raise self._translate(exc) from exc

    async def seats(self) -> None:
        return None  # billed per use, not per seat

    async def provider_total(self, start: date, end: date) -> Decimal:
        total = Decimal(0)
        for first, last in chunks(start, end):
            bounds = self._bounds(first, last)
            if bounds is None:
                continue
            try:
                async for item in self._client.beta.organization.analytics.cost.list(
                    starting_at=bounds[0], ending_at=bounds[1], limit=1000
                ):
                    if item.cost.currency.upper() == "USD":
                        total += _usd_from_cents(item.cost.amount)
            except anthropic.AnthropicError as exc:
                raise self._translate(exc) from exc
        return total


def normalize(kind: str, day: date, payload: dict[str, Any]) -> FactRow:
    group = payload.get("group") or {}
    workspace = group.get("workspace_id")
    api_key = group.get("api_key_id")
    model = canonical_model(group.get("model"))
    if kind == "cost":
        cost = payload.get("cost") or {}
        currency = str(cost.get("currency") or "USD").upper()
        cost_type = group.get("cost_type")
        token_type = group.get("token_type")
        line_item = ", ".join(str(p) for p in (cost_type, token_type) if p) or None
        return FactRow(
            kind="cost",
            day=day,
            scope_kind="workspace" if workspace else None,
            scope_id=workspace,
            api_key_id=api_key,
            model=model,
            line_item=line_item,
            cost_usd=_usd_from_cents(cost.get("amount", "0")),
            usd=currency == "USD",
            extra={"currency": currency},
        )
    usage = payload.get("usage") or {}
    creation = usage.get("cache_creation") or {}
    return FactRow(
        kind="usage",
        day=day,
        scope_kind="workspace" if workspace else None,
        scope_id=workspace,
        api_key_id=api_key,
        model=model,
        input_tokens=to_int(usage.get("uncached_input_tokens")),
        output_tokens=to_int(usage.get("output_tokens")),
        cache_read_tokens=to_int(usage.get("cache_read_input_tokens")),
        cache_write_tokens=to_int(creation.get("ephemeral_1h_input_tokens"))
        + to_int(creation.get("ephemeral_5m_input_tokens")),
        requests=to_int(usage.get("requests")),
    )
