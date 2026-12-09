"""Adoption: who has an AI tool seat, who uses it, which features and models, by department.

Definitions (shown in the product too):
- A user is *active* on a day when they initiated an interaction, received generated code, or
  used chat, agent mode or the CLI that day (provider daily report).
- A seat is *used in a range* when its user was active in the range, or the provider's own
  "last activity" timestamp falls inside it.
- A seat is *idle* when its last use is more than IDLE_DAYS ago, or it was never used and was
  assigned more than IDLE_DAYS ago. Idle is always "as of today", whatever range is selected.
- A provider login belongs to a person through a manual link, or when the person's external
  ID equals the login (case-insensitive). Cairn never guesses from names or emails.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adoption.models import IdentityLink, Seat, UserActivityDaily
from app.directory.models import Department, Person, Team
from app.insights.overview import _usd, previous_period
from app.integrations.connectors import PROVIDER_NAMES, SEAT_PROVIDERS
from app.integrations.models import Integration, UsageFact
from app.integrations.router import health

IDLE_DAYS = 30
NO_DEPARTMENT = "No department"
NOT_IN_DIRECTORY = "Not in the directory"
FEATURE_LABELS = {
    "code_completion": "Code completion",
    "chat_inline": "Inline chat",
    "chat_panel_ask_mode": "Chat (ask)",
    "chat_panel_edit_mode": "Chat (edit)",
    "chat_panel_agent_mode": "Agent mode",
    "chat_panel_plan_mode": "Plan mode",
    "chat_panel_custom_mode": "Custom chat mode",
    "chat_panel_unknown_mode": "Chat (other)",
    "agent_edit": "Agent edits",
    "copilot_cli": "Copilot CLI",
    "copilot_app": "Copilot app",
    "others": "Other",
}


class SeatSummary(BaseModel):
    total: int
    used_in_range: int
    idle: int
    new_unused: int
    pending_cancellation: int


class DailyActive(BaseModel):
    date: date
    active_users: int


class DepartmentRow(BaseModel):
    department: str
    seats: int
    used: int
    idle: int


class UsageRow(BaseModel):
    name: str
    users: int
    activity: int


class ApiModelRow(BaseModel):
    provider: str
    model: str
    requests: int
    spend: str


class SeatRowOut(BaseModel):
    seat_id: uuid.UUID
    tool: str
    login: str
    person: str | None
    department: str | None
    plan_type: str | None
    assigned_at: datetime | None
    last_used_on: date | None
    last_activity_editor: str | None
    days_idle: int | None
    pending_cancellation_date: date | None


class LoginRow(BaseModel):
    external_user_id: str
    login: str
    person_id: uuid.UUID | None
    person: str | None
    link_id: uuid.UUID | None  # set when the match is a manual link
    last_used_on: date | None


class ToolStatus(BaseModel):
    tool: str
    name: str
    health: str
    last_synced_at: datetime | None


class AdoptionOut(BaseModel):
    evidence: str  # measured | demo | none
    start: date
    end: date
    previous_start: date
    previous_end: date
    idle_days: int = IDLE_DAYS
    seats: SeatSummary | None
    active_users: dict[str, int] | None  # current, previous
    daily: list[DailyActive]
    by_department: list[DepartmentRow]
    features: list[UsageRow]
    editors: list[UsageRow]
    models: list[UsageRow]
    api_models: list[ApiModelRow]
    # Per-person lists: only for roles that may see members (else None).
    idle_seats: list[SeatRowOut] | None
    logins: list[LoginRow] | None
    tools: list[ToolStatus]


class _Agg:
    def __init__(self) -> None:
        self.users: set[str] = set()
        self.activity = 0

    def add(self, user: str, count: int) -> None:
        self.users.add(user)
        self.activity += count


def _rows(source: dict[str, _Agg], labels: dict[str, str] | None = None) -> list[UsageRow]:
    out = [
        UsageRow(name=(labels or {}).get(key, key), users=len(v.users), activity=v.activity)
        for key, v in source.items()
    ]
    return sorted(out, key=lambda r: (-r.users, -r.activity, r.name))


def empty_adoption(start: date, end: date, tools: list[ToolStatus] | None = None) -> AdoptionOut:
    ps, pe = previous_period(start, end)
    return AdoptionOut(
        evidence="none",
        start=start,
        end=end,
        previous_start=ps,
        previous_end=pe,
        seats=None,
        active_users=None,
        daily=[],
        by_department=[],
        features=[],
        editors=[],
        models=[],
        api_models=[],
        idle_seats=None,
        logins=None,
        tools=tools or [],
    )


def _dt_day(value: datetime | None) -> date | None:
    return value.astimezone(UTC).date() if value else None


async def _people(db: AsyncSession, org_id: uuid.UUID) -> dict[uuid.UUID, tuple[str, str]]:
    """person id -> (display name, department name)."""
    rows = (
        await db.execute(
            select(Person.id, Person.full_name, Person.email, Department.name)
            .outerjoin(Team, Team.id == Person.team_id)
            .outerjoin(Department, Department.id == Team.department_id)
            .where(Person.org_id == org_id)
        )
    ).all()
    return {pid: (name or email, dept or NO_DEPARTMENT) for pid, name, email, dept in rows}


async def _resolver(
    db: AsyncSession, org_id: uuid.UUID
) -> tuple[dict[str, IdentityLink], dict[str, uuid.UUID]]:
    links = {
        link.external_user_id: link
        for link in (
            await db.execute(
                select(IdentityLink).where(
                    IdentityLink.org_id == org_id, IdentityLink.provider == "github"
                )
            )
        ).scalars()
    }
    by_external_id = {
        ext.lower(): pid
        for pid, ext in (
            await db.execute(
                select(Person.id, Person.external_id).where(
                    Person.org_id == org_id, Person.external_id.is_not(None)
                )
            )
        ).all()
        if ext
    }
    return links, by_external_id


async def measured_adoption(
    db: AsyncSession,
    org_id: uuid.UUID,
    start: date,
    end: date,
    today: date,
    now: datetime,
    *,
    show_people: bool,
) -> AdoptionOut:
    integrations = list(
        (
            await db.execute(
                select(Integration)
                .where(Integration.org_id == org_id)
                .order_by(Integration.created_at)
            )
        ).scalars()
    )
    tools = [
        ToolStatus(
            tool=PROVIDER_NAMES[i.provider],
            name=i.name,
            health=health(i, now),
            last_synced_at=i.last_success_at,
        )
        for i in integrations
        if i.provider in SEAT_PROVIDERS
    ]
    api_models = await _api_models(db, org_id, start, end)
    seats = list(
        (
            await db.execute(select(Seat).where(Seat.org_id == org_id, Seat.status == "active"))
        ).scalars()
    )
    if not seats and not tools:
        out = empty_adoption(start, end)
        if api_models:
            out.api_models = api_models
            out.evidence = "measured"
        return out
    if not seats:
        out = empty_adoption(start, end, tools)
        out.api_models = api_models
        return out

    ps, pe = previous_period(start, end)
    activity = (
        await db.execute(
            select(UserActivityDaily).where(
                UserActivityDaily.org_id == org_id,
                UserActivityDaily.day >= ps,
                UserActivityDaily.day <= end,
            )
        )
    ).scalars()
    current: list[UserActivityDaily] = []
    previous_users: set[str] = set()
    for row in activity:
        if not row.active:
            continue
        if row.day >= start:
            current.append(row)
        else:
            previous_users.add(row.external_user_id)

    # Last use per user over all synced history, not only the selected range.
    last_active = {
        ext: day
        for ext, day in (
            await db.execute(
                select(UserActivityDaily.external_user_id, func.max(UserActivityDaily.day))
                .where(UserActivityDaily.org_id == org_id, UserActivityDaily.active)
                .group_by(UserActivityDaily.external_user_id)
            )
        ).all()
    }

    people = await _people(db, org_id)
    links, by_external_id = await _resolver(db, org_id)

    def person_of(external_user_id: str, login: str) -> uuid.UUID | None:
        link = links.get(external_user_id)
        if link is not None:
            return link.person_id
        return by_external_id.get(login.lower())

    current_users = {r.external_user_id for r in current}
    idle_cutoff = today - timedelta(days=IDLE_DAYS)
    summary = SeatSummary(total=0, used_in_range=0, idle=0, new_unused=0, pending_cancellation=0)
    departments: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    idle_rows: list[SeatRowOut] = []
    logins: dict[str, LoginRow] = {}
    tool_of = {i.id: PROVIDER_NAMES[i.provider] for i in integrations}
    for seat in seats:
        seat_last = max(
            (
                d
                for d in (_dt_day(seat.last_activity_at), last_active.get(seat.external_user_id))
                if d
            ),
            default=None,
        )
        used = seat.external_user_id in current_users or (
            seat_last is not None and start <= seat_last <= end
        )
        assigned = _dt_day(seat.assigned_at)
        if seat_last is not None:
            idle = seat_last < idle_cutoff
            new_unused = False
        else:
            idle = assigned is None or assigned < idle_cutoff
            new_unused = not idle
        pid = person_of(seat.external_user_id, seat.user_login)
        name, dept = people.get(pid, (None, NOT_IN_DIRECTORY)) if pid else (None, NOT_IN_DIRECTORY)
        summary.total += 1
        summary.used_in_range += used
        summary.idle += idle
        summary.new_unused += new_unused
        summary.pending_cancellation += seat.pending_cancellation_date is not None
        bucket = departments[dept]
        bucket[0] += 1
        bucket[1] += used
        bucket[2] += idle
        if idle:
            idle_rows.append(
                SeatRowOut(
                    seat_id=seat.id,
                    tool=tool_of.get(seat.integration_id, "AI tool"),
                    login=seat.user_login,
                    person=name,
                    department=dept if pid else None,
                    plan_type=seat.plan_type,
                    assigned_at=seat.assigned_at,
                    last_used_on=seat_last,
                    last_activity_editor=seat.last_activity_editor,
                    days_idle=(today - seat_last).days if seat_last else None,
                    pending_cancellation_date=seat.pending_cancellation_date,
                )
            )
        link = links.get(seat.external_user_id)
        logins[seat.external_user_id] = LoginRow(
            external_user_id=seat.external_user_id,
            login=seat.user_login,
            person_id=pid,
            person=name,
            link_id=link.id if link else None,
            last_used_on=seat_last,
        )

    daily_sets: dict[date, set[str]] = defaultdict(set)
    features: dict[str, _Agg] = defaultdict(_Agg)
    editors: dict[str, _Agg] = defaultdict(_Agg)
    models: dict[str, _Agg] = defaultdict(_Agg)
    for row in current:
        daily_sets[row.day].add(row.external_user_id)
        for target, values in ((features, row.features), (editors, row.ides), (models, row.models)):
            for key, count in (values or {}).items():
                target[key].add(row.external_user_id, int(count))

    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    return AdoptionOut(
        evidence="measured",
        start=start,
        end=end,
        previous_start=ps,
        previous_end=pe,
        seats=summary,
        active_users={"current": len(current_users), "previous": len(previous_users)},
        daily=[DailyActive(date=d, active_users=len(daily_sets.get(d, ()))) for d in days],
        by_department=sorted(
            (
                DepartmentRow(department=k, seats=v[0], used=v[1], idle=v[2])
                for k, v in departments.items()
            ),
            key=lambda r: (r.department == NOT_IN_DIRECTORY, -r.seats, r.department),
        ),
        features=_rows(features, FEATURE_LABELS),
        editors=_rows(editors),
        models=_rows(models),
        api_models=api_models,
        idle_seats=sorted(idle_rows, key=lambda r: -(r.days_idle or 10**6))
        if show_people
        else None,
        logins=sorted(logins.values(), key=lambda r: (r.person_id is not None, r.login.lower()))
        if show_people
        else None,
        tools=tools,
    )


async def _api_models(
    db: AsyncSession, org_id: uuid.UUID, start: date, end: date
) -> list[ApiModelRow]:
    """Model adoption on pay-per-use APIs, from measured usage (Phase 5 facts)."""
    usage = {
        (p, m): int(req or 0)
        for p, m, req in (
            await db.execute(
                select(UsageFact.provider, UsageFact.model, func.sum(UsageFact.requests))
                .where(
                    UsageFact.org_id == org_id,
                    UsageFact.kind == "usage",
                    UsageFact.day >= start,
                    UsageFact.day <= end,
                    UsageFact.model.is_not(None),
                )
                .group_by(UsageFact.provider, UsageFact.model)
            )
        ).all()
    }
    spend = {
        (p, m): Decimal(total or 0)
        for p, m, total in (
            await db.execute(
                select(UsageFact.provider, UsageFact.model, func.sum(UsageFact.cost_usd))
                .where(
                    UsageFact.org_id == org_id,
                    UsageFact.kind == "cost",
                    UsageFact.day >= start,
                    UsageFact.day <= end,
                    UsageFact.model.is_not(None),
                )
                .group_by(UsageFact.provider, UsageFact.model)
            )
        ).all()
    }
    keys = set(usage) | set(spend)
    out = [
        ApiModelRow(
            provider=PROVIDER_NAMES.get(p, p),
            model=str(m),
            requests=usage.get((p, m), 0),
            spend=_usd(spend.get((p, m), Decimal(0))),
        )
        for p, m in keys
    ]
    return sorted(out, key=lambda r: (-r.requests, r.model))
