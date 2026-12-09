"""OpenAI connector: the organization Costs and Usage APIs, read with an Admin API key.

Endpoints (OpenAI API reference, checked 2026-12-09):
  GET /v1/organization/costs               daily; group_by project_id, line_item, api_key_id
  GET /v1/organization/usage/completions   daily; group_by project_id, api_key_id, model
  GET /v1/organization/projects              projects (include_archived)
  GET /v1/organization/projects/{id}/api_keys
Times are Unix seconds (start inclusive, end exclusive). Costs are `{value: number, currency}`;
the number is parsed from its exact JSON text, never through a float.
"""

from __future__ import annotations

import asyncio
import json
import random
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.core.config import get_settings
from app.integrations.connectors.base import (
    AuthFailed,
    BadRequest,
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

MAX_ATTEMPTS = 5
MAX_RETRY_WAIT_S = 60.0
_sleep = asyncio.sleep  # replaced in tests

COST_GROUPS = ["project_id", "line_item", "api_key_id"]
USAGE_GROUPS = ["project_id", "api_key_id", "model"]


def _ts(day: date) -> int:
    return int(day_start(day).timestamp())


def _day(ts: Any) -> date:
    return datetime.fromtimestamp(int(ts), UTC).date()


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise InvalidResponse(f"OpenAI returned an amount Cairn could not read: {value!r}") from exc


def _retry_after(response: httpx.Response, attempt: int) -> float:
    header = response.headers.get("retry-after")
    if header:
        try:
            return min(float(header), MAX_RETRY_WAIT_S)
        except ValueError:
            pass
    return min(float(2**attempt) + random.uniform(0, 1), MAX_RETRY_WAIT_S)  # noqa: S311 - jitter


class OpenAIConnector:
    provider = "openai"
    includes_today = True

    def __init__(self, api_key: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._secret = api_key  # only for scrubbing provider error messages
        # Endpoints where OpenAI refused grouping by API key for this organization.
        self._no_key_grouping: set[str] = set()
        self._client = httpx.AsyncClient(
            base_url=get_settings().openai_base_url,
            headers={"Authorization": f"Bearer {api_key}", "User-Agent": "Cairn/0.1"},
            timeout=httpx.Timeout(30.0),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        query: list[tuple[str, Any]] = []
        for key, value in params.items():
            if isinstance(value, list):
                query.extend((f"{key}[]", item) for item in value)
            elif value is not None:
                query.append((key, str(value).lower() if isinstance(value, bool) else value))
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = await self._client.get(path, params=query)
            except httpx.TransportError as exc:
                if attempt == MAX_ATTEMPTS - 1:
                    raise ProviderUnavailable("Could not reach OpenAI. Try again shortly.") from exc
                await _sleep(min(2**attempt, MAX_RETRY_WAIT_S))
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == MAX_ATTEMPTS - 1:
                    if response.status_code == 429:
                        raise RateLimited("OpenAI is rate limiting requests. Cairn will retry.")
                    raise ProviderUnavailable(
                        f"OpenAI returned an error ({response.status_code}). Cairn will retry."
                    )
                await _sleep(_retry_after(response, attempt))
                continue
            detail = said = ""
            if response.status_code >= 400:
                try:
                    body: Any = response.json()
                except ValueError:
                    body = None
                said = provider_detail(body, self._secret)
                detail = f"OpenAI said: {said}" if said else ""
            if response.status_code == 400:
                raise BadRequest(
                    with_detail("OpenAI rejected the request (400).", detail), detail=said
                )
            if response.status_code == 401:
                raise AuthFailed(
                    with_detail(
                        "OpenAI rejected the key. Check that it is an Admin key (sk-admin-…) "
                        "and that it has not been revoked.",
                        detail,
                    )
                )
            if response.status_code == 403:
                raise MissingPermission(
                    with_detail(
                        "The key cannot read organization usage. OpenAI requires an Admin key "
                        "created by an organization owner.",
                        detail,
                    )
                )
            if response.status_code >= 400:
                raise ConnectorError(
                    with_detail(f"OpenAI rejected the request ({response.status_code}).", detail)
                )
            try:
                data: dict[str, Any] = json.loads(response.text, parse_float=str)
            except json.JSONDecodeError as exc:
                raise InvalidResponse("OpenAI returned a response Cairn could not read.") from exc
            return data
        raise ProviderUnavailable("OpenAI did not respond.")  # pragma: no cover

    async def _pages(self, path: str, params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        page: str | None = None
        while True:
            data = await self._get(path, {**params, "page": page})
            yield data
            page = data.get("next_page")
            if not data.get("has_more") or not page:
                return

    async def _list(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        after: str | None = None
        while True:
            data = await self._get(path, {**params, "limit": 100, "after": after})
            batch = data.get("data") or []
            items.extend(batch)
            if not data.get("has_more") or not batch:
                return items
            after = data.get("last_id") or batch[-1].get("id")

    async def validate(self) -> None:
        today = datetime.now(UTC).date()
        await self._get(
            "/organization/costs",
            {"start_time": _ts(today - timedelta(days=1)), "bucket_width": "1d", "limit": 1},
        )

    async def discover(self) -> list[DiscoveredEntity]:
        entities: list[DiscoveredEntity] = []
        projects = await self._list("/organization/projects", {"include_archived": True})
        for project in projects:
            pid = str(project["id"])
            entities.append(
                DiscoveredEntity(
                    kind="project",
                    external_id=pid,
                    name=str(project.get("name") or pid),
                    status=project.get("status"),
                )
            )
            for key in await self._list(f"/organization/projects/{pid}/api_keys", {}):
                redacted = str(key.get("redacted_value") or "")
                entities.append(
                    DiscoveredEntity(
                        kind="api_key",
                        external_id=str(key["id"]),
                        name=str(key.get("name") or key["id"]),
                        parent_external_id=pid,
                        hint=redacted[-4:] if redacted else None,
                    )
                )
        return entities

    async def _grouped(
        self, path: str, window: dict[str, Any], groups: list[str]
    ) -> AsyncIterator[tuple[list[str], dict[str, Any]]]:
        """Pages grouped by `groups`. Some organizations cannot group by API key; OpenAI then
        answers 400 naming api_key_id, and Cairn asks again without it (totals are unchanged,
        only the per-key split is lost). The refusal is remembered for the rest of the sync."""
        if path in self._no_key_grouping:
            groups = [g for g in groups if g != "api_key_id"]
        started = False
        try:
            async for page in self._pages(path, {**window, "group_by": groups, "limit": 31}):
                started = True
                yield groups, page
        except BadRequest as exc:
            if started or "api_key_id" not in groups or "api_key_id" not in exc.detail:
                raise
            self._no_key_grouping.add(path)
            async for item in self._grouped(path, window, groups):
                yield item

    @property
    def key_grouping_unavailable(self) -> bool:
        return bool(self._no_key_grouping)

    async def fetch(self, start: date, end: date) -> AsyncIterator[RawRow]:
        now = datetime.now(UTC)
        for first, last in chunks(start, end):
            end_ts = min(int(day_start(last + timedelta(days=1)).timestamp()), int(now.timestamp()))
            window = {"start_time": _ts(first), "end_time": end_ts, "bucket_width": "1d"}
            async for groups, page in self._grouped("/organization/costs", window, COST_GROUPS):
                for bucket in page.get("data") or []:
                    day = _day(bucket["start_time"])
                    for result in bucket.get("results") or []:
                        yield RawRow(
                            kind="cost",
                            day=day,
                            key=tuple(result.get(g) for g in groups),
                            payload={
                                "start_time": bucket["start_time"],
                                "end_time": bucket["end_time"],
                                **result,
                            },
                        )
            async for groups, page in self._grouped(
                "/organization/usage/completions", window, USAGE_GROUPS
            ):
                for bucket in page.get("data") or []:
                    day = _day(bucket["start_time"])
                    for result in bucket.get("results") or []:
                        yield RawRow(
                            kind="usage",
                            day=day,
                            key=(*(result.get(g) for g in groups), "completions"),
                            payload={
                                "start_time": bucket["start_time"],
                                "end_time": bucket["end_time"],
                                **result,
                            },
                        )

    async def seats(self) -> None:
        return None  # billed per use, not per seat

    async def provider_total(self, start: date, end: date) -> Decimal:
        total = Decimal(0)
        now = datetime.now(UTC)
        for first, last in chunks(start, end):
            end_ts = min(int(day_start(last + timedelta(days=1)).timestamp()), int(now.timestamp()))
            async for page in self._pages(
                "/organization/costs",
                {"start_time": _ts(first), "end_time": end_ts, "bucket_width": "1d", "limit": 31},
            ):
                for bucket in page.get("data") or []:
                    for result in bucket.get("results") or []:
                        amount = result.get("amount") or {}
                        if str(amount.get("currency", "usd")).lower() == "usd":
                            total += _decimal(amount.get("value", 0))
        return total


def normalize(kind: str, day: date, payload: dict[str, Any]) -> FactRow:
    project = payload.get("project_id")
    api_key = payload.get("api_key_id")
    if kind == "cost":
        amount = payload.get("amount") or {}
        currency = str(amount.get("currency") or "usd").lower()
        line_item = payload.get("line_item")
        model = payload.get("model")
        if not model and isinstance(line_item, str) and ", " in line_item:
            model = line_item.split(", ", 1)[0]
        return FactRow(
            kind="cost",
            day=day,
            scope_kind="project" if project else None,
            scope_id=project,
            api_key_id=api_key,
            model=canonical_model(model),
            line_item=line_item,
            cost_usd=_decimal(amount.get("value", 0)),
            usd=currency == "usd",
            extra={"currency": currency},
        )
    cached = to_int(payload.get("input_cached_tokens"))
    uncached = payload.get("input_uncached_tokens")
    input_tokens = (
        to_int(uncached) if uncached is not None else to_int(payload.get("input_tokens")) - cached
    )
    return FactRow(
        kind="usage",
        day=day,
        scope_kind="project" if project else None,
        scope_id=project,
        api_key_id=api_key,
        model=canonical_model(payload.get("model")),
        input_tokens=max(input_tokens, 0),
        output_tokens=to_int(payload.get("output_tokens")),
        cache_read_tokens=cached,
        cache_write_tokens=to_int(payload.get("input_cache_write_tokens")),
        requests=to_int(payload.get("num_model_requests")),
    )
