import uuid
from datetime import datetime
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
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.auth.deps import DB
from app.directory.csv_import import MAX_BYTES, parse_people_csv
from app.directory.models import Department, Person, Project, Team
from app.tenancy.deps import OrgContext, require
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1", tags=["directory"])
Read = Annotated[OrgContext, Depends(require(Permission.DIRECTORY_READ))]
Write = Annotated[OrgContext, Depends(require(Permission.DIRECTORY_WRITE))]
Limit = Annotated[int, Query(ge=1, le=1000)]
Offset = Annotated[int, Query(ge=0)]


# ---------- schemas ----------


class DepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class DepartmentOut(DepartmentIn):
    id: str
    created_at: datetime


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    department_id: uuid.UUID | None = None


class TeamOut(BaseModel):
    id: str
    name: str
    department_id: str | None
    created_at: datetime


class PersonIn(BaseModel):
    email: EmailStr
    full_name: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, max_length=200)
    team_id: uuid.UUID | None = None
    external_id: str | None = Field(default=None, max_length=120)
    status: Literal["active", "inactive"] = "active"


class PersonOut(BaseModel):
    id: str
    email: str
    full_name: str | None
    title: str | None
    team_id: str | None
    external_id: str | None
    status: str
    created_at: datetime


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    team_id: uuid.UUID | None = None
    status: Literal["active", "archived"] = "active"


class ProjectOut(BaseModel):
    id: str
    name: str
    description: str | None
    team_id: str | None
    status: str
    created_at: datetime


def _s(value: uuid.UUID | None) -> str | None:
    return str(value) if value else None


def dept_out(d: Department) -> DepartmentOut:
    return DepartmentOut(id=str(d.id), name=d.name, created_at=d.created_at)


def team_out(t: Team) -> TeamOut:
    return TeamOut(
        id=str(t.id), name=t.name, department_id=_s(t.department_id), created_at=t.created_at
    )


def person_out(p: Person) -> PersonOut:
    return PersonOut(
        id=str(p.id),
        email=p.email,
        full_name=p.full_name,
        title=p.title,
        team_id=_s(p.team_id),
        external_id=p.external_id,
        status=p.status,
        created_at=p.created_at,
    )


def project_out(p: Project) -> ProjectOut:
    return ProjectOut(
        id=str(p.id),
        name=p.name,
        description=p.description,
        team_id=_s(p.team_id),
        status=p.status,
        created_at=p.created_at,
    )


# ---------- shared helpers ----------


async def _get(
    db: AsyncSession, model: Any, ctx: OrgContext, item_id: uuid.UUID, label: str
) -> Any:
    item = (
        await db.execute(select(model).where(model.id == item_id, model.org_id == ctx.org_id))
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found.")
    return item


async def _check_ref(
    db: AsyncSession, model: Any, ctx: OrgContext, ref: uuid.UUID | None, label: str
) -> None:
    """Reject references to rows outside this organization with a clear 422 (the composite
    foreign keys would also reject them, less readably)."""
    if ref is None:
        return
    found = (
        await db.execute(select(model.id).where(model.id == ref, model.org_id == ctx.org_id))
    ).first()
    if found is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{label} does not exist.")


async def _commit_unique(db: AsyncSession, message: str) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, message) from exc


def _changes(item: Any, data: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    before = {k: getattr(item, k) for k in data}
    for key, value in data.items():
        setattr(item, key, value)
    return before, data


# ---------- departments ----------


@router.get("/departments", response_model=list[DepartmentOut])
async def list_departments(
    ctx: Read, db: DB, limit: Limit = 200, offset: Offset = 0
) -> list[DepartmentOut]:
    rows = await db.execute(
        select(Department)
        .where(Department.org_id == ctx.org_id)
        .order_by(func.lower(Department.name))
        .limit(limit)
        .offset(offset)
    )
    return [dept_out(d) for d in rows.scalars()]


@router.post("/departments", response_model=DepartmentOut, status_code=201)
async def create_department(
    body: DepartmentIn, ctx: Write, db: DB, request: Request
) -> DepartmentOut:
    dept = Department(org_id=ctx.org_id, name=body.name.strip())
    db.add(dept)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="department.created",
        target_type="department",
        target_id=dept.id,
        after={"name": dept.name},
        request=request,
    )
    await _commit_unique(db, "A department with that name already exists.")
    return dept_out(dept)


