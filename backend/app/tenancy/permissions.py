"""Roles and permissions.

Roles are defined in code for the MVP (custom roles come later and will need a table).
Permissions are fine-grained strings so routes check capabilities, never role names.
"""

from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    FINANCE = "finance"
    TEAM_LEAD = "team_lead"
    VIEWER = "viewer"


class Permission(StrEnum):
    ORG_READ = "org:read"
    ORG_WRITE = "org:write"
    MEMBERS_READ = "members:read"
    MEMBERS_WRITE = "members:write"
    DIRECTORY_READ = "directory:read"
    DIRECTORY_WRITE = "directory:write"
    AUDIT_READ = "audit:read"
    INTEGRATIONS_READ = "integrations:read"
    INTEGRATIONS_WRITE = "integrations:write"
    # Budgets, subscriptions, anomaly reviews and thresholds (Phase 7).
    SPEND_WRITE = "spend:write"
    # The AI app registry: approve, review or reject apps (Phase 9).
    APPS_WRITE = "apps:write"


P = Permission
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: frozenset(P),
    Role.ADMIN: frozenset(P),
    Role.FINANCE: frozenset(
        {
            P.ORG_READ,
            P.MEMBERS_READ,
            P.DIRECTORY_READ,
            P.AUDIT_READ,
            P.INTEGRATIONS_READ,
            P.SPEND_WRITE,
        }
    ),
    # Team leads see spend only for the teams assigned to them (team_scopes); see
    # OrgContext.teams. Everything else they read is organization-wide, as for viewers.
    Role.TEAM_LEAD: frozenset({P.ORG_READ, P.MEMBERS_READ, P.DIRECTORY_READ}),
    Role.VIEWER: frozenset({P.ORG_READ, P.DIRECTORY_READ}),
}

ROLE_DESCRIPTIONS: dict[Role, str] = {
    Role.OWNER: "Full control, including managing owners.",
    Role.ADMIN: "Full control except granting or removing the owner role.",
    Role.FINANCE: "Read access to the organization, members, directory, audit log and "
    "integration health (never credentials); manages budgets, subscriptions, alerts and "
    "ROI assumptions.",
    Role.TEAM_LEAD: "Read access to the organization, members and directory; sees spend "
    "only for the teams assigned to them.",
    Role.VIEWER: "Read access to the organization and directory.",
}


def permissions_for(role: str) -> frozenset[Permission]:
    try:
        return ROLE_PERMISSIONS[Role(role)]
    except ValueError:
        return frozenset()
