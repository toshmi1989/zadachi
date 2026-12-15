"""EDO dashboard: the lists of tasks of edo.ijro.uz, loaded from Excel, and the matrix «employee × type of the document».

This module is separate from the dashboard of the tasks: it has its own tables (edo_*), its own routes (/api/edo/...) and its own settings,
so nothing that already works is touched.

Three sections (the lists of the site), two files each (the status of the list):
  inbox   «Ижро учун»      what came to the head for execution
  appeal  «Мурожаатлар»    appeals of the citizens
  sent    «Юборилган»      what the head has sent to the employees
  lists:  overdue «Бажарилмаган», progress «Бажарилмоқда»

A load is a snapshot of ONE list of ONE section: the rows of that list that are not in the new file are taken off, the others are added or refreshed
(the same document can have a row in both lists: a task with two terms, one passed and one not).
The type of a task is the code after the number of the document («14058-05» is 05, «3007--XDFU» is XDFU, «01/11826» is an appeal); the meaning of the codes is a
dictionary that the administrator edits. The employee is the main executor (the column «Асосий ижрочи»), found in the list of the staff by the surname and the initials; everybody else is one line «Остальные».
"""
import hashlib
import io
import re
from datetime import datetime

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from . import auth
from .db import MAX_PHOTO, audit, connect, now, photo_type, tx

router = APIRouter(prefix="/api/edo")

SECTIONS = {"inbox": "Ижро учун", "appeal": "Мурожаатлар", "sent": "Юборилган"}
LISTS = {"overdue": "Бажарилмаган", "progress": "Бажарилмоқда"}
STATUS_OF = {"бажарилмаган": "overdue", "бажарилмоқда": "progress", "муддати белгиланманган": "nodue"}
OTHER = "~"                                  # the column «Прочие»: a code the dictionary does not know, or no code at all
MAX_UPLOAD = 20 * 1024 * 1024

# what the customer gave (and what the lists of the site show); 06 is named twice in the list the customer sent, the site calls the code 06 «Маҳаллий давлат ҳокимияти органлари»
TYPES_SEED = [
    ("XDFU", "Xizmatda foydalanish uchun"), ("YT", "Yuqori tashkilotlar"), ("01", "Олий Мажлис Сенатининг Девони"), ("02", "Президент Администрацияси"),
    ("03", "Вазирлар Маҳкамаси"), ("04", "Sud va huquqiy-tartibot organlari"), ("05", "Vazirlik va idoralar"), ("06", "Маҳаллий давлат ҳокимияти органлари"),
    ("07", "Sog'liqni saqlash vazirligi tashkilotlари".replace("и", "i") if False else "Sog'liqni saqlash vazirligi tashkilotlari"),
    ("08", "Boshqa davlatdan kelgan hujjatlar"), ("/", "Мурожаатлар (рақам 01/…)"),
]

TABLES = """
CREATE TABLE IF NOT EXISTS edo_tasks (
    id INTEGER PRIMARY KEY,
    section TEXT NOT NULL,
    list TEXT NOT NULL,
    key TEXT NOT NULL,
    number TEXT NOT NULL DEFAULT '',
    doc_date TEXT NOT NULL DEFAULT '',
    doc_id TEXT NOT NULL DEFAULT '',
    code TEXT NOT NULL DEFAULT '',
    sender TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    applicant TEXT NOT NULL DEFAULT '',
    journal TEXT NOT NULL DEFAULT '',
    due TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'progress',
    kind TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    executors TEXT NOT NULL DEFAULT '',
    main_exec TEXT NOT NULL DEFAULT '',
    answer TEXT NOT NULL DEFAULT '',
    answered_at TEXT NOT NULL DEFAULT '',
    loaded_at TEXT NOT NULL,
    UNIQUE (section, list, key)
);
CREATE INDEX IF NOT EXISTS edo_tasks_section ON edo_tasks(section, list);
CREATE TABLE IF NOT EXISTS edo_types (code TEXT PRIMARY KEY, name TEXT NOT NULL, sort INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS edo_people (id INTEGER PRIMARY KEY, name TEXT NOT NULL, grp TEXT NOT NULL DEFAULT '', sort INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS edo_photos (id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, photo BLOB NOT NULL, v INTEGER NOT NULL DEFAULT 1);   -- by surname and initials, so that a new list of the staff keeps them
CREATE TABLE IF NOT EXISTS edo_imports (
    id INTEGER PRIMARY KEY, section TEXT NOT NULL, list TEXT NOT NULL, filename TEXT NOT NULL DEFAULT '',
    rows INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL DEFAULT 0, updated INTEGER NOT NULL DEFAULT 0, removed INTEGER NOT NULL DEFAULT 0,
    user_id INTEGER, created_at TEXT NOT NULL
);
"""


