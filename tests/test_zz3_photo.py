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


def login_as(admin, login, role):
    r = admin.post("/api/users", json={"name": "Spec " + login, "login": login, "password": "Passw0rd-" + login, "role": role})
    assert r.status_code == 200, r.text
    c = TestClient(app)
    c.post("/login", data={"login": login, "password": "Passw0rd-" + login}, follow_redirects=False)
    return c


def test_photo_of_an_employee_who_is_not_a_user(admin):
    """An employee of the EDO list without an account on the platform: the photo is loaded on the settings of the EDO, by the name; it survives a new list; the photo of a user is the second choice."""
    c = connect(); c.execute("DELETE FROM edo_people"); c.execute("DELETE FROM edo_photos")
    c.execute("INSERT INTO edo_people(name, grp, sort) VALUES ('ZZPHOTO ZAKIR ZAKIROVICH', 'A', 0), ('ZZOTHER OLEG OLEGOVICH', 'A', 1)"); c.commit(); c.close()
    r = admin.post("/api/edo/photo", data={"name": "ZZPHOTO ZAKIR ZAKIROVICH"}, files={"file": ("a.jpg", JPG, "image/jpeg")})
    assert r.status_code == 200 and r.json()["photo"].startswith("/api/edo/photo/") and r.json()["photo"].endswith("?v=1")
    url = r.json()["photo"]
    g = admin.get(url.split("?")[0])
    assert g.status_code == 200 and g.content == JPG and "max-age" in g.headers["cache-control"]
    people = {p["name"]: p for p in admin.get("/api/edo/people").json()["items"]}
    assert people["ZZPHOTO ZAKIR ZAKIROVICH"]["photo"] == url and people["ZZPHOTO ZAKIR ZAKIROVICH"]["own"] and people["ZZOTHER OLEG OLEGOVICH"]["photo"] == ""
    admin.put("/api/edo/people", json={"items": [{"name": "ZZPHOTO ZAKIR ZAKIROVICH", "grp": "B"}, {"name": "ZZOTHER OLEG OLEGOVICH", "grp": "B"}]})        # a new list: the ids of the people change, the photo stays
    rows = {r["name"]: r for g in admin.get("/api/edo/dashboard?section=sent").json()["groups"] for r in g["rows"]}
    assert rows["ZZPHOTO ZAKIR ZAKIROVICH"]["photo"] == url and rows["ZZOTHER OLEG OLEGOVICH"]["photo"] == ""
    r2 = admin.post("/api/edo/photo", data={"name": "Z.Z.Zzphoto"}, files={"file": ("a.png", PNG, "image/png")})      # the short form of the name is the same person
    assert r2.json()["photo"].endswith("?v=2") and admin.get(r2.json()["photo"].split("?")[0]).headers["content-type"] == "image/png"
    # the photo of a user with the same name is the second choice
    uid = mkuser(admin, "ph.two", "Zzphoto Zakir Zakirovich") if not any(u["login"] == "ph.two" for u in admin.get("/api/users").json()["items"]) else next(u["id"] for u in admin.get("/api/users").json()["items"] if u["login"] == "ph.two")
    admin.patch(f"/api/users/{uid}", json={"name": "Zzphoto Zakir Zakirovich"})
    admin.post(f"/api/users/{uid}/photo", files={"file": ("a.jpg", JPG, "image/jpeg")})
    d = admin.delete("/api/edo/photo", params={"name": "ZZPHOTO ZAKIR ZAKIROVICH"})
    assert d.status_code == 200 and d.json()["photo"].startswith(f"/api/photo/{uid}?v=")          # the own photo is gone, the photo of the user shows
    assert not admin.get("/api/edo/people").json()["items"][0]["own"]
    admin.delete(f"/api/users/{uid}/photo")
    assert admin.get("/api/edo/people").json()["items"][0]["photo"] == ""


