"""Alert rules and the shared helpers Control needs: who sees which budget, and app spend."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.control.models import RULE_KINDS, AiAppSource, AlertRule
from app.spend.ledger import Directory, Ledger
from app.spend.models import Budget

ALL_ROLES = ("owner", "admin", "finance", "team_lead")
# Team leads can only receive alerts about budgets for their own teams.
TEAM_LEAD_KINDS = frozenset({"budget_threshold", "budget_forecast"})


@dataclass(frozen=True)
class Rule:
    kind: str
    label: str
    description: str
    enabled: bool
    email: bool
    roles: tuple[str, ...]


DEFAULTS: dict[str, Rule] = {
    r.kind: r
    for r in (
        Rule(
            "budget_threshold",
            "Budget threshold crossed",
            "Spend in a budget's period reaches one of its alert thresholds.",
            True,
            True,
            ("owner", "admin", "finance"),
        ),
        Rule(
            "budget_forecast",
            "Budget forecast to be exceeded",
            "The estimated forecast for a budget's period is above its amount.",
            True,
            True,
            ("owner", "admin", "finance"),
        ),
        Rule(
            "anomaly",
            "Unusual daily spend",
            "A provider, model or project spends far more or less than usual (see Cost, "
            "Anomalies, for the thresholds).",
            True,
            True,
            ("owner", "admin", "finance"),
        ),
        Rule(
            "unapproved_app",
            "Spend on an app that is not approved",
            "An app marked Not approved in the registry has spend this month.",
            True,
            True,
            ("owner", "admin"),
        ),
        Rule(
            "integration_failing",
            "Integration failing",
            "An integration's latest sync failed, so its data is not up to date.",
            True,
            True,
            ("owner", "admin"),
        ),
    )
}
assert tuple(DEFAULTS) == RULE_KINDS


async def rules_for(db: AsyncSession, org_id: uuid.UUID) -> dict[str, Rule]:
    rules = dict(DEFAULTS)
    for row in (await db.execute(select(AlertRule).where(AlertRule.org_id == org_id))).scalars():
        d = DEFAULTS[row.kind]
        rules[row.kind] = Rule(
            row.kind, d.label, d.description, row.enabled, row.email, tuple(row.roles)
        )
    return rules


def budget_team(budget: Budget, directory: Directory) -> str | None:
    """The team a budget belongs to, if it belongs to exactly one (team or project scope)."""
    if budget.scope_type == "team":
        return budget.scope_ref
    if budget.scope_type == "project" and budget.scope_ref:
        return directory.project_team.get(budget.scope_ref)
    return None


def visible_budget(budget: Budget, directory: Directory, teams: frozenset[str] | None) -> bool:
    return teams is None or budget_team(budget, directory) in teams


async def app_sources(db: AsyncSession, org_id: uuid.UUID) -> dict[uuid.UUID, list[AiAppSource]]:
    out: dict[uuid.UUID, list[AiAppSource]] = defaultdict(list)
    for s in (await db.execute(select(AiAppSource).where(AiAppSource.org_id == org_id))).scalars():
        out[s.app_id].append(s)
    return out


def source_matches(
    kind: str, ref: str, line_source: str, line_ref: str | None, provider: str
) -> bool:
    if kind == "provider":
        return line_source == "usage" and provider == ref
    if kind == "integration":
        return line_source == "usage" and line_ref == ref
    return line_source == "subscription" and line_ref == ref


def source_spend(ledger: Ledger, kind: str, ref: str) -> Decimal:
    return sum(
        (x.cost for x in ledger.lines if source_matches(kind, ref, x.source, x.ref, x.provider)),
        Decimal(0),
    )
