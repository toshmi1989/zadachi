"""Import of the raw export from edo.ijro.uz ("ТОПШИРИҚЛАР КЕСИМИДА": one row per task, executor and department).

What it does with it:
  * keeps only the rows of OUR departments (column «Бўлим номи» matched with the units of the structure; the names come in Latin and Cyrillic,
    so both sides are compared in one transliterated form). A row of an employee we already know is ours as well;
  * a task of the file may have several rows (several departments, periods): one row is chosen per code;
  * the status comes from the file (the site's «Топшириқ ҳолати»);
  * the dates of closing are not in the file: they are proposed afterwards (closing.py).
The result has the same shape as the old import (importer.apply stores it)."""
import difflib
import io
import re
from datetime import date

import openpyxl

from . import auth
from .importer import ImportError_, parse_date, parse_doc, parse_text

# Only the tasks whose main executor («Масъул ижрочи») is this ministry are taken: the export of the site also carries rows of other executors.
# Compared in the one transliterated form, so Latin / Cyrillic spelling and the apostrophes of the site do not matter.
EXECUTOR = "Соғлиқни сақлаш вазирлиги"

AUTO_MATCH = 0.90          # a department name this similar to a unit of ours is taken without asking
SUGGEST_MIN = 0.75
ORG_MATCH = 0.85           # a department name this similar to the name of another organization is that organization (without asking)

_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ", ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "x", "ts",
                                                             "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))

# columns of the export by the beginning of the header (casefolded)
COLS = {"num": "№", "kind": "ҳужжат тури", "doc": "ҳужжат рақами ва санаси", "text": "топшириқ мазмуни", "due": "топшириқ муддати", "exec": "масъул ижрочи",
        "who": "масъул ҳодим", "dept": "бўлим номи", "code": "топшириқ коди", "state": "топшириқ ҳолати", "role": "топшириқ тури", "ext_n": "муддат узайтириш сони", "ext_d": "муддат узайтириш санаси"}


def skeleton(s) -> str:
    """One comparable form for a name written in Latin or Cyrillic (ў → o, қ → q, ц → ts ...), without punctuation and repeated words."""
    s = "".join(_CYR.get(ch, ch) for ch in str(s or "").lower())
    s = re.sub(r"[ʻʼ’‘`']", "", s)
    out: list[str] = []
    for w in re.sub(r"[^a-z0-9]+", " ", s).split():
        if not out or out[-1] != w:
            out.append(w)
    return " ".join(out)


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, skeleton(a), skeleton(b)).ratio()


def executor_ok(raw) -> bool:
    """True when the «Масъул ижрочи» cell is exactly our ministry (whole value, not a part of a longer name)."""
    return skeleton(raw) == skeleton(EXECUTOR)


def kind_of(raw: str) -> str:
    """The type of the document in our terms (Қарор, Фармон, Баён, ВМ, ПА)."""
    k = str(raw or "").strip()
    low = k.lower()
    if any(w in low for w in ("резолюци", "ёрдамчиси", "administratsiyasi", "администрацияси раҳбари", "администрацияси ҳужжат")):
        return "ПА"
    if any(w in low for w in ("вазирлар", "бош вазир", "сенат", "хавфсизлик кенгаши", "vazirlar")):
        return "ВМ"
    return k


# The list of the Cabinet of Ministers has many kinds of documents; only «Вазирлар маҳкамаси қарори (Янги)» is kept (the others are not tracked by the department).
# The values are what column B «Ҳужжат тури» holds for them; a kind that is not named here is taken as it is.
VM_NOT_KEPT = {" ".join(n.casefold().split()) for n in (
    "Бош вазир йўл хариталари", "Бош вазир рахбарлигидаги баёнлар", "Бош вазир раҳбарлигидаги баёнлар", "Бош вазир топшириқлари", "Вазирлар Маҳкамаси қарорлари",
    "Вазирлар Маҳкамаси Раёсат мажлиси баёнлари", "Вазирлар Маҳкамаси фармойишлари", "Қонунчилик палатаси қўмиталари топшириқлари", "Қонунчилик палатаси топшириқлари",
    "Сенат топшириқлари", "Ўзбекистон Республикаси Президенти Администрацияси раҳбари топшириқлари",
    "Ўзбекистон Республикаси Президенти Администрацияси раҳбари ўринбосарлари топшириқлари", "Ўзбекистон Республикаси Президенти Администрацияси ҳужжатлари",
    "Ўзбекистон Республикаси Президенти маслаҳатчилари топшириқлари", "Ўзбекистон Республикаси Президенти ҳузуридаги Хавфсизлик кенгаши топшириқлари")}