def test_edo_photo_rules(admin):
    admin.put("/api/edo/people", json={"items": [{"name": "ZZPHOTO ZAKIR ZAKIROVICH", "grp": "B"}]})
    assert admin.post("/api/edo/photo", data={"name": "x"}, files={"file": ("a.jpg", JPG, "image/jpeg")}).status_code == 400            # not a name
    assert admin.post("/api/edo/photo", data={"name": "ZZPHOTO ZAKIR ZAKIROVICH"}, files={"file": ("a.txt", b"hello", "text/plain")}).status_code == 400
    assert admin.post("/api/edo/photo", data={"name": "ZZPHOTO ZAKIR ZAKIROVICH"}, files={"file": ("a.jpg", JPG + b"0" * (600 * 1024), "image/jpeg")}).status_code == 413
    ok_ = admin.post("/api/edo/photo", data={"name": "ZZPHOTO ZAKIR ZAKIROVICH"}, files={"file": ("a.jpg", JPG, "image/jpeg")}).json()["photo"]
    spec, user = login_as(admin, "ph.spec", "specialist"), login_as(admin, "ph.usr", "user")
    assert spec.get(ok_.split("?")[0]).status_code == 200                                                                               # the specialist sees the dashboard, so the photos too
    assert spec.post("/api/edo/photo", data={"name": "ZZPHOTO ZAKIR ZAKIROVICH"}, files={"file": ("a.jpg", JPG, "image/jpeg")}).status_code == 403
    assert spec.delete("/api/edo/photo", params={"name": "ZZPHOTO ZAKIR ZAKIROVICH"}).status_code == 403
    assert user.get(ok_.split("?")[0]).status_code == 403
    d = connect(); d.execute("DELETE FROM users WHERE login IN ('ph.spec', 'ph.usr')"); d.execute("DELETE FROM edo_photos"); d.commit(); d.close()


def test_the_photo_is_found_through_the_differences_of_the_spelling(admin):
    """The users of the platform come from another system: «Khalilov Shahzod Bakhtiyor», «Халилов Шаҳзод Бахтиёр ўғли» are the same person as «XALILOV SHAHZOD BAXTIYOR O‘G‘LI»."""
    c = connect(); c.execute("DELETE FROM edo_people"); c.execute("DELETE FROM edo_photos")
    c.execute("INSERT INTO edo_people(name, grp, sort) VALUES ('XALILOV SHAHZOD BAXTIYOR O‘G‘LI', 'A', 0), ('NASIROVA RANO RAXIMOVNA', 'A', 1), ('QOSIMOV AKMAL ORIF O‘G‘LI', 'A', 2), ('SOLO SERGEY SERGEEVICH', 'A', 3), ('TOLIPOV TOHIR TOLIPOVICH', 'A', 4)")
    c.commit(); c.close()
    ids = {}
    for login, name in (("ph.k1", "Халилов Шаҳзод Бахтиёр ўғли"), ("ph.k2", "Nasirova Rano Rahimovna"), ("ph.k3", "Kosimov Akmal Orif ugli"), ("ph.k4", "Tolipov Anvar Tolipovich")):
        ids[login] = mkuser(admin, login, name)
    for login in ("ph.k1", "ph.k2", "ph.k3"):
        admin.post(f"/api/users/{ids[login]}/photo", files={"file": ("a.jpg", JPG, "image/jpeg")})
    people = {p["name"]: p for p in admin.get("/api/edo/people").json()["items"]}
    assert people["XALILOV SHAHZOD BAXTIYOR O‘G‘LI"]["photo"].startswith(f"/api/photo/{ids['ph.k1']}")          # Cyrillic
    assert people["NASIROVA RANO RAXIMOVNA"]["photo"].startswith(f"/api/photo/{ids['ph.k2']}")                  # h / x
    assert people["QOSIMOV AKMAL ORIF O‘G‘LI"]["photo"].startswith(f"/api/photo/{ids['ph.k3']}")                # q / k
    assert people["SOLO SERGEY SERGEEVICH"]["why"] == {"kind": "nouser"} and people["SOLO SERGEY SERGEEVICH"]["photo"] == ""
    w = people["TOLIPOV TOHIR TOLIPOVICH"]["why"]
    assert w["kind"] == "other" and w["user"] == "Tolipov Anvar Tolipovich"                                      # the surname is there, the name is another person
    admin.post(f"/api/users/{ids['ph.k4']}/photo", files={"file": ("a.jpg", JPG, "image/jpeg")})
    assert next(p for p in admin.get("/api/edo/people").json()["items"] if p["name"].startswith("TOLIPOV"))["photo"] == ""      # another first name: not the same person, no photo
    admin.delete(f"/api/users/{ids['ph.k4']}/photo")
    w = next(p for p in admin.get("/api/edo/people").json()["items"] if p["name"].startswith("NASIROVA"))
    assert w["why"] is None
    d = connect(); d.execute("DELETE FROM users WHERE login LIKE 'ph.k%'"); d.commit(); d.close()
