"""In-process fakes of the OpenAI and Anthropic admin APIs, following their documented shapes.

They exist to test Cairn's side of the contract (paging, retries, error mapping, exact money).
They are not evidence that the real APIs behave this way: that is checked against real
accounts (see docs/integrations/*.md).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import httpx2

OPENAI_KEY = "sk-admin-test-good-0000000000001234"
ANTHROPIC_KEY = "sk-ant-admin01-test-good-000000005678"


def _num(value: str) -> str:
    """Mark a value to be emitted as a bare JSON number with its exact digits."""
    return f"__NUM__{value}"


def _dumps(data: Any) -> str:
    text = json.dumps(data)
    import re

    return re.sub(r'"__NUM__([-0-9.eE]+)"', r"\1", text)


def _days(start: date, end_exclusive: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end_exclusive - start).days)]


# ---------------------------------------------------------------- OpenAI

OPENAI_COST_ROWS = [
    # project, line_item, api_key, value (exact decimal text)
    ("proj_a", "gpt-4o-2024-08-06, input", "key_1", "0.1"),
    ("proj_a", "gpt-4o-2024-08-06, output", "key_1", "0.2"),
    ("proj_b", "o3, input", "key_2", "1.005"),
    ("proj_b", "web search tool calls", None, "0.3"),
]
OPENAI_DAILY_TOTAL = sum(Decimal(v) for *_, v in OPENAI_COST_ROWS)


@dataclass
class FakeOpenAI:
    rate_limit_once: bool = False
    currency: str = "usd"
    # Like some real organizations: grouping by api_key_id is refused with a 400.
    no_key_grouping: bool = False
    calls: list[str] = field(default_factory=list)
    _limited: bool = False

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(f"{request.method} {request.url.path}?{request.url.query.decode()}")
        auth = request.headers.get("authorization", "")
        if auth == "Bearer sk-proj-not-admin-000000":
            return httpx.Response(403, json={"error": {"message": "insufficient permissions"}})
        if auth != f"Bearer {OPENAI_KEY}":
            return httpx.Response(401, json={"error": {"message": "Incorrect API key provided"}})
        if self.rate_limit_once and not self._limited:
            self._limited = True
            return httpx.Response(429, headers={"retry-after": "1"}, json={"error": {}})
        path = request.url.path.removeprefix("/v1")
        params = request.url.params
        if path == "/organization/projects":
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "data": [
                        {
                            "id": "proj_a",
                            "object": "organization.project",
                            "name": "Support bot",
                            "status": "active",
                            "created_at": 1,
                            "archived_at": None,
                        },
                        {
                            "id": "proj_b",
                            "object": "organization.project",
                            "name": "Research",
                            "status": "active",
                            "created_at": 1,
                            "archived_at": None,
                        },
                    ],
                    "has_more": False,
                    "first_id": "proj_a",
                    "last_id": "proj_b",
                },
            )
        if path.startswith("/organization/projects/") and path.endswith("/api_keys"):
            project = path.split("/")[3]
            key = {"proj_a": "key_1", "proj_b": "key_2"}[project]
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "data": [
                        {
                            "id": key,
                            "object": "organization.project.api_key",
                            "name": f"{project} prod key",
                            "redacted_value": f"sk-...{key[-1]}abc",
                            "created_at": 1,
                            "last_used_at": 2,
                            "owner": {"type": "user"},
                        }
                    ],
                    "has_more": False,
                },
            )
        start = datetime.fromtimestamp(int(params["start_time"]), UTC).date()
        end_ts = int(params.get("end_time") or datetime.now(UTC).timestamp())
        end_dt = datetime.fromtimestamp(end_ts, UTC)
        days = [
            d
            for d in _days(start, end_dt.date() + timedelta(days=1))
            if datetime.combine(d, datetime.min.time(), tzinfo=UTC) < end_dt
        ]
        groups = params.get_list("group_by[]")
        grouped = bool(groups)
        if self.no_key_grouping and "api_key_id" in groups:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "group_by=api_key_id is unavailable for this organization.",
                        "type": "invalid_request_error",
                    }
                },
            )
        if path == "/organization/costs":
            buckets = []
            for d in days:
                st = int(datetime.combine(d, datetime.min.time(), tzinfo=UTC).timestamp())
                if grouped:
                    with_key = "api_key_id" in groups
                    assert groups == ["project_id", "line_item"] + (
                        ["api_key_id"] if with_key else []
                    )
                    merged: dict[tuple[str, str, str | None], Decimal] = {}
                    for p, li, k, v in OPENAI_COST_ROWS:
                        key = (p, li, k if with_key else None)
                        merged[key] = merged.get(key, Decimal(0)) + Decimal(v)
                    results = [
                        {
                            "object": "organization.costs.result",
                            "amount": {"value": _num(str(v)), "currency": self.currency},
                            "line_item": li,
                            "project_id": p,
                            **({"api_key_id": k} if with_key else {}),
                        }
                        for (p, li, k), v in merged.items()
                    ]
                else:
                    results = [
                        {
                            "object": "organization.costs.result",
                            "amount": {
                                "value": _num(str(OPENAI_DAILY_TOTAL)),
                                "currency": self.currency,
                            },
                            "line_item": None,
                            "project_id": None,
                        }
                    ]
                buckets.append(
                    {
                        "object": "bucket",
                        "start_time": st,
                        "end_time": st + 86400,
                        "results": results,
                    }
                )
            return self._page(buckets, params)
        if path == "/organization/usage/completions":
            buckets = []
            for d in days:
                st = int(datetime.combine(d, datetime.min.time(), tzinfo=UTC).timestamp())
                buckets.append(
                    {
                        "object": "bucket",
                        "start_time": st,
                        "end_time": st + 86400,
                        "results": [
                            {
                                "object": "organization.usage.completions.result",
                                "project_id": "proj_a",
                                "api_key_id": "key_1",
                                "model": "gpt-4o-2024-08-06",
                                "input_tokens": 1000,
                                "input_cached_tokens": 200,
                                "output_tokens": 500,
                                "num_model_requests": 10,
                            },
                            {
                                "object": "organization.usage.completions.result",
                                "project_id": "proj_b",
                                "api_key_id": "key_2",
                                "model": "o3",
                                "input_tokens": 3000,
                                "input_cached_tokens": 0,
                                "output_tokens": 1000,
                                "num_model_requests": 5,
                            },
                        ],
                    }
                )
            return self._page(buckets, params)
        return httpx.Response(404, json={"error": {"message": "not found"}})

    @staticmethod
    def _page(buckets: list[dict[str, Any]], params: httpx.QueryParams) -> httpx.Response:
        # Three buckets per page, so multi-page reads are always exercised.
        offset = int(params.get("page") or 0)
        chunk = buckets[offset : offset + 3]
        more = offset + 3 < len(buckets)
        body = {
            "object": "page",
            "data": chunk,
            "has_more": more,
            "next_page": str(offset + 3) if more else None,
        }
        return httpx.Response(200, text=_dumps(body), headers={"content-type": "application/json"})


# ---------------------------------------------------------------- Anthropic

ANTHROPIC_COST_ROWS = [
    # workspace, api_key, model, cost_type, token_type, amount in cents
    ("wrkspc_1", "apikey_a", "claude-opus-5-5", "tokens", "uncached_input_tokens", "12345.678900"),
    ("wrkspc_1", "apikey_a", "claude-opus-5-5", "tokens", "output_tokens", "20000.000000"),
    ("wrkspc_2", None, None, "web_search", None, "150.000000"),
]
ANTHROPIC_DAILY_TOTAL_USD = sum(Decimal(r[-1]) for r in ANTHROPIC_COST_ROWS) / 100


def _group(**values: Any) -> dict[str, Any]:
    keys = [
        "product",
        "model",
        "context_window",
        "inference_geo",
        "speed",
        "workspace_id",
        "service_tier",
        "api_key_id",
        "actor",
        "actor_type",
        "user_profile_id",
    ]
    return {k: values.get(k) for k in keys}


@dataclass
class FakeAnthropic:
    calls: list[str] = field(default_factory=list)

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self.handle)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(f"{request.method} {request.url.path}?{request.url.query.decode()}")
        # The SDK sends Admin keys as a bearer token; raw HTTP uses x-api-key.
        key = request.headers.get("x-api-key") or request.headers.get(
            "authorization", ""
        ).removeprefix("Bearer ")
        if key == "sk-ant-api03-not-admin-0000":
            return httpx2.Response(
                403,
                json={
                    "type": "error",
                    "error": {"type": "permission_error", "message": "not an admin key"},
                },
            )
        if key != ANTHROPIC_KEY:
            return httpx2.Response(
                401,
                json={
                    "type": "error",
                    "error": {"type": "authentication_error", "message": "invalid x-api-key"},
                },
            )
        path = request.url.path
        params = request.url.params
        if path == "/v1/organizations/workspaces":
            return httpx2.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "wrkspc_1",
                            "type": "workspace",
                            "name": "Production",
                            "created_at": "2026-01-01T00:00:00Z",
                            "archived_at": None,
                            "display_color": "#000",
                        },
                        {
                            "id": "wrkspc_2",
                            "type": "workspace",
                            "name": "Research",
                            "created_at": "2026-01-01T00:00:00Z",
                            "archived_at": None,
                            "display_color": "#111",
                        },
                    ],
                    "has_more": False,
                    "first_id": "wrkspc_1",
                    "last_id": "wrkspc_2",
                },
            )
        if path == "/v1/organizations/api_keys":
            return httpx2.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "apikey_a",
                            "type": "api_key",
                            "name": "prod-backend",
                            "created_at": "2026-01-01T00:00:00Z",
                            "status": "active",
                            "partial_key_hint": "sk-ant-api03-R2D...igAA",
                            "scope": {"type": "workspace", "workspace_id": "wrkspc_1"},
                            "created_by": {"id": "user_1", "type": "user"},
                        }
                    ],
                    "has_more": False,
                    "first_id": "apikey_a",
                    "last_id": "apikey_a",
                },
            )
        assert (
            request.headers.get("anthropic-beta", "").find("analytics-usage-cost-2026-08-24") >= 0
        )
        starting = datetime.fromisoformat(params["starting_at"].replace("Z", "+00:00"))
        ending = datetime.fromisoformat(params["ending_at"].replace("Z", "+00:00"))
        bucket = params.get("time_bucket_width")
        if bucket == "1d":
            ending = ending.replace(hour=0, minute=0, second=0, microsecond=0)
        days = _days(starting.date(), ending.date()) if bucket == "1d" else []
        refreshed = datetime.now(UTC).replace(minute=0, second=0, microsecond=0).isoformat()
        if path == "/v1/organizations/analytics/cost":
            if bucket != "1d":
                n = (ending - starting).total_seconds() / 86400
                cents = sum(Decimal(r[-1]) for r in ANTHROPIC_COST_ROWS) * Decimal(str(n))
                rows = [
                    {
                        "starting_at": params["starting_at"],
                        "ending_at": params["ending_at"],
                        "group": _group(),
                        "cost": {
                            "currency": "USD",
                            "amount": f"{cents:.6f}",
                            "list_amount": f"{cents:.6f}",
                            "requests": 1,
                        },
                    }
                ]
                return self._page(rows, params, refreshed)
            assert params.get_list("group_by[]") == [
                "workspace_id",
                "api_key_id",
                "model",
                "cost_type",
                "token_type",
            ]
            rows = []
            for d in days:
                s = datetime.combine(d, datetime.min.time(), tzinfo=UTC)
                for ws, k, m, ct, tt, amount in ANTHROPIC_COST_ROWS:
                    g = _group(workspace_id=ws, api_key_id=k, model=m)
                    g |= {"cost_type": ct, "token_type": tt}
                    rows.append(
                        {
                            "starting_at": s.isoformat(),
                            "ending_at": (s + timedelta(days=1)).isoformat(),
                            "group": g,
                            "cost": {
                                "currency": "USD",
                                "amount": amount,
                                "list_amount": amount,
                                "requests": None,
                            },
                        }
                    )
            return self._page(rows, params, refreshed)
        if path == "/v1/organizations/analytics/usage":
            rows = []
            for d in days:
                s = datetime.combine(d, datetime.min.time(), tzinfo=UTC)
                rows.append(
                    {
                        "starting_at": s.isoformat(),
                        "ending_at": (s + timedelta(days=1)).isoformat(),
                        "group": _group(
                            workspace_id="wrkspc_1", api_key_id="apikey_a", model="claude-opus-5-5"
                        ),
                        "usage": {
                            "uncached_input_tokens": 10000,
                            "cache_creation": {
                                "ephemeral_1h_input_tokens": 0,
                                "ephemeral_5m_input_tokens": 500,
                            },
                            "cache_read_input_tokens": 2000,
                            "output_tokens": 3000,
                            "total_tokens": 15500,
                            "server_tool_use": {"web_search_requests": 0},
                            "requests": 40,
                        },
                    }
                )
            return self._page(rows, params, refreshed)
        return httpx2.Response(404, json={"type": "error", "error": {"type": "not_found_error"}})

    @staticmethod
    def _page(rows: list[dict[str, Any]], params: Any, refreshed: str) -> httpx2.Response:
        # Five rows per page, so the SDK's paging is always exercised.
        offset = int(params.get("page") or 0)
        more = offset + 5 < len(rows)
        return httpx2.Response(
            200,
            json={
                "data": rows[offset : offset + 5],
                "has_more": more,
                "next_page": str(offset + 5) if more else None,
                "data_refreshed_at": refreshed,
            },
        )


# ---------------------------------------------------------------- GitHub Copilot

GITHUB_TOKEN = "ghp_testtoken000000000000000000000abcd"  # noqa: S105 - fake
GITHUB_NO_METRICS_TOKEN = "ghp_nometrics00000000000000000000000000"  # noqa: S105 - fake


@dataclass
class FakeGitHub:
    """Copilot seats and users-1-day reports for the organization "acme".

    Seats: alice (active daily), bob (last active 45 days ago), carol (never used, assigned
    60 days ago), dave (assigned 5 days ago, never used), plus `extra_seats` filler users.
    Report files live on a separate storage host and must be fetched without credentials.
    """

    extra_seats: int = 0
    no_reports: bool = False
    link_scheme: str = "https"
    calls: list[str] = field(default_factory=list)
    storage_auth_headers: list[str] = field(default_factory=list)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def _seats(self) -> list[dict[str, Any]]:
        now = datetime.now(UTC)

        def seat(uid: int, login: str, assigned_days: int, last_days: int | None) -> dict[str, Any]:
            return {
                "created_at": (now - timedelta(days=assigned_days)).isoformat(),
                "updated_at": now.isoformat(),
                "pending_cancellation_date": None,
                "last_activity_at": (now - timedelta(days=last_days)).isoformat()
                if last_days is not None
                else None,
                "last_activity_editor": "vscode/1.106.0/copilot/1.388.0" if last_days else None,
                "last_authenticated_at": now.isoformat(),
                "plan_type": "business",
                "assignee": {"login": login, "id": uid, "type": "User"},
                "assigning_team": {"name": "Engineering", "slug": "engineering"}
                if uid == 1
                else None,
            }

        seats = [
            seat(1, "alice", 200, 1),
            seat(2, "bob", 200, 45),
            seat(3, "carol", 60, None),
            seat(4, "dave", 5, None),
        ]
        seats += [seat(100 + i, f"user{i}", 100, 2) for i in range(self.extra_seats)]
        return seats

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(f"{request.url.host}{request.url.path}?{request.url.query.decode()}")
        if request.url.host == "storage.example":
            if "authorization" in request.headers:
                self.storage_auth_headers.append(request.headers["authorization"])
            day = request.url.path.rsplit("/", 1)[-1].removesuffix(".ndjson")
            return httpx.Response(200, text=self._report(day))
        auth = request.headers.get("authorization", "")
        if auth not in (f"Bearer {GITHUB_TOKEN}", f"Bearer {GITHUB_NO_METRICS_TOKEN}"):
            return httpx.Response(401, json={"message": "Bad credentials"})
        assert request.headers.get("x-github-api-version") == "2026-03-10"
        path = request.url.path
        if not path.startswith("/orgs/acme/"):
            return httpx.Response(404, json={"message": "Not Found"})
        if path == "/orgs/acme/copilot/billing":
            return httpx.Response(
                200, json={"seat_breakdown": {"total": 4}, "plan_type": "business"}
            )
        if path == "/orgs/acme/copilot/billing/seats":
            page = int(request.url.params.get("page", "1"))
            per_page = int(request.url.params.get("per_page", "50"))
            seats = self._seats()
            chunk = seats[(page - 1) * per_page : page * per_page]
            return httpx.Response(200, json={"total_seats": len(seats), "seats": chunk})
        if path == "/orgs/acme/copilot/metrics/reports/users-1-day":
            if auth == f"Bearer {GITHUB_NO_METRICS_TOKEN}":
                return httpx.Response(
                    403, json={"message": "Resource not accessible by personal access token"}
                )
            day = request.url.params["day"]
            if self.no_reports:
                return httpx.Response(204)
            return httpx.Response(
                200,
                json={
                    "download_links": [
                        f"{self.link_scheme}://storage.example/reports/{day}.ndjson"
                    ],
                    "report_day": day,
                },
            )
        return httpx.Response(404, json={"message": "Not Found"})

    @staticmethod
    def _report(day: str) -> str:
        alice = {
            "day": day,
            "user_id": 1,
            "user_login": "alice",
            "user_initiated_interaction_count": 6,
            "code_generation_activity_count": 20,
            "code_acceptance_activity_count": 8,
            "loc_suggested_to_add_sum": 120,
            "loc_added_sum": 40,
            "used_chat": True,
            "used_agent": True,
            "used_cli": False,
            "ai_credits_used": 1.25,
            "totals_by_feature": [
                {
                    "feature": "code_completion",
                    "user_initiated_interaction_count": 0,
                    "code_generation_activity_count": 15,
                },
                {
                    "feature": "chat_panel_agent_mode",
                    "user_initiated_interaction_count": 6,
                    "code_generation_activity_count": 5,
                },
            ],
            "totals_by_ide": [
                {
                    "ide": "vscode",
                    "user_initiated_interaction_count": 6,
                    "code_generation_activity_count": 20,
                }
            ],
            "totals_by_model_feature": [
                {
                    "model": "gpt-5.4",
                    "feature": "chat_panel_agent_mode",
                    "user_initiated_interaction_count": 6,
                    "code_generation_activity_count": 5,
                },
            ],
            "totals_by_language_feature": [],
            "totals_by_client": [],
        }
        # Telemetry only: present in the report, but not an active day.
        carol = {
            "day": day,
            "user_id": 3,
            "user_login": "carol",
            "user_initiated_interaction_count": 0,
            "code_generation_activity_count": 0,
            "used_chat": False,
            "used_agent": False,
            "used_cli": False,
            "totals_by_feature": [],
            "totals_by_ide": [],
            "totals_by_model_feature": [],
        }
        return json.dumps(alice) + "\n" + json.dumps(carol) + "\n"
