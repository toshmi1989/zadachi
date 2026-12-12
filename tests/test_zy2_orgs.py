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
        d = connect(); d.execute("DELETE FROM tasks WHERE code LIKE 'OR%' OR site_code LIKE 'OR%' OR code LIKE 'BRS1637%' OR site_code LIKE 'BRS1637%'"); d.execute("DELETE FROM users WHERE name LIKE 'Org %'"); d.commit(); d.close()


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


def test_the_list_can_be_sorted_by_the_day_a_task_appeared(admin):
    load(admin, [row("OR0090", PRIMARY, "Org Alpha", "20.12.2026")])
    items = admin.get("/api/tasks?status=all&sort=created&dir=desc&size=50").json()["items"]
    assert items and all(t["created_at"] for t in items)
    assert [t["created_at"] for t in items] == sorted((t["created_at"] for t in items), reverse=True)           # the newest first: where a number came from


def test_the_total_row_of_the_table_of_departments_is_named_after_the_first_organization(admin):
    d = admin.get("/api/dashboard").json()
    assert d["org"]["id"] == 1 and d["org"]["name"].startswith("Даволаш-профилактика") and d["org"]["head"] == "М.Каримов"
    assert admin.put("/api/orgs/1", json={"name": "Другое название", "head": "М.Каримов"}).status_code == 200
    assert admin.get("/api/dashboard").json()["org"]["name"] == "Другое название"                     # it follows the name that is set in Settings
    assert admin.put("/api/orgs/1", json={"name": d["org"]["name"], "head": d["org"]["head"]}).status_code == 200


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
    # the card «all organizations»: the first organization and the others together; the first organization's own card does not change
    A, T = d["all_totals"], d["totals"]
    assert A["done"] == T["done"] + sum(r["sum"]["done"] for r in o["rows"]) and A["open"] == T["open"] + sum(r["sum"]["open"] for r in o["rows"]) and A["total"] == A["done"] + A["open"] + A["info"]
    assert A["total"] == T["total"] + 2 and A["open"] == T["open"] + 1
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
        assert u.get("/api/dashboard").json()["orgs"] is None and u.get("/api/dashboard").json()["all_totals"] is None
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


def test_the_synchronisation_reads_every_organization_and_the_ministry_report_is_the_first_ones(admin):
    h = {"authorization": "Bearer " + admin.post("/api/sync/keys", json={"name": "orgs"}).json()["key"]}
    job = TestClient(app).get("/api/sync/job", headers=h).json()
    codes = {i["code"] for i in job["items"]}
    assert "OR0103" in codes and ("OR0001" in codes or "OR0002" in codes or "OR0003" in codes)               # the script reads the cards of every organization (their stages come from it)
    snap = {"code": "OR0103", "found": True, "section": "president", "recipient_id": "r-or", "status": 0, "is_done": False, "answers_loaded": True, "answers_total": 1,
            "answers": [{"sender_type": 10, "state": 1, "at_ms": 1764000000000, "active": False, "text": "Ответ", "org": "Орган", "pd": None}]}
    assert TestClient(app).post("/api/sync/ingest", json={"run_id": 0, "items": [snap]}, headers=h).status_code == 200
    two = admin.get("/api/tasks?q=OR0103&status=all&org=2").json()["items"][0]
    assert admin.get(f"/api/tasks/{two['id']}").json()["site"]["stage"]["code"] == "moj"                         # the stage of a task of another organization
    d = admin.get("/api/dashboard").json()["orgs"]["rows"]
    assert [r for r in d if r["id"] == 2][0]["stages"].get("moj", 0) >= 1                                       # ... is in its row of the dashboard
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


AUTO = "&f_dept=1&f_exec=0&f_kind=0&f_window=0&overwrite=1&replace=0&confirm=1"
SANEPID = "Санитария-епидемиологик осойишталик ва жамоат саломатлиги қўмитаси."          # how the site writes the third organization (known from the start)
PHARMA = "Farmatsevtika mahsulotlari xavfsizligi markazi Davlat muassasasi"                # ... and the sixth
STRANGE = "Совсем Другое Ведомство"


