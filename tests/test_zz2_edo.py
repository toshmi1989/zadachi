"""The EDO dashboard: lists of edo.ijro.uz from Excel, the matrix «employee × type of the document». It is a module of its own: the dashboard of the tasks does not change."""
import io

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app import edo
from app.db import connect
from app.main import app

HEAD_IN = ["№", "Кириш рақами ва санаси", "Юборувчи", "Ҳужжатнинг қисқача мазмуни", "Мурожаатчи исми", "Журнал", "Бажариш муддати", "Топшириқ ҳолати", "Топшириқ тури",
           "Топшириқ мазмуни", "Ижрочилар", "Асосий ижрочи ", "Асосий ижрочи жавоби", "Жавоб берилган вақт"]
HEAD_SENT = ["№", "Ҳужжат рақами", "Кириш рақами ва санаси", "Юборувчи", "Ҳужжатнинг қисқача мазмуни", "Журнал", "Бажариш муддати", "Топшириқ ҳолати", "Топшириқ тури",
             "Топшириқ мазмуни", "Ижрочилар", "Асосий ижрочи ", "Асосий ижрочи жавоби"]
OD, PR, ND = "Бажарилмаган", "Бажарилмоқда", "Муддати белгиланманган"


def inbox(*rows):
    """(number+date, status, executors, main, due)"""
    return [HEAD_IN] + [[i + 1, r[0], "Sender", "Summary " + r[0].split("\n")[0], None, "", r[4] if len(r) > 4 else "2026-12-05", r[1], "Ижро учун", "Content", r[2], r[3], "", ""] for i, r in enumerate(rows)]


def sent(*rows):
    """(doc id, number+date, status, executors, main)"""
    return [HEAD_SENT] + [[i + 1, r[0], r[1], "-", "Summary " + r[1].split("\n")[0], "", "2026-12-05", r[2], "Ижро учун", "Content", r[3], r[4], ""] for i, r in enumerate(rows)]


def book(rows) -> bytes:
    wb = openpyxl.Workbook(); ws = wb.active
    for r in rows:
        ws.append(r)
    b = io.BytesIO(); wb.save(b)
    return b.getvalue()


STAFF = [["Ўзбекистон Республикаси Соғлиқни сақлаш вазирлиги Ходимлар рўйхати", None], [None, None], ["№", "Ф.И.Ш"], ["Отдел А", None], [1, "BOBAYEV FARXOD FOZILOVICH"], [2, "XALILOV SHAHZOD BAXTIYOR O‘G‘LI"],
         ["Отдел Б", None], [1, "NASIROVA RANO RAXIMOVNA"], [2, "OCHILOV AKMAL OMONOVICH"]]


@pytest.fixture(scope="module")
def admin():
    with TestClient(app) as c:
        c.post("/login", data={"login": "admin", "password": "secret123"}, follow_redirects=False)
        yield c
        d = connect()
        d.execute("DELETE FROM edo_tasks"); d.execute("DELETE FROM edo_people"); d.execute("DELETE FROM edo_imports")
        d.execute("DELETE FROM users WHERE login IN ('edo.spec', 'edo.user', 'edo.spec2')")
        d.commit(); d.close()


def user_client(admin, login, role):
    assert admin.post("/api/users", json={"name": "Edo " + login, "login": login, "role": role}).status_code == 200
    uid = [u for u in admin.get("/api/users").json()["items"] if u["login"] == login][0]["id"]
    pw = admin.post(f"/api/users/{uid}/password", json={}).json()["password"]
    c = TestClient(app)
    assert c.post("/login", data={"login": login, "password": pw}, follow_redirects=False).status_code in (200, 303)
    return c


def load(admin, section, lst, rows, dry=0):
    r = admin.post("/api/edo/import", files={"file": ("x.xlsx", book(rows))}, data={"section": section, "list": lst, "dry": str(dry)})
    return r


def matrix(admin, section):
    return admin.get("/api/edo/dashboard", params={"section": section}).json()


def row_of(m, name_part):
    return next(r for g in m["groups"] for r in g["rows"] if name_part.lower() in r["name"].lower())


