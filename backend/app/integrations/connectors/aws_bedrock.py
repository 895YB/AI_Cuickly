"""AWS Bedrock: daily cost by usage type from AWS Cost Explorer, through a read-only IAM role
the customer creates in their account. BETA: not yet tested against a real AWS account.

How it connects (AWS API reference, checked 2026-12-09):
  STS AssumeRole (RoleArn, RoleSessionName, ExternalId, DurationSeconds 900-43200). Cairn's
  own AWS identity (settings: AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY) assumes the role; the
  role's trust policy names that identity and requires the ExternalId Cairn shows, which is
  unique to the organization (protection against the confused-deputy problem).
  Cost Explorer GetDimensionValues and GetCostAndUsage (JSON 1.1, X-Amz-Target
  AWSInsightsIndexService.*, host ce.us-east-1.amazonaws.com). TimePeriod End is exclusive.

The Cost Explorer SERVICE value for Bedrock is not stated in AWS's docs, and values are
case-sensitive, so Cairn looks it up with GetDimensionValues (search "Bedrock") instead of
assuming one. Metric: UnblendedCost (before credits and discounts). AWS charges for each
Cost Explorer request; a sync makes a few.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings
from app.integrations.connectors.base import (
    AuthFailed,
    ConnectorError,
    DiscoveredEntity,
    FactRow,
    InvalidResponse,
    MissingPermission,
    RawRow,
    chunks,
)
from app.integrations.connectors.http import Http, need
from app.integrations.connectors.sigv4 import AwsCredentials, sign

STS_HOST = "sts.amazonaws.com"
CE_HOST = "ce.us-east-1.amazonaws.com"
REGION = "us-east-1"
ROLE_ARN = re.compile(r"^arn:aws:iam::\d{12}:role/[\w+=,.@/-]{1,512}$")
MAX_DAYS = 90
SEARCH = "Bedrock"
STS_NS = "{https://sts.amazonaws.com/doc/2011-06-15/}"
ACCESS_HINT = (
    "Check the role's trust policy (Cairn's AWS principal and the external ID) and that it "
    "allows ce:GetCostAndUsage and ce:GetDimensionValues."
)


def external_id(org_id: str) -> str:
    return f"cairn-{org_id}"


class AwsBedrockConnector:
    provider = "aws_bedrock"
    includes_today = False

    def __init__(
        self,
        role_arn: str,
        *,
        org_id: str,
        transport: httpx.AsyncBaseTransport | None = None,
        now: datetime | None = None,
    ) -> None:
        if not ROLE_ARN.match(role_arn):
            raise ConnectorError(
                "Enter the role ARN, like arn:aws:iam::123456789012:role/CairnCostReader."
            )
        settings = get_settings()
        if not settings.aws_access_key_id or not settings.aws_secret_access_key:
            raise ConnectorError(
                "This Cairn installation has no AWS identity configured, so it cannot assume "
                "your role. Ask your Cairn administrator to set one up."
            )
        self.role_arn = role_arn
        self.external_id = external_id(org_id)
        self._own = AwsCredentials(
            settings.aws_access_key_id,
            settings.aws_secret_access_key.get_secret_value(),
            settings.aws_session_token.get_secret_value() if settings.aws_session_token else None,
        )
        self._http = Http(
            "AWS",
            secrets=[self._own.secret_access_key, self._own.session_token or ""],
            transport=transport,
        )
        self._role: AwsCredentials | None = None
        self._services: list[str] | None = None
        self._now = now

    async def aclose(self) -> None:
        await self._http.aclose()

    def _clock(self) -> datetime:
        return self._now or datetime.now(UTC)

    async def _signed(
        self, host: str, service: str, body: bytes, headers: dict[str, str], creds: AwsCredentials
    ) -> httpx.Response:
        auth = sign(
            method="POST",
            host=host,
            path="/",
            query="",
            headers=headers,
            body=body,
            region=REGION,
            service=service,
            credentials=creds,
            now=self._clock(),
        )
        return await self._http.send(
            "POST", f"https://{host}/", content=body, headers={**headers, **auth}
        )

    async def _assume(self) -> AwsCredentials:
        if self._role:
            return self._role
        body = urlencode(
            {
                "Action": "AssumeRole",
                "Version": "2011-06-15",
                "RoleArn": self.role_arn,
                "RoleSessionName": "cairn-cost-sync",
                "ExternalId": self.external_id,
                "DurationSeconds": "900",
            }
        ).encode()
        response = await self._signed(
            STS_HOST,
            "sts",
            body,
            {"Content-Type": "application/x-www-form-urlencoded; charset=utf-8"},
            self._own,
        )
        if response.status_code in (400, 403):
            raise MissingPermission(
                "AWS did not let Cairn assume the role. "
                + ACCESS_HINT
                + (f" {self._xml_message(response)}" if self._xml_message(response) else "")
            )
        if response.status_code == 401:
            raise AuthFailed(
                "AWS rejected Cairn's own credentials. Contact your Cairn administrator."
            )
        self._http.check(response, "the role")
        try:
            root = ET.fromstring(response.text)  # noqa: S314 - STS's own answer over TLS
        except ET.ParseError as exc:
            raise InvalidResponse("AWS returned a response Cairn could not read.") from exc
        creds = root.find(f".//{STS_NS}Credentials")
        if creds is None:
            raise InvalidResponse("AWS did not return credentials for the role.")

        def text(tag: str) -> str:
            node = creds.find(f"{STS_NS}{tag}")
            if node is None or not node.text:
                raise InvalidResponse("AWS returned incomplete credentials for the role.")
            return node.text

        self._role = AwsCredentials(
            text("AccessKeyId"), text("SecretAccessKey"), text("SessionToken")
        )
        self._http.secrets += [self._role.secret_access_key, self._role.session_token or ""]
        return self._role

    @staticmethod
    def _xml_message(response: httpx.Response) -> str:
        match = re.search(r"<Message>([^<]{1,300})</Message>", response.text)
        return f"AWS said: {match.group(1)}" if match else ""

    async def _ce(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        creds = await self._assume()
        body = json.dumps(payload).encode()
        response = await self._signed(
            CE_HOST,
            "ce",
            body,
            {
                "Content-Type": "application/x-amz-json-1.1",
                "X-Amz-Target": f"AWSInsightsIndexService.{action}",
            },
            creds,
        )
        self._http.check(response, "Cost Explorer data", access_hint=ACCESS_HINT)
        try:
            return need(response.json(), dict, "the response")  # type: ignore[no-any-return]
        except ValueError as exc:
            raise InvalidResponse("AWS returned a response Cairn could not read.") from exc

    async def services(self) -> list[str]:
        """Cost Explorer SERVICE values that mention Bedrock, as AWS spells them."""
        if self._services is None:
            today = self._clock().date()
            body = await self._ce(
                "GetDimensionValues",
                {
                    "TimePeriod": {
                        "Start": (today - timedelta(days=365)).isoformat(),
                        "End": today.isoformat(),
                    },
                    "Dimension": "SERVICE",
                    "SearchString": SEARCH,
                    "Context": "COST_AND_USAGE",
                },
            )
            values = need(body.get("DimensionValues"), list, "DimensionValues")
            self._services = sorted(
                str(v["Value"]) for v in values if isinstance(v, dict) and v.get("Value")
            )
        return self._services

    async def validate(self) -> None:
        await self.services()

    async def discover(self) -> list[DiscoveredEntity]:
        return []

    async def seats(self) -> None:
        return None

    def _filter(self, services: list[str]) -> dict[str, Any]:
        return {"Dimensions": {"Key": "SERVICE", "Values": services}}

    async def fetch(self, start: date, end: date) -> AsyncIterator[RawRow]:
        services = await self.services()
        last = min(end, self._clock().date() - timedelta(1))
        if not services or last < start:
            return
        for a, b in chunks(start, last, MAX_DAYS):
            token: str | None = None
            while True:
                payload: dict[str, Any] = {
                    "TimePeriod": {"Start": a.isoformat(), "End": (b + timedelta(1)).isoformat()},
                    "Granularity": "DAILY",
                    "Metrics": ["UnblendedCost", "UsageQuantity"],
                    "Filter": self._filter(services),
                    "GroupBy": [
                        {"Type": "DIMENSION", "Key": "USAGE_TYPE"},
                        {"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"},
                    ],
                }
                if token:
                    payload["NextPageToken"] = token
                body = await self._ce("GetCostAndUsage", payload)
                for result in need(body.get("ResultsByTime"), list, "ResultsByTime"):
                    day = date.fromisoformat(str(result["TimePeriod"]["Start"])[:10])
                    for group in result.get("Groups") or []:
                        keys = group.get("Keys") or []
                        metrics = group.get("Metrics") or {}
                        cost = metrics.get("UnblendedCost") or {}
                        quantity = metrics.get("UsageQuantity") or {}
                        usage_type = str(keys[0]) if keys else None
                        account = str(keys[1]) if len(keys) > 1 else None
                        yield RawRow(
                            kind="cost",
                            day=day,
                            key=(usage_type, account),
                            payload={
                                "usage_type": usage_type,
                                "account": account,
                                "amount": cost.get("Amount"),
                                "unit": cost.get("Unit"),
                                "quantity": quantity.get("Amount"),
                                "estimated": bool(result.get("Estimated")),
                            },
                        )
                token = body.get("NextPageToken")
                if not token:
                    break

    async def provider_total(self, start: date, end: date) -> Decimal | None:
        services = await self.services()
        last = min(end, self._clock().date() - timedelta(1))
        if not services or last < start:
            return Decimal(0)
        total = Decimal(0)
        for a, b in chunks(start, last, MAX_DAYS):
            body = await self._ce(
                "GetCostAndUsage",
                {
                    "TimePeriod": {"Start": a.isoformat(), "End": (b + timedelta(1)).isoformat()},
                    "Granularity": "MONTHLY",
                    "Metrics": ["UnblendedCost"],
                    "Filter": self._filter(services),
                },
            )
            for result in body.get("ResultsByTime") or []:
                amount = ((result.get("Total") or {}).get("UnblendedCost") or {}).get("Amount")
                if amount is not None:
                    total += Decimal(str(amount))
        return total


def normalize(kind: str, day: date, payload: dict[str, Any]) -> FactRow:
    try:
        amount = Decimal(str(payload.get("amount") or "0"))
    except InvalidOperation:
        amount = Decimal(0)
    extra = {"account": str(payload["account"])} if payload.get("account") else {}
    if payload.get("estimated"):
        extra["estimated_by_aws"] = "true"
    return FactRow(
        kind="cost",
        day=day,
        line_item=str(payload.get("usage_type") or "Bedrock"),
        cost_usd=amount,
        usd=payload.get("unit") in (None, "USD"),
        extra=extra,
    )
