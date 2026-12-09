"""Imports every model so Alembic and the test suite see the full metadata."""

from app.audit.models import AuditLog
from app.auth.models import User, UserSession
from app.directory.models import Department, Person, Project, Team
from app.marketing.models import DemoRequest
from app.tenancy.models import Invitation, Membership, Organization

__all__ = [
    "AuditLog",
    "DemoRequest",
    "Department",
    "Invitation",
    "Membership",
    "Organization",
    "Person",
    "Project",
    "Team",
    "User",
    "UserSession",
]
