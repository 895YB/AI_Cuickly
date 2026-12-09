import pytest

from tests.conftest import LoginFn, create_org, invite_and_join, requires_db

pytestmark = [pytest.mark.integration, requires_db]


async def test_directory_crud_and_uniqueness(login: LoginFn) -> None:
    c = await login("owner@example.com")
    await create_org(c)
    eng = (await c.post("/api/v1/departments", json={"name": "Engineering"})).json()
    assert (await c.post("/api/v1/departments", json={"name": "engineering"})).status_code == 409
    team = (
        await c.post("/api/v1/teams", json={"name": "Platform", "department_id": eng["id"]})
    ).json()
    assert team["department_id"] == eng["id"]
    person = await c.post(
        "/api/v1/people",
        json={"email": "ada@example.com", "full_name": "Ada", "team_id": team["id"]},
    )
    assert person.status_code == 201
    assert (await c.post("/api/v1/people", json={"email": "ADA@example.com"})).status_code == 409
    project = (
        await c.post("/api/v1/projects", json={"name": "Support Assistant", "team_id": team["id"]})
    ).json()

    updated = await c.patch(
        f"/api/v1/projects/{project['id']}", json={"name": "Support Bot", "status": "archived"}
    )
    assert updated.json()["status"] == "archived"
    assert [p["email"] for p in (await c.get("/api/v1/people", params={"q": "ADA"})).json()] == [
        "ada@example.com"
    ]

    # deleting a department detaches its teams instead of deleting them
    assert (await c.delete(f"/api/v1/departments/{eng['id']}")).status_code == 204
    teams = (await c.get("/api/v1/teams")).json()
    assert teams[0]["department_id"] is None
    assert (await c.delete(f"/api/v1/teams/{team['id']}")).status_code == 204
    assert (await c.get("/api/v1/people")).json()[0]["team_id"] is None


async def test_validation_errors_are_problem_json(login: LoginFn) -> None:
    c = await login("owner@example.com")
    await create_org(c)
    response = await c.post("/api/v1/people", json={"email": "not-an-email"})
    assert response.status_code == 422
    body = response.json()
    assert body["title"] == "Validation failed" and body["errors"][0]["loc"] == ["body", "email"]
    missing = await c.post(
        "/api/v1/teams", json={"name": "X", "department_id": "00000000-0000-0000-0000-000000000001"}
    )
    assert missing.status_code == 422 and missing.json()["detail"] == "Department does not exist."


async def test_viewers_can_read_but_not_write(login: LoginFn) -> None:
    owner = await login("owner@example.com")
    await create_org(owner)
    await owner.post("/api/v1/departments", json={"name": "Finance"})
    viewer = await login("viewer@example.com")
    await invite_and_join(owner, viewer, "viewer@example.com", "viewer")
    assert len((await viewer.get("/api/v1/departments")).json()) == 1
    assert (await viewer.post("/api/v1/departments", json={"name": "X"})).status_code == 403


CSV = (
    "email,full_name,department,team,title\n"
    "ada@example.com,Ada Lovelace,Engineering,Platform,Engineer\n"
    "grace@example.com,Grace Hopper,Engineering,Platform,Manager\n"
    "lin@example.com,Lin Wu,Finance,,Analyst\n"
)


async def test_people_import_preview_then_apply(login: LoginFn) -> None:
    c = await login("owner@example.com")
    await create_org(c)
    await c.post("/api/v1/people", json={"email": "lin@example.com", "full_name": "Old Name"})
    files = {"file": ("org.csv", CSV.encode(), "text/csv")}

    preview = (await c.post("/api/v1/people/import", files=files)).json()
    assert preview["applied"] is False
    assert preview["summary"] == {
        "rows": 3,
        "create": 2,
        "update": 1,
        "unchanged": 0,
        "departments_to_create": ["Engineering", "Finance"],
        "teams_to_create": ["Platform"],
    }
    assert len((await c.get("/api/v1/people")).json()) == 1  # preview changed nothing

    applied = (await c.post("/api/v1/people/import", params={"apply": "true"}, files=files)).json()
    assert applied["applied"] is True
    people = {p["email"]: p for p in (await c.get("/api/v1/people")).json()}
    assert people["lin@example.com"]["full_name"] == "Lin Wu"
    teams = (await c.get("/api/v1/teams")).json()
    assert people["ada@example.com"]["team_id"] == teams[0]["id"]
    depts = {d["name"]: d["id"] for d in (await c.get("/api/v1/departments")).json()}
    assert teams[0]["department_id"] == depts["Engineering"]

    again = (await c.post("/api/v1/people/import", files=files)).json()
    assert again["summary"]["unchanged"] == 3 and again["summary"]["departments_to_create"] == []


async def test_people_import_with_errors_changes_nothing(login: LoginFn) -> None:
    c = await login("owner@example.com")
    await create_org(c)
    bad = "email,department\nok@example.com,Eng\nbroken,Eng\n"
    files = {"file": ("bad.csv", bad.encode(), "text/csv")}
    preview = (await c.post("/api/v1/people/import", files=files)).json()
    assert preview["errors"] == [
        {"row": 3, "field": "email", "message": "'broken' is not a valid email."}
    ]
    applied = await c.post("/api/v1/people/import", params={"apply": "true"}, files=files)
    assert applied.status_code == 422
    assert (await c.get("/api/v1/people")).json() == []
    assert (await c.get("/api/v1/departments")).json() == []
