"""Deterministic, invented adoption data for demo workspaces only (labelled DEMO in the UI).

Same organization and range -> same numbers. Nothing here is shown for a real organization.
"""

from __future__ import annotations

import hashlib
import random
import uuid
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache

from app.adoption.service import (
    FEATURE_LABELS,
    IDLE_DAYS,
    AdoptionOut,
    ApiModelRow,
    DailyActive,
    DepartmentRow,
    SeatRowOut,
    SeatSummary,
    ToolStatus,
    UsageRow,
)
from app.insights.overview import previous_period

# (department, seats, chance a seat holder uses Copilot on a working day)
DEPARTMENTS = [
    ("Engineering", 64, 0.78),
    ("Data", 18, 0.66),
    ("Product", 12, 0.35),
    ("Design", 8, 0.22),
    ("Support", 10, 0.30),
]
FEATURES = [
    ("code_completion", 0.92),
    ("chat_panel_ask_mode", 0.71),
    ("chat_inline", 0.48),
    ("chat_panel_agent_mode", 0.39),
    ("chat_panel_edit_mode", 0.26),
    ("copilot_cli", 0.12),
]
EDITORS = [("vscode", 0.74), ("intellij", 0.21), ("visualstudio", 0.07), ("neovim", 0.03)]
MODELS = [
    ("auto", 0.61),
    ("gpt-6.2-sol", 0.36),
    ("claude-sonnet-5-5", 0.29),
    ("gemini-3.8-flash", 0.08),
]


def _rng(*parts: object) -> random.Random:
    seed = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return random.Random(int.from_bytes(seed[:8], "big"))  # noqa: S311 - demo data only


def demo_adoption(org_id: str, start: date, end: date, today: date) -> AdoptionOut:
    """Generating this is pure but costly (a random draw per seat per day), so the result is
    cached; each caller gets its own deep copy so nothing can change the cached one."""
    return _demo_adoption(org_id, start, end, today).model_copy(deep=True)


@lru_cache(maxsize=64)
def _demo_adoption(org_id: str, start: date, end: date, today: date) -> AdoptionOut:
    ps, pe = previous_period(start, end)
    seats: list[tuple[str, str, float, date | None, date]] = []  # login, dept, rate, last, assigned
    for dept, count, rate in DEPARTMENTS:
        for i in range(count):
            r = _rng(org_id, "seat", dept, i)
            login = f"{dept.lower()}-{i + 1:02d}"
            personal = max(0.0, min(1.0, rate + r.uniform(-0.25, 0.2)))
            assigned = today - timedelta(days=r.randint(20, 400))
            if r.random() < 0.13:  # never or long ago
                last = None if r.random() < 0.4 else today - timedelta(days=r.randint(31, 120))
                personal = 0.0
            else:
                last = today - timedelta(days=r.randint(0, 4))
            seats.append((login, dept, personal, last, assigned))

    def active_on(day: date, login: str, rate: float) -> bool:
        if rate == 0.0 or (day.weekday() >= 5 and _rng(org_id, login, day, "wk").random() > 0.1):
            return False
        return _rng(org_id, login, day).random() < rate

    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    prev_days = [ps + timedelta(days=i) for i in range((pe - ps).days + 1)]
    current: dict[str, int] = {}
    daily: list[DailyActive] = []
    for day in days:
        n = 0
        for login, _, rate, _, _ in seats:
            if day <= today and active_on(day, login, rate):
                current[login] = current.get(login, 0) + 1
                n += 1
        daily.append(DailyActive(date=day, active_users=n))
    previous = {
        login
        for login, _, rate, _, _ in seats
        for day in prev_days
        if active_on(day, login, rate * 0.93)
    }

    idle_cutoff = today - timedelta(days=IDLE_DAYS)
    by_dept: dict[str, list[int]] = {d: [0, 0, 0] for d, _, _ in DEPARTMENTS}
    idle_rows: list[SeatRowOut] = []
    summary = SeatSummary(total=0, used_in_range=0, idle=0, new_unused=0, pending_cancellation=0)
    for idx, (login, dept, _, last, assigned) in enumerate(seats):
        used = login in current
        idle = (last is None and assigned < idle_cutoff) or (
            last is not None and last < idle_cutoff
        )
        summary.total += 1
        summary.used_in_range += used
        summary.idle += idle
        summary.new_unused += last is None and not idle
        pending = idle and idx % 5 == 0
        summary.pending_cancellation += pending
        by_dept[dept][0] += 1
        by_dept[dept][1] += used
        by_dept[dept][2] += idle
        if idle:
            idle_rows.append(
                SeatRowOut(
                    seat_id=uuid.uuid5(uuid.NAMESPACE_URL, f"{org_id}/{login}"),
                    tool="GitHub Copilot",
                    login=login,
                    person=f"Demo person {idx + 1}",
                    department=dept,
                    plan_type="business",
                    assigned_at=datetime.combine(assigned, datetime.min.time(), tzinfo=UTC),
                    last_used_on=last,
                    last_activity_editor="vscode/1.106" if last else None,
                    days_idle=(today - last).days if last else None,
                    pending_cancellation_date=today + timedelta(days=12) if pending else None,
                )
            )

    users = len(current)
    activity = sum(current.values())

    def usage(
        items: list[tuple[str, float]], labels: dict[str, str] | None = None
    ) -> list[UsageRow]:
        return [
            UsageRow(
                name=(labels or {}).get(name, name),
                users=round(users * share),
                activity=round(activity * share * 9),
            )
            for name, share in items
        ]

    return AdoptionOut(
        evidence="demo",
        start=start,
        end=end,
        previous_start=ps,
        previous_end=pe,
        seats=summary,
        active_users={"current": users, "previous": len(previous)},
        daily=daily,
        by_department=[
            DepartmentRow(department=d, seats=v[0], used=v[1], idle=v[2])
            for d, v in by_dept.items()
        ],
        features=usage(FEATURES, FEATURE_LABELS),
        editors=usage(EDITORS),
        models=usage(MODELS),
        api_models=[
            ApiModelRow(provider="OpenAI", model="gpt-6-luna", requests=48210, spend="912.40"),
            ApiModelRow(
                provider="Anthropic", model="claude-sonnet-5-5", requests=21877, spend="1310.05"
            ),
            ApiModelRow(provider="OpenAI", model="gpt-6.2-sol", requests=6402, spend="1188.92"),
        ],
        idle_seats=sorted(idle_rows, key=lambda r: -(r.days_idle or 10**6)),
        logins=[],
        tools=[
            ToolStatus(
                tool="GitHub Copilot",
                name="Demo",
                health="healthy",
                last_synced_at=datetime.combine(today, datetime.min.time(), tzinfo=UTC),
            )
        ],
    )
