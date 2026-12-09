"""Writes people from a directory connector (Google Workspace) into Cairn's directory.

Same rules as the people CSV import: departments and teams are matched by name, and a team
someone chose by hand is never overridden. Workspace has departments but no teams, so a
person with a department and no team joins the team "<Department> (Google Workspace)" in
that department; it can be renamed or split. People missing from the directory are left as
they are: Cairn does not delete anyone.
"""

from __future__ import annotations

import uuid
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.directory.models import Department, Person, Team

SUFFIX = " (Google Workspace)"


class Row(Protocol):
    email: str
    full_name: str | None
    title: str | None
    department: str | None
    active: bool
    external_id: str | None


async def upsert_directory(db: AsyncSession, org_id: uuid.UUID, rows: list[Row]) -> int:
    departments = {
        d.name.lower(): d
        for d in (await db.execute(select(Department).where(Department.org_id == org_id))).scalars()
    }
    teams = {
        t.name.lower(): t
        for t in (await db.execute(select(Team).where(Team.org_id == org_id))).scalars()
    }
    people = {
        p.email.lower(): p
        for p in (await db.execute(select(Person).where(Person.org_id == org_id))).scalars()
    }

    async def team_for(department: str) -> Team:
        dept = departments.get(department.lower())
        if dept is None:
            dept = departments[department.lower()] = Department(
                id=uuid.uuid4(), org_id=org_id, name=department[:120]
            )
            db.add(dept)
        name = (department[: 120 - len(SUFFIX)] + SUFFIX).strip()
        team = teams.get(name.lower())
        if team is None:
            team = teams[name.lower()] = Team(
                id=uuid.uuid4(), org_id=org_id, name=name, department_id=dept.id
            )
            db.add(team)
            await db.flush()  # before any person points at it: no ORM relationship orders this
        return team

    changed = 0
    for row in rows:
        email = row.email.strip().lower()[:320]
        person = people.get(email)
        status = "active" if row.active else "inactive"
        if person is None:
            person = people[email] = Person(id=uuid.uuid4(), org_id=org_id, email=email)
            db.add(person)
        before = (person.full_name, person.title, person.status, person.external_id, person.team_id)
        person.full_name = (row.full_name or "")[:200] or person.full_name
        person.title = (row.title or "")[:200] or person.title
        person.status = status
        person.external_id = row.external_id or person.external_id
        if person.team_id is None and row.department:
            person.team_id = (await team_for(row.department)).id
        changed += before != (
            person.full_name,
            person.title,
            person.status,
            person.external_id,
            person.team_id,
        )
    await db.flush()
    return changed
