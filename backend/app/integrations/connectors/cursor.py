"""Cursor (renamed Grok Build on 2026-11-30; the API host is unchanged): seats, per-user
daily activity, and on-demand charges for one team.

Endpoints (Admin API docs, now at docs.grok.com/build/agents-window/account/teams/admin-api,
checked 2026-12-09). Base https://api.cursor.com, Basic auth with the key as the username:
  GET  /teams/members              teamMembers[]: id, email, name, role, isRemoved
  POST /teams/daily-usage-data     startDate/endDate in epoch ms, at most 30 days; page and
                                   pageSize return every member with isActive. 20 req/min.
  GET  /v2/teams/billing-items     startTime (inclusive) / endTime (exclusive), RFC 3339,
                                   at most 31 days; cursor paging, pageSize <= 500; amounts
                                   are USD decimal strings (pricing.contracted). 60 req/min.

People are joined by email: daily usage reports a numeric userId and the other endpoints a
"user_..." id, and the docs do not say how the two map.

Money: only on-demand usage and adjustments are costs. Included usage is paid for by the seat
price, which the customer enters as a subscription; counting it too would double-count.
Credits and free usage cost nothing. Cursor offers no total for an arbitrary window, so
there is nothing independent to reconcile against.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.integrations.connectors.base import (
    DiscoveredEntity,
    FactRow,
    InvalidResponse,
    RawRow,
    SeatRow,
    chunks,
    day_start,
)
from app.integrations.connectors.http import Http, need

BASE_URL = "https://api.cursor.com"
USAGE_MAX_DAYS = 30
BILLING_MAX_DAYS = 31
PAGE_SIZE = 100
BILLING_PAGE_SIZE = 500
LAST_ACTIVE_LOOKBACK_DAYS = 90
ACCESS_HINT = "Use an Admin API key created by a team admin (Settings, Advanced, Admin API Keys)."


def _ms(day: date) -> int:
    return int(day_start(day).timestamp() * 1000)


def _rfc3339(day: date) -> str:
    return day_start(day).strftime("%Y-%m-%dT%H:%M:%SZ")


def _int(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _row_day(row: dict[str, Any]) -> date | None:
    value = row.get("day")
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            pass
    ms = row.get("date")
    if isinstance(ms, int | float) and not isinstance(ms, bool):
        return datetime.fromtimestamp(ms / 1000, UTC).date()
    return None


class CursorConnector:
    provider = "cursor"
    includes_today = False  # complete UTC days only

    def __init__(self, key: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = Http(
            "Cursor",
            secrets=[key],
            transport=transport,
            base_url=BASE_URL,
            auth=httpx.BasicAuth(key, ""),
            headers={"Accept": "application/json"},
        )
        self._daily_cache: dict[tuple[date, date], list[dict[str, Any]]] = {}

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _members(self) -> list[dict[str, Any]]:
        body = await self._http.json(
            "GET", "/teams/members", "the team's members", access_hint=ACCESS_HINT
        )
        members = need(need(body, dict, "the response").get("teamMembers"), list, "teamMembers")
        return [m for m in members if isinstance(m, dict)]

    async def validate(self) -> None:
        await self._members()

    async def discover(self) -> list[DiscoveredEntity]:
        return []

    async def _daily_chunk(self, start: date, end: date) -> list[dict[str, Any]]:
        if (start, end) in self._daily_cache:
            return self._daily_cache[(start, end)]
        rows: list[dict[str, Any]] = []
        page = 1
        while True:
            body = need(
                await self._http.json(
                    "POST",
                    "/teams/daily-usage-data",
                    "daily usage",
                    access_hint=ACCESS_HINT,
                    json={
                        "startDate": _ms(start),
                        "endDate": _ms(end + timedelta(days=1)) - 1,
                        "page": page,
                        "pageSize": PAGE_SIZE,
                    },
                ),
                dict,
                "the response",
            )
            rows += [r for r in need(body.get("data"), list, "data") if isinstance(r, dict)]
            pagination = body.get("pagination")
            if not isinstance(pagination, dict) or not pagination.get("hasNextPage"):
                break
            page += 1
            if page > 10_000:
                raise InvalidResponse("Cursor kept returning more pages; stopping.")
        self._daily_cache[(start, end)] = rows
        return rows

    async def _daily(self, start: date, end: date) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for a, b in chunks(start, end, USAGE_MAX_DAYS):
            out += await self._daily_chunk(a, b)
        return out

    async def seats(self) -> list[SeatRow]:
        today = datetime.now(UTC).date()
        last_active: dict[str, date] = {}
        for row in await self._daily(
            today - timedelta(LAST_ACTIVE_LOOKBACK_DAYS), today - timedelta(1)
        ):
            email = str(row.get("email") or "").lower()
            day = _row_day(row)
            if email and day and normalize_user_day(row)["active"]:
                last_active[email] = max(day, last_active.get(email, day))
        out = []
        for m in await self._members():
            email = str(m.get("email") or "").strip()
            if not email or m.get("isRemoved"):
                continue
            seen = last_active.get(email.lower())
            out.append(
                SeatRow(
                    external_user_id=email.lower(),
                    user_login=email,
                    plan_type=str(m.get("role")) if m.get("role") else None,
                    last_activity_at=day_start(seen) if seen else None,
                    last_activity_editor="Cursor" if seen else None,
                )
            )
        return out

    async def _billing(self, start: date, end: date) -> AsyncIterator[dict[str, Any]]:
        for a, b in chunks(start, end, BILLING_MAX_DAYS):
            params: dict[str, Any] = {
                "startTime": _rfc3339(a),
                "endTime": _rfc3339(b + timedelta(days=1)),
                "pageSize": BILLING_PAGE_SIZE,
            }
            for _ in range(100_000):
                body = need(
                    await self._http.json(
                        "GET",
                        "/v2/teams/billing-items",
                        "billing items",
                        access_hint=ACCESS_HINT + " The key needs a read:* or admin:* scope.",
                        params=params,
                    ),
                    dict,
                    "the response",
                )
                for item in need(body.get("data"), list, "data"):
                    if isinstance(item, dict):
                        yield item
                pagination = body.get("pagination")
                cursor = pagination.get("nextCursor") if isinstance(pagination, dict) else None
                if not (isinstance(pagination, dict) and pagination.get("hasMore") and cursor):
                    break
                params = {**params, "cursor": cursor}

    async def fetch(self, start: date, end: date) -> AsyncIterator[RawRow]:
        last = min(end, datetime.now(UTC).date() - timedelta(1))
        if last < start:
            return
        for row in await self._daily(start, last):
            day, email = _row_day(row), str(row.get("email") or "").lower()
            if day and email and start <= day <= last:
                yield RawRow(kind="user_day", day=day, key=(email,), payload=row)
        # One cost row per day, product, usage type, charge category, model and currency.
        groups: dict[tuple[Any, ...], dict[str, Any]] = {}
        meters: dict[tuple[Any, ...], dict[str, Decimal]] = defaultdict(
            lambda: defaultdict(Decimal)
        )
        async for item in self._billing(start, last):
            try:
                when = datetime.fromisoformat(str(item.get("eventTime")).replace("Z", "+00:00"))
            except ValueError as exc:
                raise InvalidResponse(
                    "Cursor returned a billing item without a valid time."
                ) from exc
            day = when.astimezone(UTC).date()
            if not start <= day <= last:
                continue
            pricing = _dict(item.get("pricing"))
            extras = _dict(item.get("displayExtras"))
            key = (
                day,
                item.get("product"),
                item.get("usageType"),
                item.get("chargeCategory"),
                extras.get("model"),
                pricing.get("currency"),
            )
            try:
                amount = Decimal(str(pricing.get("contracted") or "0"))
            except InvalidOperation as exc:
                raise InvalidResponse(
                    "Cursor returned a billing amount Cairn could not read."
                ) from exc
            group = groups.setdefault(key, {"contracted": Decimal(0), "items": 0})
            group["contracted"] += amount
            group["items"] += 1
            usage = _dict(item.get("usage"))
            for meter, value in usage.items():
                try:
                    meters[key][str(meter)] += Decimal(str(value))
                except InvalidOperation:
                    continue
        for key, group in groups.items():
            day, product, usage_type, category, model, currency = key
            yield RawRow(
                kind="cost",
                day=day,
                key=tuple(None if v is None else str(v) for v in key[1:]),
                payload={
                    "product": product,
                    "usageType": usage_type,
                    "chargeCategory": category,
                    "model": model,
                    "currency": currency,
                    "contracted": str(group["contracted"]),
                    "items": group["items"],
                    "usage": {m: str(v) for m, v in meters[key].items()},
                },
            )

    async def provider_total(self, start: date, end: date) -> Decimal | None:
        return None  # no independent total for an arbitrary window


def _token_slot(meter: str) -> str | None:
    m = meter.lower()
    if "token" not in m:
        return None
    if "cache" in m and "read" in m:
        return "cache_read_tokens"
    if "cache" in m and ("write" in m or "creation" in m):
        return "cache_write_tokens"
    if "prompt" in m or "input" in m:
        return "input_tokens"
    if "completion" in m or "output" in m:
        return "output_tokens"
    return None


def normalize(kind: str, day: date, payload: dict[str, Any]) -> FactRow:
    """One aggregated billing row. Only on-demand usage and adjustments are costs."""
    category = payload.get("chargeCategory")
    usage_type = payload.get("usageType")
    chargeable = category == "adjustment" or (category == "usage" and usage_type == "on_demand")
    try:
        contracted = Decimal(str(payload.get("contracted") or "0"))
    except InvalidOperation:
        contracted = Decimal(0)
    counts = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "requests": 0,
    }
    extra: dict[str, str] = {}
    usage = _dict(payload.get("usage"))
    for meter, value in usage.items():
        slot = "requests" if str(meter).lower() == "requests" else _token_slot(str(meter))
        try:
            amount = int(Decimal(str(value)))
        except (InvalidOperation, ValueError):
            continue
        if slot:
            counts[slot] += amount
        else:
            extra[str(meter)] = str(value)
    if not chargeable and contracted:
        extra["not_charged_usd"] = str(contracted)  # included in seats, credits or free
    product = payload.get("product") or "cursor"
    return FactRow(
        kind="cost",
        day=day,
        model=str(payload["model"]) if payload.get("model") else None,
        line_item=f"{product}, {usage_type or 'usage'}",
        cost_usd=contracted if chargeable else Decimal(0),
        usd=payload.get("currency") in (None, "USD"),
        input_tokens=counts["input_tokens"],
        output_tokens=counts["output_tokens"],
        cache_read_tokens=counts["cache_read_tokens"],
        cache_write_tokens=counts["cache_write_tokens"],
        requests=counts["requests"],
        extra=extra,
    )


def normalize_user_day(payload: dict[str, Any]) -> dict[str, Any]:
    """Columns of user_activity_daily for one daily-usage row."""
    chat = _int(payload.get("chatRequests"))
    agent = _int(payload.get("agentRequests")) + _int(payload.get("composerRequests"))
    cmdk = _int(payload.get("cmdkUsages"))
    bugbot = _int(payload.get("bugbotUsages"))
    tabs_accepted = _int(payload.get("totalTabsAccepted"))
    accepts = _int(payload.get("totalAccepts"))
    generations = _int(payload.get("totalTabsShown")) + _int(payload.get("totalApplies"))
    activity = chat + agent + cmdk + bugbot + tabs_accepted + accepts + generations
    is_active = payload.get("isActive")
    active = bool(is_active) if isinstance(is_active, bool) else activity > 0
    features = {
        "Tab": tabs_accepted,
        "Chat": chat,
        "Agent": agent,
        "Cmd+K": cmdk,
        "Bugbot": bugbot,
    }
    model = payload.get("mostUsedModel")
    email = str(payload.get("email") or "")
    return {
        "external_user_id": email.lower(),
        "user_login": email,
        "active": active,
        "interactions": chat + agent + cmdk + bugbot,
        "code_generations": generations,
        "code_acceptances": tabs_accepted + accepts,
        "loc_suggested": _int(payload.get("totalLinesAdded")),
        "loc_added": _int(payload.get("acceptedLinesAdded")),
        "used_chat": chat > 0,
        "used_agent": agent > 0,
        "used_cli": False,
        "features": {k: v for k, v in features.items() if v > 0},
        "ides": {"Cursor": 1} if active else {},
        "models": {str(model): 1} if model and active else {},
        "ai_credits": None,
    }