def init() -> None:
    with tx() as c:
        c.executescript(TABLES)
        if "ext_id" not in {r["name"] for r in c.execute("PRAGMA table_info(edo_tasks)")}:       # the id of the task on the site (the lists read by the browser script): rows from Excel have none
            c.execute("ALTER TABLE edo_tasks ADD COLUMN ext_id TEXT NOT NULL DEFAULT ''")
        if not c.execute("SELECT 1 FROM edo_types LIMIT 1").fetchone():
            c.executemany("INSERT INTO edo_types(code, name, sort) VALUES (?,?,?)", [(code, name, i) for i, (code, name) in enumerate(TYPES_SEED)])


class EdoError(Exception):
    def __init__(self, message: str, status: int = 400):
        self.message, self.status = message, status


# ---------------------------------------------------------------- reading a number, a name

def _apos(s: str) -> str:
    return (s or "").replace("‘", "'").replace("’", "'").replace("ʻ", "'").replace("ʼ", "'").replace("`", "'")


def split_number(cell) -> tuple[str, str]:
    """«14058-05\\n2026-12-03» -> ('14058-05', '2026-12-03'); a date that is not a date stays out."""
    parts = [p.strip() for p in str(cell or "").replace("\r", "").split("\n")]
    number = parts[0] if parts else ""
    day = next((p for p in parts[1:] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p)), "")
    return number, day


def code_of(number: str) -> str:
    """The type of the document by its number: «14058-05» -> 05, «3007--XDFU» -> XDFU, «01/11826» -> '/' (an appeal), «8» or «UN01552688» -> '' (no code)."""
    n = (number or "").strip()
    if re.match(r"^\d+/", n):
        return "/"
    m = re.search(r"-+([A-Za-z]+|\d+)$", n)
    return m.group(1).upper() if m else ""


def day_of(v) -> str:
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    s = str(v or "").strip()
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    if m:
        return m.group(1)
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def _name_parts(s: str):
    """(surname, [given name, patronymic] or [initials]) of «M.M.Karimov», «Sh.B.Xalilov» or the full «XALILOV SHAHZOD BAXTIYOR O‘G‘LI»; None for what is not a person."""
    s = _apos(s).strip()
    if not s:
        return None
    if "." in s:
        pieces = [p.strip() for p in s.split(".") if p.strip()]
        if len(pieces) >= 2 and all(re.fullmatch(r"[A-Za-zА-Яа-я']{1,3}", p) for p in pieces[:-1]) and len(pieces[-1]) > 1:
            return pieces[-1], pieces[:-1]
        return None
    tokens = s.split()
    if len(tokens) < 2 or len(tokens) > 5:
        return None
    cut = {"o'g'li", "ogli", "o'g'l", "qizi", "kizi", "ugli", "оғли", "қизи", "ўғли", "угли", "кизи", "оглы"}
    rest = [t for t in tokens[1:] if t.casefold() not in cut]
    if not rest or not all(t[0].isupper() for t in [tokens[0]] + rest):          # «Davlat tibbiy sug‘urta jamg‘armasi» is an organization, not a person
        return None
    return tokens[0], rest


def name_key(s: str) -> tuple[str, str, str] | None:
    """(surname, first initial, second initial), lower case; None for what is not a person."""
    p = _name_parts(s)
    if not p:
        return None
    sur, giv = p
    return sur.casefold(), giv[0][0].casefold(), giv[1][0].casefold() if len(giv) > 1 else ""


_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшъыьэюяўқғҳ", ["a", "b", "v", "g", "d", "e", "o", "j", "z", "i", "i", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "x", "c", "c", "s", "", "i", "", "e", "u", "a", "o", "k", "g", "x"]))


def skel(s: str) -> str:
    """A name without the differences of the spelling between the systems: «Khalilov», «Halilov» and «Халилов» are one «xalilov» (used only to look for a photo)."""
    s = _apos(s).casefold().replace("'", "")
    s = "".join(_CYR.get(ch, ch) for ch in s)
    for a, b in (("dzh", "j"), ("zh", "j"), ("dj", "j"), ("kh", "x"), ("gh", "g"), ("sh", "s"), ("ch", "c"), ("ts", "c"), ("h", "x"), ("q", "k"), ("w", "v"), ("y", "i"), ("ey", "e")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)


def pk(name: str):
    """The key of a person for the photos: the skeleton of the surname and of the initials."""
    p = _name_parts(name)
    if not p:
        return None
    sur, giv = p
    return skel(sur), skel(giv[0])[:1], skel(giv[1])[:1] if len(giv) > 1 else ""


def split_execs(s) -> list[str]:
    return [p.strip() for p in str(s or "").replace("\r", "").split("\n") if p.strip()]


