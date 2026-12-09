"""What every connector provides, and the errors it may raise.

A connector reads a provider's own usage and cost reports with a read-only purpose. It never
changes anything at the provider. Plaintext credentials live only inside the connector object.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Protocol

MAX_DAYS_PER_REQUEST = 31


@dataclass(frozen=True)
class DiscoveredEntity:
    kind: str  # project | workspace | api_key
    external_id: str
    name: str
    parent_external_id: str | None = None
    status: str | None = None
    hint: str | None = None


@dataclass(frozen=True)
class SeatRow:
    """A paid seat as the provider lists it (GitHub Copilot)."""

    external_user_id: str
    user_login: str
    plan_type: str | None = None
    assigned_at: datetime | None = None
    last_activity_at: datetime | None = None
    last_activity_editor: str | None = None
    last_authenticated_at: datetime | None = None
    pending_cancellation_date: date | None = None
    assigning_team: str | None = None


@dataclass(frozen=True)
class RawRow:
    """One provider row, stored as returned. `key` identifies it within its day and kind."""

    kind: str  # cost | usage
    day: date
    key: tuple[str | None, ...]
    payload: dict[str, Any]

    @property
    def record_hash(self) -> str:
        material = json.dumps([self.kind, self.day.isoformat(), *self.key])
        return hashlib.sha256(material.encode()).hexdigest()


@dataclass(frozen=True)
class FactRow:
    """A raw row translated into Cairn's vocabulary."""

    kind: str
    day: date
    scope_kind: str | None = None  # project | workspace
    scope_id: str | None = None
    api_key_id: str | None = None
    model: str | None = None
    line_item: str | None = None
    cost_usd: Decimal | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    requests: int = 0
    # False when the provider reported a currency other than USD: the row is held out of
    # totals and shown as a warning. Amounts are never converted.
    usd: bool = True
    extra: dict[str, str] = field(default_factory=dict)


class ConnectorError(Exception):
    """A failure the user can understand. `message` never contains a credential."""

    error_class = "provider_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class BadRequest(ConnectorError):
    """The provider refused the request itself (HTTP 400). `detail` is its scrubbed message."""

    def __init__(self, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.detail = detail


class AuthFailed(ConnectorError):
    error_class = "auth_failed"


class MissingPermission(ConnectorError):
    error_class = "permission"


class RateLimited(ConnectorError):
    error_class = "rate_limited"


class ProviderUnavailable(ConnectorError):
    error_class = "provider_unavailable"


class InvalidResponse(ConnectorError):
    error_class = "invalid_response"


class Connector(Protocol):
    provider: str
    # Whether daily data includes today's partial day (otherwise it ends at the last midnight).
    includes_today: bool

    async def validate(self) -> None:
        """Raise a ConnectorError unless the credential can read what the connector needs."""

    async def discover(self) -> list[DiscoveredEntity]: ...

    async def seats(self) -> list[SeatRow] | None:
        """Paid seats, for seat-based tools; None for pay-per-use APIs."""
        ...

    def fetch(self, start: date, end: date) -> AsyncIterator[RawRow]:
        """Cost and usage rows for each UTC day from start to end, inclusive."""
        ...

    async def provider_total(self, start: date, end: date) -> Decimal | None:
        """The provider's own ungrouped cost total for the window, in USD; None when the
        provider reports no money (seat activity), so there is nothing to reconcile."""
        ...

    async def aclose(self) -> None: ...


def day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def chunks(start: date, end: date, size: int = MAX_DAYS_PER_REQUEST) -> Iterator[tuple[date, date]]:
    """Split an inclusive day range into inclusive chunks of at most `size` days."""
    cursor = start
    while cursor <= end:
        last = min(end, cursor + timedelta(days=size - 1))
        yield cursor, last
        cursor = last + timedelta(days=1)


def to_int(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        raise InvalidResponse("Unexpected boolean where a count was expected.")
    return int(value)


_KEYLIKE = re.compile(r"(sk-[A-Za-z0-9_\-]{6,})")


def provider_detail(body: Any, secret: str, limit: int = 300) -> str:
    """The provider's own error message, safe to store and show: one line, at most `limit`
    characters, with the credential and anything key-shaped removed. Empty if none."""
    message: Any = None
    if isinstance(body, dict):
        error = body.get("error")
        message = error.get("message") if isinstance(error, dict) else error
        # OAuth token errors (RFC 6749) put the readable text in error_description.
        message = body.get("error_description") or message or body.get("message")
    if not isinstance(message, str):
        return ""
    text = " ".join(message.split())
    if len(secret) >= 8:  # a shorter "secret" would only mangle ordinary words
        text = text.replace(secret, "[redacted]")
    text = _KEYLIKE.sub("[redacted]", text)
    return text[:limit].rstrip()


def with_detail(summary: str, detail: str) -> str:
    return f"{summary} {detail}" if detail else summary
