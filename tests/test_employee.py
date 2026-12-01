"""An employee sees their own tasks and only views them: nothing can be changed by the role «Пользователь»."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from test_app import xlsx

ROWS = [[i + 1, "Қарор", f"ЭМ-{i} \n 01.01.2026", f"{i}-банд\nТекст {i}", "31.12.2026", "2026-12-01", who, "Бажарилмаган", f"EM000{i}"]
        for i, who in enumerate(["Employee Emil", "Employee Emil", "Other Olga", ""])]


@pytest.fixture(scope="module")
def admin():
    with TestClient(app) as c:
        c.post("/login", data={"login": "admin", "password": "secret123"}, follow_redirects=False)
        assert c.post("/api/import?dry=0", files={"file": ("x.xlsx", xlsx(ROWS))}).status_code == 200
        c.put("/api/settings", json={"users_tasks": "own"})        # other test modules share this database and change the setting
        yield c


def login_as(admin, login):
    uid = [u for u in admin.get("/api/users").json()["items"] if u["login"] == login][0]["id"]
    pw = admin.post(f"/api/users/{uid}/password", json={}).json()["password"]
    c = TestClient(app)
    assert c.post("/login", data={"login": login, "password": pw}, follow_redirects=False).status_code == 303
    c.uid = uid
    return c


@pytest.fixture(scope="module")
def emil(admin):
    return login_as(admin, "employee.e")


def tid(client, code):
    return client.get(f"/api/tasks?q={code}").json()["items"][0]["id"]


def test_default_is_own_tasks_only(admin, emil):
    from app import db
    assert db.DEFAULT_SETTINGS["users_tasks"] == "own"                                         # the default for a new site (and applied once to an existing one)
    got = emil.get("/api/tasks?size=200&q=EM000").json()
    assert {t["code"] for t in got["items"]} == {"EM0000", "EM0001"} and not any(t["can_edit"] for t in got["items"])
    other = tid(admin, "EM0002")
    assert emil.get(f"/api/tasks/{other}").status_code == 404                                  # somebody else's task does not exist for them
    assert emil.get("/api/tasks?assignee=0").json()["total"] == 0                              # nor can they ask for the unassigned ones
    assert "EM0002" not in emil.get("/api/tasks.xlsx?q=EM000").text


def test_employee_cannot_change_anything_not_even_the_status_of_own_task(admin, emil):
    t = tid(emil, "EM0000")
    for body in ({"status": "progress"}, {"status": "done"}, {"status": "todo"}, {"status": "info"}, {"status": "bogus"}, {"assignee_id": None}, {"close_date": "2026-12-31"},
                 {"status": "done", "assignee_id": emil.uid}, {"status": "done", "close_date": "2026-12-02"}):
        assert emil.patch(f"/api/tasks/{t}", json=body).status_code == 403, body
    assert emil.patch(f"/api/tasks/{t}", json={}).status_code == 403
    assert emil.post("/api/tasks/bulk", json={"ids": [t], "status": "done"}).status_code == 403
    assert emil.post("/api/tasks", json={"text": "x"}).status_code == 403
    got = admin.get(f"/api/tasks/{t}").json()
    assert got["status"] == "todo" and not got["events"]                                               # nothing of it got through: no change in the history either
    assert emil.get(f"/api/tasks/{t}").json()["can_edit"] is False                                    # the card says it is read-only


def test_somebody_elses_task_is_out_of_reach(admin, emil):
    other, free = tid(admin, "EM0002"), tid(admin, "EM0003")
    for t in (other, free):
        assert emil.patch(f"/api/tasks/{t}", json={"status": "done"}).status_code == 403               # refused whoever's task it is
    assert admin.get(f"/api/tasks/{other}").json()["status"] == "todo"
    admin.put("/api/settings", json={"users_tasks": "all"})                                           # they may read everything, edit nothing
    try:
        assert emil.get(f"/api/tasks/{other}").status_code == 200
        r = emil.get(f"/api/tasks?q=EM000&size=200").json()["items"]
        assert {t["code"]: t["can_edit"] for t in r} == {"EM0000": False, "EM0001": False, "EM0002": False, "EM0003": False}
        assert emil.patch(f"/api/tasks/{other}", json={"status": "done"}).status_code == 403
        assert "site" not in emil.get(f"/api/tasks/{other}").json()
    finally:
        admin.put("/api/settings", json={"users_tasks": "own"})


def test_no_task_list_no_editing(admin, emil):
    t = tid(emil, "EM0000")
    admin.put("/api/settings", json={"users_tasks": "none"})
    try:
        assert emil.get("/api/tasks").status_code == 403
        assert emil.patch(f"/api/tasks/{t}", json={"status": "done"}).status_code == 403
    finally:
        admin.put("/api/settings", json={"users_tasks": "own"})


def test_administrator_is_unchanged(admin):
    t = tid(admin, "EM0003")
    assert admin.patch(f"/api/tasks/{t}", json={"status": "info", "close_date": "2026-12-05"}).status_code == 200
    assert admin.patch(f"/api/tasks/{t}", json={"status": "todo"}).status_code == 200


def test_a_refused_change_leaves_no_trace_in_the_history_or_the_audit(admin, emil):
    t = tid(emil, "EM0000")
    n = len(admin.get("/api/audit").json()["items"])
    emil.patch(f"/api/tasks/{t}", json={"status": "progress"})
    assert len(admin.get("/api/audit").json()["items"]) == n and admin.get(f"/api/tasks/{t}").json()["status"] == "todo"