class Staff:
    """The staff list: an executor of a task is found by the surname and the initials."""

    def __init__(self, c):
        self.people = [dict(r) for r in c.execute("SELECT id, name, grp, sort FROM edo_people ORDER BY sort, id")]
        self.exact, self.loose = {}, {}
        for p in self.people:
            k = name_key(p["name"])
            if k:
                self.exact.setdefault(k, p["id"])
                self.loose.setdefault((k[0], k[1]), []).append(p["id"])

    def find(self, name: str) -> int | None:
        k = name_key(name)
        if not k:
            return None
        if k in self.exact:
            return self.exact[k]
        ids = self.loose.get((k[0], k[1]))
        return ids[0] if ids and len(ids) == 1 and not k[2] else None


def pkey(name: str) -> str:
    """The key of a person in edo_photos: «karimov|m|m»."""
    k = name_key(name)
    return "|".join(k) if k else ""


def photo_index(c):
    """A function «name of the employee -> address of the photo», and a function «name -> why there is none». Two sources of photos: the ones loaded on the page of the EDO settings
    (by the key of the name) and the ones of the users of the platform (the page Users); the first wins. A person is found by the surname and the initials, the differences of the
    spelling between the systems (Kh / X / H, Cyrillic / Latin) do not matter. Read only: this module does not change the users."""
    exact, loose, users = {}, {}, {}

    def put(k, src, ident, url):
        exact.setdefault(k, url)
        loose.setdefault((k[0], k[1]), {})[(src, ident)] = (url, k[2])
    for r in c.execute("SELECT id, key, v FROM edo_photos"):
        a = (r["key"].split("|") + ["", "", ""])[:3]
        put((skel(a[0]), skel(a[1])[:1], skel(a[2])[:1]), "e", r["id"], f"/api/edo/photo/{r['id']}?v={r['v']}")
    for r in c.execute("SELECT id, name, excel_name, photo_v FROM users WHERE active = 1 OR photo_v > 0"):
        for nm in (r["name"], r["excel_name"]):
            k = pk(nm or "")
            if k:
                users.setdefault(k[0], []).append((k, r["name"], r["photo_v"] > 0))
                if r["photo_v"] > 0:
                    put(k, "u", r["id"], f"/api/photo/{r['id']}?v={r['photo_v']}")

    def find(name: str) -> str:
        k = pk(name)
        if not k:
            return ""
        if k in exact:
            return exact[k]
        cand = loose.get((k[0], k[1]), {})
        if len(cand) == 1:                       # one person with this surname and first initial; a patronymic that is missing on one side does not forbid
            url, k2 = next(iter(cand.values()))
            if not k[2] or not k2:
                return url
        return ""

    def why(name: str):
        """For a person without a photo: what is known about the users of the platform with this surname (None if there is a photo)."""
        k = pk(name)
        if not k or find(name):
            return None
        same = users.get(k[0], [])
        if not same:
            return {"kind": "nouser"}
        mine = [u for u in same if u[0][1] == k[1]] or same
        return {"kind": "nophoto" if mine[0][0][1] == k[1] else "other", "user": mine[0][1]}
    find.why = why
    return find


# ---------------------------------------------------------------- reading a file

HEAD = {"num": "кириш рақами ва санаси", "doc": "ҳужжат рақами", "sender": "юборувчи", "summary": "ҳужжатнинг қисқача мазмуни", "applicant": "мурожаатчи исми",
        "journal": "журнал", "due": "бажариш муддати", "status": "топшириқ ҳолати", "kind": "топшириқ тури", "content": "топшириқ мазмуни",
        "execs": "ижрочилар", "main": "асосий ижрочи", "answer": "асосий ижрочи жавоби", "answered": "жавоб берилган вақт"}


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return str(v).strip()


def read_rows(data: bytes, section: str) -> list[dict]:
    import openpyxl

    if section not in SECTIONS:
        raise EdoError("Неизвестный раздел")
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise EdoError("Файл не открывается: нужен Excel (.xlsx), выгруженный с сайта")
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    head = None
    for row in it:
        names = [re.sub(r"\s+", " ", str(x or "")).strip().casefold() for x in row]
        if "топшириқ ҳолати" in names and ("ижрочилар" in names or "асосий ижрочи" in names):
            head = {n: i for i, n in enumerate(names) if n}
            break
    if head is None:
        raise EdoError("Это не список задач EDO: в файле нет колонок «Топшириқ ҳолати» и «Ижрочилар»")
    col = {k: head.get(v) for k, v in HEAD.items()}
    if col["num"] is None and col["doc"] is None:
        raise EdoError("В файле нет колонки «Кириш рақами ва санаси»")
    has_doc = col["doc"] is not None
    if section == "sent" and not has_doc:
        raise EdoError("Это файл не раздела «Юборилган»: в нём нет колонки «Ҳужжат рақами». Похоже, это «Ижро учун» или «Мурожаатлар»")
    if section != "sent" and has_doc:
        raise EdoError("Это файл раздела «Юборилган» (есть колонка «Ҳужжат рақами»): загрузите его в раздел «Юборилган»")

    def get(row, k):
        i = col.get(k)
        return row[i] if i is not None and i < len(row) else None

    out = []
    for row in it:
        if not any(x not in (None, "") for x in row):
            continue
        number_cell = get(row, "num")
        number, day = split_number(number_cell)
        execs = split_execs(get(row, "execs"))
        main = _cell(get(row, "main"))
        if not number and not day and not execs and not main:
            continue
        status_text = _cell(get(row, "status"))
        out.append({"number": number, "doc_date": day, "doc_id": _cell(get(row, "doc")), "sender": _cell(get(row, "sender")), "summary": _cell(get(row, "summary")),
                    "applicant": _cell(get(row, "applicant")), "journal": _cell(get(row, "journal")), "due": day_of(get(row, "due")),
                    "status_text": status_text, "kind": _cell(get(row, "kind")), "content": _cell(get(row, "content")), "executors": "\n".join(execs), "main_exec": main,
                    "answer": _cell(get(row, "answer")), "answered_at": _cell(get(row, "answered"))})
    return out


