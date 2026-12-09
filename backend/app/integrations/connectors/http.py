"""Shared HTTP handling for connectors: retries on transport errors, 429 and 5xx (honouring
Retry-After), and errors the user can act on with every credential scrubbed out."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Iterable
from typing import Any

import httpx

from app.integrations.connectors.base import (
    AuthFailed,
    BadRequest,
    ConnectorError,
    InvalidResponse,
    MissingPermission,
    ProviderUnavailable,
    RateLimited,
    provider_detail,
    with_detail,
)

MAX_ATTEMPTS = 5
MAX_RETRY_WAIT_S = 60.0

_sleep = asyncio.sleep  # replaced in tests

RETRY_AFTER_HEADERS = ("retry-after", "x-ms-ratelimit-microsoft.consumption-retry-after")


def _wait(response: httpx.Response, attempt: int) -> float:
    for header in RETRY_AFTER_HEADERS:
        value = response.headers.get(header)
        if value:
            try:
                return min(max(float(value), 1.0), MAX_RETRY_WAIT_S)
            except ValueError:
                pass
    return min(float(2**attempt) + random.uniform(0, 1), MAX_RETRY_WAIT_S)  # noqa: S311


class Http:
    """One provider's HTTP client. `secrets` are removed from any message shown to users."""

    def __init__(
        self,
        provider_name: str,
        *,
        secrets: Iterable[str],
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 60.0,
        **client: Any,
    ) -> None:
        self.name = provider_name
        self.secrets = [s for s in secrets if s]
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            transport=transport,
            headers={"User-Agent": "Cairn/0.1", **client.pop("headers", {})},
            **client,
        )

    async def aclose(self) -> None:
        await self.client.aclose()

    async def send(self, method: str, url: str, **kw: Any) -> httpx.Response:
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = await self.client.request(method, url, **kw)
            except httpx.TransportError as exc:
                if attempt == MAX_ATTEMPTS - 1:
                    raise ProviderUnavailable(
                        f"Could not reach {self.name}. Try again shortly."
                    ) from exc
                await _sleep(min(2**attempt, MAX_RETRY_WAIT_S))
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == MAX_ATTEMPTS - 1:
                    if response.status_code == 429:
                        raise RateLimited(
                            f"{self.name} is rate limiting requests. Cairn will retry."
                        )
                    raise ProviderUnavailable(
                        f"{self.name} returned an error ({response.status_code}). Cairn will retry."
                    )
                await _sleep(_wait(response, attempt))
                continue
            return response
        raise ProviderUnavailable(f"{self.name} did not answer.")  # pragma: no cover

    def said(self, response: httpx.Response) -> str:
        try:
            body: Any = response.json()
        except ValueError:
            body = None
        text = provider_detail(body, self.secrets[0] if self.secrets else "")
        for secret in self.secrets:  # every credential part, not only the first
            if len(secret) >= 8:
                text = text.replace(secret, "[redacted]")
        return f"{self.name} said: {text}" if text else ""

    def check(self, response: httpx.Response, what: str, *, access_hint: str = "") -> None:
        """Raise a ConnectorError for a 4xx answer."""
        if response.status_code < 400:
            return
        detail = self.said(response)
        if response.status_code == 401:
            raise AuthFailed(
                with_detail(
                    f"{self.name} rejected the credentials. Check that they are correct and "
                    "have not expired or been revoked.",
                    detail,
                )
            )
        if response.status_code == 403:
            raise MissingPermission(
                with_detail(f"The credentials cannot read {what}. {access_hint}".strip(), detail)
            )
        if response.status_code == 404:
            raise ConnectorError(with_detail(f"{self.name} could not find {what}.", detail))
        if response.status_code in (400, 422):
            raise BadRequest(
                with_detail(f"{self.name} rejected the request ({response.status_code}).", detail),
                detail=detail,
            )
        raise ConnectorError(
            with_detail(f"{self.name} rejected the request ({response.status_code}).", detail)
        )

    async def json(
        self, method: str, url: str, what: str, *, access_hint: str = "", **kw: Any
    ) -> Any:
        response = await self.send(method, url, **kw)
        self.check(response, what, access_hint=access_hint)
        if response.status_code == 204:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise InvalidResponse(f"{self.name} returned a response Cairn could not read.") from exc


def need(value: Any, kind: type, what: str) -> Any:
    """A response field of the expected type, or a clear error."""
    if not isinstance(value, kind):
        raise InvalidResponse(f"Unexpected response: {what} is missing or malformed.")
    return value


__all__ = ["ConnectorError", "Http", "need"]