def test_the_type_of_a_document_is_the_code_after_its_number():
    assert edo.code_of("14058-05") == "05" and edo.code_of("3007--XDFU") == "XDFU" and edo.code_of("2941--xdfu") == "XDFU" and edo.code_of("01/11826") == "/"
    assert edo.code_of("8") == "" and edo.code_of("UN01552688") == "" and edo.code_of("") == ""
    assert edo.split_number("14058-05\n2026-12-03") == ("14058-05", "2026-12-03") and edo.split_number("\n2026-12-04") == ("", "2026-12-04")


def test_an_executor_is_found_by_the_surname_and_the_initials():
    full = edo.name_key("XALILOV SHAHZOD BAXTIYOR O‘G‘LI")
    assert edo.name_key("Sh.B.Xalilov") == full == ("xalilov", "s", "b")
    assert edo.name_key("A.X.Xamrakulov") == edo.name_key("XAMRAKULOV AZIZBEK XAYRULLO-O‘G‘LI")
    assert edo.name_key("M.N.Urinov") == edo.name_key("URINOV MIRSHOD NURXONOVICH")
    assert edo.name_key("Davlat tibbiy sugʻurtasi jamgʻarmasi") is None and edo.name_key("Respublika ixtisoslashtirilgan gematologiya ilmiy-amaliy tibbiyot markazi") is None


def test_the_staff_comes_from_a_file_with_the_departments_as_headings(admin):
    r = admin.post("/api/edo/people/import", files={"file": ("s.xlsx", book(STAFF))}, data={"dry": "1"}).json()
    assert r["count"] == 4 and r["groups"] == ["Отдел А", "Отдел Б"] and admin.get("/api/edo/people").json()["items"] == []     # a preview changes nothing
    assert admin.post("/api/edo/people/import", files={"file": ("s.xlsx", book(STAFF))}, data={"dry": "0"}).status_code == 200
    items = admin.get("/api/edo/people").json()["items"]
    assert [p["grp"] for p in items] == ["Отдел А", "Отдел А", "Отдел Б", "Отдел Б"] and items[0]["name"].startswith("BOBAYEV")


def test_a_file_of_another_list_is_refused(admin):
    r = load(admin, "inbox", "overdue", sent(("PQ1", "14058-05\n2026-12-04", OD, "F.F.Bobayev", "F.F.Bobayev")))
    assert r.status_code == 400 and "Юборилган" in r.json()["error"]
    r = load(admin, "sent", "overdue", inbox(("14058-05\n2026-12-03", OD, "M.M.Karimov", "M.M.Karimov")))
    assert r.status_code == 400 and "Ҳужжат рақами" in r.json()["error"]
    r = admin.post("/api/edo/import", files={"file": ("x.xlsx", book([["a", "b"], [1, 2]]))}, data={"section": "inbox", "list": "overdue"})
    assert r.status_code == 400 and "не список задач EDO" in r.json()["error"]
    assert admin.post("/api/edo/import", files={"file": ("x.xlsx", b"not excel")}, data={"section": "inbox", "list": "overdue"}).status_code == 400


def test_the_matrix_counts_the_tasks_of_each_employee_by_the_type_of_the_document(admin):
    rows = sent(("A1", "14058-05\n2026-12-04", OD, "F.F.Bobayev", "F.F.Bobayev"), ("A2", "14059-05\n2026-12-04", PR, "F.F.Bobayev", "F.F.Bobayev"), ("A3", "3007--XDFU\n2026-12-02", PR, "Sh.B.Xalilov", "Sh.B.Xalilov"),
                ("A4", "238-77\n2026-12-02", ND, "Sh.B.Xalilov", "Sh.B.Xalilov"), ("A5", "01/11745\n2026-12-07", PR, "R.R.Nasirova", "R.R.Nasirova"), ("A6", "8\n2026-12-07", PR, "M.M.Karimov", "M.M.Karimov"))
    prev = load(admin, "sent", "progress", rows, dry=1).json()
    assert prev["dry"] and prev["rows"] == 6 and prev["created"] == 6 and prev["unknown_codes"] == [["77", 1]] and admin.get("/api/edo/dashboard?section=sent").json()["totals"]["t"] == 0
    assert load(admin, "sent", "progress", rows).status_code == 200
    m = matrix(admin, "sent")
    assert m["totals"] == {"t": 6, "o": 1, "p": 4, "n": 1}
    bob = row_of(m, "bobayev")
    assert bob["cells"]["05"] == {"t": 2, "o": 1, "p": 1, "n": 0} and bob["sum"]["t"] == 2
    assert row_of(m, "xalilov")["cells"]["XDFU"]["t"] == 1 and row_of(m, "xalilov")["cells"]["~"]["t"] == 1        # 77 is a code the dictionary does not know
    assert row_of(m, "nasirova")["cells"]["/"]["t"] == 1
    assert [t["code"] for t in m["types"]] == ["XDFU", "05", "/", "~"] and m["unknown_codes"] == [["77", 1]]
    assert [g["name"] for g in m["groups"]] == ["Отдел А", "Отдел Б"] and m["rest"]["sum"]["t"] == 1 and m["rest"]["people"] == 1       # only our structure has rows; the others are one line, not lost
    assert sum(r["sum"]["t"] for g in m["groups"] for r in g["rows"]) + m["rest"]["sum"]["t"] == m["totals"]["t"]


