"""Directory: departments, teams, people (the employee directory) and projects.

Cross-table references use composite foreign keys on (org_id, id), so a row can never point
at another organization's department, team or project, even by guessing a UUID.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin


class UpdatedMixin:
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Department(TimestampMixin, UpdatedMixin, Base):
    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_departments_org_id_id"),
        Index("uq_departments_org_name", "org_id", text("lower(name)"), unique=True),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(120))


class Team(TimestampMixin, UpdatedMixin, Base):
    __tablename__ = "teams"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_teams_org_id_id"),
        Index("uq_teams_org_name", "org_id", text("lower(name)"), unique=True),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["org_id", "department_id"],
            ["departments.org_id", "departments.id"],
            ondelete="SET NULL (department_id)",
            name="fk_teams_department",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column()
    name: Mapped[str] = mapped_column(String(120))


class Person(TimestampMixin, UpdatedMixin, Base):
    __tablename__ = "people"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_people_org_id_id"),
        Index("uq_people_org_email", "org_id", text("lower(email)"), unique=True),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["org_id", "team_id"],
            ["teams.org_id", "teams.id"],
            ondelete="SET NULL (team_id)",
            name="fk_people_team",
        ),
        CheckConstraint("status IN ('active','inactive')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    email: Mapped[str] = mapped_column(String(320))
    full_name: Mapped[str | None] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(200))
    team_id: Mapped[uuid.UUID | None] = mapped_column()
    external_id: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")


class Project(TimestampMixin, UpdatedMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_projects_org_id_id"),
        Index("uq_projects_org_name", "org_id", text("lower(name)"), unique=True),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["org_id", "team_id"],
            ["teams.org_id", "teams.id"],
            ondelete="SET NULL (team_id)",
            name="fk_projects_team",
        ),
        CheckConstraint("status IN ('active','archived')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(1000))
    team_id: Mapped[uuid.UUID | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
