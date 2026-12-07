"""Organizations: the first one is the department of the platform (its table of departments, its sync); the others are loaded by Excel, counted apart and never mixed."""
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from test_site_import import PRIMARY, row
from test_zs_periods import FLAGS, load, mine

FREE = "Free Department"


@pytest.fixture(scope="module")
def admin():
    with TestClient(app) as c:
        c.post("/login", data={"login": "admin", "password": "secret123"}, follow_redirects=False)
        yield c
        d = connect(); d.execute("DELETE FROM tasks WHERE code LIKE 'OR%' OR site_code LIKE 'OR%'"); d.execute("DELETE FROM users WHERE name LIKE 'Org %'"); d.commit(); d.close()


def load_org(admin, rows, org, replace=0):
    from test_site_import import post
    r = post(admin, rows, dry=0, extra=FLAGS + f"&replace={replace}&confirm=1&org={org}")
    assert r.status_code == 200, r.text
    return r.json()


def totals(admin, **q):
    d = admin.get("/api/dashboard", params=q).json()
    return d["totals"], d


def test_the_six_organizations_are_there_and_the_first_is_the_department(admin):
    orgs = admin.get("/api/meta").json()["orgs"]
    assert [o["id"] for o in orgs] == [1, 2, 3, 4, 5, 6] and orgs[0]["name"].startswith("Даволаш-профилактика") and orgs[2]["name"] == "Санэпидқўмита"
    assert orgs[1]["head"] == "С.Усмонов"


def test_the_names_of_the_organizations_can_be_changed_by_the_administrator_only(admin):
    orgs = admin.get("/api/meta").json()["orgs"]
    assert admin.put("/api/orgs/3", json={"name": "Санэпидқўмита (тест)", "head": "Б.Юсупалиев"}).status_code == 200
    assert [o["name"] for o in admin.get("/api/meta").json()["orgs"] if o["id"] == 3] == ["Санэпидқўмита (тест)"]
    assert admin.put("/api/orgs/3", json={"name": orgs[2]["name"], "head": orgs[2]["head"]}).status_code == 200
    assert admin.put("/api/orgs/3", json={"name": " "}).status_code == 400 and admin.put("/api/orgs/99", json={"name": "x"}).status_code == 404
    assert TestClient(app).put("/api/orgs/3", json={"name": "x"}).status_code == 401


def test_a_load_for_another_organization_never_touches_the_first(admin):
    load(admin, [row("OR0001", PRIMARY, "Org Alpha", "20.12.2026")])                                       # the first organization (as always)
    before, d0 = totals(admin)
    assert before["total"] >= 1
    r = load_org(admin, [row("OR0101", FREE, "Org Beta", "10.12.2026"), row("OR0102", FREE, "Org Gamma", "11.12.2026", state="Бажарилган")], 2)
    assert r["created"] == 2 and r["org"] == 2
    after, d1 = totals(admin)
    assert after == before and d1["rows"] == d0["rows"] and d1["months"] == d0["months"]                       # the table of departments did not move: no task, no number
    # the lists are of one organization each
    assert {t["code"] for t in admin.get("/api/tasks?q=OR01&status=all&size=50").json()["items"]} == set()    # the first organization's list: none of them
    two = admin.get("/api/tasks?q=OR01&status=all&size=50&org=2").json()["items"]
    assert {t["code"] for t in two} == {"OR0101", "OR0102"}
    assert not admin.get("/api/tasks?q=OR0001&status=all&org=2").json()["items"]                              # and the first one's task is not in the other's list
    # the people of the other organization are theirs: not in the pickers of the first
    assert {p["name"] for p in admin.get("/api/meta?org=2").json()["people"]} >= {"Org Beta", "Org Gamma"}
    assert not {p["name"] for p in admin.get("/api/meta").json()["people"]} & {"Org Beta", "Org Gamma"}
    c = connect(); assert {r[0] for r in c.execute("SELECT org_id FROM users WHERE name IN ('Org Beta','Org Gamma')")} == {2}; c.close()


