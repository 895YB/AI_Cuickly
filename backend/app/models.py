"""Imports every model so Alembic and the test suite see the full metadata."""

from app.adoption.models import IdentityLink, Seat, UserActivityDaily
from app.audit.models import AuditLog
from app.auth.models import User, UserSession
from app.control.models import AiApp, AiAppSource, AlertRule, TeamScope
from app.directory.models import Department, Person, Project, Team
from app.integrations.models import (
    AttributionRule,
    ExternalEntity,
    Integration,
    OrgDataKey,
    RawRecord,
    SyncRun,
    UsageFact,
)
from app.marketing.models import DemoRequest
from app.optimize.models import ModelPrice, OptimizeSettings, Recommendation
from app.roi.models import RoiAssumptions
from app.spend.models import (
    AlertEvent,
    AnomalyReview,
    Budget,
    SpendSettings,
    Subscription,
    SubscriptionTerm,
)
from app.tenancy.models import Invitation, Membership, Organization

__all__ = [
    "AiApp",
    "AiAppSource",
    "AlertEvent",
    "AlertRule",
    "AnomalyReview",
    "AttributionRule",
    "AuditLog",
    "Budget",
    "DemoRequest",
    "Department",
    "ExternalEntity",
    "IdentityLink",
    "Integration",
    "Invitation",
    "Membership",
    "ModelPrice",
    "OptimizeSettings",
    "OrgDataKey",
    "Organization",
    "Person",
    "Project",
    "RawRecord",
    "Recommendation",
    "RoiAssumptions",
    "Seat",
    "SpendSettings",
    "Subscription",
    "SubscriptionTerm",
    "SyncRun",
    "Team",
    "TeamScope",
    "UsageFact",
    "User",
    "UserActivityDaily",
    "UserSession",
]
