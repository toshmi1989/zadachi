"""A task of the Excel base that the administrator deleted in the editor: what the next load of the same file does with it."""
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from test_site_import import row, post

SAN = "Санитария-епидемиологик осойишталик ва жамоат саломатлиги қўмитаси."
AUTO = "&f_dept=1&f_exec=0&f_kind=0&f_window=0&overwrite=1&replace=0&confirm=1"


@pytest.fixture(scope="module")
def admin():
    with TestClient(app) as c:
        c.post("/login", data={"login": "admin", "password": "secret123"}, follow_redirects=False)
        yield c
        d = connect(); d.execute("DELETE FROM tasks WHERE code LIKE 'DEL000%'"); d.execute("DELETE FROM deleted_tasks WHERE code LIKE 'DEL000%'"); d.execute("DELETE FROM users WHERE name='Del Person'"); d.commit(); d.close()


def load(admin):
    r = post(admin, [row("DEL0001", SAN, "Del Person", "25.06.2026", state="Бажарилган"), row("DEL0002", SAN, "Del Person", "20.12.2026")], dry=0, extra=AUTO)
    assert r.status_code == 200, r.text
    return r.json()


def in_org3(admin, code):
    return admin.get(f"/api/tasks?q={code}&status=all&org=3").json()["items"]


def test_a_deleted_task_stays_deleted_when_the_same_base_is_loaded_again(admin):
    assert load(admin)["created"] == 2
    t = in_org3(admin, "DEL0001")[0]
    assert admin.delete(f"/api/tasks/{t['id']}").status_code == 200
    assert not in_org3(admin, "DEL0001")
    r = load(admin)                                                                                  # the same file again (the base is loaded every time as a whole)
    assert r["created"] == 0 and not in_org3(admin, "DEL0001") and len(in_org3(admin, "DEL0002")) == 1   # the deleted one does not come back; the other one is as it was
    assert r["site"]["skipped"].get("deleted") == 1                                                    # and the preview says so
    # the administrator can bring it back on purpose
    assert admin.post("/api/import/restore-deleted", json={"codes": ["DEL0001"]}).json()["restored"] == 1
    assert load(admin)["created"] == 1 and len(in_org3(admin, "DEL0001")) == 1


def test_the_deleted_list_and_the_manual_tasks(admin):
    load(admin)
    t = in_org3(admin, "DEL0002")[0]
    assert admin.delete(f"/api/tasks/{t['id']}").status_code == 200
    items = admin.get("/api/import/deleted").json()["items"]
    assert [i["code"] for i in items if i["code"].startswith("DEL")] == ["DEL0002"]
    assert admin.post("/api/import/restore-deleted", json={"codes": "all"}).json()["restored"] >= 1
    assert not [i for i in admin.get("/api/import/deleted").json()["items"] if i["code"].startswith("DEL")]
    assert admin.post("/api/import/restore-deleted", json={"codes": 5}).status_code == 400
    m = admin.post("/api/tasks", json={"text": "Вручную"}).json()                                      # a manual task is not «of the base»: deleting it leaves no mark
    assert admin.delete(f"/api/tasks/{m['id']}").status_code == 200
    assert not [i for i in admin.get("/api/import/deleted").json()["items"] if i["text"] == "Вручную"]
