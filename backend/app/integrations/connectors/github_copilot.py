"""GitHub Copilot: seats and per-user daily activity for one GitHub organization.

Endpoints (GitHub REST docs, API version 2026-03-10, checked 2026-12-09):
  GET /orgs/{org}/copilot/billing                       seat summary (used to validate access)
  GET /orgs/{org}/copilot/billing/seats                 seats; page/per_page (max 100)
  GET /orgs/{org}/copilot/metrics/reports/users-1-day   ?day=YYYY-MM-DD -> download_links

Report files are NDJSON, one record per user per day, behind short-lived signed URLs. Those
URLs are fetched WITHOUT the GitHub token: they point at storage hosts, which must never
receive it. Reports exist from 2025-10-10 and reach back about one year.

Copilot reports seats and activity, not money: this connector has no cost rows and nothing
to reconcile in dollars. Seat cost arrives with subscriptions (Phase 7).
"""

from __future__ import annotations

import asyncio
import json
import random
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings
from app.integrations.connectors.base import (
    AuthFailed,
    BadRequest,
    ConnectorError,
    DiscoveredEntity,
    InvalidResponse,
    MissingPermission,
    ProviderUnavailable,
    RateLimited,
    RawRow,
    SeatRow,
    provider_detail,
    with_detail,
)

API_VERSION = "2026-03-10"
EARLIEST = date(2025, 10, 10)
LOOKBACK_DAYS = 364
MAX_ATTEMPTS = 5
MAX_RETRY_WAIT_S = 60.0
# A window this long with no report at all means metrics are not available, not "no use".
MIN_DAYS_TO_TRUST_EMPTY = 3

_sleep = asyncio.sleep  # replaced in tests


def _parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _wait(response: httpx.Response, attempt: int) -> float:
    retry_after = response.headers.get("retry-after")
    if retry_after:
        try:
            return min(float(retry_after), MAX_RETRY_WAIT_S)
        except ValueError:
            pass
    reset = response.headers.get("x-ratelimit-reset")
    if reset and reset.isdigit():
        return min(max(float(reset) - datetime.now(UTC).timestamp(), 1.0), MAX_RETRY_WAIT_S)
    return min(float(2**attempt) + random.uniform(0, 1), MAX_RETRY_WAIT_S)  # noqa: S311