def _fields_key(r: dict) -> str:
    raw = "\x1f".join([r["number"], r["doc_date"], r["doc_id"], r["summary"][:160], r["content"][:160], r["executors"], r["main_exec"], r["sender"][:80]])
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def with_keys(rows: list[dict]) -> list[dict]:
    """A key that does not change when the status or the term of a task changes (so a refreshed list updates the task); two identical rows stay two tasks."""
    seen: dict[str, int] = {}
    for r in rows:
        base = _fields_key(r)
        seen[base] = seen.get(base, 0) + 1
        r["key"] = f"{base}.{seen[base]}"
    return rows


def import_rows(c, section: str, lst: str, rows: list[dict], filename: str, dry: bool, user_id: int | None = None, keyed: bool = False) -> dict:
    if lst not in LISTS:
        raise EdoError("Неизвестный список")
    if not keyed:
        with_keys(rows)
    stamp = now()
    types = {r["code"]: r["name"] for r in c.execute("SELECT code, name FROM edo_types")}
    staff = Staff(c)
    existing = {r["key"]: dict(r) for r in c.execute("SELECT * FROM edo_tasks WHERE section=? AND list=?", (section, lst))}
    created = updated = unchanged = 0
    status_counts = {"overdue": 0, "progress": 0, "nodue": 0}
    unknown, outside = {}, {}
    new_keys = set()
    for r in rows:
        status = STATUS_OF.get(re.sub(r"\s+", " ", r["status_text"]).casefold(), "overdue" if lst == "overdue" else "progress")
        r["status"] = status
        r["code"] = code_of(r["number"])
        status_counts[status] += 1
        if r["code"] and r["code"] not in types:
            unknown[r["code"]] = unknown.get(r["code"], 0) + 1
        if staff.find(r["main_exec"]) is None:
            outside[r["main_exec"] or "—"] = outside.get(r["main_exec"] or "—", 0) + 1
        new_keys.add(r["key"])
        old = existing.get(r["key"])
        if not old:
            created += 1
        elif (old["status"] == status and old["due"] == r["due"] and old["answer"] == r["answer"] and old["answered_at"] == r["answered_at"]
              and old["kind"] == r["kind"] and old["journal"] == r["journal"] and old["applicant"] == r["applicant"]):
            unchanged += 1
        else:
            updated += 1
    gone = [k for k in existing if k not in new_keys]
    summary = {"section": section, "list": lst, "rows": len(rows), "created": created, "updated": updated, "unchanged": unchanged, "removed": len(gone),
               "statuses": status_counts, "unknown_codes": sorted(unknown.items(), key=lambda x: -x[1])[:12],
               "outside": sorted(outside.items(), key=lambda x: -x[1])[:8], "dry": dry}
    if dry:
        return summary
    for k in gone:
        c.execute("DELETE FROM edo_tasks WHERE section=? AND list=? AND key=?", (section, lst, k))
    for r in rows:
        c.execute("""INSERT INTO edo_tasks(section, list, key, number, doc_date, doc_id, code, sender, summary, applicant, journal, due, status, kind, content, executors,
                                           main_exec, answer, answered_at, loaded_at, ext_id)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                     ON CONFLICT(section, list, key) DO UPDATE SET number=excluded.number, doc_date=excluded.doc_date, doc_id=excluded.doc_id, code=excluded.code,
                        sender=excluded.sender, summary=excluded.summary, applicant=excluded.applicant, journal=excluded.journal, due=excluded.due, status=excluded.status,
                        kind=excluded.kind, content=excluded.content, executors=excluded.executors, main_exec=excluded.main_exec, answer=excluded.answer,
                        answered_at=excluded.answered_at, loaded_at=excluded.loaded_at, ext_id=excluded.ext_id""",
                  (section, lst, r["key"], r["number"], r["doc_date"], r["doc_id"], r["code"], r["sender"], r["summary"], r["applicant"], r["journal"], r["due"], r["status"],
                   r["kind"], r["content"], r["executors"], r["main_exec"], r["answer"], r["answered_at"], stamp, r.get("ext_id", "")))
    user = auth.CURRENT.get()
    c.execute("INSERT INTO edo_imports(section, list, filename, rows, created, updated, removed, user_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
              (section, lst, filename[:200], len(rows), created, updated, len(gone), user_id if user_id is not None else (user["id"] if user else None), stamp))
    audit(c, "edo.import", "edo", None, {"section": section, "list": lst, "rows": len(rows), "created": created, "removed": len(gone)})
    return summary


