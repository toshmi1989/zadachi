"""The photo of a person: loaded by the administrator on the page Users, shown in the avatars of the platform and on the cards of the EDO dashboard (found there by the name)."""
import pytest
from fastapi.testclient import TestClient

from app import edo
from app.db import connect
from app.main import app

JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 200
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


@pytest.fixture(scope="module")
def admin():
    with TestClient(app) as c:
        c.post("/login", data={"login": "admin", "password": "secret123"}, follow_redirects=False)
        yield c
        d = connect()
        d.execute("DELETE FROM edo_people")
        d.execute("DELETE FROM users WHERE login IN ('ph.one', 'ph.two')")
        d.commit(); d.close()


def mkuser(admin, login, name):
    r = admin.post("/api/users", json={"name": name, "login": login, "password": "Passw0rd-" + login, "role": "user"})
    assert r.status_code == 200, r.text
    return next(u["id"] for u in admin.get("/api/users").json()["items"] if u["login"] == login)


def test_upload_show_and_delete(admin):
    uid = mkuser(admin, "ph.one", "Photoev Pavel Petrovich")
    assert admin.get(f"/api/photo/{uid}").status_code == 404
    r = admin.post(f"/api/users/{uid}/photo", files={"file": ("a.jpg", JPG, "image/jpeg")})
    assert r.status_code == 200 and r.json()["photo_v"] == 1
    g = admin.get(f"/api/photo/{uid}?v=1")
    assert g.status_code == 200 and g.content == JPG and g.headers["content-type"] == "image/jpeg" and "max-age" in g.headers["cache-control"]
    assert next(u for u in admin.get("/api/users").json()["items"] if u["id"] == uid)["photo_v"] == 1
    assert admin.get("/api/me").json()["photos"][str(uid)] == 1
    r = admin.post(f"/api/users/{uid}/photo", files={"file": ("a.png", PNG, "image/png")})
    assert r.json()["photo_v"] == 2 and admin.get(f"/api/photo/{uid}").headers["content-type"] == "image/png"      # a new photo: a new version
    assert admin.delete(f"/api/users/{uid}/photo").status_code == 200
    assert admin.get(f"/api/photo/{uid}").status_code == 404 and str(uid) not in admin.get("/api/me").json()["photos"]


def test_only_a_picture_of_a_sane_size(admin):
    uid = mkuser(admin, "ph.two", "Photoeva Pavla Pavlovna")
    assert admin.post(f"/api/users/{uid}/photo", files={"file": ("a.txt", b"hello", "text/plain")}).status_code == 400
    assert admin.post(f"/api/users/{uid}/photo", files={"file": ("a.jpg", b"<html>" + JPG, "image/jpeg")}).status_code == 400
    assert admin.post(f"/api/users/{uid}/photo", files={"file": ("big.jpg", JPG + b"0" * (600 * 1024), "image/jpeg")}).status_code == 413
    assert admin.post("/api/users/999999/photo", files={"file": ("a.jpg", JPG, "image/jpeg")}).status_code == 404
    assert admin.get(f"/api/photo/{uid}").status_code == 404


def test_the_photo_is_seen_by_others_but_loaded_by_the_administrator_only(admin):
    uid = mkuser(admin, "ph.one", "Photoev Pavel Petrovich") if False else next(u["id"] for u in admin.get("/api/users").json()["items"] if u["login"] == "ph.one")
    admin.post(f"/api/users/{uid}/photo", files={"file": ("a.jpg", JPG, "image/jpeg")})
    with TestClient(app) as other:
        assert other.get(f"/api/photo/{uid}").status_code in (401, 403, 302, 307)          # not signed in: no picture
        other.post("/login", data={"login": "ph.one", "password": "Passw0rd-ph.one"}, follow_redirects=False)
        assert other.get(f"/api/photo/{uid}").status_code == 200                              # a signed-in person sees the avatars of the others
        assert other.post(f"/api/users/{uid}/photo", files={"file": ("a.jpg", JPG, "image/jpeg")}).status_code == 403
        assert other.delete(f"/api/users/{uid}/photo").status_code == 403


def test_the_card_of_the_edo_dashboard_gets_the_photo_by_the_name(admin):
    c = connect()
    c.execute("DELETE FROM edo_people")
    c.execute("INSERT INTO edo_people(name, grp, sort) VALUES ('PHOTOEV PAVEL PETROVICH', 'A', 0), ('NOPHOTO NIKITA NIKOLAEVICH', 'A', 1), ('PHOTOEVA PAVLA PAVLOVNA', 'B', 2)")
    c.commit()
    find = edo.photo_index(c)
    uid = next(u["id"] for u in admin.get("/api/users").json()["items"] if u["login"] == "ph.one")
    v = next(u for u in admin.get("/api/users").json()["items"] if u["id"] == uid)["photo_v"]
    assert find("PHOTOEV PAVEL PETROVICH") == f"/api/photo/{uid}?v={v}"
    assert find("P.P.Photoev") == f"/api/photo/{uid}?v={v}"            # and by the short form of the site
    assert find("NOPHOTO NIKITA NIKOLAEVICH") == "" and find("PHOTOEVA PAVLA PAVLOVNA") == ""       # a person without a photo, another surname: nothing
    c.close()
    rows = [r for g in admin.get("/api/edo/dashboard?section=sent").json()["groups"] for r in g["rows"]]
    mine = next(r for r in rows if r["name"] == "PHOTOEV PAVEL PETROVICH")
    assert mine["photo"] == f"/api/photo/{uid}?v={v}" and next(r for r in rows if r["name"] == "NOPHOTO NIKITA NIKOLAEVICH")["photo"] == ""