def test_the_dashboard_shows_the_other_organizations_as_rows_for_staff_only(admin):
    d = admin.get("/api/dashboard").json()
    o = d["orgs"]
    assert [r["id"] for r in o["rows"]] == [2, 3, 4, 5, 6]
    r2 = [r for r in o["rows"] if r["id"] == 2][0]
    assert r2["sum"]["done"] == 1 and r2["sum"]["open"] == 1 and "2026-12" in o["months"] and r2["months"]["2026-12"]["done"] + r2["months"]["2026-12"]["open"] == 2
    assert all(r["sum"]["done"] + r["sum"]["open"] == 0 for r in o["rows"] if r["id"] != 2)                    # nothing of it in the others
    assert d["totals"]["total"] == admin.get("/api/dashboard?scope=main").json()["totals"]["total"]
    # a number of the row opens exactly its list
    n = admin.get("/api/tasks?org=2&status=open&date_from=2026-12-01&date_to=2026-12-31&scope=main&size=50&by=close").json()["total"]
    assert n == r2["months"]["2026-12"]["open"]
    # the others do not get it: an ordinary user, and the list of another organization is refused to them (their own list is the first one's whatever they ask)
    admin.post("/api/users", json={"name": "Org Plain", "login": "org.plain", "role": "user"})
    uid = [u for u in admin.get("/api/users").json()["items"] if u["login"] == "org.plain"][0]["id"]
    pw = admin.post(f"/api/users/{uid}/password", json={}).json()["password"]
    u = TestClient(app); u.post("/login", data={"login": "org.plain", "password": pw})
    admin.put("/api/settings", json={"users_tasks": "all"})
    try:
        assert u.get("/api/dashboard").json()["orgs"] is None
        assert not u.get("/api/tasks?org=2&q=OR01&status=all").json()["items"]                                  # «org=2» is ignored for them: it is the first organization's list
        assert u.get("/api/meta?org=2").json()["orgs"] == []
    finally:
        admin.put("/api/settings", json={"users_tasks": "own"})


def test_a_replace_load_only_takes_off_the_tasks_of_its_own_organization(admin):
    load(admin, [row("OR0002", PRIMARY, "Org Alpha", "21.12.2026")])
    r = load_org(admin, [row("OR0103", FREE, "Org Beta", "12.12.2026")], 2, replace=1)                         # replaces the base of the SECOND organization
    assert r["absent_tasks"]["count"] == 2                                                                      # OR0101 and OR0102 are not in the file: they go
    assert not any(g["code"] in ("OR0001", "OR0002") for g in r["absent_tasks"]["sample"])                     # none of the first organization's tasks is even a candidate
    assert mine(admin, "OR0001") and mine(admin, "OR0002")
    r1 = load(admin, [row("OR0003", PRIMARY, "Org Alpha", "22.12.2026")], replace=1)                           # and the other way round
    assert not any(g["code"].startswith("OR01") for g in r1["absent_tasks"]["sample"])
    assert admin.get("/api/tasks?q=OR0103&status=all&org=2").json()["total"] == 1


def test_the_synchronisation_and_the_ministry_report_are_of_the_first_organization(admin):
    h = {"authorization": "Bearer " + admin.post("/api/sync/keys", json={"name": "orgs"}).json()["key"]}
    job = TestClient(app).get("/api/sync/job", headers=h).json()
    codes = {i["code"] for i in job["items"]}
    assert "OR0103" not in codes and ("OR0001" in codes or "OR0002" in codes or "OR0003" in codes)           # the script reads the first organization's tasks only
    rep = admin.get("/api/report.xlsx")
    assert rep.status_code == 200


def test_an_unknown_organization_is_refused_and_the_clear_can_be_limited_to_one(admin):
    from test_site_import import post
    assert post(admin, [row("OR0199", FREE, "Org Beta", "10.12.2026")], dry=0, extra=FLAGS + "&org=99").status_code == 400
    assert post(admin, [row("OR0199", FREE, "Org Beta", "10.12.2026")], dry=0, extra=FLAGS + "&org=x").status_code in (400, 422)
    n2 = admin.get("/api/import/clear", params={"org": "2"}).json()["tasks"]
    n_all = admin.get("/api/import/clear").json()["tasks"]
    assert 0 < n2 < n_all and admin.get("/api/import/clear", params={"org": "nope"}).status_code == 400
    before1 = admin.get("/api/dashboard").json()["totals"]
    r = admin.post("/api/import/clear", json={"org": "2", "confirm": "ОЧИСТИТЬ"})
    assert r.status_code == 200 and r.json()["deleted"] == n2
    assert admin.get("/api/dashboard").json()["totals"] == before1                                              # the first organization has all its tasks
    assert admin.get("/api/tasks?org=2&status=all").json()["total"] == 0