# ---------------------------------------------------------------- the lists read by the browser script

SYNC_NAME = "edo.ijro.uz (автоматически)"
STATUS_TEXT = {"overdue": "Бажарилмаган", "progress": "Бажарилмоқда", "nodue": "Муддати белгиланманган"}
MAX_SYNC_ROWS = 20000


def _s(v, n: int) -> str:
    return str(v if v is not None else "").replace("\r", "").strip()[:n]


def ingest_rows(c, section: str, lst: str, raw: list, total, user_id: int | None) -> dict:
    """One whole list of the site, read by the script of the browser (the same questions the site asks itself). It is a snapshot exactly like a file of Excel:
    the tasks that are not in it any more are taken off. A task is known by its id on the site, so a status that moved is an update, not a new task.
    A list that is not complete (fewer rows than the site counts) or an empty one over a filled list is refused: it would take tasks off by mistake."""
    if section not in SECTIONS:
        raise EdoError("Неизвестный раздел")
    if lst not in LISTS:
        raise EdoError("Неизвестный список")
    if not isinstance(raw, list) or len(raw) > MAX_SYNC_ROWS:
        raise EdoError("Строки списка переданы неверно")
    staff = Staff(c)
    rows, seen = [], set()
    for x in raw:
        if not isinstance(x, dict):
            continue
        ext = _s(x.get("ext_id"), 100)
        if not ext or ext in seen:
            continue
        seen.add(ext)
        names = [n for n in (_s(v, 120) for v in (x.get("main") or []) if isinstance(v, str)) if n]
        everyone = [n for n in (_s(v, 120) for v in (x.get("executors") or []) if isinstance(v, str)) if n] or names
        main = next((n for n in names if staff.find(n) is not None), names[0] if names else "")
        rows.append({"key": "ext:" + ext, "ext_id": ext, "number": _s(x.get("number"), 80), "doc_date": day_of(x.get("doc_date")), "doc_id": _s(x.get("doc_id"), 40),
                     "sender": _s(x.get("sender"), 300), "summary": _s(x.get("summary"), 600), "applicant": "", "journal": "", "due": day_of(x.get("due")),
                     "status_text": STATUS_TEXT.get(x.get("status"), ""), "kind": "", "content": _s(x.get("content"), 1000), "executors": "\n".join(everyone), "main_exec": main,
                     "answer": "", "answered_at": ""})
    if isinstance(total, int) and not isinstance(total, bool) and len(rows) < total:
        raise EdoError(f"Список неполный: прочитано {len(rows)} из {total}. Ничего не изменено.")
    if not rows:
        have = c.execute("SELECT COUNT(*) n FROM edo_tasks WHERE section=? AND list=?", (section, lst)).fetchone()["n"]
        if have:
            raise EdoError(f"Сайт вернул пустой список, а в базе {have} задач. Ничего не изменено: проверьте вход на сайт и повторите.")
    return import_rows(c, section, lst, rows, SYNC_NAME, False, user_id=user_id, keyed=True)


# ---------------------------------------------------------------- the matrix

def owner_key(row: dict, staff: "Staff") -> str:
    """Whose task it is: the main executor (the column «Асосий ижрочи»). «p<id>» is a person of our structure, «x» is everybody else (another structure, no main executor)."""
    pid = staff.find(row["main_exec"]) if row["main_exec"] else None
    return f"p{pid}" if pid else "x"


def _bucket(row: dict, types: dict) -> str:
    return row["code"] if row["code"] and row["code"] in types else OTHER


def _tally(cell: dict, status: str) -> None:
    cell["t"] += 1
    cell[{"overdue": "o", "progress": "p", "nodue": "n"}.get(status, "p")] += 1


def _new() -> dict:
    return {"t": 0, "o": 0, "p": 0, "n": 0}


