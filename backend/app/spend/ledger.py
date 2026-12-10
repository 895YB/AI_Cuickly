"""The spend ledger: every cost line for an organization and range, in one shape.

Real organizations: grouped queries over measured usage facts (Phase 5), plus subscriptions
entered by the customer, spread evenly over their billing period's days. Demo organizations:
the same deterministic generator as the demo Overview (labelled DEMO by every caller).

Every Cost view (explorer, breakdown, explanation, forecast, anomalies, budgets) reads this, so
they always agree with each other.
"""

from __future__ import annotations

import calendar
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.directory.models import Department, Project, Team
from app.insights import demo_data as demo
from app.integrations.connectors import PROVIDER_NAMES
from app.integrations.models import ExternalEntity, UsageFact
from app.spend.models import Subscription, SubscriptionTerm

ZERO = Decimal(0)
TOKEN_TYPES = ("input", "output", "cache_read", "cache_write", "other", "seat")
TOKEN_LABELS = {
    "input": "Input tokens",
    "output": "Output tokens",
    "cache_read": "Cached input (read)",
    "cache_write": "Cache writes",
    "other": "Other charges",
    "seat": "Subscriptions",
}
DIMENSIONS = (
    "provider",
    "model",
    "project",
    "team",
    "department",
    "api_key",
    "token_type",
    "source",
    "tool",
)
UNATTRIBUTED = "Unattributed"


def token_type(line_item: str | None) -> str:
    """Token type of a cost line item, from the provider's own wording.

    OpenAI: "gpt-5.4, input" / "…, cached input" / "…, output". Anthropic: "tokens,
    uncached_input_tokens" / "…, cache_read_input_tokens" / "…, cache_creation…" /
    "…, output_tokens". Anything else (web search, code execution, …) is "other"."""
    text = (line_item or "").lower()
    if "cache_read" in text or "cached input" in text or "cache read" in text:
        return "cache_read"
    if "cache_creation" in text or "cache write" in text or "cache_write" in text:
        return "cache_write"
    if "output" in text:
        return "output"
    if "input" in text:
        return "input"
    return "other"


@dataclass(frozen=True)
class Line:
    day: date
    source: str  # usage | subscription
    provider: str  # provider key, or "subscription"
    model: str | None
    token_type: str
    project_id: str | None
    team_id: str | None
    department_id: str | None
    api_key: str | None  # key display name
    tool: str  # provider name for usage, subscription name for subscriptions
    cost: Decimal
    units: Decimal = ZERO  # seat-days for subscription lines
    # Where the line came from: the integration ID for synced usage, the subscription ID for
    # subscriptions; None for demo usage (the app registry links demo usage by provider).
    ref: str | None = None


@dataclass(frozen=True)
class TokenLine:
    day: date
    provider: str
    model: str
    token_type: str
    project_id: str | None
    team_id: str | None
    department_id: str | None
    tokens: int


@dataclass
class Directory:
    projects: dict[str, str] = field(default_factory=dict)  # id -> name
    teams: dict[str, str] = field(default_factory=dict)
    departments: dict[str, str] = field(default_factory=dict)
    project_team: dict[str, str | None] = field(default_factory=dict)
    team_department: dict[str, str | None] = field(default_factory=dict)

    def owners(self, project_id: str | None) -> tuple[str | None, str | None]:
        team = self.project_team.get(project_id) if project_id else None
        dept = self.team_department.get(team) if team else None
        return team, dept


@dataclass
class Ledger:
    start: date
    end: date
    lines: list[Line]
    tokens: list[TokenLine]
    directory: Directory
    evidence: str  # measured | demo

    def scoped(self, teams: frozenset[str] | None) -> Ledger:
        """Only the lines owned by these teams (None: the whole organization). Unattributed
        lines belong to no team, so a team-scoped reader never sees them."""
        if teams is None:
            return self
        return Ledger(
            self.start,
            self.end,
            [x for x in self.lines if x.team_id in teams],
            [t for t in self.tokens if t.team_id in teams],
            self.directory,
            self.evidence,
        )

    def label(self, dimension: str, key: str | None) -> str:
        if key is None:
            return UNATTRIBUTED if dimension in ("project", "team", "department") else "—"
        if dimension == "provider":
            return PROVIDER_NAMES.get(key, demo_provider_label(key))
        if dimension == "project":
            return self.directory.projects.get(key, key)
        if dimension == "team":
            return self.directory.teams.get(key, key)
        if dimension == "department":
            return self.directory.departments.get(key, key)
        if dimension == "token_type":
            return TOKEN_LABELS.get(key, key)
        if dimension == "source":
            return {"usage": "Usage-based (API)", "subscription": "Subscriptions"}.get(key, key)
        return key