SCOPES = ("main", "co", "vm")
SCOPE_NAMES = {"main": "Асосий ижрочи", "co": "Ҳамижрочи", "vm": "ВМ топшириқлари"}


def scope_of(r: dict) -> str:
    """The group of a row of the site's list: a co-executor's task (role «Ҳамижрочи») is «co»; a document of the Cabinet's list of the kinds that are not «Қарор (Янги)» is
    «vm»; every other is the ministry's own task as the main executor, «main»."""
    if str(r.get("role") or "").strip().casefold().startswith("ҳамижрочи"):
        return "co"
    if not_kept_kind(r.get("kind")):
        return "vm"
    return "main"


def not_kept_kind(raw) -> bool:
    return " ".join(str(raw or "").casefold().split()) in VM_NOT_KEPT


STATE = {"бажарилган": "done", "муддатидан кеч бажарилган": "done", "бажарилмасдан ёпилган": "info", "бажарилмоқда": "todo", "бажарилмаган": "todo"}


def is_site_export(data: bytes) -> bool:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        for ws in wb.worksheets:
            for row in ws.iter_rows(min_row=1, max_row=8, values_only=True):
                cells = [str(c).strip().casefold() for c in row if c is not None]
                if any(c.startswith(COLS["dept"]) for c in cells) and any(c.startswith(COLS["code"]) for c in cells):
                    return True
    except Exception:
        return False
    return False


