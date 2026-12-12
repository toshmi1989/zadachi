"""Numbers for the dashboard: three tables of departments (units).

  1. departments x months: how many tasks are done / not done in each month (the month of the term), and the percent done;
  2. departments x kinds of documents (Фармон, Қарор, Баён, ВМ, ПА): done / not done and the percent;
  3. departments x stages of the approval (Justice -> Cabinet -> Chamber of Accounts): where the open tasks are.

A task belongs to the department of its responsible person (a task nobody is responsible for, or a person without a department: «Без отдела»).
A management's numbers include its divisions. Tasks «К сведению» are counted apart: they are neither done nor open, so they are not in the percent.
Every number is a button on the page that opens the list of exactly those tasks, so the filters of the list must be able to say the same thing."""
from . import ijro
from .db import OPEN, today
from .tasks import eff_value

KIND_ORDER = ["Фармон", "Қарор", "Баён", "ВМ", "ПА"]      # the columns of the table of kinds, in this order (others seen in the data follow)
STAGE_COLS = [(k, label, hint) for k, label, hint in ijro.FUNNEL] + [
    ("other", "Другое", "Этап не распознан или задача не найдена на сайте"),
    ("unchecked", "Не проверялись", "Историю этапов ещё не читали (синхронизация читает только задачи, выбранные в настройках)")]


def _two() -> dict:
    """done, not done, and how many of the not done are past their term («over»: the term is before today by the chosen basis)."""
    return {"done": 0, "open": 0, "over": 0}


def _acc() -> dict:
    return {"months": {}, "nodate": _two(), "kinds": {}, "stages": {}, "sum": {"done": 0, "open": 0, "info": 0, "over": 0}}


def _add(a: dict, b: dict) -> dict:
    """a += b (a management takes its divisions' numbers)."""
    for ym, v in b["months"].items():
        t = a["months"].setdefault(ym, _two())
        t["done"] += v["done"]; t["open"] += v["open"]; t["over"] += v["over"]
    for k, v in b["kinds"].items():
        t = a["kinds"].setdefault(k, _two())
        t["done"] += v["done"]; t["open"] += v["open"]; t["over"] += v["over"]
    for k, n in b["stages"].items():
        a["stages"][k] = a["stages"].get(k, 0) + n
    for k in ("done", "open", "over"):
        a["nodate"][k] += b["nodate"][k]
    for k in ("done", "open", "info", "over"):
        a["sum"][k] += b["sum"][k]
    return a


def _copy(a: dict) -> dict:
    return _add(_acc(), a)


def _tally(a: dict, r, eff_by: str, period: str, today_s: str, stage: dict, st: dict) -> None:
    """One task into the numbers of one row (a department or an organization). st: {"months": set, "every": set, "kinds": list, "no_term": int} of the table it belongs to."""
    status = r["status"]
    eff = eff_value(r, eff_by)
    if eff:
        st["every"].add(eff[:7])
    if period and not (eff and eff.startswith(period)):
        if not eff and status != "info":
            st["no_term"] += 1                             # a task without a term (e.g. just added by its code, waiting for the site's data) is in no period: the page says so
        return                                             # not in the chosen year / month (a task without a term is in no period)
    if status == "info":
        a["sum"]["info"] += 1
        return
    key = "open" if status in OPEN else "done"
    late = key == "open" and bool(eff) and eff < today_s              # not done and past its term (a task without a term is never past it)
    a["sum"][key] += 1
    a["sum"]["over"] += late
    if eff:
        st["months"].add(eff[:7])
        m = a["months"].setdefault(eff[:7], _two())
        m[key] += 1; m["over"] += late
    else:
        a["nodate"][key] += 1
    kind = r["kind"] or "—"
    if kind not in KIND_ORDER and kind not in st["kinds"]:
        st["kinds"].append(kind)
    k2 = a["kinds"].setdefault(kind, _two())
    k2[key] += 1; k2["over"] += late
    if key == "open":
        sk = stage.get(r["id"], "unchecked")
        a["stages"][sk] = a["stages"].get(sk, 0) + 1