@router.patch("/departments/{item_id}", response_model=DepartmentOut)
async def update_department(
    item_id: uuid.UUID, body: DepartmentIn, ctx: Write, db: DB, request: Request
) -> DepartmentOut:
    dept = await _get(db, Department, ctx, item_id, "Department")
    before, after = _changes(dept, {"name": body.name.strip()})
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="department.updated",
        target_type="department",
        target_id=dept.id,
        before=before,
        after=after,
        request=request,
    )
    await _commit_unique(db, "A department with that name already exists.")
    return dept_out(dept)


@router.delete("/departments/{item_id}", status_code=204)
async def delete_department(item_id: uuid.UUID, ctx: Write, db: DB, request: Request) -> Response:
    dept = await _get(db, Department, ctx, item_id, "Department")
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="department.deleted",
        target_type="department",
        target_id=dept.id,
        before={"name": dept.name},
        request=request,
    )
    await db.delete(dept)
    await db.commit()
    return Response(status_code=204)


# ---------- teams ----------


@router.get("/teams", response_model=list[TeamOut])
async def list_teams(ctx: Read, db: DB, limit: Limit = 200, offset: Offset = 0) -> list[TeamOut]:
    rows = await db.execute(
        select(Team)
        .where(Team.org_id == ctx.org_id)
        .order_by(func.lower(Team.name))
        .limit(limit)
        .offset(offset)
    )
    return [team_out(t) for t in rows.scalars()]


@router.post("/teams", response_model=TeamOut, status_code=201)
async def create_team(body: TeamIn, ctx: Write, db: DB, request: Request) -> TeamOut:
    await _check_ref(db, Department, ctx, body.department_id, "Department")
    team = Team(org_id=ctx.org_id, name=body.name.strip(), department_id=body.department_id)
    db.add(team)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="team.created",
        target_type="team",
        target_id=team.id,
        after={"name": team.name, "department_id": body.department_id},
        request=request,
    )
    await _commit_unique(db, "A team with that name already exists.")
    return team_out(team)


@router.patch("/teams/{item_id}", response_model=TeamOut)
async def update_team(
    item_id: uuid.UUID, body: TeamIn, ctx: Write, db: DB, request: Request
) -> TeamOut:
    team = await _get(db, Team, ctx, item_id, "Team")
    await _check_ref(db, Department, ctx, body.department_id, "Department")
    before, after = _changes(team, {"name": body.name.strip(), "department_id": body.department_id})
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="team.updated",
        target_type="team",
        target_id=team.id,
        before=before,
        after=after,
        request=request,
    )
    await _commit_unique(db, "A team with that name already exists.")
    return team_out(team)


@router.delete("/teams/{item_id}", status_code=204)
async def delete_team(item_id: uuid.UUID, ctx: Write, db: DB, request: Request) -> Response:
    team = await _get(db, Team, ctx, item_id, "Team")
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="team.deleted",
        target_type="team",
        target_id=team.id,
        before={"name": team.name},
        request=request,
    )
    await db.delete(team)
    await db.commit()
    return Response(status_code=204)


# ---------- people ----------