def test_a_task_belongs_to_its_main_executor_only(admin):
    m = matrix(admin, "sent")
    assert row_of(m, "xalilov")["sum"]["t"] == 2
    load(admin, "inbox", "progress", inbox(("100-05\n2026-12-01", PR, "F.F.Bobayev\nR.R.Nasirova\nM.M.Karimov", "M.M.Karimov"), ("101-05\n2026-12-01", PR, "F.F.Bobayev\nR.R.Nasirova", ""),
                                           ("102-05\n2026-12-01", PR, "F.F.Bobayev\nR.R.Nasirova", "R.R.Nasirova")))
    m = matrix(admin, "inbox")
    assert row_of(m, "nasirova")["sum"]["t"] == 1 and row_of(m, "bobayev")["sum"]["t"] == 0           # the co-executors do not get the task: the column «Асосий ижрочи» decides
    assert m["rest"]["sum"]["t"] == 2 and m["rest"]["people"] == 1                                    # Karimov is not in our structure; the task without a main executor is in the same line
    assert [t["number"] for t in admin.get("/api/edo/tasks", params={"section": "inbox", "person": "x"}).json()["items"]] == ["100-05", "101-05"]


def test_a_load_is_the_whole_list_the_missing_rows_go_away(admin):
    first = inbox(("200-05\n2026-12-01", OD, "M.M.Karimov", "M.M.Karimov"), ("201-05\n2026-12-01", OD, "M.M.Karimov", "M.M.Karimov"))
    assert load(admin, "appeal", "overdue", first).json()["created"] == 2
    again = load(admin, "appeal", "overdue", first).json()
    assert (again["created"], again["unchanged"], again["removed"]) == (0, 2, 0)
    second = inbox(("201-05\n2026-12-01", OD, "M.M.Karimov", "M.M.Karimov", "2026-12-20"), ("202-05\n2026-12-01", OD, "M.M.Karimov", "M.M.Karimov"))
    prev = load(admin, "appeal", "overdue", second, dry=1).json()
    assert (prev["created"], prev["updated"], prev["removed"]) == (1, 1, 1)
    assert matrix(admin, "appeal")["totals"]["t"] == 2                                                         # the preview took nothing off
    assert load(admin, "appeal", "overdue", second).status_code == 200
    items = admin.get("/api/edo/tasks", params={"section": "appeal"}).json()["items"]
    assert sorted(t["number"] for t in items) == ["201-05", "202-05"] and [t["due"] for t in items if t["number"] == "201-05"] == ["2026-12-20"]
    hist = admin.get("/api/edo/state").json()["history"]
    assert hist[0]["removed"] == 1 and hist[0]["section"] == "appeal"


def test_the_same_document_in_both_lists_stays_two_tasks_and_two_identical_rows_stay_two(admin):
    a = ("300-05\n2026-12-01", OD, "M.M.Karimov", "M.M.Karimov", "2026-12-05")
    b = ("300-05\n2026-12-01", PR, "M.M.Karimov", "M.M.Karimov", "2027-01-05")
    load(admin, "inbox", "overdue", inbox(a, a))
    load(admin, "inbox", "progress", inbox(b))
    items = admin.get("/api/edo/tasks", params={"section": "inbox", "type": "05"}).json()["items"]
    assert len([t for t in items if t["number"] == "300-05"]) == 3
    load(admin, "inbox", "progress", inbox(("100-05\n2026-12-01", PR, "F.F.Bobayev\nR.R.Nasirova\nM.M.Karimov", "M.M.Karimov"), ("101-05\n2026-12-01", PR, "F.F.Bobayev\nR.R.Nasirova", "")))
    assert len([t for t in admin.get("/api/edo/tasks", params={"section": "inbox", "type": "05"}).json()["items"] if t["number"] == "300-05"]) == 2   # loading one list leaves the other