@dataclass(frozen=True)
class Filters:
    provider: str | None = None
    model: str | None = None
    project_id: str | None = None
    team_id: str | None = None
    department_id: str | None = None
    source: str | None = None

    def match(self, line: Line | TokenLine) -> bool:
        if self.provider and line.provider != self.provider:
            return False
        if self.model and line.model != self.model:
            return False
        if self.project_id and line.project_id != self.project_id:
            return False
        if self.team_id and line.team_id != self.team_id:
            return False
        if self.department_id and line.department_id != self.department_id:
            return False
        if self.source:
            source = line.source if isinstance(line, Line) else "usage"
            if source != self.source:
                return False
        return True

    def active(self) -> bool:
        return any(vars(self).values())


def key_of(dimension: str) -> Callable[[Line], str | None]:
    return {
        "provider": lambda line: line.provider,
        "model": lambda line: (
            line.model or ("Subscriptions" if line.source == "subscription" else "Other charges")
        ),
        "project": lambda line: line.project_id,
        "team": lambda line: line.team_id,
        "department": lambda line: line.department_id,
        "api_key": lambda line: line.api_key,
        "token_type": lambda line: line.token_type,
        "source": lambda line: line.source,
        "tool": lambda line: line.tool,
    }[dimension]


def daily_totals(lines: Iterable[Line]) -> dict[date, Decimal]:
    out: dict[date, Decimal] = defaultdict(Decimal)
    for line in lines:
        out[line.day] += line.cost
    return dict(out)


# ---------------------------------------------------------------- real organizations


async def load_directory(db: AsyncSession, org_id: uuid.UUID) -> Directory:
    d = Directory()
    for pid, name, team_id in await db.execute(
        select(Project.id, Project.name, Project.team_id).where(Project.org_id == org_id)
    ):
        d.projects[str(pid)] = name
        d.project_team[str(pid)] = str(team_id) if team_id else None
    for tid, name, dept_id in await db.execute(
        select(Team.id, Team.name, Team.department_id).where(Team.org_id == org_id)
    ):
        d.teams[str(tid)] = name
        d.team_department[str(tid)] = str(dept_id) if dept_id else None
    for did, name in await db.execute(
        select(Department.id, Department.name).where(Department.org_id == org_id)
    ):
        d.departments[str(did)] = name
    return d


def period_days(day: date, billing_period: str) -> int:
    if billing_period == "annual":
        return 366 if calendar.isleap(day.year) else 365
    return calendar.monthrange(day.year, day.month)[1]


def subscription_lines(
    subscription: Subscription,
    terms: list[SubscriptionTerm],
    start: date,
    end: date,
    directory: Directory,
) -> list[Line]:
    """One line per day the subscription runs: unit price x quantity / days in the period."""
    ordered = sorted(terms, key=lambda t: t.effective_from)
    first = max(start, subscription.start_date)
    last = min(end, subscription.end_date) if subscription.end_date else end
    project = str(subscription.project_id) if subscription.project_id else None
    team = str(subscription.team_id) if subscription.team_id else None
    dept = str(subscription.department_id) if subscription.department_id else None
    if project and not team:
        team, owner_dept = directory.owners(project)
        dept = dept or owner_dept
    if team and not dept:
        dept = directory.team_department.get(team)
    out: list[Line] = []
    day = first
    while day <= last:
        term = None
        for t in ordered:
            if t.effective_from <= day:
                term = t
            else:
                break
        if term is not None and term.quantity > 0:
            cost = term.unit_price * term.quantity / period_days(day, subscription.billing_period)
            out.append(
                Line(
                    day=day,
                    source="subscription",
                    provider="subscription",
                    model=None,
                    token_type="seat",  # noqa: S106 - a cost category, not a secret
                    project_id=project,
                    team_id=team,
                    department_id=dept,
                    api_key=None,
                    tool=subscription.name,
                    cost=cost,
                    units=Decimal(term.quantity),
                    ref=str(subscription.id),
                )
            )
        day += timedelta(1)
    return out