def matrix(c, section: str) -> dict:
    if section not in SECTIONS:
        raise EdoError("Неизвестный раздел")
    types = {r["code"]: r["name"] for r in c.execute("SELECT code, name FROM edo_types ORDER BY sort, code")}
    staff = Staff(c)
    rows = [dict(r) for r in c.execute("SELECT * FROM edo_tasks WHERE section=?", (section,))]
    person: dict[str, dict] = {}                           # key -> {cells, sum}
    elsewhere: set[str] = set()
    totals, by_type, unknown = _new(), {}, {}
    for r in rows:
        b = _bucket(r, types)
        _tally(totals, r["status"])
        _tally(by_type.setdefault(b, _new()), r["status"])
        if r["code"] and b == OTHER:
            unknown[r["code"]] = unknown.get(r["code"], 0) + 1
        key = owner_key(r, staff)
        if key == "x" and r["main_exec"]:
            elsewhere.add(r["main_exec"])
        p = person.setdefault(key, {"cells": {}, "sum": _new()})
        _tally(p["cells"].setdefault(b, _new()), r["status"])
        _tally(p["sum"], r["status"])
    photos = photo_index(c)
    used = [code for code in types if code in by_type] + ([OTHER] if OTHER in by_type else [])
    groups, order = [], []
    for p in staff.people:
        if p["grp"] not in order:
            order.append(p["grp"])
            groups.append({"name": p["grp"], "rows": []})
        g = groups[order.index(p["grp"])]
        d = person.get(f"p{p['id']}", {"cells": {}, "sum": _new()})
        g["rows"].append({"key": f"p{p['id']}", "name": p["name"], "cells": d["cells"], "sum": d["sum"], "photo": photos(p["name"])})
    rest = person.get("x")                                  # everybody who is not in our structure: one line, not a long list of names
    last = {lst: (c.execute("SELECT MAX(loaded_at) m, COUNT(*) n FROM edo_tasks WHERE section=? AND list=?", (section, lst)).fetchone()) for lst in LISTS}
    return {"section": section, "totals": totals, "types": [{"code": k, "name": types.get(k, "Прочие")} for k in used], "by_type": by_type, "groups": groups,
            "rest": {"key": "x", "cells": rest["cells"], "sum": rest["sum"], "people": len(elsewhere)} if rest else None,
            "unknown_codes": sorted(unknown.items(), key=lambda x: -x[1])[:12], "loaded": {lst: {"at": r["m"] or "", "rows": r["n"]} for lst, r in last.items()}}


def task_out(r) -> dict:
    return {"id": r["id"], "number": r["number"], "doc_date": r["doc_date"], "doc_id": r["doc_id"], "code": r["code"], "sender": r["sender"], "summary": r["summary"],
            "applicant": r["applicant"], "journal": r["journal"], "due": r["due"], "status": r["status"], "kind": r["kind"], "content": r["content"],
            "executors": split_execs(r["executors"]), "main_exec": r["main_exec"], "answer": r["answer"]}


def task_list(c, section: str, person: str, typ: str, status: str, limit: int) -> dict:
    if section not in SECTIONS:
        raise EdoError("Неизвестный раздел")
    types = {r["code"]: r["name"] for r in c.execute("SELECT code, name FROM edo_types")}
    staff = Staff(c)
    out = []
    for r in c.execute("SELECT * FROM edo_tasks WHERE section=? ORDER BY (due='') , due, id", (section,)):
        r = dict(r)
        if status and r["status"] != status:
            continue
        if typ and _bucket(r, types) != typ:
            continue
        if person and owner_key(r, staff) != person:
            continue
        out.append(task_out(r))
    return {"total": len(out), "items": out[:limit]}


# ---------------------------------------------------------------- the staff list from a file

def read_staff(data: bytes) -> list[dict]:
    """The list of the staff: a line with only a name of a division is a heading, a line with a number and a full name is a person."""
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise EdoError("Файл не открывается: нужен Excel (.xlsx)")
    grp, people = "", []
    for row in wb.worksheets[0].iter_rows(values_only=True):
        a = _cell(row[0]) if len(row) > 0 else ""
        b = _cell(row[1]) if len(row) > 1 else ""
        if not a and not b:
            continue
        if a.casefold() in ("№", "no", "n") or b.casefold() in ("ф.и.ш", "фио", "f.i.sh"):
            continue
        if a and not b:
            if re.fullmatch(r"\d+", a):
                continue
            if len(a) > 25 and "ходимлар рўйхати" in a:
                continue
            grp = a
            continue
        if b and name_key(b):
            people.append({"name": re.sub(r"\s+", " ", b), "grp": grp})
    return people


# ---------------------------------------------------------------- routes

def _user(request: Request) -> dict:
    u = request.state.user
    if u["role"] not in auth.STAFF:
        raise EdoError("Раздел EDO доступен администратору и специалисту", 403)
    return u


def _admin(request: Request) -> dict:
    u = request.state.user
    if u["role"] != "admin":
        raise EdoError("Раздел доступен только администратору", 403)
    return u


async def edo_error_handler(_r, exc: EdoError):
    return JSONResponse({"error": exc.message}, exc.status)