def last_date(v) -> str | None:
    """The latest date written in a cell (a date, or text with one or several dates: 25.11.2026, 2026-11-25 ...), ISO, or None."""
    from datetime import date as _d, datetime as _dt
    if v in (None, "", "-"):
        return None
    if isinstance(v, _dt):
        return v.date().isoformat()
    if isinstance(v, _d):
        return v.isoformat()
    found = []
    for m in re.finditer(r"(\d{4})-(\d{2})-(\d{2})|(\d{1,2})[./-](\d{1,2})[./-](\d{4})", str(v)):
        try:
            found.append(_d(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m.group(1) else _d(int(m.group(6)), int(m.group(5)), int(m.group(4))))
        except ValueError:
            pass
    return max(found).isoformat() if found else None


def _read_rows(data: bytes) -> list[dict]:
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    for ws in wb.worksheets:
        header = cols = None
        rows_iter = ws.iter_rows(values_only=True)
        out = []
        for i, row in enumerate(rows_iter, 1):
            if header is None:
                names = [str(c).strip().casefold() if c is not None else "" for c in row]
                m = {k: next((j for j, n in enumerate(names) if n.startswith(v)), None) for k, v in COLS.items()}
                if m["code"] is not None and m["dept"] is not None and m["due"] is not None:
                    header, cols = i, m
                continue
            get = lambda k: (row[cols[k]] if cols.get(k) is not None and cols[k] < len(row) else None)
            code = str(get("code") or "").strip()
            if not code:
                continue
            out.append({"code": code, "kind": get("kind"), "doc": get("doc"), "text": get("text"), "due": get("due"), "who": re.sub(r"\s+", " ", str(get("who") or "")).strip(),
                        "dept": re.sub(r"\s+", " ", str(get("dept") or "")).strip(), "state": str(get("state") or "").strip(), "role": str(get("role") or "").strip(),
                        "exec": str(get("exec") or "").strip(), "ext": str(get("ext_n") or "").strip(), "ext_d": get("ext_d"), "n": i})
        if header:
            if cols.get("exec") is None:       # without the column the filter would drop everything: say so instead
                raise ImportError_("В выгрузке нет колонки «Масъул ижрочи»: по ней отбираются задачи Соғлиқни сақлаш вазирлиги")
            return out
    raise ImportError_("Не нашёл таблицу выгрузки с сайта (нужны колонки «Бўлим номи», «Топшириқ коди», «Топшириқ муддати»)")


def load_aliases(c) -> dict:
    """{skeleton of a department name: unit_id, or None for 'not ours'} as the administrator has confirmed it."""
    return {r["alias_key"]: r["unit_id"] for r in c.execute("SELECT alias_key, unit_id FROM unit_aliases")}


def load_org_aliases(c) -> dict:
    """{skeleton of a department name: id of the organization it stands for}: how the site writes the other organizations in its lists."""
    return {r["alias_key"]: r["org_id"] for r in c.execute("SELECT alias_key, org_id FROM org_aliases")}


def suggest_unit(c, name: str, units=None) -> tuple[int | None, float]:
    units = units or c.execute("SELECT id, name FROM units WHERE active=1").fetchall()
    best = max(((similarity(name, u["name"]), u["id"]) for u in units), default=(0.0, None))
    return (best[1], best[0])


def read(c, data: bytes, due_from: str | None, due_to: str | None, ours_out: set | None = None, by_dept: bool = True, by_exec: bool = True, by_kind: bool = True, scope: str | None = None, org: int | None = 1) -> tuple[list[dict], list[str], dict]:
    """(rows in the shape of importer.apply, warnings, report). due_from/due_to: only the terms of this window are taken (ISO dates, both ends included)."""
    return read_rows(c, _read_rows(data), due_from, due_to, ours_out, by_dept, by_exec, by_kind, scope, org)


def read_rows(c, raw_all: list[dict], due_from: str | None, due_to: str | None, ours_out: set | None = None, by_dept: bool = True, by_exec: bool = True,
              by_kind: bool = True, scope: str | None = None, org: int | None = 1, nodate_ok: bool = False) -> tuple[list[dict], list[str], dict]:
    """The same for rows that are already read: the rows of SEVERAL files (one list per section) are one base, so they are judged together.
    Which rows are taken is chosen by three independent filters (each can be switched off when the person has already selected the rows):
      by_dept - only the departments that are in the structure (or were matched to it by the person); a row of an employee we already know is taken as well;
      by_exec - only the rows whose main executor is the ministry («Масъул ижрочи»);
      by_kind - no co-executors, and of the cabinet's list only the kept kind (used only when no scope is given);
      scope   - the group the files are loaded for: "main" (the ministry as the main executor), "co" (co-executor's tasks) or "vm" (the Cabinet's kinds other than «Қарор (Янги)»):
                only the rows of that group are taken, the others are counted (skipped) and left for a load of their own; the groups never mix.
    org     - the organization the files are loaded for. Only the first one (id 1) has the structure of units: for every other organization the rows are taken whole (no
              department filter) and nobody is put into a unit of ours, so the organizations never mix. org=None: the organization of every row is found from its department
              (the column «Бўлим номи» names the organization): a department of our structure is the first organization, a name that the site uses for another one (or is very
              like its name) is that one, anything else is not ours.
    The departments are matched to the structure in any case (it puts people into their departments); a department that is not in the structure leaves its tasks
    in «Без отдела» when by_dept is off. due_from/due_to: only the terms of this window are taken (None = no window)."""
    raw = [r for r in raw_all if scope == "co" or not by_exec or executor_ok(r["exec"])]      # a co-executor's row has another body as the main executor: it is the role that makes it ours       # the main executor is another body: not ours, whatever the department says (and its department is not asked about)
    auto = org is None
    org1 = auto or org == 1                                  # the structure of units is the first organization's
    aliases = load_aliases(c) if org1 else {}
    units = c.execute("SELECT id, name FROM units WHERE active=1").fetchall() if org1 else []
    org_alias = load_org_aliases(c) if auto else {}
    orgs_other = c.execute("SELECT id, num, name FROM orgs WHERE active=1 AND id != 1 ORDER BY sort, id").fetchall() if auto else []
    by_dept = by_dept and org1
    unit_name = {u["id"]: u["name"] for u in units}
    known = {}   # employees of ours (name -> unit of the user): their rows are ours even when the department name is not matched
    who_is = {}  # the same names -> the user
    for u in c.execute("SELECT id, name, excel_name, unit_id FROM users WHERE active=1"):
        for nm in (u["name"], u["excel_name"]):
            if nm:
                who_is[auth.norm_name(nm)] = u
                if u["unit_id"] is not None and org1:
                    known[auth.norm_name(nm)] = u["unit_id"]
    depts: dict[str, dict] = {}
    chosen: dict[str, dict] = {}
    skipped = {"window": 0, "not_ours": 0, "coexec": 0, "executor": len(raw_all) - len(raw)}
    warnings: list[str] = []
    all_codes = {r["code"] for r in raw_all}
    for r in raw:
        key = skeleton(r["dept"])
        d = depts.setdefault(key, {"name": r["dept"], "rows": 0, "tasks": set(), "people": {}, "unit_id": None, "how": "", "suggest": None, "score": 0.0})
        d["rows"] += 1
        d["tasks"].add(r["code"])
        d["people"][r["who"]] = d["people"].get(r["who"], 0) + 1
    for key, d in depts.items():                         # which department is ours, and which organization it is
        d["org"] = org if not auto else 1
        if auto and key in org_alias:                     # the site's name of another organization (confirmed by the person or known from the start)
            d["org"], d["how"] = org_alias[key], "org"
            continue
        if key in aliases:
            d["unit_id"], d["how"] = aliases[key], "confirmed"
        else:
            uid, score = suggest_unit(c, d["name"], units)
            d["score"] = round(score, 2)
            if uid and score >= AUTO_MATCH:
                d["unit_id"], d["how"] = uid, "auto"
            elif uid and score >= SUGGEST_MIN:
                d["suggest"] = uid
        if auto and d["unit_id"] is None and key not in aliases and orgs_other:      # not a unit of ours, and the person did not say «not ours»: the name of another organization?
            sc_o, id_o = max(((similarity(d["name"], o["name"]), o["id"]) for o in orgs_other), key=lambda x: x[0])
            if sc_o >= ORG_MATCH:
                d["org"], d["how"], d["score"] = id_o, "org-auto", round(sc_o, 2)
                continue
        if d["unit_id"] is None:                          # a department unknown to us, but with employees of ours in it: suggested from them
            votes: dict[int, int] = {}
            for who, n in d["people"].items():
                uid = known.get(auth.norm_name(who))
                if uid:
                    votes[uid] = votes.get(uid, 0) + n
            if votes:
                d["suggest"] = max(votes, key=votes.get)
                d["how"] = "people"
    lo = parse_date(due_from)[0] if due_from else None
    hi = parse_date(due_to)[0] if due_to else None
    owner = {(r["site_code"] or r["code"]): r["assignee_raw"] for r in c.execute("SELECT code, site_code, assignee_raw FROM tasks WHERE assignee_raw != ''")}
    cand: dict[str, list[dict]] = {}
    for r in raw:
        sc = scope_of(r)
        if scope is not None:
            if sc != scope:                                                      # a row of another group: left for the load of that group
                k = {"co": "coexec", "vm": "doc_type", "main": "main_rows"}[sc]
                skipped[k] = skipped.get(k, 0) + 1
                continue
        else:                                                                    # no group given: the old filters
            if by_kind and sc == "vm":
                skipped["doc_type"] = skipped.get("doc_type", 0) + 1
                continue
            if by_kind and sc == "co":
                skipped["coexec"] += 1
                continue
        d = depts[skeleton(r["dept"])]
        r_org = d["org"]
        uid = (d["unit_id"] or (known.get(auth.norm_name(r["who"])) if r["who"] else None)) if r_org == 1 else None
        if r_org == 1 and uid is None and by_dept:
            skipped["not_ours"] += 1
            continue
        if ours_out is not None and r_org == 1:
            ours_out.add(r["code"])                                  # ours by department, role and kind, whatever the term is (the first organization: the lists of the script are its own)
        due, prob = parse_date(r["due"])
        if prob or not due:
            if not (nodate_ok and not prob):                                   # a task that was asked for by its code may have no term on the site: it is filled without one
                warnings.append(f"{r['code']}: срок — {prob or 'пусто'}; строка пропущена")
                continue
        if (lo and due < lo) or (hi and due > hi):
            skipped["window"] += 1
            continue
        cand.setdefault((r["code"], due), []).append(dict(r, _due=due, _unit=uid, _org=r_org))      # a periodic task has a row for EVERY period (its own term): each is kept
    dues_of: dict[str, set] = {}
    for (code, due) in cand:
        dues_of.setdefault(code, set()).add(due)
    rows = []
    for (code, _due0), lst in cand.items():
        mine = auth.norm_name(owner.get(code, ""))
        lst.sort(key=lambda x: (auth.norm_name(x["who"]) != mine, x["role"] != "Асосий", x["_due"]))   # the person who already has the task, then the main executor, then the earliest term
        r = lst[0]
        if len({x["who"] for x in lst}) > 1:
            warnings.append(f"{code}: несколько ответственных в наших отделах ({', '.join(sorted({x['who'] for x in lst}))}); взят {r['who']}")
        doc_no, doc_date = parse_doc(r["doc"])
        point, text = parse_text(r["text"])
        text = re.sub(r"\s*\n\s*Механизм:\s*-\s*$", "", text).rstrip()                # the site adds an empty "Механизм: -" and blank lines

        st = STATE.get(r["state"].strip().casefold(), "todo")
        rows.append({"code": code, "seq": 0, "scope": scope_of(r), "kind": (" ".join(str(r["kind"] or "").split()) if scope_of(r) == "vm" else kind_of(r["kind"])), "doc_no": doc_no, "doc_date": doc_date, "point": point, "text": text, "due": r["_due"], "close_date": None,
                     "who": r["who"], "status": st, "tag": "", "unit_id": r["_unit"], "org": r["_org"], "department": r["dept"], "ext": r["ext"], "occ": len(dues_of[code]),
                     "ext_date": last_date(r.get("ext_d")), "ext_n": int(r["ext"]) if str(r["ext"]).strip().isdigit() else None})
    votes: dict[tuple, int] = {}            # which unit the export puts a person in, and where he is now
    for r in rows:
        u = who_is.get(auth.norm_name(r["who"])) if r["who"] else None
        if u is not None and r["unit_id"] is not None:
            votes[(u["id"], r["unit_id"])] = votes.get((u["id"], r["unit_id"]), 0) + 1
    moves = []
    for uid in {k[0] for k in votes}:
        wanted = max((k for k in votes if k[0] == uid), key=lambda k: votes[k])[1]
        u = next(x for x in who_is.values() if x["id"] == uid)
        if u["unit_id"] is not None and u["unit_id"] != wanted:
            moves.append({"user_id": uid, "name": u["name"], "now": unit_name.get(u["unit_id"], "?"), "wanted_id": wanted, "wanted": unit_name.get(wanted, "?"), "tasks": votes[(uid, wanted)]})
    report = {"people_moves": sorted(moves, key=lambda m: -m["tasks"]), "file_rows": len(raw_all), "file_tasks": len(all_codes), "skipped": skipped, "tasks": len(rows),
              "by_org": {str(o): sum(1 for r in rows if r["org"] == o) for o in sorted({r["org"] for r in rows})},
              "orgs": [{"id": o["id"], "num": o["num"], "name": o["name"]} for o in orgs_other], "auto_org": auto,
              "departments": sorted(({"key": k, "name": d["name"], "rows": d["rows"], "tasks": len(d["tasks"]), "unit_id": d["unit_id"], "unit": unit_name.get(d["unit_id"], ""), "org": d["org"],
                                      "how": d["how"], "suggest": d["suggest"], "suggest_name": unit_name.get(d["suggest"], ""), "score": d["score"],
                                      "people": sorted(d["people"], key=lambda n: -d["people"][n])[:3]} for k, d in depts.items()), key=lambda x: (x["unit_id"] is None and x["org"] == 1, -x["rows"])),
              "units": [{"id": u["id"], "name": u["name"]} for u in units]}
    return rows, warnings, report


def absent(c, data_codes: set[str], due_from: str | None, due_to: str | None, scope: str = "main", org: int = 1) -> list[dict]:
    """Open tasks of ours with a term in the window that the file does not contain at all: probably closed on the site (nothing is changed by this)."""
    q = "SELECT code, doc_no, point, due FROM tasks WHERE status IN ('todo','progress') AND scope=? AND org_id=?"
    args: list = [scope, org]
    if due_from:
        q += " AND due >= ?"; args.append(due_from)
    if due_to:
        q += " AND due <= ?"; args.append(due_to)
    q = q.replace("SELECT code,", "SELECT code, site_code,")
    return [dict(r) for r in c.execute(q, args) if (r["site_code"] or r["code"]) not in data_codes]


def save_aliases(c, mapping: dict) -> int:
    """What the person decided for a department name of a list: a unit of the first organization (a number), «not ours» (None) or another organization («o:N»).
    The two kinds of decision exclude each other for one name."""
    n = 0
    for key, uid in mapping.items():
        if not key:
            continue
        if isinstance(uid, str) and uid.startswith("o:"):
            c.execute("INSERT INTO org_aliases(alias_key, org_id) VALUES (?,?) ON CONFLICT(alias_key) DO UPDATE SET org_id=excluded.org_id", (key, int(uid[2:])))
            c.execute("DELETE FROM unit_aliases WHERE alias_key=?", (key,))
        else:
            c.execute("INSERT INTO unit_aliases(alias_key, unit_id) VALUES (?,?) ON CONFLICT(alias_key) DO UPDATE SET unit_id=excluded.unit_id", (key, uid))
            c.execute("DELETE FROM org_aliases WHERE alias_key=?", (key,))
        n += 1
    return n
