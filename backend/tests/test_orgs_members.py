import pytest

from tests.conftest import LoginFn, create_org, invite_and_join, requires_db

pytestmark = [pytest.mark.integration, requires_db]


async def test_creator_becomes_owner_and_sees_org(login: LoginFn) -> None:
    owner = await login("owner@example.com")
    org_id = await create_org(owner, "Acme AI")
    me = (await owner.get("/api/v1/me")).json()
    assert me["memberships"][0]["org_id"] == org_id and me["memberships"][0]["role"] == "owner"
    current = (await owner.get("/api/v1/orgs/current")).json()
    assert current["name"] == "Acme AI" and current["slug"].startswith("acme-ai-")
    renamed = await owner.patch("/api/v1/orgs/current", json={"name": "Acme"})
    assert renamed.json()["name"] == "Acme"


async def test_org_header_is_required_and_validated(login: LoginFn) -> None:
    owner = await login("owner@example.com")
    await create_org(owner)
    assert (await owner.get("/api/v1/orgs/current", headers={"X-Org-Id": ""})).status_code == 400
    assert (
        await owner.get("/api/v1/orgs/current", headers={"X-Org-Id": "nope"})
    ).status_code == 400


async def test_invitation_lifecycle(login: LoginFn) -> None:
    owner = await login("owner@example.com")
    await create_org(owner)
    created = await owner.post(
        "/api/v1/invitations", json={"email": "Fin@Example.com", "role": "finance"}
    )
    assert created.status_code == 201
    token = created.json()["accept_url"].rsplit("/", 1)[1]
    assert created.json()["accept_url"].startswith("http://localhost:5173/invite/")
    dup = await owner.post("/api/v1/invitations", json={"email": "fin@example.com"})
    assert dup.status_code == 409

    stranger = await login("stranger@example.com")
    lookup = await stranger.post("/api/v1/invitations/lookup", json={"token": token})
    assert lookup.json() == {
        "org_name": "Acme",
        "email": "Fin@example.com",
        "role": "finance",
        "status": "pending",
    }
    wrong = await stranger.post("/api/v1/invitations/accept", json={"token": token})
    assert wrong.status_code == 403

    fin = await login("fin@example.com")
    accepted = await fin.post("/api/v1/invitations/accept", json={"token": token})
    assert accepted.status_code == 200 and accepted.json()["role"] == "finance"
    again = await fin.post("/api/v1/invitations/accept", json={"token": token})
    assert again.status_code == 409

    invites = (await owner.get("/api/v1/invitations")).json()
    assert invites[0]["status"] == "accepted"
    members = (await owner.get("/api/v1/members")).json()
    assert sorted((m["email"], m["role"]) for m in members) == [
        ("fin@example.com", "finance"),
        ("owner@example.com", "owner"),
    ]
    already = await owner.post("/api/v1/invitations", json={"email": "fin@example.com"})
    assert already.status_code == 409


async def test_revoked_invitation_cannot_be_used(login: LoginFn) -> None:
    owner = await login("owner@example.com")
    await create_org(owner)
    created = (await owner.post("/api/v1/invitations", json={"email": "v@example.com"})).json()
    assert (await owner.delete(f"/api/v1/invitations/{created['id']}")).status_code == 204
    v = await login("v@example.com")
    token = created["accept_url"].rsplit("/", 1)[1]
    assert (await v.post("/api/v1/invitations/accept", json={"token": token})).status_code == 409
    assert (await v.post("/api/v1/invitations/accept", json={"token": "x" * 43})).status_code == 404


async def test_role_rules(login: LoginFn) -> None:
    owner = await login("owner@example.com")
    await create_org(owner)
    admin = await login("admin@example.com")
    await invite_and_join(owner, admin, "admin@example.com", "admin")
    viewer = await login("viewer@example.com")
    await invite_and_join(owner, viewer, "viewer@example.com", "viewer")
    members = {m["email"]: m["id"] for m in (await owner.get("/api/v1/members")).json()}

    # viewers cannot list members or invite
    assert (await viewer.get("/api/v1/members")).status_code == 403
    assert (
        await viewer.post("/api/v1/invitations", json={"email": "z@example.com"})
    ).status_code == 403
    # admins manage non-owners but cannot touch the owner role
    assert (
        await admin.patch(
            f"/api/v1/members/{members['viewer@example.com']}", json={"role": "finance"}
        )
    ).status_code == 200
    assert (
        await admin.patch(
            f"/api/v1/members/{members['viewer@example.com']}", json={"role": "owner"}
        )
    ).status_code == 403
    assert (
        await admin.patch(
            f"/api/v1/members/{members['owner@example.com']}", json={"role": "viewer"}
        )
    ).status_code == 403
    assert (
        await admin.post("/api/v1/invitations", json={"email": "o2@example.com", "role": "owner"})
    ).status_code == 403
    # the last owner cannot be demoted or removed
    assert (
        await owner.patch(f"/api/v1/members/{members['owner@example.com']}", json={"role": "admin"})
    ).status_code == 409
    assert (
        await owner.delete(f"/api/v1/members/{members['owner@example.com']}")
    ).status_code == 409
    # an owner can promote another owner, after which demotion is allowed
    assert (
        await owner.patch(f"/api/v1/members/{members['admin@example.com']}", json={"role": "owner"})
    ).status_code == 200
    assert (
        await owner.patch(f"/api/v1/members/{members['owner@example.com']}", json={"role": "admin"})
    ).status_code == 200


async def test_members_can_leave_and_lose_access(login: LoginFn) -> None:
    owner = await login("owner@example.com")
    await create_org(owner)
    viewer = await login("viewer@example.com")
    await invite_and_join(owner, viewer, "viewer@example.com", "viewer")
    my_id = next(
        m["id"]
        for m in (await owner.get("/api/v1/members")).json()
        if m["email"] == "viewer@example.com"
    )
    assert (await viewer.delete(f"/api/v1/members/{my_id}")).status_code == 204
    assert (await viewer.get("/api/v1/orgs/current")).status_code == 403
    assert (await viewer.get("/api/v1/me")).json()["memberships"] == []


async def test_roles_catalog(login: LoginFn) -> None:
    c = await login("a@example.com")
    roles = {r["role"]: r for r in (await c.get("/api/v1/roles")).json()}
    assert list(roles) == ["owner", "admin", "finance", "team_lead", "viewer"]
    assert "directory:write" not in roles["viewer"]["permissions"]