@router.get("/state")
def api_state(request: Request):
    _user(request)
    c = connect()
    try:
        slots = []
        for s in SECTIONS:
            for lst in LISTS:
                r = c.execute("SELECT MAX(loaded_at) m, COUNT(*) n FROM edo_tasks WHERE section=? AND list=?", (s, lst)).fetchone()
                slots.append({"section": s, "list": lst, "rows": r["n"], "loaded_at": r["m"] or ""})
        hist = [dict(r) for r in c.execute("SELECT i.*, u.name AS who FROM edo_imports i LEFT JOIN users u ON u.id=i.user_id ORDER BY i.id DESC LIMIT 20")]
        return {"sections": SECTIONS, "lists": LISTS, "slots": slots, "history": hist, "people": c.execute("SELECT COUNT(*) n FROM edo_people").fetchone()["n"],
                "types": [dict(r) for r in c.execute("SELECT code, name FROM edo_types ORDER BY sort, code")]}
    finally:
        c.close()


@router.get("/dashboard")
def api_dashboard(request: Request, section: str = "inbox"):
    _user(request)
    c = connect()
    try:
        return matrix(c, section)
    finally:
        c.close()


@router.get("/tasks")
def api_tasks(request: Request, section: str = "inbox", person: str = "", type: str = "", status: str = "", limit: int = 300):
    _user(request)
    if status and status not in ("overdue", "progress", "nodue"):
        raise EdoError("status: overdue, progress или nodue")
    c = connect()
    try:
        return task_list(c, section, person, type, status, max(1, min(limit, 1000)))
    finally:
        c.close()


@router.post("/import")
async def api_import(request: Request, file: UploadFile = File(...), section: str = Form(...), list: str = Form(...), dry: int = Form(1)):
    _admin(request)
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise EdoError("Файл больше 20 МБ", 413)
    rows = read_rows(data, section)
    if not rows:
        raise EdoError("В файле нет ни одной строки задач")
    with tx() as c:
        return import_rows(c, section, list, rows, file.filename or "", bool(dry))


@router.post("/ingest")
async def api_ingest(request: Request):
    """The browser script (the key of the platform, no cookie): one whole list of the site."""
    key = getattr(request.state, "key", None)
    if not key:
        raise EdoError("Нужен ключ синхронизации", 401)
    try:
        body = await request.json()
    except Exception:
        raise EdoError("Нужен JSON")
    if not isinstance(body, dict):
        raise EdoError("Нужен JSON")
    with tx() as c:
        return ingest_rows(c, str(body.get("section") or ""), str(body.get("list") or ""), body.get("rows"), body.get("total"), key["created_by"])


@router.get("/keys")
def api_keys(request: Request):
    _admin(request)
    c = connect()
    try:
        return {"items": [{"id": r["id"], "name": r["name"], "created_at": r["created_at"], "last_used": r["last_used"]}
                          for r in c.execute("SELECT * FROM sync_keys WHERE scope='edo' AND revoked=0 ORDER BY id DESC")]}
    finally:
        c.close()


@router.post("/keys")
async def api_key_create(request: Request):
    """A key of the EDO side: it opens /api/edo/ingest and nothing of the dashboard of the tasks. Shown once, only its hash stays."""
    u = _admin(request)
    try:
        name = str((await request.json()).get("name") or "")
    except Exception:
        name = ""
    from . import ijro
    with tx() as c:
        key = ijro.new_key(c, name or "Скрипт EDO", u["id"], "edo")
        audit(c, "edo.key_create", "edo", None, {"name": name[:60]})
    return {"key": key}


@router.delete("/keys/{key_id}")
def api_key_revoke(request: Request, key_id: int):
    _admin(request)
    with tx() as c:
        if not c.execute("UPDATE sync_keys SET revoked=1 WHERE id=? AND scope='edo'", (key_id,)).rowcount:
            raise EdoError("Ключ не найден", 404)
        audit(c, "edo.key_revoke", "edo", key_id, {})
    return {"ok": True}


@router.get("/types")
def api_types(request: Request):
    _user(request)
    c = connect()
    try:
        return {"items": [dict(r) for r in c.execute("SELECT code, name FROM edo_types ORDER BY sort, code")]}
    finally:
        c.close()


@router.put("/types")
async def api_types_put(request: Request):
    _admin(request)
    body = await request.json()
    items, seen = [], set()
    for it in body.get("items") or []:
        code = re.sub(r"^-+", "", str((it or {}).get("code") or "").strip()).upper()
        name = str((it or {}).get("name") or "").strip()
        if not code or not name:
            continue
        if not re.fullmatch(r"[A-Z0-9/]{1,12}", code):
            raise EdoError(f"Код «{code[:20]}»: допустимы буквы, цифры и «/» (например 05, XDFU)")
        if code in seen:
            raise EdoError(f"Код «{code}» указан дважды")
        seen.add(code)
        items.append((code, name[:120]))
    if not items:
        raise EdoError("Список расшифровок не может быть пустым")
    with tx() as c:
        c.execute("DELETE FROM edo_types")
        c.executemany("INSERT INTO edo_types(code, name, sort) VALUES (?,?,?)", [(code, name, i) for i, (code, name) in enumerate(items)])
        audit(c, "edo.types", "edo", None, {"count": len(items)})
    return {"count": len(items)}