def test_the_organization_of_a_row_is_found_from_its_department_in_the_file(admin):
    from test_site_import import post
    first = totals(admin)[0]
    r = post(admin, [row("OR0201", SANEPID, "Org Delta", "10.12.2026"), row("OR0202", PHARMA, "Org Epsilon", "11.12.2026"), row("OR0203", PHARMA, "Org Epsilon", "12.12.2026", state="Бажарилган"),
                     row("OR0204", PRIMARY, "Org Alpha", "13.12.2026"), row("OR0205", STRANGE, "Org Zeta", "14.12.2026")], dry=0, extra=AUTO)
    assert r.status_code == 200, r.text
    j = r.json()
    codes = lambda org: {t["code"] for t in admin.get(f"/api/tasks?q=OR02&status=all&size=50&org={org}").json()["items"]}
    assert codes(3) == {"OR0201"} and codes(6) == {"OR0202", "OR0203"}                                          # recognised by the name, no question asked
    assert "OR0205" not in codes(1) | codes(2) | codes(3) | codes(4) | codes(5) | codes(6)                    # a name nobody knows is not loaded (not ours) until the person says whose it is
    assert j["site"]["skipped"]["not_ours"] == 1 and {o["id"] for o in j["orgs"]} >= {3, 6}
    assert j["site"]["by_org"]["3"] == 1 and j["site"]["by_org"]["6"] == 2
    assert totals(admin)[0]["total"] == first["total"] + (1 if "OR0204" in codes(1) else 0)                    # nothing but the first organization's own row changed its numbers
    # the person says that the strange name is the fourth organization: it is remembered, the next load needs no question
    key = [d["key"] for d in j["site"]["departments"] if d["name"] == STRANGE][0]
    assert admin.put("/api/import/aliases", json={"map": {key: "o:4"}}).status_code == 200
    assert admin.put("/api/import/aliases", json={"map": {key: "o:1"}}).status_code == 400 and admin.put("/api/import/aliases", json={"map": {key: "o:99"}}).status_code == 400
    r2 = post(admin, [row("OR0205", STRANGE, "Org Zeta", "14.12.2026")], dry=0, extra=AUTO)
    assert r2.status_code == 200 and {t["code"] for t in admin.get("/api/tasks?q=OR0205&status=all&org=4").json()["items"]} == {"OR0205"}
    assert r2.json()["site"]["departments"][0]["how"] == "org"
    # ... and a later change of mind (the name is a unit of the first organization, or not ours) replaces it: the two kinds of answer exclude each other
    assert admin.put("/api/import/aliases", json={"map": {key: None}}).status_code == 200
    c = connect(); assert c.execute("SELECT COUNT(*) FROM org_aliases WHERE alias_key=?", (key,)).fetchone()[0] == 0; c.close()


def test_a_chosen_organization_still_forces_every_row_into_it(admin):
    from test_site_import import post
    r = post(admin, [row("OR0301", PHARMA, "Org Eta", "10.12.2026")], dry=0, extra=AUTO + "&org=5")             # a given organization is not second-guessed
    assert r.status_code == 200 and {t["code"] for t in admin.get("/api/tasks?q=OR0301&status=all&org=5").json()["items"]} == {"OR0301"}
    assert not admin.get("/api/tasks?q=OR0301&status=all&org=6").json()["items"]


def test_a_task_added_by_code_goes_to_the_organization_of_its_department(admin):
    from test_site_import import export
    admin.post("/api/tasks/by-codes", json={"codes": "BRS1637"})
    before = totals(admin)[0]
    h = {"authorization": "Bearer " + admin.post("/api/sync/keys", json={"name": "fill-org"}).json()["key"]}
    r = admin.post("/api/sync/export?source=x&fill=1", content=export([row("BRS1637", SANEPID, "Org Theta", "31.12.2026", state="Бажарилган")]), headers=h).json()
    assert r["filled"] == 1 and "BRS1637" not in r["pending"]
    t3 = admin.get("/api/tasks?q=BRS1637&status=all&org=3").json()["items"]
    assert len(t3) == 1 and t3[0]["assignee"] and not t3[0]["pending"]                                          # it is the third organization's task now, not the first one's
    assert not admin.get("/api/tasks?q=BRS1637&status=all").json()["items"]                                    # and it is not in the first organization's list
    card = admin.get(f"/api/tasks/{t3[0]['id']}").json()
    assert card["org_id"] == 3
    assert t3[0]["assignee_id"] in {p["id"] for p in admin.get("/api/meta?org=3").json()["people"]}           # the person is in the pickers of that organization
    after = totals(admin)[0]
    assert after["open"] == before["open"] - 1 and after["done"] == before["done"]                            # the waiting placeholder left the first organization (it was never its task)


def test_a_task_of_the_first_organization_whose_person_belongs_to_another_moves_there(admin):
    from app import tasks as tasks_mod
    c = connect()
    uid = c.execute("INSERT INTO users(login, name, password_hash, role, excel_name, created_at, org_id) VALUES ('org.rehome', 'Org Rehome', 'x', 'user', 'Org Rehome', '', 2)").lastrowid
    own = c.execute("SELECT id FROM users WHERE org_id=1 AND role='user' LIMIT 1").fetchone()
    c.execute("INSERT INTO tasks(code, seq, kind, doc_no, point, text, status, tag, manual, created_at, updated_at, assignee_id, org_id) VALUES ('OR0777', 0, '', '', '', 'Чужой', 'todo', '', 0, '', '', ?, 1)", (uid,))
    if own:
        c.execute("INSERT INTO tasks(code, seq, kind, doc_no, point, text, status, tag, manual, created_at, updated_at, assignee_id, org_id) VALUES ('OR0778', 0, '', '', '', 'Свой', 'todo', '', 0, '', '', ?, 1)", (own["id"],))
    c.commit()
    assert tasks_mod.rehome(c) == 1
    c.commit()
    rows = {r["code"]: r["org_id"] for r in c.execute("SELECT code, org_id FROM tasks WHERE code IN ('OR0777', 'OR0778')")}
    c.close()
    assert rows["OR0777"] == 2 and rows.get("OR0778", 1) == 1                                                    # only the misplaced one moved
    c = connect(); c.execute("DELETE FROM tasks WHERE code IN ('OR0777', 'OR0778')"); c.execute("DELETE FROM users WHERE login='org.rehome'"); c.commit(); c.close()