async def load_subscriptions(
    db: AsyncSession, org_id: uuid.UUID, start: date, end: date, directory: Directory
) -> list[Line]:
    subs = list(
        (
            await db.execute(
                select(Subscription).where(
                    Subscription.org_id == org_id,
                    Subscription.start_date <= end,
                    (Subscription.end_date.is_(None)) | (Subscription.end_date >= start),
                )
            )
        ).scalars()
    )
    if not subs:
        return []
    terms: dict[uuid.UUID, list[SubscriptionTerm]] = defaultdict(list)
    for term in (
        await db.execute(
            select(SubscriptionTerm).where(
                SubscriptionTerm.org_id == org_id,
                SubscriptionTerm.subscription_id.in_([s.id for s in subs]),
            )
        )
    ).scalars():
        terms[term.subscription_id].append(term)
    lines: list[Line] = []
    for sub in subs:
        lines += subscription_lines(sub, terms[sub.id], start, end, directory)
    return lines


async def load_ledger(db: AsyncSession, org_id: uuid.UUID, start: date, end: date) -> Ledger:
    directory = await load_directory(db, org_id)
    keys = {
        eid: f"{name} …{hint}" if hint else name
        for eid, name, hint in await db.execute(
            select(ExternalEntity.id, ExternalEntity.name, ExternalEntity.hint).where(
                ExternalEntity.org_id == org_id, ExternalEntity.kind == "api_key"
            )
        )
    }
    window = (UsageFact.org_id == org_id, UsageFact.day >= start, UsageFact.day <= end)
    lines: list[Line] = []
    for (
        day,
        integration_id,
        provider,
        model,
        line_item,
        project_id,
        key_id,
        cost,
    ) in await db.execute(
        select(
            UsageFact.day,
            UsageFact.integration_id,
            UsageFact.provider,
            UsageFact.model,
            UsageFact.line_item,
            UsageFact.project_id,
            UsageFact.api_key_entity_id,
            func.sum(UsageFact.cost_usd),
        )
        .where(*window, UsageFact.kind == "cost")
        .group_by(
            UsageFact.day,
            UsageFact.integration_id,
            UsageFact.provider,
            UsageFact.model,
            UsageFact.line_item,
            UsageFact.project_id,
            UsageFact.api_key_entity_id,
        )
    ):
        if not cost:
            continue
        project = str(project_id) if project_id else None
        team, dept = directory.owners(project)
        lines.append(
            Line(
                day=day,
                source="usage",
                provider=provider,
                model=model,
                token_type=token_type(line_item),
                project_id=project,
                team_id=team,
                department_id=dept,
                api_key=keys.get(key_id) if key_id else None,
                tool=PROVIDER_NAMES.get(provider, provider),
                cost=Decimal(cost),
                ref=str(integration_id),
            )
        )
    tokens: list[TokenLine] = []
    for day, provider, model, project_id, i, o, cr, cw in await db.execute(
        select(
            UsageFact.day,
            UsageFact.provider,
            UsageFact.model,
            UsageFact.project_id,
            func.sum(UsageFact.input_tokens),
            func.sum(UsageFact.output_tokens),
            func.sum(UsageFact.cache_read_tokens),
            func.sum(UsageFact.cache_write_tokens),
        )
        .where(*window, UsageFact.kind == "usage", UsageFact.model.is_not(None))
        .group_by(UsageFact.day, UsageFact.provider, UsageFact.model, UsageFact.project_id)
    ):
        project = str(project_id) if project_id else None
        team, dept = directory.owners(project)
        for kind, count in (("input", i), ("output", o), ("cache_read", cr), ("cache_write", cw)):
            if count:
                tokens.append(
                    TokenLine(day, provider, str(model), kind, project, team, dept, int(count))
                )
    lines += await load_subscriptions(db, org_id, start, end, directory)
    return Ledger(start, end, lines, tokens, directory, "measured")


# ---------------------------------------------------------------- demo organizations

# Invented directory for the demo workspace: project -> (team, department).
DEMO_OWNERS = {
    "Support Assistant": ("Support Tools", "Customer Success"),
    "Search Rerank": ("Search", "Engineering"),
    "Code Review Bot": ("Developer Productivity", "Engineering"),
    "Docs Summarizer": ("Knowledge", "Operations"),
    "Internal Chat": ("IT", "Operations"),
}
# Share of a model's spend and of its tokens by token type (illustrative).
DEMO_SPEND_SPLIT = (
    ("input", Decimal("0.34")),
    ("output", Decimal("0.56")),
    ("cache_read", Decimal("0.10")),
)
DEMO_TOKEN_SPLIT = (
    ("input", Decimal("0.58")),
    ("output", Decimal("0.22")),
    ("cache_read", Decimal("0.20")),
)
# (name, monthly price per seat, seats, start days ago, seat change (days ago, seats))
DEMO_SUBSCRIPTIONS = (
    (
        "Coding assistant (demo)",
        Decimal("19"),
        112,
        400,
        (12, 120),
        ("Developer Productivity", "Engineering"),
    ),
    ("Chat assistant (demo)", Decimal("30"), 60, 400, None, (None, "Operations")),
)