@router.get("/people")
def api_people(request: Request):
    _user(request)
    c = connect()
    try:
        find = photo_index(c)
        own = {r["key"] for r in c.execute("SELECT key FROM edo_photos")}
        return {"items": [dict(r) | {"photo": find(r["name"]), "own": pkey(r["name"]) in own, "why": find.why(r["name"])} for r in c.execute("SELECT id, name, grp FROM edo_people ORDER BY sort, id")]}
    finally:
        c.close()


@router.get("/photo/{pid}")
def api_photo(request: Request, pid: int):
    """The photo of an employee of the list (administrator and specialist, as the dashboard itself)."""
    _user(request)
    c = connect()
    try:
        r = c.execute("SELECT photo FROM edo_photos WHERE id=?", (pid,)).fetchone()
    finally:
        c.close()
    if not r:
        raise EdoError("Фото нет", 404)
    b = bytes(r["photo"])
    return Response(b, media_type=photo_type(b) or "image/jpeg", headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.post("/photo")
async def api_photo_put(request: Request, name: str = Form(...), file: UploadFile = File(...)):
    """The photo of an employee of the list (the browser cuts a square and makes it small). The person is found later by the surname and the initials, so the photo survives a new list."""
    _admin(request)
    key = pkey(name)
    if not key:
        raise EdoError("Сначала впишите имя сотрудника: «ФАМИЛИЯ ИМЯ ОТЧЕСТВО» или «M.M.Karimov»")
    data = await file.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise EdoError("Фото слишком большое (не больше 600 КБ)", 413)
    if not photo_type(data):
        raise EdoError("Нужен снимок в формате JPG, PNG или WebP")
    with tx() as c:
        c.execute("INSERT INTO edo_photos(key, photo, v) VALUES (?,?,1) ON CONFLICT(key) DO UPDATE SET photo=excluded.photo, v=v+1", (key, data))
        audit(c, "edo.photo", "edo", None, {"bytes": len(data)})
        r = photo_index(c)(name)
    return {"photo": r}


@router.delete("/photo")
def api_photo_delete(request: Request, name: str):
    _admin(request)
    key = pkey(name)
    with tx() as c:
        if key:
            c.execute("DELETE FROM edo_photos WHERE key=?", (key,))
            audit(c, "edo.photo_delete", "edo", None, {})
        r = photo_index(c)(name)
    return {"photo": r}                                   # what is left: the photo of the user of the platform with the same name, or nothing


@router.put("/people")
async def api_people_put(request: Request):
    """The whole list of the staff in one piece (from the page of the settings)."""
    _admin(request)
    body = await request.json()
    people = []
    for it in body.get("items") or []:
        name = re.sub(r"\s+", " ", str((it or {}).get("name") or "")).strip()
        if not name:
            continue
        if not name_key(name):
            raise EdoError(f"«{name[:60]}»: не похоже на имя. Нужно «ФАМИЛИЯ ИМЯ ОТЧЕСТВО» или «M.M.Karimov» (инициалы и фамилия латиницей, как на сайте)")
        people.append({"name": name[:120], "grp": str((it or {}).get("grp") or "").strip()[:200]})
    with tx() as c:
        c.execute("DELETE FROM edo_people")
        c.executemany("INSERT INTO edo_people(name, grp, sort) VALUES (?,?,?)", [(p["name"], p["grp"], i) for i, p in enumerate(people)])
        audit(c, "edo.people", "edo", None, {"count": len(people)})
    return {"count": len(people)}


@router.post("/people/import")
async def api_people_import(request: Request, file: UploadFile = File(...), dry: int = Form(1)):
    _admin(request)
    people = read_staff(await file.read())
    if not people:
        raise EdoError("В файле не нашлось ни одного сотрудника: нужны колонки «№» и «Ф.И.Ш», над сотрудниками название отдела")
    groups: list[str] = []
    for p in people:
        if p["grp"] not in groups:
            groups.append(p["grp"])
    if not dry:
        with tx() as c:
            c.execute("DELETE FROM edo_people")
            c.executemany("INSERT INTO edo_people(name, grp, sort) VALUES (?,?,?)", [(p["name"], p["grp"], i) for i, p in enumerate(people)])
            audit(c, "edo.people", "edo", None, {"count": len(people), "file": (file.filename or "")[:100]})
    return {"count": len(people), "groups": groups, "dry": bool(dry)}


@router.delete("/data")
def api_clear(request: Request, section: str = ""):
    _admin(request)
    if section and section not in SECTIONS:
        raise EdoError("Неизвестный раздел")
    with tx() as c:
        n = c.execute("DELETE FROM edo_tasks WHERE section=?", (section,)).rowcount if section else c.execute("DELETE FROM edo_tasks").rowcount
        audit(c, "edo.clear", "edo", None, {"section": section or "all", "rows": n})
    return {"removed": n}