class GitHubCopilotConnector:
    provider = "github_copilot"
    includes_today = False  # daily reports cover complete UTC days

    def __init__(
        self,
        token: str,
        *,
        account: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not account:
            raise ConnectorError("Enter the GitHub organization to read Copilot data for.")
        self._secret = token
        self.account = account
        self._api = httpx.AsyncClient(
            base_url=get_settings().github_api_url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
                "User-Agent": "Cairn/0.1",
            },
            timeout=httpx.Timeout(30.0),
            transport=transport,
        )
        # No credentials, ever: report links are pre-signed and point at storage hosts.
        self._download = httpx.AsyncClient(
            headers={"User-Agent": "Cairn/0.1"},
            timeout=httpx.Timeout(60.0),
            transport=transport,
            follow_redirects=True,
        )

    async def aclose(self) -> None:
        await self._api.aclose()
        await self._download.aclose()

    # ------------------------------------------------------------------ HTTP

    async def _request(self, client: httpx.AsyncClient, url: str, **kw: Any) -> httpx.Response:
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = await client.get(url, **kw)
            except httpx.TransportError as exc:
                if attempt == MAX_ATTEMPTS - 1:
                    raise ProviderUnavailable("Could not reach GitHub. Try again shortly.") from exc
                await _sleep(min(2**attempt, MAX_RETRY_WAIT_S))
                continue
            limited = response.status_code == 429 or (
                response.status_code == 403
                and (
                    response.headers.get("x-ratelimit-remaining") == "0"
                    or "retry-after" in response.headers
                )
            )
            if limited or response.status_code >= 500:
                if attempt == MAX_ATTEMPTS - 1:
                    if limited:
                        raise RateLimited("GitHub is rate limiting requests. Cairn will retry.")
                    raise ProviderUnavailable(
                        f"GitHub returned an error ({response.status_code}). Cairn will retry."
                    )
                await _sleep(_wait(response, attempt))
                continue
            return response
        raise ProviderUnavailable("GitHub did not answer. Cairn will retry.")  # pragma: no cover

    def _raise_for(self, response: httpx.Response, what: str) -> None:
        if response.status_code < 400:
            return
        try:
            body: Any = response.json()
        except ValueError:
            body = None
        said = provider_detail(body, self._secret)
        detail = f"GitHub said: {said}" if said else ""
        if response.status_code == 401:
            raise AuthFailed(
                with_detail(
                    "GitHub rejected the token. Check that it has not expired or been revoked.",
                    detail,
                )
            )
        if response.status_code == 403:
            raise MissingPermission(
                with_detail(
                    f"The token cannot read {what}. Use a token from an organization owner with "
                    "the read:org scope (classic), or with the Copilot billing and "
                    "Copilot metrics read permissions (fine-grained).",
                    detail,
                )
            )
        if response.status_code == 404:
            raise ConnectorError(
                with_detail(
                    f"GitHub could not find {what} for the organization “{self.account}”. Check "
                    "the organization name, that it has a Copilot Business or Enterprise plan, "
                    "and that the token can see it.",
                    detail,
                )
            )
        if response.status_code in (400, 422):
            raise BadRequest(
                with_detail(f"GitHub rejected the request ({response.status_code}).", detail),
                detail=said,
            )
        raise ConnectorError(
            with_detail(f"GitHub rejected the request ({response.status_code}).", detail)
        )

    async def _get_json(
        self, path: str, what: str, *, missing_ok: bool = False, **params: Any
    ) -> dict[str, Any] | None:
        response = await self._request(self._api, path, params=params)
        if response.status_code == 204 or (missing_ok and response.status_code == 404):
            return None
        self._raise_for(response, what)
        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidResponse("GitHub returned a response Cairn could not read.") from exc
        if not isinstance(data, dict):
            raise InvalidResponse("GitHub returned a response Cairn could not read.")
        return data

    # ------------------------------------------------------------------ contract

    async def validate(self) -> None:
        await self._get_json(f"/orgs/{self.account}/copilot/billing", "Copilot seats")
        # Metrics need their own permission and an enabled policy; check them now rather
        # than at the first sync. A day with no data answers 204, which is fine.
        probe = datetime.now(UTC).date() - timedelta(days=3)
        await self._get_json(
            f"/orgs/{self.account}/copilot/metrics/reports/users-1-day",
            "Copilot usage metrics",
            missing_ok=True,
            day=probe.isoformat(),
        )

    async def discover(self) -> list[DiscoveredEntity]:
        return []  # Copilot has no projects or keys; people come through seats()

    async def seats(self) -> list[SeatRow]:
        out: list[SeatRow] = []
        page = 1
        while True:
            data = await self._get_json(
                f"/orgs/{self.account}/copilot/billing/seats",
                "Copilot seats",
                page=page,
                per_page=100,
            )
            items = (data or {}).get("seats") or []
            for seat in items:
                assignee = seat.get("assignee") or {}
                if not assignee.get("id") or not assignee.get("login"):
                    continue  # team or enterprise placeholders without a person
                team = seat.get("assigning_team") or {}
                out.append(
                    SeatRow(
                        external_user_id=str(assignee["id"]),
                        user_login=str(assignee["login"]),
                        plan_type=seat.get("plan_type"),
                        assigned_at=_parse_dt(seat.get("created_at")),
                        last_activity_at=_parse_dt(seat.get("last_activity_at")),
                        last_activity_editor=seat.get("last_activity_editor"),
                        last_authenticated_at=_parse_dt(seat.get("last_authenticated_at")),
                        pending_cancellation_date=_parse_date(
                            seat.get("pending_cancellation_date")
                        ),
                        assigning_team=team.get("name") or team.get("slug"),
                    )
                )
            total = int((data or {}).get("total_seats") or 0)
            if not items or page * 100 >= total:
                return out
            page += 1

    async def fetch(self, start: date, end: date) -> AsyncIterator[RawRow]:
        today = datetime.now(UTC).date()
        first = max(start, EARLIEST, today - timedelta(days=LOOKBACK_DAYS))
        last = min(end, today - timedelta(days=1))
        days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
        reports = 0
        for day in days:
            data = await self._get_json(
                f"/orgs/{self.account}/copilot/metrics/reports/users-1-day",
                "Copilot usage metrics",
                missing_ok=True,
                day=day.isoformat(),
            )
            if data is None:
                continue
            reports += 1
            for link in data.get("download_links") or []:
                async for record in self._records(str(link)):
                    user_id = record.get("user_id")
                    if user_id is None:
                        continue
                    yield RawRow(
                        kind="user_day",
                        day=_parse_date(record.get("day")) or day,
                        key=(str(user_id),),
                        payload=_slim(record),
                    )
        if reports == 0 and len(days) >= MIN_DAYS_TO_TRUST_EMPTY:
            raise ConnectorError(
                f"GitHub returned no Copilot usage report for {len(days)} days. Check that the "
                "“Copilot usage metrics” policy is enabled for the organization."
            )

    async def _records(self, url: str) -> AsyncIterator[dict[str, Any]]:
        if urlsplit(url).scheme != "https":
            raise InvalidResponse("GitHub returned a report link Cairn will not follow.")
        response = await self._request(self._download, url)
        if response.status_code >= 400:
            raise ProviderUnavailable(
                f"Downloading a Copilot report failed ({response.status_code}). Cairn will retry."
            )
        for line in response.text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line, parse_float=str)
            except json.JSONDecodeError as exc:
                raise InvalidResponse(
                    "A Copilot report contained a line Cairn could not read."
                ) from exc
            for record in parsed if isinstance(parsed, list) else [parsed]:
                if isinstance(record, dict):
                    yield record

    async def provider_total(self, start: date, end: date) -> None:
        return None  # no money in Copilot reports