@router.get("/people", response_model=list[PersonOut])
async def list_people(
    ctx: Read,
    db: DB,
    limit: Limit = 200,
    offset: Offset = 0,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> list[PersonOut]:
    stmt = select(Person).where(Person.org_id == ctx.org_id)
    if q:
        pattern = f"%{q.lower().replace('%', '').replace('_', '')}%"
        stmt = stmt.where(
            func.lower(Person.email).like(pattern)
            | func.lower(func.coalesce(Person.full_name, "")).like(pattern)
        )
    rows = await db.execute(stmt.order_by(func.lower(Person.email)).limit(limit).offset(offset))
    return [person_out(p) for p in rows.scalars()]


@router.post("/people", response_model=PersonOut, status_code=201)
async def create_person(body: PersonIn, ctx: Write, db: DB, request: Request) -> PersonOut:
    await _check_ref(db, Team, ctx, body.team_id, "Team")
    person = Person(org_id=ctx.org_id, **body.model_dump() | {"email": str(body.email)})
    db.add(person)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="person.created",
        target_type="person",
        target_id=person.id,
        after={"email": person.email},
        request=request,
    )
    await _commit_unique(db, "A person with that email already exists.")
    return person_out(person)


@router.patch("/people/{item_id}", response_model=PersonOut)
async def update_person(
    item_id: uuid.UUID, body: PersonIn, ctx: Write, db: DB, request: Request
) -> PersonOut:
    person = await _get(db, Person, ctx, item_id, "Person")
    await _check_ref(db, Team, ctx, body.team_id, "Team")
    before, after = _changes(person, body.model_dump() | {"email": str(body.email)})
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="person.updated",
        target_type="person",
        target_id=person.id,
        before=before,
        after=after,
        request=request,
    )
    await _commit_unique(db, "A person with that email already exists.")
    return person_out(person)


@router.delete("/people/{item_id}", status_code=204)
async def delete_person(item_id: uuid.UUID, ctx: Write, db: DB, request: Request) -> Response:
    person = await _get(db, Person, ctx, item_id, "Person")
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="person.deleted",
        target_type="person",
        target_id=person.id,
        before={"email": person.email},
        request=request,
    )
    await db.delete(person)
    await db.commit()
    return Response(status_code=204)


class ImportError_(BaseModel):
    row: int
    field: str
    message: str


class ImportSummary(BaseModel):
    rows: int
    create: int
    update: int
    unchanged: int
    departments_to_create: list[str]
    teams_to_create: list[str]


class ImportResult(BaseModel):
    applied: bool
    summary: ImportSummary
    errors: list[ImportError_]
    warnings: list[str]