def test_the_list_behind_a_number_of_the_matrix(admin):
    m = matrix(admin, "sent")
    bob = row_of(m, "bobayev")["key"]
    r = admin.get("/api/edo/tasks", params={"section": "sent", "person": bob, "type": "05", "status": "overdue"}).json()
    assert r["total"] == 1 and r["items"][0]["number"] == "14058-05" and r["items"][0]["status"] == "overdue" and r["items"][0]["executors"] == ["F.F.Bobayev"]
    assert admin.get("/api/edo/tasks", params={"section": "sent", "type": "~"}).json()["total"] == 2          # a code the dictionary does not know (77) and a number without a code (8)
    assert admin.get("/api/edo/tasks", params={"section": "sent", "status": "weird"}).status_code == 400


def test_the_dictionary_of_the_codes_is_edited_by_the_administrator(admin):
    types = admin.get("/api/edo/types").json()["items"]
    assert {"code": "05", "name": "Vazirlik va idoralar"} in types and {"code": "/", "name": "Мурожаатлар (рақам 01/…)"} in types
    assert admin.put("/api/edo/types", json={"items": [{"code": "05", "name": "A"}, {"code": "05", "name": "B"}]}).status_code == 400
    assert admin.put("/api/edo/types", json={"items": [{"code": "bad code!", "name": "A"}]}).status_code == 400
    assert admin.put("/api/edo/types", json={"items": []}).status_code == 400
    new = types + [{"code": "-77", "name": "Ички буйруқ"}]
    assert admin.put("/api/edo/types", json={"items": new}).status_code == 200
    m = matrix(admin, "sent")
    assert "77" in [t["code"] for t in m["types"]] and m["unknown_codes"] == [] and row_of(m, "xalilov")["cells"]["77"]["t"] == 1      # the meaning is looked up when the matrix is drawn
    assert admin.put("/api/edo/types", json={"items": types}).status_code == 200


def test_only_staff_see_edo_and_only_the_administrator_loads(admin):
    spec, user = user_client(admin, "edo.spec", "specialist"), user_client(admin, "edo.user", "user")
    assert spec.get("/api/edo/dashboard?section=sent").status_code == 200 and spec.get("/api/edo/tasks?section=sent").status_code == 200 and spec.get("/api/edo/state").status_code == 200
    for c in (spec, user):
        assert c.post("/api/edo/import", files={"file": ("x.xlsx", book(inbox(("1-05\n2026-12-01", OD, "A.B.Cde", "A.B.Cde"))))}, data={"section": "inbox", "list": "overdue", "dry": "0"}).status_code == 403
        assert c.put("/api/edo/types", json={"items": [{"code": "05", "name": "x"}]}).status_code == 403
        assert c.put("/api/edo/people", json={"items": []}).status_code == 403
        assert c.delete("/api/edo/data").status_code == 403
    assert user.get("/api/edo/dashboard?section=sent").status_code == 403 and user.get("/api/edo/tasks").status_code == 403 and user.get("/api/edo/state").status_code == 403


def test_it_does_not_touch_the_tasks_dashboard(admin):
    d = connect(); before = d.execute("SELECT COUNT(*) n FROM tasks").fetchone()["n"]; d.close()
    dash = admin.get("/api/dashboard").json()["totals"]
    load(admin, "inbox", "overdue", inbox(("999-05\n2026-12-01", OD, "M.M.Karimov", "M.M.Karimov")))
    assert admin.delete("/api/edo/data").json()["removed"] > 0
    d = connect(); assert d.execute("SELECT COUNT(*) n FROM tasks").fetchone()["n"] == before; d.close()
    assert admin.get("/api/dashboard").json()["totals"] == dash and matrix(admin, "inbox")["totals"]["t"] == 0


def test_the_staff_can_be_edited_by_hand_with_the_names_as_the_site_writes_them(admin):
    assert admin.put("/api/edo/people", json={"items": [{"name": "banana", "grp": "X"}]}).status_code == 400
    assert admin.put("/api/edo/people", json={"items": [{"name": "M.M.Karimov", "grp": "Руководство"}, {"name": "BOBAYEV FARXOD FOZILOVICH", "grp": "Отдел А"}]}).json()["count"] == 2
    load(admin, "inbox", "overdue", inbox(("1-05\n2026-12-01", OD, "M.M.Karimov", "M.M.Karimov")))
    m = matrix(admin, "inbox")
    assert row_of(m, "karimov")["sum"]["t"] == 1 and m["rest"] is None
    admin.delete("/api/edo/data")


