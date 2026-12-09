"""Subscriptions API: manual and CSV-imported AI subscriptions with effective-dated terms.

A subscription's cost is spread evenly over the days of each billing period (monthly or
annual) and appears in every Cost view as source "subscription". Prices are what the
customer enters; Cairn never assumes a vendor's price.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.adoption.models import Seat
from app.audit import service as audit
from app.auth.deps import DB
from app.directory.models import Department, Project, Team
from app.insights.overview import utc_now
from app.integrations.models import Integration
from app.spend.ledger import demo_directory, demo_subscriptions, load_directory
from app.spend.models import Subscription, SubscriptionTerm
from app.spend.service import usd
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Organization
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1", tags=["subscriptions"])
Reader = Annotated[OrgContext, Depends(require(Permission.ORG_READ))]
Writer = Annotated[OrgContext, Depends(require(Permission.SPEND_WRITE))]
Money = Annotated[Decimal, Field(ge=0, le=Decimal("100000000"), max_digits=14, decimal_places=2)]
MAX_BYTES = 1024 * 1024
MAX_ROWS = 2000


class TermOut(BaseModel):
    effective_from: date
    unit_price: str
    quantity: int


class SubscriptionOut(BaseModel):
    id: uuid.UUID
    name: str
    vendor: str
    plan: str | None
    billing_period: str
    start_date: date
    end_date: date | None
    renewal_date: date | None
    department_id: uuid.UUID | None
    team_id: uuid.UUID | None
    project_id: uuid.UUID | None
    owner_label: str | None
    integration_id: uuid.UUID | None
    synced_seats: int | None  # active seats reported by the linked integration
    notes: str | None
    unit_price: str  # current term
    quantity: int
    monthly_cost: str  # current term, as a monthly amount
    active: bool
    terms: list[TermOut]
    read_only: bool = False  # generated demo subscription


class SubscriptionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    vendor: str = Field(min_length=1, max_length=120)
    plan: str | None = Field(default=None, max_length=120)
    billing_period: Literal["monthly", "annual"] = "monthly"
    unit_price: Money
    quantity: int = Field(ge=0, le=1_000_000)
    start_date: date
    end_date: date | None = None
    renewal_date: date | None = None
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    integration_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _check(self) -> SubscriptionIn:
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("The end date is before the start date.")
        if sum(x is not None for x in (self.department_id, self.team_id, self.project_id)) > 1:
            raise ValueError("Assign the subscription to one department, team or project.")
        return self


class SubscriptionUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    vendor: str = Field(min_length=1, max_length=120)
    plan: str | None = Field(default=None, max_length=120)
    end_date: date | None = None
    renewal_date: date | None = None
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    integration_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class TermIn(BaseModel):
    effective_from: date
    unit_price: Money
    quantity: int = Field(ge=0, le=1_000_000)


def _monthly(term: SubscriptionTerm | None, billing_period: str) -> Decimal:
    if term is None:
        return Decimal(0)
    total = term.unit_price * term.quantity
    return total / 12 if billing_period == "annual" else total


async def _owner_labels(db: DB, org_id: uuid.UUID) -> dict[uuid.UUID, str]:
    labels: dict[uuid.UUID, str] = {}
    for model, kind in ((Department, "Department"), (Team, "Team"), (Project, "Project")):
        for rid, name in await db.execute(
            select(model.id, model.name).where(model.org_id == org_id)
        ):
            labels[rid] = f"{kind}: {name}"
    return labels


async def _out(
    db: DB,
    org_id: uuid.UUID,
    subs: list[Subscription],
    given: dict[uuid.UUID, list[SubscriptionTerm]] | None = None,
) -> list[SubscriptionOut]:
    if not subs:
        return []
    today = utc_now().date()
    terms: dict[uuid.UUID, list[SubscriptionTerm]] = dict(given or {})
    for t in (
        await db.execute(
            select(SubscriptionTerm)
            .where(SubscriptionTerm.subscription_id.in_([s.id for s in subs]))
            .order_by(SubscriptionTerm.effective_from)
        )
    ).scalars():
        terms.setdefault(t.subscription_id, []).append(t)
    seats = {
        iid: n
        for iid, n in await db.execute(
            select(Seat.integration_id, func.count())
            .where(Seat.org_id == org_id, Seat.status == "active")
            .group_by(Seat.integration_id)
        )
    }
    labels = await _owner_labels(db, org_id)
    if given:  # generated demo subscriptions are owned by the demo directory
        directory = demo_directory()
        for kind, names in (("Team", directory.teams), ("Department", directory.departments)):
            labels.update({uuid.UUID(i): f"{kind}: {n}" for i, n in names.items()})
    out = []
    for s in subs:
        history = terms.get(s.id, [])
        current = next((t for t in reversed(history) if t.effective_from <= today), None)
        current = current or (history[0] if history else None)
        owner = s.project_id or s.team_id or s.department_id  # the most specific
        out.append(
            SubscriptionOut(
                id=s.id,
                name=s.name,
                vendor=s.vendor,
                plan=s.plan,
                billing_period=s.billing_period,
                start_date=s.start_date,
                end_date=s.end_date,
                renewal_date=s.renewal_date,
                department_id=s.department_id,
                team_id=s.team_id,
                project_id=s.project_id,
                owner_label=labels.get(owner) if owner else None,
                integration_id=s.integration_id,
                synced_seats=seats.get(s.integration_id, 0) if s.integration_id else None,
                notes=s.notes,
                unit_price=usd(current.unit_price) if current else "0.00",
                quantity=current.quantity if current else 0,
                monthly_cost=usd(_monthly(current, s.billing_period)),
                active=s.start_date <= today and (s.end_date is None or s.end_date >= today),
                terms=[
                    TermOut(
                        effective_from=t.effective_from,
                        unit_price=usd(t.unit_price),
                        quantity=t.quantity,
                    )
                    for t in history
                ],
                read_only=s.id in (given or {}),
            )
        )
    return out


async def _check_refs(
    db: DB,
    ctx: OrgContext,
    department_id: uuid.UUID | None,
    team_id: uuid.UUID | None,
    project_id: uuid.UUID | None,
    integration_id: uuid.UUID | None,
) -> None:
    for model, ref, name in (
        (Department, department_id, "Department"),
        (Team, team_id, "Team"),
        (Project, project_id, "Project"),
        (Integration, integration_id, "Integration"),
    ):
        if ref is None:
            continue
        row: Any = await db.get(model, ref)
        if row is None or row.org_id != ctx.org_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{name} not found.")


async def _get(db: DB, ctx: OrgContext, subscription_id: uuid.UUID) -> Subscription:
    sub = await db.get(Subscription, subscription_id)
    if sub is None or sub.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subscription not found.")
    return sub


def _snapshot(s: Subscription) -> dict[str, object]:
    return {
        "name": s.name,
        "vendor": s.vendor,
        "plan": s.plan,
        "billing_period": s.billing_period,
        "start_date": s.start_date.isoformat(),
        "end_date": s.end_date.isoformat() if s.end_date else None,
    }


async def _commit(db: DB) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A subscription with that name already exists."
        ) from exc


@router.get("/subscriptions", response_model=list[SubscriptionOut])
async def list_subscriptions(ctx: Reader, db: DB) -> list[SubscriptionOut]:
    subs = list(
        (
            await db.execute(
                select(Subscription)
                .where(Subscription.org_id == ctx.org_id)
                .order_by(func.lower(Subscription.name))
            )
        ).scalars()
    )
    org = await db.get_one(Organization, ctx.org_id)
    if ctx.teams is not None:  # team leads: subscriptions owned by one of their teams
        directory = await load_directory(db, ctx.org_id)

        def team_of(s: Subscription) -> str | None:
            if s.team_id:
                return str(s.team_id)
            return directory.project_team.get(str(s.project_id)) if s.project_id else None

        subs = [s for s in subs if team_of(s) in ctx.teams]
    if not org.is_demo:
        return await _out(db, ctx.org_id, subs)
    generated = demo_subscriptions(utc_now().date())
    demo_terms = {sub.id: terms for sub, terms in generated}
    return await _out(db, ctx.org_id, [sub for sub, _ in generated] + subs, demo_terms)


@router.post("/subscriptions", response_model=SubscriptionOut, status_code=status.HTTP_201_CREATED)
async def create_subscription(
    body: SubscriptionIn, ctx: Writer, db: DB, request: Request
) -> SubscriptionOut:
    await _check_refs(
        db, ctx, body.department_id, body.team_id, body.project_id, body.integration_id
    )
    data = body.model_dump(exclude={"unit_price", "quantity"})
    sub = Subscription(org_id=ctx.org_id, created_by=ctx.user.id, **data)
    sub.name = sub.name.strip()
    db.add(sub)
    await _commit_flush(db)
    db.add(
        SubscriptionTerm(
            org_id=ctx.org_id,
            subscription_id=sub.id,
            effective_from=body.start_date,
            unit_price=body.unit_price,
            quantity=body.quantity,
            created_by=ctx.user.id,
        )
    )
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="subscription.created",
        target_type="subscription",
        target_id=sub.id,
        after={**_snapshot(sub), "unit_price": usd(body.unit_price), "quantity": body.quantity},
        request=request,
    )
    await _commit(db)
    return (await _out(db, ctx.org_id, [sub]))[0]


async def _commit_flush(db: DB) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A subscription with that name already exists."
        ) from exc


@router.put("/subscriptions/{subscription_id}", response_model=SubscriptionOut)
async def update_subscription(
    subscription_id: uuid.UUID, body: SubscriptionUpdate, ctx: Writer, db: DB, request: Request
) -> SubscriptionOut:
    sub = await _get(db, ctx, subscription_id)
    if body.end_date and body.end_date < sub.start_date:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The end date is before the start date."
        )
    if sum(x is not None for x in (body.department_id, body.team_id, body.project_id)) > 1:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Assign the subscription to one department, team or project.",
        )
    await _check_refs(
        db, ctx, body.department_id, body.team_id, body.project_id, body.integration_id
    )
    before = _snapshot(sub)
    for field, value in body.model_dump().items():
        setattr(sub, field, value)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="subscription.updated",
        target_type="subscription",
        target_id=sub.id,
        before=before,
        after=_snapshot(sub),
        request=request,
    )
    await _commit(db)
    return (await _out(db, ctx.org_id, [sub]))[0]


@router.post("/subscriptions/{subscription_id}/terms", response_model=SubscriptionOut)
async def change_terms(
    subscription_id: uuid.UUID, body: TermIn, ctx: Writer, db: DB, request: Request
) -> SubscriptionOut:
    """A price or seat change from a date on. Replaces a term that starts on the same day."""
    sub = await _get(db, ctx, subscription_id)
    if body.effective_from < sub.start_date:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The change starts before the subscription."
        )
    term = (
        await db.execute(
            select(SubscriptionTerm).where(
                SubscriptionTerm.subscription_id == sub.id,
                SubscriptionTerm.effective_from == body.effective_from,
            )
        )
    ).scalar_one_or_none()
    before = {"unit_price": usd(term.unit_price), "quantity": term.quantity} if term else None
    if term is None:
        term = SubscriptionTerm(
            org_id=ctx.org_id, subscription_id=sub.id, effective_from=body.effective_from
        )
        db.add(term)
    term.unit_price = body.unit_price
    term.quantity = body.quantity
    term.created_by = ctx.user.id
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="subscription.terms_changed",
        target_type="subscription",
        target_id=sub.id,
        before=before,
        after={
            "effective_from": body.effective_from.isoformat(),
            "unit_price": usd(body.unit_price),
            "quantity": body.quantity,
        },
        request=request,
    )
    await db.commit()
    return (await _out(db, ctx.org_id, [sub]))[0]


@router.delete("/subscriptions/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_subscription(
    subscription_id: uuid.UUID, ctx: Writer, db: DB, request: Request
) -> Response:
    sub = await _get(db, ctx, subscription_id)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="subscription.deleted",
        target_type="subscription",
        target_id=sub.id,
        before=_snapshot(sub),
        request=request,
    )
    await db.delete(sub)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- CSV import

CSV_COLUMNS = (
    "name", "vendor", "plan", "billing_period", "unit_price_usd", "quantity",
    "start_date", "end_date", "renewal_date", "department", "team", "project", "notes",
)  # fmt: skip
REQUIRED = ("name", "vendor", "unit_price_usd", "quantity", "start_date")


class ImportError_(BaseModel):
    row: int
    field: str
    message: str


class ImportOut(BaseModel):
    applied: bool
    created: int
    updated: int
    errors: list[ImportError_]
    warnings: list[str]


def _date(value: str) -> date:
    return date.fromisoformat(value)


@router.post("/subscriptions/import", response_model=ImportOut)
async def import_subscriptions(
    ctx: Writer,
    db: DB,
    request: Request,
    file: Annotated[UploadFile, File(description="UTF-8 CSV, header row required")],
    apply: Annotated[bool, Query(description="false = preview only")] = False,
) -> ImportOut:
    """Columns: name, vendor, unit_price_usd, quantity, start_date (required); plan,
    billing_period (monthly|annual), end_date, renewal_date, department, team, project, notes.
    Amounts are USD. A row whose name matches an existing subscription adds a price/quantity
    change from its start_date instead of a new subscription. All rows apply, or none."""
    data = await file.read(MAX_BYTES + 1)
    errors: list[ImportError_] = []
    warnings: list[str] = []
    if len(data) > MAX_BYTES:
        errors.append(ImportError_(row=0, field="file", message="File is larger than 1 MB."))
        return ImportOut(applied=False, created=0, updated=0, errors=errors, warnings=warnings)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        errors.append(ImportError_(row=0, field="file", message="The file is not UTF-8 text."))
        return ImportOut(applied=False, created=0, updated=0, errors=errors, warnings=warnings)
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in reader.fieldnames or []]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        errors.append(
            ImportError_(row=1, field="header", message=f"Missing columns: {', '.join(missing)}.")
        )
        return ImportOut(applied=False, created=0, updated=0, errors=errors, warnings=warnings)
    unknown = [h for h in headers if h not in CSV_COLUMNS]
    if unknown:
        warnings.append(f"Ignored unknown columns: {', '.join(unknown)}")
    reader.fieldnames = headers

    names = {
        n.lower(): (sid, start)
        for sid, n, start in await db.execute(
            select(Subscription.id, Subscription.name, Subscription.start_date).where(
                Subscription.org_id == ctx.org_id
            )
        )
    }
    lookups: dict[str, dict[str, uuid.UUID]] = {}
    for model, key in ((Department, "department"), (Team, "team"), (Project, "project")):
        lookups[key] = {
            n.lower(): i
            for i, n in await db.execute(
                select(model.id, model.name).where(model.org_id == ctx.org_id)
            )
        }

    plans: list[tuple[str, dict[str, object]]] = []  # ("create" | "term", values)
    seen: set[str] = set()
    for index, raw in enumerate(reader, start=2):
        if index - 1 > MAX_ROWS:
            errors.append(
                ImportError_(row=index, field="file", message=f"More than {MAX_ROWS} rows.")
            )
            break
        row = {k: (v or "").strip() for k, v in raw.items() if k}

        def fail(field: str, message: str, row_n: int = index) -> None:
            errors.append(ImportError_(row=row_n, field=field, message=message))

        for column in REQUIRED:
            if not row.get(column):
                fail(column, "Required.")
        if any(e.row == index for e in errors):
            continue
        name = row["name"][:120]
        try:
            price = Decimal(row["unit_price_usd"].replace(",", "").removeprefix("$"))
            if price < 0 or price != price.quantize(Decimal("0.01")):
                raise InvalidOperation
        except InvalidOperation:
            fail("unit_price_usd", "Use a USD amount such as 19.00 (no other currencies).")
            continue
        try:
            quantity = int(row["quantity"])
            if quantity < 0:
                raise ValueError
        except ValueError:
            fail("quantity", "Use a whole number of seats.")
            continue
        try:
            start = _date(row["start_date"])
            end = _date(row["end_date"]) if row.get("end_date") else None
            renewal = _date(row["renewal_date"]) if row.get("renewal_date") else None
        except ValueError:
            fail("start_date", "Dates must look like 2026-12-31.")
            continue
        if end and end < start:
            fail("end_date", "The end date is before the start date.")
            continue
        period = (row.get("billing_period") or "monthly").lower()
        if period not in ("monthly", "annual"):
            fail("billing_period", "Use monthly or annual.")
            continue
        owners: dict[str, uuid.UUID | None] = {}
        for key in ("department", "team", "project"):
            value = row.get(key)
            owners[f"{key}_id"] = None
            if value:
                found = lookups[key].get(value.lower())
                if found is None:
                    fail(key, f"No {key} named '{value[:60]}'. Add it in the Directory first.")
                owners[f"{key}_id"] = found
        if sum(v is not None for v in owners.values()) > 1:
            fail("department", "Give one of department, team or project.")
        if any(e.row == index for e in errors):
            continue
        lower = name.lower()
        if lower in seen:
            fail("name", "This name appears twice in the file.")
            continue
        seen.add(lower)
        existing = names.get(lower)
        if existing:
            if start < existing[1]:
                fail("start_date", "A change cannot start before the subscription.")
                continue
            plans.append(("term", {"subscription_id": existing[0], "effective_from": start,
                                   "unit_price": price, "quantity": quantity}))  # fmt: skip
        else:
            plans.append(
                (
                    "create",
                    {
                        "name": name,
                        "vendor": row["vendor"][:120],
                        "plan": (row.get("plan") or None),
                        "billing_period": period,
                        "start_date": start,
                        "end_date": end,
                        "renewal_date": renewal,
                        "notes": (row.get("notes") or None),
                        "unit_price": price,
                        "quantity": quantity,
                        **owners,
                    },
                )
            )
    created = sum(kind == "create" for kind, _ in plans)
    updated = len(plans) - created
    if errors or not apply:
        return ImportOut(
            applied=False, created=created, updated=updated, errors=errors, warnings=warnings
        )

    for kind, values in plans:
        if kind == "create":
            term_price = Decimal(str(values.pop("unit_price")))
            term_quantity = int(str(values.pop("quantity")))
            sub = Subscription(org_id=ctx.org_id, created_by=ctx.user.id, **values)
            db.add(sub)
            await db.flush()
            db.add(SubscriptionTerm(org_id=ctx.org_id, subscription_id=sub.id,
                                    effective_from=sub.start_date, unit_price=term_price,
                                    quantity=term_quantity, created_by=ctx.user.id))  # fmt: skip
        else:
            term = (
                await db.execute(
                    select(SubscriptionTerm).where(
                        SubscriptionTerm.subscription_id == values["subscription_id"],
                        SubscriptionTerm.effective_from == values["effective_from"],
                    )
                )
            ).scalar_one_or_none()
            if term is None:
                term = SubscriptionTerm(org_id=ctx.org_id, created_by=ctx.user.id, **values)
                db.add(term)
            else:
                term.unit_price = Decimal(str(values["unit_price"]))
                term.quantity = int(str(values["quantity"]))
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="subscriptions.imported",
        target_type="subscription",
        after={"created": created, "updated": updated},
        request=request,
    )
    await _commit(db)
    return ImportOut(applied=True, created=created, updated=updated, errors=[], warnings=warnings)