# The fields Cairn uses, so raw storage stays small (the full record has dozens of arrays).
_KEEP = (
    "day",
    "user_id",
    "user_login",
    "user_initiated_interaction_count",
    "code_generation_activity_count",
    "code_acceptance_activity_count",
    "loc_suggested_to_add_sum",
    "loc_added_sum",
    "used_chat",
    "used_agent",
    "used_cli",
    "ai_credits_used",
    "totals_by_feature",
    "totals_by_ide",
    "totals_by_model_feature",
)


def _slim(record: dict[str, Any]) -> dict[str, Any]:
    return {k: record[k] for k in _KEEP if k in record}


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _activity(item: dict[str, Any]) -> int:
    return _int(item.get("user_initiated_interaction_count")) + _int(
        item.get("code_generation_activity_count")
    )


def _by(items: Any, key: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get(key):
            out[str(item[key])] = out.get(str(item[key]), 0) + _activity(item)
    return {k: v for k, v in out.items() if v > 0}


def normalize_user_day(payload: dict[str, Any]) -> dict[str, Any]:
    """Columns of user_activity_daily for one report record.

    A user counts as active on a day when they initiated an interaction, received generated
    code, or used chat, agent mode or the CLI. Rows with none of these (for example only
    telemetry) are kept but not counted as active."""
    interactions = _int(payload.get("user_initiated_interaction_count"))
    generations = _int(payload.get("code_generation_activity_count"))
    used_chat = bool(payload.get("used_chat"))
    used_agent = bool(payload.get("used_agent"))
    used_cli = bool(payload.get("used_cli"))
    credits: Decimal | None
    try:
        raw = payload.get("ai_credits_used")
        credits = Decimal(str(raw)) if raw is not None else None
    except InvalidOperation:
        credits = None
    return {
        "external_user_id": str(payload.get("user_id")),
        "user_login": str(payload.get("user_login") or payload.get("user_id")),
        "active": bool(interactions or generations or used_chat or used_agent or used_cli),
        "interactions": interactions,
        "code_generations": generations,
        "code_acceptances": _int(payload.get("code_acceptance_activity_count")),
        "loc_suggested": _int(payload.get("loc_suggested_to_add_sum")),
        "loc_added": _int(payload.get("loc_added_sum")),
        "used_chat": used_chat,
        "used_agent": used_agent,
        "used_cli": used_cli,
        "features": _by(payload.get("totals_by_feature"), "feature"),
        "ides": _by(payload.get("totals_by_ide"), "ide"),
        "models": _by(payload.get("totals_by_model_feature"), "model"),
        "ai_credits": credits,
    }