# ---------------------------------------------------------------- the lists read by the browser script (a key of the platform, no cookie)

def row(ext, number, status, main, due="2026-12-10", **more):
    return {"ext_id": ext, "number": number, "doc_date": "2026-12-01", "doc_id": "DOC" + ext, "sender": "Sender", "summary": "", "content": "Content " + ext, "due": due,
            "status": status, "main": main if isinstance(main, list) else [main], **more}


def key_headers(admin):
    return {"authorization": "Bearer " + admin.post("/api/edo/keys", json={"name": "edo script"}).json()["key"]}


def ingest(headers, section, lst, rows, total="same"):
    with TestClient(app) as anon:      # the script has no cookie: only the key
        body = {"section": section, "list": lst, "rows": rows, "total": len(rows) if total == "same" else total}
        return anon.post("/api/edo/ingest", json=body, headers=headers)


def test_the_script_loads_a_list_and_the_tasks_are_known_by_their_id_on_the_site(admin):
    assert admin.post("/api/edo/people/import", files={"file": ("s.xlsx", book(STAFF))}, data={"dry": "0"}).status_code == 200      # the staff of the file again (the test before edited it by hand)
    h = key_headers(admin)
    rows = [row("t1", "300-05", "overdue", "Sh.B.Xalilov"), row("t2", "301-05", "overdue", "Sh.B.Xalilov"), row("t3", "302--XDFU", "overdue", ["M.M.Karimov", "A.O.Ochilov"])]
    r = ingest(h, "inbox", "overdue", rows)
    assert r.status_code == 200, r.text
    assert (r.json()["created"], r.json()["removed"], r.json()["rows"]) == (3, 0, 3)
    m = matrix(admin, "inbox")
    assert row_of(m, "xalilov")["cells"]["05"]["o"] == 2
    assert row_of(m, "ochilov")["cells"]["XDFU"]["o"] == 1          # of two main executors the one of our structure gets the task
    # the same list again, one task is done (gone), one has a new term: nothing is duplicated
    again = ingest(h, "inbox", "overdue", [row("t1", "300-05", "overdue", "Sh.B.Xalilov", due="2026-12-20"), row("t3", "302--XDFU", "overdue", ["M.M.Karimov", "A.O.Ochilov"])]).json()
    assert (again["created"], again["updated"], again["unchanged"], again["removed"]) == (0, 1, 1, 1)
    items = admin.get("/api/edo/tasks", params={"section": "inbox", "status": "overdue"}).json()["items"]
    assert sorted(t["number"] for t in items) == ["300-05", "302--XDFU"] and [t for t in items if t["number"] == "300-05"][0]["due"] == "2026-12-20"
    assert [t["executors"] for t in items if t["number"] == "302--XDFU"][0] == ["M.M.Karimov", "A.O.Ochilov"]


def test_a_task_without_a_term_is_in_progress_and_a_status_follows_the_site(admin):
    h = key_headers(admin)
    assert ingest(h, "appeal", "progress", [row("a1", "01/500", "progress", "M.M.Karimov"), row("a2", "01/501", "nodue", "M.M.Karimov", due="")]).status_code == 200
    m = matrix(admin, "appeal")
    assert m["totals"] == {"t": 2, "o": 0, "p": 1, "n": 1}
    hist = admin.get("/api/edo/state").json()["history"][0]
    assert hist["filename"] == "edo.ijro.uz (автоматически)" and hist["rows"] == 2 and hist["section"] == "appeal"


def test_an_incomplete_or_an_empty_list_changes_nothing(admin):
    h = key_headers(admin)
    before = admin.get("/api/edo/tasks", params={"section": "appeal"}).json()["total"]
    r = ingest(h, "appeal", "progress", [row("a1", "01/500", "progress", "M.M.Karimov")], total=5)
    assert r.status_code == 400 and "неполный" in r.json()["error"]
    r = ingest(h, "appeal", "progress", [], total=0)
    assert r.status_code == 400 and "пустой" in r.json()["error"]
    assert admin.get("/api/edo/tasks", params={"section": "appeal"}).json()["total"] == before
    assert ingest(h, "sent", "overdue", [], total=0).status_code == 200            # an empty list over an empty list is fine


