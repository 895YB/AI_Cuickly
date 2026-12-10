"""The demo workspace's Control data: budgets, registry apps and team leads.

Invented, like the rest of the demo workspace, and never stored: the Control endpoints add
these rows for demo organizations next to anything a visitor creates, flagged ``demo`` so the
app shows them read-only. Amounts are illustrative budgets in USD, sized against the demo
ledger so the states vary (on track, warning, at risk); they are not anyone's real budget.
Budgets here never alert: the alert worker reads stored budgets only.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from app.insights import demo_data as demo
from app.spend.ledger import _demo_id, demo_subscriptions
from app.spend.models import Budget


def _uuid(name: str) -> uuid.UUID:
    return uuid.UUID(_demo_id(f"control/{name}"))


@dataclass(frozen=True)
class DemoBudget:
    budget: Budget  # transient: never added to a session
    scope_label: str


# name, scope type, scope name (directory name or provider), period, amount, thresholds
_BUDGETS: tuple[tuple[str, str, str | None, str, str, list[int]], ...] = (
    ("All AI spend", "org", None, "monthly", str(demo.MONTHLY_BUDGET), [50, 80, 100]),
    ("Anthropic API", "provider", "Anthropic", "monthly", "25000.00", [80, 100]),
    ("Engineering", "department", "Engineering", "quarterly", "45000.00", [50, 80, 100]),
    ("Support Tools", "team", "Support Tools", "monthly", "9000.00", [80, 100]),
    ("Internal Chat", "project", "Internal Chat", "monthly", "12000.00", [80, 100]),
)


def demo_budgets(org_id: uuid.UUID) -> list[DemoBudget]:
    out = []
    for name, scope_type, scope_name, period, amount, thresholds in _BUDGETS:
        if scope_type in ("department", "team", "project"):
            ref: str | None = _demo_id(scope_name or "")
            label = f"{scope_type.capitalize()}: {scope_name}"
        elif scope_type == "provider":
            ref, label = scope_name, f"Provider: {scope_name}"
        else:
            ref, label = None, "Whole organization"
        budget = Budget(
            id=_uuid(f"budget/{name}"),
            org_id=org_id,
            name=name,
            scope_type=scope_type,
            scope_ref=ref,
            period=period,
            amount=Decimal(amount),
            thresholds=thresholds,
            alert_on_forecast=True,
        )
        out.append(DemoBudget(budget, label))
    return out


@dataclass(frozen=True)
class DemoApp:
    id: uuid.UUID
    name: str
    vendor: str
    category: str
    status: str
    owner_team: str | None
    notes: str | None
    review_by: date | None
    decision_note: str | None
    decided_by: str | None
    decided_at: datetime | None
    sources: list[tuple[str, str]]  # (kind, ref)


def demo_apps(today: date) -> list[DemoApp]:
    """Registry entries covering every demo source but Google's API usage, which stays
    "not in the registry" so that section has something to show."""
    subs = [s.id for s, _ in demo_subscriptions(today)]

    def at(days_ago: int) -> datetime:
        return datetime.combine(today - timedelta(days_ago), time(15, 0), UTC)

    return [
        DemoApp(
            _uuid("app/coding"),
            "Coding assistant (demo)",
            "Demo",
            "coding_assistant",
            "approved",
            "Developer Productivity",
            "Seat-based; engineers request a seat from their team lead.",
            None,
            "Approved for engineering. Seat count reviewed each quarter.",
            "it-security@demo.example",
            at(96),
            [("subscription", str(subs[0]))],
        ),
        DemoApp(
            _uuid("app/chat"),
            "Chat assistant (demo)",
            "Demo",
            "chat_assistant",
            "approved",
            "IT",
            None,
            None,
            "Approved for internal documents; no customer data.",
            "it-security@demo.example",
            at(140),
            [("subscription", str(subs[1]))],
        ),
        DemoApp(
            _uuid("app/anthropic"),
            "Anthropic API",
            "Anthropic",
            "model_api",
            "approved",
            "Developer Productivity",
            "Powers Code Review Bot, Support Assistant and Docs Summarizer.",
            None,
            "Approved under the existing data processing terms.",
            "finance@demo.example",
            at(210),
            [("provider", "Anthropic")],
        ),
        DemoApp(
            _uuid("app/openai"),
            "OpenAI API",
            "OpenAI",
            "model_api",
            "under_review",
            "Search",
            "In use by Search Rerank and Internal Chat while the review runs.",
            today + timedelta(12),
            None,
            None,
            None,
            [("provider", "OpenAI")],
        ),
        DemoApp(
            _uuid("app/meeting-notes"),
            "Meeting notes bot (demo)",
            "Demo",
            "agent_platform",
            "not_approved",
            None,
            "Requested by Customer Success to record customer calls.",
            None,
            "Not approved: records customer calls without a signed processing agreement.",
            "it-security@demo.example",
            at(31),
            [],
        ),
        DemoApp(
            _uuid("app/agent-sandbox"),
            "Agent sandbox (demo)",
            "Demo",
            "agent_platform",
            "under_review",
            "Knowledge",
            "Pilot for automating knowledge-base updates.",
            today - timedelta(4),  # overdue, to show the flag
            None,
            None,
            None,
            [],
        ),
        DemoApp(
            _uuid("app/legacy-summarizer"),
            "Legacy summarizer (demo)",
            "Demo",
            "other",
            "retired",
            "Knowledge",
            None,
            None,
            "Retired: replaced by Docs Summarizer.",
            "finance@demo.example",
            at(75),
            [],
        ),
    ]


@dataclass(frozen=True)
class DemoTeamLead:
    user_id: uuid.UUID
    email: str
    name: str
    teams: list[tuple[uuid.UUID, str]]


def demo_team_leads() -> list[DemoTeamLead]:
    def teams(*names: str) -> list[tuple[uuid.UUID, str]]:
        return sorted(((uuid.UUID(_demo_id(n)), n) for n in names), key=lambda t: t[1].lower())

    return [
        DemoTeamLead(
            _uuid("lead/devprod"),
            "devprod-lead@demo.example",
            "Developer Productivity lead",
            teams("Developer Productivity", "Search"),
        ),
        DemoTeamLead(
            _uuid("lead/support"),
            "support-lead@demo.example",
            "Support Tools lead",
            teams("Support Tools"),
        ),
    ]
