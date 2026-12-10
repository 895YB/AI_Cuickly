"""Cost workspace API: explorer, breakdown, explanation, forecast, anomalies, CSV export,
budgets and alerts. Amounts are USD strings with two decimals."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select

from app.audit import service as audit
from app.auth.deps import DB
from app.control.demo import demo_budgets
from app.control.rules import visible_budget
from app.directory.models import Department, Project, Team
from app.insights.overview import previous_period, utc_now
from app.insights.router import End, Start, checked_range
from app.integrations.connectors import PROVIDER_NAMES
from app.spend.alerts import thresholds_for
from app.spend.anomalies import WINDOW, Thresholds
from app.spend.forecast import ForecastResult
from app.spend.ledger import (
    DIMENSIONS,
    TOKEN_TYPES,
    Filters,
    Ledger,
    demo_provider_label,
    get_ledger,
    key_of,
    load_directory,
)
from app.spend.models import AlertEvent, AnomalyReview, Budget, SpendSettings
from app.spend.service import (
    HISTORY_DAYS,
    anomalies,
    breakdown,
    budget_period,
    budget_status,
    explain_change,
    forecast,
    in_range,
    month_bounds,
    quarter_bounds,
    timeseries,
    usd,
)
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Organization
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1", tags=["spend"])
Reader = Annotated[OrgContext, Depends(require(Permission.ORG_READ))]
Writer = Annotated[OrgContext, Depends(require(Permission.SPEND_WRITE))]
Dimension = Literal[
    "provider", "model", "project", "team", "department", "api_key", "token_type", "source", "tool"
]
Interval = Literal["day", "week", "month"]
assert set(DIMENSIONS) == set(Dimension.__args__)  # type: ignore[attr-defined]


def filters_dep(
    provider: Annotated[str | None, Query(max_length=40)] = None,
    model: Annotated[str | None, Query(max_length=200)] = None,
    project_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    source: Literal["usage", "subscription"] | None = None,
) -> Filters:
    return Filters(
        provider=provider,
        model=model,
        project_id=str(project_id) if project_id else None,
        team_id=str(team_id) if team_id else None,
        department_id=str(department_id) if department_id else None,
        source=source,
    )


FiltersQ = Annotated[Filters, Depends(filters_dep)]


async def _ledger(db: DB, ctx: OrgContext, start: date, end: date, today: date) -> Ledger:
    org = await db.get_one(Organization, ctx.org_id)
    ledger = await get_ledger(db, ctx.org_id, org.is_demo, start, end, today)
    return ledger.scoped(ctx.teams)  # team leads: only their teams' lines


async def _visible(db: DB, ctx: OrgContext, budgets: list[Budget]) -> list[Budget]:
    """Team leads see only budgets for one of their teams (team, or a project of the team)."""
    if ctx.teams is None:
        return budgets
    directory = await load_directory(db, ctx.org_id)
    return [b for b in budgets if visible_budget(b, directory, ctx.teams)]


def _today() -> date:
    return utc_now().date()


# ---------------------------------------------------------------- output models


class BacktestOut(BaseModel):
    horizon_days: int
    origins: int
    mape_pct: str | None


class ForecastOut(BaseModel):
    evidence: str = "estimated"
    period_start: date
    period_end: date
    data_through: date
    actual: str
    point: str
    low: str
    high: str
    remaining_fixed: str
    band: str  # backtest | fallback | none
    method: str
    backtest: BacktestOut | None


def forecast_out(f: ForecastResult) -> ForecastOut:
    bt = f.backtest
    return ForecastOut(
        period_start=f.period_start,
        period_end=f.period_end,
        data_through=f.data_through,
        actual=usd(f.actual),
        point=usd(f.point),
        low=usd(f.low),
        high=usd(f.high),
        remaining_fixed=usd(f.remaining_fixed),
        band=f.band,
        method=f.method,
        backtest=BacktestOut(
            horizon_days=bt.horizon_days,
            origins=bt.origins,
            mape_pct=f"{bt.mape * 100:.1f}" if bt.mape is not None else None,
        )
        if bt
        else None,
    )


class BudgetStatusOut(BaseModel):
    period_start: date
    period_end: date
    actual: str
    used_pct: str
    forecast: ForecastOut
    forecast_pct: str
    state: str  # ok | warning | at_risk | over
    crossed: list[int]


class BudgetOut(BaseModel):
    id: uuid.UUID
    name: str
    scope_type: str
    scope_ref: str | None
    scope_label: str
    period: str
    amount: str
    thresholds: list[int]
    alert_on_forecast: bool
    status: BudgetStatusOut
    demo: bool = False  # invented demo budget: read-only, never alerts


class SummaryOut(BaseModel):
    evidence: str
    currency: str = "USD"
    start: date
    end: date
    previous_start: date
    previous_end: date
    total: str
    previous: str
    usage: str
    subscriptions: str
    unattributed: str
    month_to_date: str
    forecast: ForecastOut
    budgets: list[BudgetOut]
    open_anomalies: int


class BreakdownRowOut(BaseModel):
    key: str | None
    label: str
    cost: str
    previous: str
    share_pct: str
    split: dict[str, str]
    tokens: int


class BreakdownOut(BaseModel):
    evidence: str
    group_by: str
    start: date
    end: date
    previous_start: date
    previous_end: date
    total: str
    rows: list[BreakdownRowOut]


class SeriesOut(BaseModel):
    key: str
    label: str


class PointOut(BaseModel):
    date: date
    values: dict[str, str]


class TimeseriesOut(BaseModel):
    evidence: str
    group_by: str
    interval: str
    series: list[SeriesOut]
    points: list[PointOut]


class MoverOut(BaseModel):
    name: str
    previous: str
    current: str


class ExplainOut(BaseModel):
    evidence: str
    base_start: date
    base_end: date
    start: date
    end: date
    previous: str
    current: str
    change: str
    effects: dict[str, str]
    rounding_residual: str
    sentence: str
    movers: list[MoverOut]
    method: str


class AnomalyOut(BaseModel):
    dimension: str
    key: str
    label: str
    day: date
    actual: str
    baseline: str
    delta: str
    z: float | None
    direction: str
    status: str  # open | acknowledged | dismissed
    reason: str | None


class AnomaliesOut(BaseModel):
    evidence: str
    start: date
    end: date
    method: str
    thresholds: dict[str, str]
    items: list[AnomalyOut]


EXPLAIN_METHOD = (
    "Volume, mix, price, new and discontinued effects are computed per model and token type "
    "from measured cost and token counts; subscriptions split into seat-count and price "
    "changes. Effects are rounded to cents and always sum exactly to the change; any rounding "
    "remainder is added to the price effect and reported."
)
ANOMALY_METHOD = (
    "Robust z-score per provider, model and project: (day - median of the previous 28 days) / "
    "(1.4826 x median absolute deviation). Flagged when |z| reaches the threshold and the "
    "difference is at least the dollar and percent floors."
)


# ---------------------------------------------------------------- helpers


async def _scope_label(db: DB, budget: Budget) -> str:
    ref = budget.scope_ref
    if budget.scope_type == "org" or ref is None:
        return "Whole organization"
    model = {"department": Department, "team": Team, "project": Project}.get(budget.scope_type)
    if model is not None:
        row: Any = await db.get(model, uuid.UUID(ref))
        name = row.name if row is not None and row.org_id == budget.org_id else "(deleted)"
        return f"{budget.scope_type.capitalize()}: {name}"
    if budget.scope_type == "provider":
        return f"Provider: {PROVIDER_NAMES.get(ref, demo_provider_label(ref))}"
    return f"{budget.scope_type.capitalize()}: {ref}"


async def _budgets_out(
    db: DB, ctx: OrgContext, budgets: list[Budget], today: date, ledger: Ledger | None = None
) -> list[BudgetOut]:
    if not budgets:
        return []
    if ledger is None:
        periods = [budget_period(b, today) for b in budgets]
        ledger = await _ledger(
            db,
            ctx,
            min(p[0] for p in periods) - timedelta(HISTORY_DAYS),
            max(p[1] for p in periods),
            today,
        )
    out = []
    for b in budgets:
        s = budget_status(ledger, b, today)
        out.append(
            BudgetOut(
                id=b.id,
                name=b.name,
                scope_type=b.scope_type,
                scope_ref=b.scope_ref,
                scope_label=await _scope_label(db, b),
                period=b.period,
                amount=usd(b.amount),
                thresholds=sorted(b.thresholds),
                alert_on_forecast=b.alert_on_forecast,
                status=BudgetStatusOut(
                    period_start=s.period[0],
                    period_end=s.period[1],
                    actual=usd(s.actual),
                    used_pct=str(s.used_pct),
                    forecast=forecast_out(s.forecast),
                    forecast_pct=str(s.forecast_pct),
                    state=s.state,
                    crossed=s.crossed,
                ),
            )
        )
    return out


async def _thresholds(db: DB, ctx: OrgContext) -> Thresholds:
    return await thresholds_for(db, ctx.org_id)


async def _reviews(
    db: DB, ctx: OrgContext, start: date, end: date
) -> dict[tuple[str, str, date], AnomalyReview]:
    return {
        (r.dimension, r.key, r.day): r
        for r in (
            await db.execute(
                select(AnomalyReview).where(
                    AnomalyReview.org_id == ctx.org_id,
                    AnomalyReview.day >= start,
                    AnomalyReview.day <= end,
                )
            )
        ).scalars()
    }


# ---------------------------------------------------------------- spend


@router.get("/spend/summary", response_model=SummaryOut)
async def summary(ctx: Reader, db: DB, start: Start, end: End) -> SummaryOut:
    today = _today()
    start, end = checked_range(start, end, today)
    ps, pe = previous_period(start, end)
    month = month_bounds(today)
    budgets = await _visible(
        db,
        ctx,
        list(
            (
                await db.execute(
                    select(Budget).where(Budget.org_id == ctx.org_id).order_by(Budget.created_at)
                )
            ).scalars()
        ),
    )
    periods = [budget_period(b, today) for b in budgets] + [month]
    window_start = min([ps, *(p[0] - timedelta(HISTORY_DAYS) for p in periods)])
    ledger = await _ledger(db, ctx, window_start, max(p[1] for p in periods), today)
    filters = Filters()
    current = in_range(ledger.lines, start, end, filters)
    total = sum((x.cost for x in current), Decimal(0))
    previous = sum((x.cost for x in in_range(ledger.lines, ps, pe, filters)), Decimal(0))
    subscriptions = sum((x.cost for x in current if x.source == "subscription"), Decimal(0))
    unattributed = sum(
        (x.cost for x in current if x.source == "usage" and x.project_id is None), Decimal(0)
    )
    mtd = sum((x.cost for x in in_range(ledger.lines, month[0], today, filters)), Decimal(0))
    thresholds = await _thresholds(db, ctx)
    found = anomalies(ledger, start, end, thresholds)
    reviews = await _reviews(db, ctx, start, end)
    open_count = sum((a.dimension, a.key, a.day) not in reviews for a in found)
    return SummaryOut(
        evidence=ledger.evidence,
        start=start,
        end=end,
        previous_start=ps,
        previous_end=pe,
        total=usd(total),
        previous=usd(previous),
        usage=usd(total - subscriptions),
        subscriptions=usd(subscriptions),
        unattributed=usd(unattributed),
        month_to_date=usd(mtd),
        forecast=forecast_out(forecast(ledger, filters, month, today)),
        budgets=await _budgets_out(db, ctx, budgets, today, ledger),
        open_anomalies=open_count,
    )


@router.get("/spend/breakdown", response_model=BreakdownOut)
async def get_breakdown(
    ctx: Reader,
    db: DB,
    start: Start,
    end: End,
    filters: FiltersQ,
    group_by: Dimension = "provider",
) -> BreakdownOut:
    today = _today()
    start, end = checked_range(start, end, today)
    ps, pe = previous_period(start, end)
    ledger = await _ledger(db, ctx, ps, end, today)
    rows = breakdown(ledger, group_by, filters, start, end, ps, pe)
    total = sum((r.cost for r in rows), Decimal(0))
    return BreakdownOut(
        evidence=ledger.evidence,
        group_by=group_by,
        start=start,
        end=end,
        previous_start=ps,
        previous_end=pe,
        total=usd(total),
        rows=[
            BreakdownRowOut(
                key=r.key,
                label=r.label,
                cost=usd(r.cost),
                previous=usd(r.previous),
                share_pct=f"{(r.cost / total * 100) if total else 0:.1f}",
                split={k: usd(v) for k, v in r.split.items()},
                tokens=r.tokens,
            )
            for r in rows
        ],
    )


@router.get("/spend/timeseries", response_model=TimeseriesOut)
async def get_timeseries(
    ctx: Reader,
    db: DB,
    start: Start,
    end: End,
    filters: FiltersQ,
    group_by: Dimension = "provider",
    interval: Interval = "day",
) -> TimeseriesOut:
    today = _today()
    start, end = checked_range(start, end, today)
    ledger = await _ledger(db, ctx, start, end, today)
    series, points = timeseries(ledger, group_by, interval, filters, start, end)
    return TimeseriesOut(
        evidence=ledger.evidence,
        group_by=group_by,
        interval=interval,
        series=[SeriesOut(key=k, label=label) for k, label in series],
        points=[
            PointOut(date=d, values={k: usd(v) for k, v in vals.items()}) for d, vals in points
        ],
    )


@router.get("/spend/explain", response_model=ExplainOut)
async def get_explain(
    ctx: Reader,
    db: DB,
    start: Start,
    end: End,
    filters: FiltersQ,
    base_start: date | None = None,
    base_end: date | None = None,
) -> ExplainOut:
    today = _today()
    start, end = checked_range(start, end, today)
    if (base_start is None) != (base_end is None):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Give both base_start and base_end.")
    if base_start is None or base_end is None:
        base_start, base_end = previous_period(start, end)
    else:
        base_start, base_end = checked_range(base_start, base_end, today)
    ledger = await _ledger(db, ctx, min(base_start, start), max(base_end, end), today)
    r = explain_change(ledger, filters, (base_start, base_end), (start, end))
    e = r.explanation
    return ExplainOut(
        evidence=ledger.evidence,
        base_start=base_start,
        base_end=base_end,
        start=start,
        end=end,
        previous=usd(e.previous),
        current=usd(e.current),
        change=usd(e.change),
        effects={k: usd(v) for k, v in e.effects().items()},
        rounding_residual=usd(e.rounding_residual),
        sentence=r.sentence,
        movers=[MoverOut(name=n, previous=usd(p), current=usd(c)) for n, p, c in r.movers],
        method=EXPLAIN_METHOD,
    )


@router.get("/spend/forecast", response_model=ForecastOut)
async def get_forecast(
    ctx: Reader, db: DB, filters: FiltersQ, period: Literal["month", "quarter"] = "month"
) -> ForecastOut:
    today = _today()
    bounds = quarter_bounds(today) if period == "quarter" else month_bounds(today)
    ledger = await _ledger(db, ctx, bounds[0] - timedelta(HISTORY_DAYS), bounds[1], today)
    return forecast_out(forecast(ledger, filters, bounds, today))


@router.get("/spend/anomalies", response_model=AnomaliesOut)
async def get_anomalies(ctx: Reader, db: DB, start: Start, end: End) -> AnomaliesOut:
    today = _today()
    start, end = checked_range(start, end, today)
    ledger = await _ledger(db, ctx, start - timedelta(WINDOW), end, today)
    thresholds = await _thresholds(db, ctx)
    reviews = await _reviews(db, ctx, start, end)
    items = []
    for a in anomalies(ledger, start, end, thresholds):
        review = reviews.get((a.dimension, a.key, a.day))
        items.append(
            AnomalyOut(
                dimension=a.dimension,
                key=a.key,
                label=a.label,
                day=a.day,
                actual=usd(a.actual),
                baseline=usd(a.baseline),
                delta=usd(a.delta),
                z=a.z,
                direction=a.direction,
                status=review.status if review else "open",
                reason=review.reason if review else None,
            )
        )
    return AnomaliesOut(
        evidence=ledger.evidence,
        start=start,
        end=end,
        method=ANOMALY_METHOD,
        thresholds={
            "z": f"{thresholds.z:g}",
            "min_usd": usd(thresholds.min_usd),
            "min_pct": _pct_text(thresholds.min_pct),
        },
        items=items,
    )


class ReviewIn(BaseModel):
    dimension: Literal["provider", "model", "project"]
    key: str = Field(min_length=1, max_length=300)
    day: date
    status: Literal["acknowledged", "dismissed", "open"]
    reason: str | None = Field(default=None, max_length=500)


@router.put("/spend/anomalies/review", status_code=status.HTTP_204_NO_CONTENT)
async def review_anomaly(body: ReviewIn, ctx: Writer, db: DB, request: Request) -> Response:
    review = (
        await db.execute(
            select(AnomalyReview).where(
                AnomalyReview.org_id == ctx.org_id,
                AnomalyReview.dimension == body.dimension,
                AnomalyReview.key == body.key,
                AnomalyReview.day == body.day,
            )
        )
    ).scalar_one_or_none()
    before = {"status": review.status, "reason": review.reason} if review else None
    if body.status == "open":
        if review is not None:
            await db.delete(review)
    else:
        if review is None:
            review = AnomalyReview(
                org_id=ctx.org_id, dimension=body.dimension, key=body.key, day=body.day
            )
            db.add(review)
        review.status = body.status
        review.reason = body.reason
        review.reviewed_by = ctx.user.id
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="anomaly.reviewed",
        target_type="anomaly",
        target_id=f"{body.dimension}:{body.key}:{body.day.isoformat()}"[:200],
        before=before,
        after={"status": body.status, "reason": body.reason},
        request=request,
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _pct_text(fraction: Decimal) -> str:
    return format((Decimal(fraction) * 100).normalize(), "f")


def _exact(value: Decimal) -> str:
    """The amount as the provider reported it: at least cents, never rounded away, so an
    export sums to the same total as the app."""
    text = format(value.normalize(), "f")
    whole, _, frac = text.partition(".")
    return f"{whole}.{frac.ljust(2, '0')}"


def _csv_cell(value: str) -> str:
    """Keep spreadsheets from treating a label as a formula."""
    return f"'{value}" if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


@router.get("/spend/export.csv")
async def export_csv(
    ctx: Reader,
    db: DB,
    request: Request,
    start: Start,
    end: End,
    filters: FiltersQ,
    group_by: Dimension = "provider",
) -> Response:
    today = _today()
    start, end = checked_range(start, end, today)
    ledger = await _ledger(db, ctx, start, end, today)
    key = key_of(group_by)
    cells: dict[tuple[date, str | None], dict[str, Decimal]] = {}
    for line in in_range(ledger.lines, start, end, filters):
        bucket = cells.setdefault((line.day, key(line)), {})
        bucket[line.token_type] = bucket.get(line.token_type, Decimal(0)) + line.cost
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["date", group_by, "cost_usd", *(f"{t}_usd" for t in TOKEN_TYPES), "evidence"])
    for (day, k), split in sorted(cells.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        writer.writerow(
            [
                day.isoformat(),
                _csv_cell(ledger.label(group_by, k)),
                _exact(sum(split.values(), Decimal(0))),
                *(_exact(split.get(t, Decimal(0))) for t in TOKEN_TYPES),
                ledger.evidence,
            ]
        )
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="spend.exported",
        target_type="spend",
        after={
            "start": start.isoformat(),
            "end": end.isoformat(),
            "group_by": group_by,
            "filters": {k: v for k, v in vars(filters).items() if v},
            "rows": len(cells),
        },
        request=request,
    )
    await db.commit()
    return Response(
        content=out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="cairn-spend-{start}-{end}.csv"',
            "Cache-Control": "no-store",
        },
    )


class SettingsOut(BaseModel):
    anomaly_z: str
    anomaly_min_usd: str
    anomaly_min_pct: str  # percent


class SettingsIn(BaseModel):
    anomaly_z: Decimal = Field(ge=2, le=10, max_digits=4, decimal_places=1)
    anomaly_min_usd: Decimal = Field(ge=0, le=10_000_000, max_digits=12, decimal_places=2)
    anomaly_min_pct: Decimal = Field(ge=0, le=1000, max_digits=6, decimal_places=2)


def _settings_out(t: Thresholds) -> SettingsOut:
    return SettingsOut(
        anomaly_z=f"{t.z:g}",
        anomaly_min_usd=usd(t.min_usd),
        anomaly_min_pct=_pct_text(t.min_pct),
    )


@router.get("/spend/settings", response_model=SettingsOut)
async def get_settings_(ctx: Reader, db: DB) -> SettingsOut:
    return _settings_out(await _thresholds(db, ctx))


@router.put("/spend/settings", response_model=SettingsOut)
async def put_settings(body: SettingsIn, ctx: Writer, db: DB, request: Request) -> SettingsOut:
    row = await db.get(SpendSettings, ctx.org_id)
    before = _settings_out(await _thresholds(db, ctx)).model_dump()
    if row is None:
        row = SpendSettings(org_id=ctx.org_id)
        db.add(row)
    row.anomaly_z = body.anomaly_z
    row.anomaly_min_usd = body.anomaly_min_usd
    row.anomaly_min_pct = body.anomaly_min_pct / 100
    row.updated_by = ctx.user.id
    after = SettingsOut(
        anomaly_z=f"{body.anomaly_z:g}",
        anomaly_min_usd=usd(body.anomaly_min_usd),
        anomaly_min_pct=_pct_text(body.anomaly_min_pct / 100),
    )
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="spend.settings_changed",
        target_type="spend_settings",
        before=before,
        after=after.model_dump(),
        request=request,
    )
    await db.commit()
    return after


# ---------------------------------------------------------------- budgets


class BudgetIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scope_type: Literal["org", "department", "team", "project", "provider", "model"]
    scope_ref: str | None = Field(default=None, max_length=200)
    period: Literal["monthly", "quarterly"] = "monthly"
    amount: Decimal = Field(gt=0, le=Decimal("1000000000"), max_digits=14, decimal_places=2)
    thresholds: list[int] = Field(default_factory=lambda: [50, 80, 100], max_length=6)
    alert_on_forecast: bool = True

    @model_validator(mode="after")
    def _check(self) -> BudgetIn:
        if self.scope_type == "org":
            self.scope_ref = None
        elif not self.scope_ref:
            raise ValueError("Choose what the budget covers.")
        if any(t < 1 or t > 200 for t in self.thresholds):
            raise ValueError("Thresholds are percentages between 1 and 200.")
        self.thresholds = sorted(set(self.thresholds))
        return self


async def _check_scope(db: DB, ctx: OrgContext, body: BudgetIn) -> None:
    model = {"department": Department, "team": Team, "project": Project}.get(body.scope_type)
    if model is None or body.scope_ref is None:
        return
    try:
        ref = uuid.UUID(body.scope_ref)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown scope.") from exc
    row: Any = await db.get(model, ref)
    if row is None or row.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{body.scope_type.capitalize()} not found.")


def _budget_snapshot(b: Budget) -> dict[str, object]:
    return {
        "name": b.name,
        "scope_type": b.scope_type,
        "scope_ref": b.scope_ref,
        "period": b.period,
        "amount": usd(b.amount),
        "thresholds": list(b.thresholds),
        "alert_on_forecast": b.alert_on_forecast,
    }


async def _get_budget(db: DB, ctx: OrgContext, budget_id: uuid.UUID) -> Budget:
    budget = await db.get(Budget, budget_id)
    if budget is None or budget.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Budget not found.")
    return budget


@router.get("/budgets", response_model=list[BudgetOut])
async def list_budgets(ctx: Reader, db: DB) -> list[BudgetOut]:
    budgets = list(
        (
            await db.execute(
                select(Budget).where(Budget.org_id == ctx.org_id).order_by(Budget.created_at)
            )
        ).scalars()
    )
    org = await db.get_one(Organization, ctx.org_id)
    # Demo budgets are organization-wide examples; team leads see only their own teams'.
    demo_rows = demo_budgets(ctx.org_id) if org.is_demo and ctx.teams is None else []
    out = await _budgets_out(
        db, ctx, [d.budget for d in demo_rows] + await _visible(db, ctx, budgets), _today()
    )
    labels = {d.budget.id: d.scope_label for d in demo_rows}
    for b in out:
        if b.id in labels:
            b.scope_label, b.demo = labels[b.id], True
    return out


@router.post("/budgets", response_model=BudgetOut, status_code=status.HTTP_201_CREATED)
async def create_budget(body: BudgetIn, ctx: Writer, db: DB, request: Request) -> BudgetOut:
    await _check_scope(db, ctx, body)
    budget = Budget(org_id=ctx.org_id, created_by=ctx.user.id, **body.model_dump())
    db.add(budget)
    await db.flush()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="budget.created",
        target_type="budget",
        target_id=budget.id,
        after=_budget_snapshot(budget),
        request=request,
    )
    await db.commit()
    return (await _budgets_out(db, ctx, [budget], _today()))[0]


@router.put("/budgets/{budget_id}", response_model=BudgetOut)
async def update_budget(
    budget_id: uuid.UUID, body: BudgetIn, ctx: Writer, db: DB, request: Request
) -> BudgetOut:
    budget = await _get_budget(db, ctx, budget_id)
    await _check_scope(db, ctx, body)
    before = _budget_snapshot(budget)
    for field, value in body.model_dump().items():
        setattr(budget, field, value)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="budget.updated",
        target_type="budget",
        target_id=budget.id,
        before=before,
        after=_budget_snapshot(budget),
        request=request,
    )
    await db.commit()
    return (await _budgets_out(db, ctx, [budget], _today()))[0]


@router.delete("/budgets/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_budget(budget_id: uuid.UUID, ctx: Writer, db: DB, request: Request) -> Response:
    budget = await _get_budget(db, ctx, budget_id)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="budget.deleted",
        target_type="budget",
        target_id=budget.id,
        before=_budget_snapshot(budget),
        request=request,
    )
    await db.delete(budget)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- alerts


class AlertOut(BaseModel):
    id: uuid.UUID
    kind: str
    severity: str
    title: str
    detail: str
    link: str | None
    created_at: datetime
    acknowledged_at: datetime | None
    email_status: str


class AlertsOut(BaseModel):
    open: int
    items: list[AlertOut]


@router.get("/alerts", response_model=AlertsOut)
async def list_alerts(ctx: Reader, db: DB, state: Literal["open", "all"] = "open") -> AlertsOut:
    query = select(AlertEvent).where(AlertEvent.org_id == ctx.org_id)
    count = select(func.count()).where(
        AlertEvent.org_id == ctx.org_id, AlertEvent.acknowledged_at.is_(None)
    )
    if ctx.teams is not None:  # team leads: alerts about their teams' budgets only
        all_budgets = list(
            (await db.execute(select(Budget).where(Budget.org_id == ctx.org_id))).scalars()
        )
        ids = [b.id for b in await _visible(db, ctx, all_budgets)]
        query = query.where(AlertEvent.budget_id.in_(ids))
        count = count.where(AlertEvent.budget_id.in_(ids))
    if state == "open":
        query = query.where(AlertEvent.acknowledged_at.is_(None))
    items = (await db.execute(query.order_by(AlertEvent.created_at.desc()).limit(100))).scalars()
    open_count = (await db.execute(count)).scalar_one()
    return AlertsOut(
        open=open_count,
        items=[AlertOut.model_validate(e, from_attributes=True) for e in items],
    )


@router.post("/alerts/{alert_id}/acknowledge", response_model=AlertOut)
async def acknowledge_alert(alert_id: uuid.UUID, ctx: Writer, db: DB, request: Request) -> AlertOut:
    event = await db.get(AlertEvent, alert_id)
    if event is None or event.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found.")
    if event.acknowledged_at is None:
        event.acknowledged_at = utc_now()
        event.acknowledged_by = ctx.user.id
        audit.record(
            db,
            org_id=ctx.org_id,
            actor_user_id=ctx.user.id,
            action="alert.acknowledged",
            target_type="alert",
            target_id=event.id,
            after={"title": event.title},
            request=request,
        )
        await db.commit()
    return AlertOut.model_validate(event, from_attributes=True)