def test_the_script_needs_a_key_and_cannot_read_the_dashboard(admin):
    with TestClient(app) as anon:
        assert anon.post("/api/edo/ingest", json={"section": "inbox", "list": "overdue", "rows": []}).status_code == 401
        assert anon.post("/api/edo/ingest", json={"section": "inbox", "list": "overdue", "rows": []}, headers={"authorization": "Bearer nope"}).status_code == 401
        h = key_headers(admin)
        assert anon.get("/api/edo/state", headers=h).status_code == 401          # the key opens the loading only
    assert ingest(h, "nowhere", "overdue", []).status_code == 400 and ingest(h, "inbox", "later", []).status_code == 400
    assert TestClient(app).post("/api/edo/ingest", content=b"x", headers={**h, "content-type": "application/json"}).status_code == 400


def test_the_lists_of_the_script_and_of_excel_replace_each_other(admin):
    h = key_headers(admin)
    assert ingest(h, "inbox", "progress", [row("p1", "400-05", "progress", "Sh.B.Xalilov")]).status_code == 200
    assert [t["number"] for t in admin.get("/api/edo/tasks", params={"section": "inbox", "status": "progress"}).json()["items"]] == ["400-05"]
    r = load(admin, "inbox", "progress", inbox(("500-05\n2026-12-01", PR, "Sh.B.Xalilov", "Sh.B.Xalilov")))
    assert r.json()["removed"] >= 1
    assert [t["number"] for t in admin.get("/api/edo/tasks", params={"section": "inbox", "status": "progress"}).json()["items"]] == ["500-05"]
    r = ingest(h, "inbox", "progress", [row("p1", "400-05", "progress", "Sh.B.Xalilov")]).json()
    assert (r["created"], r["removed"]) == (1, 1)
    assert [t["number"] for t in admin.get("/api/edo/tasks", params={"section": "inbox", "status": "progress"}).json()["items"]] == ["400-05"]


def test_the_key_of_edo_opens_edo_only_and_the_key_of_the_tasks_does_not_open_edo(admin):
    edo_h = key_headers(admin)
    tasks_h = {"authorization": "Bearer " + admin.post("/api/sync/keys", json={"name": "tasks collector"}).json()["key"]}
    assert ingest(tasks_h, "inbox", "overdue", []).status_code == 401                      # the key of the tasks collector does not load EDO
    with TestClient(app) as anon:
        assert anon.get("/api/sync/job", headers=edo_h).status_code == 401                 # and the key of EDO does not touch the synchronisation of the tasks
        assert anon.get("/api/sync/job", headers=tasks_h).status_code == 200
    names = [k["name"] for k in admin.get("/api/sync/keys").json()["items"]]
    assert "tasks collector" in names and "edo script" not in names                        # the page of the tasks does not show the keys of EDO
    mine = admin.get("/api/edo/keys").json()["items"]
    assert [k["name"] for k in mine if k["name"] == "edo script"] and "tasks collector" not in [k["name"] for k in mine]
    kid = [k["id"] for k in mine if k["name"] == "edo script"][0]
    assert admin.delete(f"/api/sync/keys/{kid}").status_code == 404                        # the tasks page cannot revoke it either
    assert admin.delete(f"/api/edo/keys/{kid}").status_code == 200
    assert ingest(edo_h, "inbox", "overdue", []).status_code == 401                        # revoked


def test_the_keys_of_edo_are_for_the_administrator_and_the_script_has_its_own_address(admin):
    with user_client(admin, "edo.spec2", "specialist") as c:
        assert c.get("/api/edo/keys").status_code == 403 and c.post("/api/edo/keys", json={}).status_code == 403
    with TestClient(app) as anon:
        r = anon.get("/edo-sync.user.js", headers={"host": "zadachi.example"})
        assert r.status_code == 200 and "@name         EDO:" in r.text and "http://zadachi.example" in r.text and "{{" not in r.text
        assert "/ijro-sync.user.js" not in r.text and "zadachi-edo" in r.text
        old = anon.get("/ijro-sync.user.js", headers={"host": "zadachi.example"}).text
        assert "incoming-list-by-recipient" not in old and "/api/edo/" not in old           # the script of the tasks does not know EDO