@router.post("/people/import", response_model=ImportResult)
async def import_people(
    ctx: Write,
    db: DB,
    request: Request,
    file: Annotated[UploadFile, File(description="UTF-8 CSV with an 'email' header")],
    apply: Annotated[bool, Query(description="false = preview only")] = False,
) -> ImportResult:
    data = await file.read(MAX_BYTES + 1)
    parsed = parse_people_csv(data)
    warnings = (
        [f"Ignored unknown columns: {', '.join(parsed.unknown_columns)}"]
        if parsed.unknown_columns
        else []
    )

    departments = {
        d.name.lower(): d
        for d in (
            await db.execute(select(Department).where(Department.org_id == ctx.org_id))
        ).scalars()
    }
    teams = {
        t.name.lower(): t
        for t in (await db.execute(select(Team).where(Team.org_id == ctx.org_id))).scalars()
    }
    people = {
        p.email.lower(): p
        for p in (await db.execute(select(Person).where(Person.org_id == ctx.org_id))).scalars()
    }

    new_departments: dict[str, str] = {}
    new_teams: dict[str, tuple[str, str | None]] = {}
    for row in parsed.rows:
        if row.department and row.department.lower() not in departments:
            new_departments.setdefault(row.department.lower(), row.department)
        if row.team:
            existing = teams.get(row.team.lower())
            if existing is None:
                new_teams.setdefault(row.team.lower(), (row.team, row.department))
            elif row.department:
                current = next(
                    (d for d in departments.values() if d.id == existing.department_id), None
                )
                if current is None or current.name.lower() != row.department.lower():
                    where = f"department '{current.name}'" if current else "no department"
                    warnings.append(
                        f"Row {row.row}: team '{existing.name}' already belongs to {where};"
                        " kept as is."
                    )

    create = update = unchanged = 0
    for row in parsed.rows:
        person = people.get(row.email.lower())
        if person is None:
            create += 1
            continue
        team = teams.get(row.team.lower()) if row.team else None
        same = (
            person.full_name == row.full_name
            and person.title == row.title
            and person.external_id == row.external_id
            and person.status == row.status
            and (row.team is None or (team is not None and person.team_id == team.id))
        )
        unchanged += same
        update += not same

    summary = ImportSummary(
        rows=len(parsed.rows),
        create=create,
        update=update,
        unchanged=unchanged,
        departments_to_create=sorted(new_departments.values()),
        teams_to_create=sorted(name for name, _ in new_teams.values()),
    )
    errors = [ImportError_(row=e.row, field=e.field, message=e.message) for e in parsed.errors]
    if not apply or errors:
        if apply and errors:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Fix {len(errors)} error(s) before importing; nothing was changed.",
            )
        return ImportResult(applied=False, summary=summary, errors=errors, warnings=warnings)

    for key, name in new_departments.items():
        departments[key] = Department(org_id=ctx.org_id, name=name)
        db.add(departments[key])
    for key, (name, dept_name) in new_teams.items():
        dept = departments.get(dept_name.lower()) if dept_name else None
        teams[key] = Team(org_id=ctx.org_id, name=name, department_id=dept.id if dept else None)
        db.add(teams[key])
    await db.flush()
    for row in parsed.rows:
        team = teams.get(row.team.lower()) if row.team else None
        values = {
            "full_name": row.full_name,
            "title": row.title,
            "external_id": row.external_id,
            "status": row.status,
        }
        person = people.get(row.email.lower())
        if person is None:
            db.add(
                Person(
                    org_id=ctx.org_id, email=row.email, team_id=team.id if team else None, **values
                )
            )
        else:
            for key, value in values.items():
                setattr(person, key, value)
            if team is not None:
                person.team_id = team.id
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="people.imported",
        target_type="person",
        after=summary.model_dump() | {"filename": (file.filename or "")[:200]},
        request=request,
    )
    await _commit_unique(db, "The import conflicts with a concurrent change. Try again.")
    return ImportResult(applied=True, summary=summary, errors=[], warnings=warnings)


# ---------- projects ----------


@router.get("/projects", response_model=list[ProjectOut])
async def list_projects(
    ctx: Read, db: DB, limit: Limit = 200, offset: Offset = 0
) -> list[ProjectOut]:
    rows = await db.execute(
        select(Project)
        .where(Project.org_id == ctx.org_id)
        .order_by(func.lower(Project.name))
        .limit(limit)
        .offset(offset)
    )
    return [project_out(p) for p in rows.scalars()]


@router.post("/projects", response_model=ProjectOut, status_code=201)
async def create_project(body: ProjectIn, ctx: Write, db: DB, request: Request) -> ProjectOut:
    await _check_ref(db, Team, ctx, body.team_id, "Team")
    project = Project(org_id=ctx.org_id, **body.model_dump())
    db.add(project)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="project.created",
        target_type="project",
        target_id=project.id,
        after={"name": project.name},
        request=request,
    )
    await _commit_unique(db, "A project with that name already exists.")
    return project_out(project)


@router.patch("/projects/{item_id}", response_model=ProjectOut)
async def update_project(
    item_id: uuid.UUID, body: ProjectIn, ctx: Write, db: DB, request: Request
) -> ProjectOut:
    project = await _get(db, Project, ctx, item_id, "Project")
    await _check_ref(db, Team, ctx, body.team_id, "Team")
    before, after = _changes(project, body.model_dump())
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="project.updated",
        target_type="project",
        target_id=project.id,
        before=before,
        after=after,
        request=request,
    )
    await _commit_unique(db, "A project with that name already exists.")
    return project_out(project)


@router.delete("/projects/{item_id}", status_code=204)
async def delete_project(item_id: uuid.UUID, ctx: Write, db: DB, request: Request) -> Response:
    project = await _get(db, Project, ctx, item_id, "Project")
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="project.deleted",
        target_type="project",
        target_id=project.id,
        before={"name": project.name},
        request=request,
    )
    await db.delete(project)
    await db.commit()
    return Response(status_code=204)