def dashboard(c, by: str = "close", period: str = "", scope: str = "main", with_orgs: bool = False) -> dict:
    """period: "" (every task, also those without a term), "YYYY" (the terms of that year) or "YYYY-MM" (that month). `periods` always lists every month that has tasks,
    whatever the period is, so that the page can offer the years and the months.
    The table of departments is of the FIRST organization only (its tasks, its structure). with_orgs (administrator, specialist): the other organizations come apart in
    `orgs`: one row each (their own months and kinds), counted from their own tasks; nothing of them enters the numbers of the table of departments."""
    by = by if by in ("due", "strict", "ucl") else "close"          # "ucl": an ordinary user's dashboard grouped like the administrator's (see tasks.norm_by)
    eff_by = "close" if by == "ucl" else by
    period = period if period and len(period) in (4, 7) else ""
    units = c.execute("SELECT id, num, name, parent_id FROM units WHERE active=1 ORDER BY sort, id").fetchall()
    ids = {u["id"] for u in units}
    today_s = today().isoformat()
    stage = ijro.stage_map(c)                                       # {task id: stage key} for the open tasks
    own: dict[int, dict] = {u["id"]: _acc() for u in units}
    own[0] = _acc()                                                  # «Без отдела»
    st = {"months": set(), "every": set(), "kinds": [], "no_term": 0}
    for r in c.execute("""SELECT t.id, t.status, t.due, t.close_date, t.kind, u.unit_id FROM tasks t LEFT JOIN users u ON u.id = t.assignee_id
                          WHERE t.status != 'gone' AND t.scope=? AND t.org_id=1""", (scope,)).fetchall():
        _tally(own[r["unit_id"] if r["unit_id"] in ids else 0], r, eff_by, period, today_s, stage, st)
    months, every_month, kinds_seen, no_term = st["months"], st["every"], st["kinds"], st["no_term"]
    o1 = c.execute("SELECT id, num, name, head FROM orgs WHERE id=1").fetchone()                  # the first organization: its name is the title of the total row of the table of departments
    org_one = dict(o1) if o1 else {"id": 1, "num": 1, "name": "Весь департамент", "head": ""}
    orgs_out = None
    if with_orgs:
        orgs = c.execute("SELECT id, num, name, head FROM orgs WHERE active=1 AND id != 1 ORDER BY sort, id").fetchall()
        acc = {o["id"]: _acc() for o in orgs}
        ost = {"months": set(), "every": set(), "kinds": [], "no_term": 0}
        for r in c.execute("SELECT t.id, t.status, t.due, t.close_date, t.kind, t.org_id FROM tasks t WHERE t.status != 'gone' AND t.scope=? AND t.org_id != 1", (scope,)).fetchall():
            if r["org_id"] in acc:
                _tally(acc[r["org_id"]], r, eff_by, period, today_s, stage, ost)
        every_month = every_month | ost["every"]                    # the year and month selectors offer the months of every organization
        orgs_out = {"months": sorted(ost["months"]), "kinds": KIND_ORDER + ost["kinds"], "no_term": ost["no_term"],
                    "rows": [{"id": o["id"], "num": o["num"], "name": o["name"], "head": o["head"], **acc[o["id"]]} for o in orgs]}
    by_parent: dict[int, list[int]] = {}
    for u in units:
        if u["parent_id"] in ids:
            by_parent.setdefault(u["parent_id"], []).append(u["id"])
    rows, total = [], _acc()
    for u in units:
        agg = _copy(own[u["id"]])
        for child in by_parent.get(u["id"], []):                      # a management includes its divisions
            _add(agg, own[child])
        rows.append({"id": u["id"], "num": u["num"], "name": u["name"], "parent_id": u["parent_id"] if u["parent_id"] in ids else None,
                     "level": 1 if u["parent_id"] in ids else 0, **agg})
        if u["parent_id"] not in ids:
            _add(total, agg)
    none = _copy(own[0])
    _add(total, none)
    has_none = any(none["sum"].values())
    t = total["sum"]
    all_totals = None
    if orgs_out and orgs_out["rows"]:                                # the card «all organizations» above the card of the first one: the sum of the first and of the others (for the administrator and the specialist)
        a = dict(t)
        for o in orgs_out["rows"]:
            for k in ("done", "open", "over", "info"):
                a[k] += o["sum"][k]
        all_totals = {"done": a["done"], "open": a["open"], "over": a["over"], "info": a["info"], "total": a["done"] + a["open"] + a["info"]}
    return {"today": today().isoformat(), "by": by, "period": period, "scope": scope, "no_term": no_term, "periods": sorted(every_month), "months": sorted(months), "kinds": KIND_ORDER + kinds_seen,
            "stages": [{"key": k, "label": label, "hint": hint} for k, label, hint in STAGE_COLS],
            "totals": {"done": t["done"], "open": t["open"], "over": t["over"], "info": t["info"], "total": t["done"] + t["open"] + t["info"]},
            "rows": rows, "none": {"id": 0, "num": "", "name": "Без отдела", "parent_id": None, "level": 0, **none} if has_none else None,
            "total": total, "orgs": orgs_out, "org": org_one, "all_totals": all_totals}