def demo_provider_label(key: str) -> str:
    return {"subscription": "Subscriptions"}.get(key, key)


def _demo_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"cairn-demo/{name}"))


def demo_directory() -> Directory:
    d = Directory()
    for project, (team, dept) in DEMO_OWNERS.items():
        pid, tid, did = _demo_id(project), _demo_id(team), _demo_id(dept)
        d.projects[pid] = project
        d.teams[tid] = team
        d.departments[did] = dept
        d.project_team[pid] = tid
        d.team_department[tid] = did
    return d


def demo_ledger(seed: str, start: date, end: date, today: date) -> Ledger:
    """The demo workspace's invented ledger. Generating it is pure but costly (a year of
    lines), so the frozen lines are cached; each call still gets its own Ledger, lists and
    directory, because callers add to them (subscriptions a visitor creates)."""
    lines, tokens = _demo_lines(seed, start, end, today)
    return Ledger(start, end, list(lines), list(tokens), demo_directory(), "demo")


@lru_cache(maxsize=64)
def _demo_lines(
    seed: str, start: date, end: date, today: date
) -> tuple[tuple[Line, ...], tuple[TokenLine, ...]]:
    directory = demo_directory()
    lines: list[Line] = []
    tokens: list[TokenLine] = []
    usage_end = min(end, today)  # usage stops today; known subscription charges continue
    day = start
    while day <= usage_end:
        for model in demo.MODELS:
            spend, volume = demo.model_day(seed, model, day, today)
            if spend <= 0:
                continue
            provider = model.provider  # display name doubles as the demo provider key
            name = model.label  # real model names already say whose they are
            shares = [(p, Decimal(str(s[model.key]))) for p, s in demo.PROJECTS if model.key in s]
            rest = Decimal(1) - sum((s for _, s in shares), ZERO)
            owners: list[tuple[str | None, Decimal]] = [(_demo_id(p), s) for p, s in shares]
            if rest > 0:
                owners.append((None, rest))
            for project_id, share in owners:
                team, dept = directory.owners(project_id)
                for kind, part in DEMO_SPEND_SPLIT:
                    lines.append(
                        Line(day, "usage", provider, name, kind, project_id, team, dept,
                             None, provider, spend * share * part)
                    )  # fmt: skip
                for kind, part in DEMO_TOKEN_SPLIT:
                    tokens.append(
                        TokenLine(day, provider, name, kind, project_id, team, dept,
                                  int(volume * share * part))
                    )  # fmt: skip
        day += timedelta(1)
    for sub, terms in demo_subscriptions(today):
        lines += subscription_lines(sub, terms, start, end, directory)
    return tuple(lines), tuple(tokens)


def demo_subscriptions(today: date) -> list[tuple[Subscription, list[SubscriptionTerm]]]:
    """The demo workspace's generated subscriptions (generic names, invented prices).
    Not stored: the demo ledger and the Subscriptions list both build them from here."""
    out = []
    for index, (name, price, seats, started, change, (team_name, dept_name)) in enumerate(
        DEMO_SUBSCRIPTIONS
    ):
        sub = Subscription(
            id=uuid.UUID(_demo_id(f"subscription-{index}")),
            name=name,
            vendor="Demo",
            billing_period="monthly",
            start_date=today - timedelta(started),
            end_date=None,
            team_id=uuid.UUID(_demo_id(team_name)) if team_name else None,
            department_id=uuid.UUID(_demo_id(dept_name)),
        )
        terms = [SubscriptionTerm(effective_from=sub.start_date, unit_price=price, quantity=seats)]
        if change:
            terms.append(
                SubscriptionTerm(
                    effective_from=today - timedelta(change[0]),
                    unit_price=price,
                    quantity=change[1],
                )
            )
        out.append((sub, terms))
    return out


async def get_ledger(
    db: AsyncSession, org_id: uuid.UUID, is_demo: bool, start: date, end: date, today: date
) -> Ledger:
    if is_demo:
        ledger = demo_ledger(str(org_id), start, end, today)
        # Subscriptions a visitor adds to the demo workspace count too.
        ledger.lines += await load_subscriptions(db, org_id, start, end, ledger.directory)
        return ledger
    return await load_ledger(db, org_id, start, end)
