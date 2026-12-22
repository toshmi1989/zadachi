"""The site moves the term of a task that was added BY ITS CODE (it stays marked «по коду» after it is filled), or moves a term inside the month:
the platform follows, the same way as it does for the tasks of the base."""
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from test_site_import import PRIMARY, row
from test_zs_periods import MS, load, mine

CODES = ("TC0001", "TC0002", "TC0003", "TC0004")


@pytest.fixture(scope="module")
def admin():
    with TestClient(app) as c:
        c.post("/login", data={"login": "admin", "password": "secret123"}, follow_redirects=False)
        yield c
        d = connect()
        d.execute("DELETE FROM tasks WHERE code LIKE 'TC000%' OR site_code LIKE 'TC000%'"); d.execute("DELETE FROM users WHERE name='Code Person'")
        d.commit(); d.close()


def by_code(admin, code, due):
    assert admin.post("/api/tasks/by-codes", json={"codes": code}).json()["created"] == [code]
    load(admin, [row(code, PRIMARY, "Code Person", due)])                       # the list of the site fills it: text and term
    t = mine(admin, code)
    assert len(t) == 1 and t[0]["by_code"] and t[0]["text"], t                  # filled, and still «по коду»


def ingest(admin, code, due, h, anon):
    return anon.post("/api/sync/ingest", json={"run_id": 0, "items": [{"code": code, "found": True, "section": "president", "recipient_id": "r", "status": 0, "is_done": False,
                                                                        "repeatable": False, "due_ms": MS(*due), "answers": []}]}, headers=h).json()


def test_the_load_moves_a_term_of_a_filled_by_code_task_to_another_month(admin):
    by_code(admin, "TC0001", "25.11.2026")
    r = load(admin, [row("TC0001", PRIMARY, "Code Person", "25.12.2026")])
    t = mine(admin, "TC0001")
    assert r["term_moved"] == 1 and [(x["due"], x["status"]) for x in t] == [("2026-11-25", "done"), ("2026-12-25", "todo")]
    assert all(x["by_code"] for x in t)                                         # the task of the new month is still «по коду»


def test_the_synchronisation_moves_a_term_of_a_by_code_task_to_another_month(admin):
    by_code(admin, "TC0002", "25.11.2026")
    h = {"authorization": "Bearer " + admin.post("/api/sync/keys", json={"name": "tc"}).json()["key"]}
    anon = TestClient(app)
    assert ingest(admin, "TC0002", (2026, 11, 25), h, anon)["term_split"] == 0
    assert ingest(admin, "TC0002", (2026, 12, 25), h, anon)["term_split"] == 1
    assert [(x["due"], x["status"]) for x in mine(admin, "TC0002")] == [("2026-11-25", "done"), ("2026-12-25", "todo")]


def test_the_synchronisation_follows_a_term_moved_inside_the_month(admin):
    load(admin, [row("TC0003", PRIMARY, "Code Person", "10.11.2026")])
    h = {"authorization": "Bearer " + admin.post("/api/sync/keys", json={"name": "tc3"}).json()["key"]}
    anon = TestClient(app)
    assert ingest(admin, "TC0003", (2026, 11, 10), h, anon)["term_split"] == 0
    assert ingest(admin, "TC0003", (2026, 11, 28), h, anon)["term_split"] == 0         # the site moved the day, the month is the same
    t = mine(admin, "TC0003")
    assert [(x["due"], x["status"]) for x in t] == [("2026-11-28", "todo")]             # our term follows: it is not overdue any more
    ev = admin.get(f"/api/tasks/{t[0]['id']}").json()["events"]
    assert any(e["field"] == "term" for e in ev)                                       # the history says why
    assert ingest(admin, "TC0003", (2026, 11, 28), h, anon)["term_split"] == 0         # a repeated reading changes nothing
    assert len(mine(admin, "TC0003")) == 1


def test_a_term_that_a_person_set_is_not_touched_while_the_site_does_not_move_its_own(admin):
    load(admin, [row("TC0004", PRIMARY, "Code Person", "10.11.2026")])
    t = mine(admin, "TC0004")[0]
    d = connect(); d.execute("UPDATE tasks SET due='2026-11-20' WHERE id=?", (t["id"],)); d.commit(); d.close()      # the term was changed on the platform (the editor of the task)
    h = {"authorization": "Bearer " + admin.post("/api/sync/keys", json={"name": "tc4"}).json()["key"]}
    anon = TestClient(app)
    ingest(admin, "TC0004", (2026, 11, 10), h, anon)
    ingest(admin, "TC0004", (2026, 11, 10), h, anon)                                    # the site's term did not move: ours stays
    assert mine(admin, "TC0004")[0]["due"] == "2026-11-20"
