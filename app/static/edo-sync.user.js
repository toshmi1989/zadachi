// ==UserScript==
// @name         EDO: списки → дашборд «Задачи»
// @namespace    zadachi-edo
// @version      1.0.4
// @description  Читает списки раздела EDO на edo.ijro.uz (Ижро учун, Мурожаатлар, Юборилган) из вашей уже открытой сессии и передаёт их в дашборд EDO платформы «Задачи». Только чтение, на сайте ничего не меняется. Отдельный скрипт со своей кнопкой и своим ключом: к дашборду задач отношения не имеет.
// @match        https://edo.ijro.uz/*
// @connect      {{HOST}}
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        unsafeWindow
// @run-at       document-start
// @downloadURL  {{ORIGIN}}/edo-sync.user.js
// @updateURL    {{ORIGIN}}/edo-sync.user.js
// ==/UserScript==

/* What this script does and does not do.
 *  - It only READS: it asks edo.ijro.uz the same questions the site asks itself (a page of a list of tasks). It never presses a button of the site and never changes anything there.
 *  - Your sign-in stays in your browser. The session id of the site is used in this tab and is never sent anywhere.
 *  - What it sends to the platform (with the key of the EDO side only): the rows of the six lists: number, date, sender, content, term, executors.
 *  - It is a script of its own: its key is not the key of the tasks dashboard, and it does not touch the tasks.
 */
(function (root) {
  "use strict";
  const SERVER = "{{ORIGIN}}";
  const VERSION = "1.0.0";

  /* ───────────── MessagePack (the site speaks it in both directions) ───────────── */
  const te = new TextEncoder(), td = new TextDecoder();
  function encode(value) {
    const out = [];
    const u8 = (...b) => out.push(Uint8Array.from(b));
    const be = (n, bytes) => { const a = new Uint8Array(bytes); for (let i = bytes - 1; i >= 0; i--) { a[i] = n % 256; n = Math.floor(n / 256); } out.push(a); };
    (function put(v) {
      if (v === null || v === undefined) return u8(0xc0);
      if (v === true) return u8(0xc3);
      if (v === false) return u8(0xc2);
      if (typeof v === "number") {
        if (Number.isInteger(v) && Math.abs(v) < 2 ** 53) {
          if (v >= 0) { if (v < 128) return u8(v); if (v < 256) { u8(0xcc, v); return; } if (v < 65536) { u8(0xcd); return be(v, 2); } if (v < 2 ** 32) { u8(0xce); return be(v, 4); } u8(0xcf); return be(v, 8); }
          if (v >= -32) return u8(256 + v);
          if (v >= -128) { u8(0xd0, 256 + v); return; }
          if (v >= -32768) { u8(0xd1); return be(65536 + v, 2); }
          if (v >= -(2 ** 31)) { u8(0xd2); return be(2 ** 32 + v, 4); }
          { u8(0xd3); const hi = Math.floor(v / 2 ** 32), lo = v - hi * 2 ** 32; be((hi + 2 ** 32) % 2 ** 32, 4); return be(lo, 4); }
        }
        const a = new Uint8Array(9); a[0] = 0xcb; new DataView(a.buffer).setFloat64(1, v); out.push(a); return;
      }
      if (typeof v === "string") {
        const b = te.encode(v), n = b.length;
        if (n < 32) u8(0xa0 | n); else if (n < 256) u8(0xd9, n); else if (n < 65536) { u8(0xda); be(n, 2); } else { u8(0xdb); be(n, 4); }
        out.push(b); return;
      }
      if (v instanceof Uint8Array) { const n = v.length; if (n < 256) u8(0xc4, n); else if (n < 65536) { u8(0xc5); be(n, 2); } else { u8(0xc6); be(n, 4); } out.push(v); return; }
      if (Array.isArray(v)) { const n = v.length; if (n < 16) u8(0x90 | n); else if (n < 65536) { u8(0xdc); be(n, 2); } else { u8(0xdd); be(n, 4); } v.forEach(put); return; }
      if (typeof v === "object") {
        const ks = Object.keys(v).filter(k => v[k] !== undefined), n = ks.length;
        if (n < 16) u8(0x80 | n); else if (n < 65536) { u8(0xde); be(n, 2); } else { u8(0xdf); be(n, 4); }
        ks.forEach(k => { put(k); put(v[k]); }); return;
      }
      throw new Error("msgpack: неподдерживаемое значение");
    })(value);
    let len = 0; out.forEach(a => len += a.length);
    const res = new Uint8Array(len); let o = 0; out.forEach(a => { res.set(a, o); o += a.length; });
    return res;
  }
  function decode(buf) {
    const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
    let p = 0;
    const need = n => { if (p + n > buf.length) throw new Error("msgpack: обрыв данных"); };
    const str = n => { need(n); const s = td.decode(buf.subarray(p, p + n)); p += n; return s; };
    const arr = n => { const a = new Array(n); for (let i = 0; i < n; i++) a[i] = read(); return a; };
    const map = n => { const m = {}; for (let i = 0; i < n; i++) { const k = read(); m[String(k)] = read(); } return m; };
    const bin = n => { need(n); const b = buf.slice(p, p + n); p += n; return b; };
    const ext = n => {   // type 13 carries a date: milliseconds as float64. Anything else is skipped.
      need(n + 1); const t = dv.getInt8(p); p += 1; let v = null;
      if (t === 13 && n === 8) v = dv.getFloat64(p); else if (t === 13 && n === 4) v = dv.getUint32(p) * 1000;
      else if (t === 13 && n === 9 && buf[p] === 0xcb) v = dv.getFloat64(p + 1);      // the lists of the EDO section: a float64 (ms) written as MessagePack inside the extension
      p += n; return v;
    };
    function read() {
      need(1); const b = buf[p++];
      if (b < 0x80) return b; if (b >= 0xe0) return b - 256;
      if (b >= 0xa0 && b < 0xc0) return str(b & 0x1f);
      if (b >= 0x90 && b < 0xa0) return arr(b & 0x0f);
      if (b >= 0x80 && b < 0x90) return map(b & 0x0f);
      switch (b) {
        case 0xc0: return null; case 0xc2: return false; case 0xc3: return true;
        case 0xc4: { need(1); const n = buf[p++]; return bin(n); } case 0xc5: { need(2); const n = dv.getUint16(p); p += 2; return bin(n); } case 0xc6: { need(4); const n = dv.getUint32(p); p += 4; return bin(n); }
        case 0xc7: { need(1); const n = buf[p++]; return ext(n); } case 0xc8: { need(2); const n = dv.getUint16(p); p += 2; return ext(n); } case 0xc9: { need(4); const n = dv.getUint32(p); p += 4; return ext(n); }
        case 0xca: { need(4); const v = dv.getFloat32(p); p += 4; return v; } case 0xcb: { need(8); const v = dv.getFloat64(p); p += 8; return v; }
        case 0xcc: { need(1); return buf[p++]; } case 0xcd: { need(2); const v = dv.getUint16(p); p += 2; return v; } case 0xce: { need(4); const v = dv.getUint32(p); p += 4; return v; }
        case 0xcf: { need(8); const v = dv.getUint32(p) * 2 ** 32 + dv.getUint32(p + 4); p += 8; return v; }
        case 0xd0: { need(1); const v = dv.getInt8(p); p += 1; return v; } case 0xd1: { need(2); const v = dv.getInt16(p); p += 2; return v; } case 0xd2: { need(4); const v = dv.getInt32(p); p += 4; return v; }
        case 0xd3: { need(8); const v = dv.getInt32(p) * 2 ** 32 + dv.getUint32(p + 4); p += 8; return v; }
        case 0xd4: return ext(1); case 0xd5: return ext(2); case 0xd6: return ext(4); case 0xd7: return ext(8); case 0xd8: return ext(16);
        case 0xd9: { need(1); const n = buf[p++]; return str(n); } case 0xda: { need(2); const n = dv.getUint16(p); p += 2; return str(n); } case 0xdb: { need(4); const n = dv.getUint32(p); p += 4; return str(n); }
        case 0xdc: { need(2); const n = dv.getUint16(p); p += 2; return arr(n); } case 0xdd: { need(4); const n = dv.getUint32(p); p += 4; return arr(n); }
        case 0xde: { need(2); const n = dv.getUint16(p); p += 2; return map(n); } case 0xdf: { need(4); const n = dv.getUint32(p); p += 4; return map(n); }
      }
      throw new Error("msgpack: неизвестный тип 0x" + b.toString(16));
    }
    return read();
  }

  /* ───────────── reading the site ───────────── */
  class SessionError extends Error {}
  class RateError extends Error {}
  class TransientError extends Error {}   // the site is overloaded or unreachable right now: worth waiting, not worth giving up
  const rid = () => Array.from({ length: 24 }, () => "0123456789abcdef"[Math.floor(Math.random() * 16)]).join("");
  const toMs = v => {
    if (v == null) return null;
    if (typeof v === "string" && /^\d{10,20}(\.\d+)?$/.test(v)) { let n = Number(v); if (n >= 1e17) n /= 1e6; else if (n >= 1e14) n /= 1e3; v = n; }   // ms, seconds, microseconds or nanoseconds
    if (typeof v === "number") return v < 1e11 ? Math.round(v * 1000) : Math.round(v); if (v instanceof Date) return v.getTime(); const t = Date.parse(v); return isNaN(t) ? null : t; };
  const pick = (o, keys) => { for (const k of keys) if (o && o[k] !== undefined && o[k] !== null) return o[k]; return undefined; };
  const listOf = r => {
    if (Array.isArray(r)) return r;
    if (r && typeof r === "object") { for (const k of ["data", "items", "list", "results", "rows", "tasks", "content"]) if (Array.isArray(r[k])) return r[k]; for (const k in r) if (Array.isArray(r[k])) return r[k]; }
    return [];
  };
  /* a question to the site: MessagePack in both directions, the session headers of this tab; a busy site gets time to recover, a closed session stops everything */
  function makeClient({ pageFetch, getSession, apiBase, sleep }) {
    const BACKOFF = [2000, 5000, 10000, 20000, 30000];
    const withTimeout = (p, ms) => Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error("timeout")), ms))]);
    async function call(path, body, timeoutMs = 60000) {
      for (let attempt = 0; ; attempt++) {
        const s = getSession();
        if (!s.id) throw new SessionError("Не удалось получить сессию сайта: откройте любой раздел EDO на сайте, дождитесь списка и повторите.");
        let res = null, why = "";
        try {
          res = await withTimeout(pageFetch((/^https?:/.test(path) ? path : apiBase + path), { method: "POST", headers: { "Content-Type": "application/octet-stream", "x-session-id": s.id, "x-year": String(s.year), "x-request-id": rid() }, body: encode(body) }), timeoutMs);
        } catch (e) { why = "нет ответа от сайта"; }
        if (res) {
          if (res.status === 401 || res.status === 403) throw new SessionError("Сессия сайта закончилась или доступ закрыт (" + res.status + "). Войдите заново и повторите.");
          if (res.status === 429 || res.status >= 500) why = "сайт отвечает " + res.status;
          else if (!res.ok) throw new Error("сайт ответил " + res.status);
          else return decode(new Uint8Array(await res.arrayBuffer()));
        }
        if (attempt >= BACKOFF.length) throw new TransientError(why);
        await sleep(BACKOFF[attempt] * (0.8 + Math.random() * 0.4));
      }
    }
    return { call };
  }

  /* ───────────── the lists of the EDO section of the site: «Ижро учун», «Мурожаатлар», «Юборилган» × not done / in progress ─────────────
     The site asks its own API for a page of 50 rows (MessagePack, the same session headers). We ask the same questions, page by page, and hand each whole list to
     the platform (/api/edo/ingest), where it replaces the list the way a file of Excel does. Only reading: nothing is pressed or changed on the site. */
  const EDO = {
    order: ["inbox", "appeal", "sent"],
    names: { inbox: "Ижро учун", appeal: "Мурожаатлар", sent: "Юборилган" },
    lists: { overdue: { label: "не выполнено", statuses: [10, 12, 13, 14, 11] }, progress: { label: "выполняется", statuses: [1, 0, 2, 3, 4] } },
    paths: { inbox: "/workflow/task/v2/incoming-list-by-recipient", appeal: "/workflow/task/v3/inbox-appeal-list", sent: "/workflow/task/outbox-all-list" },
  };
  /* the bodies are written key by key in the order the site writes them */
  function edoBody(section, lst, page, limit, mainOnly, style) {
    const statuses = EDO.lists[lst].statuses.slice(), off = style === "offset" ? (page - 1) * limit : 0, pg = style === "offset" ? 1 : page;
    if (section === "sent") return { limit, offset: off, page: pg, statuses, document_content: null, document_number: null, document_type_id: null, keyword: null, recipient_user_id: null, recipient_db_id: null,
      task_due_date: null, task_sent_time: null, root_registration_number: null, doc_from_at: null, doc_to_at: null, done_from_at: null, done_to_at: null, registration_number: null, is_exact: null,
      journal_id: null, chief_user_id: null, sender_db_name: null, from_due_date: null, to_due_date: null, rangeType: null, from_prev_years: false, internal_doc_type_ids: [], sender_db_id: null,
      root_document_sender_number: null, doc_label_ids: [] };
    if (section === "appeal") return { limit, page: pg, statuses, days_left: null, document_type_id: null, journal_id: null, task_document_content: null, root_document_registration_number: null,
      root_document_sender_number: null, document_number: null, sender_db_name: null, signed_by: null, keyword: null, date_filter: null, from_at: null, to_at: null, child_status: null, is_exact: false,
      is_main_recipient: false, with_due_date: false, without_due_date: false, last_recipient_added: false, is_parent_not_sent: false, exclude_pending: false, from_prev_years: false, offset: off };
    return { limit, page: pg, statuses, days_left: null, document_type_id: null, internal_doc_type_ids: [], task_document_content: null, journal_id: null, root_document_registration_number: null,
      root_document_sender_number: null, document_number: null, sender_db_name: null, signed_by: null, keyword: null, date_filter: null, from_at: null, to_at: null, sender_user_id: null, child_status: null,
      label_ids: [], doc_label_ids: [], is_exact: false, is_main_recipient: !!mainOnly, with_due_date: false, without_due_date: false, last_recipient_added: false, is_parent_not_sent: false,
      exclude_pending: false, from_prev_years: false, offset: off };
  }
  const edoDay = v => { const t = toMs(v); return t == null ? "" : new Date(t + 5 * 3600000).toISOString().slice(0, 10); };       // a date of the site is a day in Tashkent (UTC+5)
  const edoStr = v => typeof v === "string" ? v.replace(/\s+/g, " ").trim() : "";
  const edoOrg = o => o && typeof o === "object" ? edoStr(o.name_uz || o.name_ru || o.name_uz_lat || o.short_name_uz || o.short_name_ru) : "";
  const edoRef = (section, it) => section === "sent" ? String(it.task_id ?? "") : String(it.task_id ?? "") + "|" + String(it.recipient_id ?? "");
  function edoRow(section, lst, it) {
    let r;
    if (section === "sent") {
      const root = it.root_document || {}, doc = it.document || {}, rec = Array.isArray(it.recipients) ? it.recipients : [];
      const nm = x => { const u = x.recipient_user_json || {}; return edoStr(u.short_name || u.full_name) || edoOrg(x.recipient_db_json); };
      const mains = rec.filter(x => x.is_main).map(nm).filter(Boolean), all = rec.map(nm).filter(Boolean);
      r = { number: edoStr(root.registration_number || doc.registration_number), doc_date: root.document_date || doc.document_date || "", doc_id: edoStr(root.document_number || doc.document_number), sender: "",
        summary: edoStr(root.brief_content || doc.brief_content), main: mains, executors: all.length ? all : mains };
    } else {
      const doc = it.document || {}, root = it.root_document || {}, mains = (Array.isArray(it.main_recipients) ? it.main_recipients : []).map(m => edoStr(m && m.short_name)).filter(Boolean);
      r = { number: edoStr(doc.registration_number), doc_date: doc.document_date || "", doc_id: edoStr(doc.document_number), sender: edoOrg(doc.sender_db_json) || edoOrg(root.sender_db_json), summary: "", main: mains, executors: mains };
    }
    const due = edoDay(pick(it, section === "sent" ? ["due_date"] : ["task_due_date_ms", "due_date"]));
    return Object.assign(r, { ext_id: edoRef(section, it), content: edoStr(it.contents), due, status: lst === "overdue" ? "overdue" : due ? "progress" : "nodue" });
  }
  /* one whole list: page after page until the site's own count (the field `total` of every row) is reached. Whether the site pages by `page` or by `offset` is not assumed:
     if the second page begins with the same task as the first, the other way is tried. */
  async function edoReadList(client, section, lst, { limit = 50, mainOnly = true, sleep, pause = 350, onPage } = {}) {
    const items = [], seen = new Map(); let total = null, style = "page", first = "", dups = 0, noid = 0;
    for (let page = 1; page <= 400; page++) {
      let rows = listOf(await client.call(EDO.paths[section], edoBody(section, lst, page, limit, mainOnly, style)));
      if (page === 2 && rows.length && edoRef(section, rows[0]) === first) {
        if (style === "offset") throw new Error("сайт не отдаёт вторую страницу списка");
        style = "offset"; rows = listOf(await client.call(EDO.paths[section], edoBody(section, lst, page, limit, mainOnly, style)));
        if (rows.length && edoRef(section, rows[0]) === first) throw new Error("сайт не отдаёт вторую страницу списка");
      }
      if (!rows.length) break;
      if (page === 1) first = edoRef(section, rows[0]);
      const t = Number(rows[0].total); if (Number.isFinite(t)) total = t;
      let fresh = 0;
      for (const it of rows) {
        const ref = edoRef(section, it); if (!ref || ref === "|") { noid++; continue; }
        const raw = JSON.stringify(it), prev = seen.get(ref);
        if (prev === undefined) { seen.set(ref, [raw]); fresh++; items.push(edoRow(section, lst, it)); continue; }
        if (prev.includes(raw)) { dups++; continue; }       // the very same row again: the site lists it twice
        prev.push(raw); fresh++; const row = edoRow(section, lst, it); row.ext_id = ref + "#" + prev.length; items.push(row);   // the same ids, another row: a task of its own
      }
      if (onPage) onPage({ page, got: items.length + dups + noid, total });
      if (!fresh || rows.length < limit || (total !== null && items.length + dups + noid >= total)) break;
      if (sleep) await sleep(pause);
    }
    return { items, total: total === null ? items.length : total, dups, noid };
  }
  /* the number of tasks in a read: for «Ижро учун» and the appeals a task can have several rows (one per recipient), the site's `total` counts tasks */
  const edoTasks = items => new Set(items.map(x => String(x.ext_id).split("#")[0].split("|")[0])).size;
  /* a list that has repeated rows is read again with other page sizes until the tasks of all readings are as many as the site counts: the site pages unstably
     (a task seen twice on two pages means another one slipped between them: every reading misses a few other tasks), so the readings are united. */
  async function edoReadChecked(client, section, lst, opts) {
    const first = await edoReadList(client, section, lst, opts);
    if (!first.dups) return Object.assign(first, { found: 0, passes: [first.items.length], tasks: edoTasks(first.items) });
    const all = new Map(first.items.map(x => [x.ext_id, x])); let found = 0; const passes = [first.items.length];
    for (const limit of [30, 40, 25, 35, 45, 20]) {
      if (first.total !== null && edoTasks([...all.values()]) >= first.total) break;
      const again = await edoReadList(client, section, lst, Object.assign({}, opts, { limit })); let added = 0;
      again.items.forEach(x => { if (!all.has(x.ext_id)) { all.set(x.ext_id, x); added++; } });
      passes.push(again.items.length); found += added;
    }
    const items = [...all.values()];
    return Object.assign(first, { items, found, passes, tasks: edoTasks(items) });
  }
  const edoComplete = r => r.tasks >= r.total || (!r.dups && !r.noid && r.items.length >= r.total);
  /* all six lists: each is sent to the platform when it is read completely; a list that failed is left as it was (a half-read list would take tasks off by mistake) */
  async function runEdo({ server, client, onProgress, shouldStop, sleep, limit = 50, pause = 350, mainOnly = true }) {
    const jobs = []; EDO.order.forEach(sec => Object.keys(EDO.lists).forEach(lst => jobs.push({ sec, lst })));
    const out = { lists: [], errors: [], stopped: "" };
    for (let i = 0; i < jobs.length; i++) {
      if (shouldStop && shouldStop()) { out.stopped = "Остановлено вами"; break; }
      const { sec, lst } = jobs[i], label = EDO.names[sec] + " · " + EDO.lists[lst].label;
      if (onProgress) onProgress({ i, n: jobs.length, what: label, got: 0, total: null });
      try {
        let read = null;
        for (let attempt = 0; attempt < 2; attempt++) {          // the list moves while it is read (a task is done): once more before giving up
          read = await edoReadChecked(client, sec, lst, { limit, mainOnly, sleep, pause, onPage: p => { if (onProgress) onProgress({ i, n: jobs.length, what: label, got: p.got, total: p.total }); } });
          if (edoComplete(read)) break;
        }
        if (!edoComplete(read)) throw new Error("собрано " + read.tasks + " задач из " + read.total + " (повторов: " + read.dups + ", без номера: " + read.noid + "; чтений: " + read.passes.join(" / ") + "), список не передан");
        const r = await server("POST", "/api/edo/ingest", { section: sec, list: lst, total: read.items.length, rows: read.items });
        out.lists.push(Object.assign({ section: sec, list: lst, label, site: read.total, dups: read.dups, noid: read.noid, found: read.found, passes: read.passes, tasks: read.tasks }, r));
      } catch (e) {
        if (e instanceof SessionError || e instanceof RateError) { out.stopped = e.message; break; }
        out.errors.push(label + ": " + (e.message || e));
      }
      if (sleep) await sleep(pause);
    }
    return out;
  }
  const edoSummary = r => (r.stopped ? r.stopped + "\n" : "") + r.lists.map(l => `${l.label}: на сайте ${l.site}, новых ${l.created}, обновлено ${l.updated}, ушло ${l.removed}` + (l.dups || l.noid ? ` (повторов строки на сайте: ${l.dups}, без номера: ${l.noid}` + (l.found ? `, при перечитывании найдено ещё: ${l.found}` : "") + (l.passes && l.passes.length > 1 ? `; чтений: ${l.passes.join(" / ")}, разных задач: ${l.tasks}` : "") + ")" : "")).join("\n")
    + (r.errors.length ? "\nНе удалось: " + r.errors.join("; ") : "") + (r.lists.length ? "\nОткройте в платформе раздел EDO." : "");


  /* a call to the platform that failed for a reason that passes (no answer, the connection broke, the server is restarting: 5xx, 429) is repeated; any other answer is final.
     Sending a whole list again is safe: it replaces the same list. */
  async function withRetry(fn, { tries = 3, waits = [3000, 10000], sleep } = {}) {
    let last;
    for (let i = 0; i < tries; i++) {
      try { return await fn(); } catch (e) {
        last = e; if (!e || !e.retryable || i === tries - 1) break;
        await sleep(waits[Math.min(i, waits.length - 1)]);
      }
    }
    if (last && last.retryable) last.message += " (попыток: " + tries + ")";
    throw last;
  }

  const core = { encode, decode, makeClient, withRetry, edoBody, edoRow, edoReadList, edoReadChecked, edoComplete, runEdo, edoSummary, EDO, toMs, listOf, SessionError, RateError, TransientError };
  if (typeof module !== "undefined" && module.exports) { module.exports = core; return; }
  if (typeof GM_xmlhttpRequest === "undefined" || typeof document === "undefined") return;

  /* ───────────── in the browser: the session of the tab, the panel ───────────── */
  const W = typeof unsafeWindow !== "undefined" ? unsafeWindow : window;
  const state = { id: "", year: new Date().getFullYear() };
  try { const sid = String(W.localStorage.getItem("session_id") || "").replace(/^"|"$/g, ""); if (sid) state.id = sid; } catch (e) { /* the site's own requests will tell it */ }
  const pageFetch = W.fetch.bind(W);   // the original, taken before the hook below
  const noteHeaders = h => {
    try {
      const get = n => h instanceof W.Headers ? h.get(n) : Array.isArray(h) ? (h.find(x => String(x[0]).toLowerCase() === n) || [])[1] : h && (h[n] || h[n.replace(/(^|-)(\w)/g, (m, a, b) => a + b.toUpperCase())]);
      const id = get("x-session-id"), yr = get("x-year");
      if (id) state.id = String(id); if (yr) state.year = Number(yr) || state.year;
    } catch (e) { /* the site must never break because of this script */ }
  };
  const ours = url => /^\/api\//.test(String(url)) || /edo\.ijro\.uz\/api\//.test(String(url));
  const origFetch = W.fetch;
  W.fetch = function (input, init) {
    try { const url = typeof input === "string" ? input : input && input.url; if (ours(url)) noteHeaders((init && init.headers) || (input && input.headers)); } catch (e) { /* ignore */ }
    return origFetch.apply(this, arguments);
  };
  try {
    const X = W.XMLHttpRequest.prototype, open = X.open, setH = X.setRequestHeader, send = X.send;
    X.open = function (m, u) { this.__zu = u; this.__zh = {}; return open.apply(this, arguments); };
    X.setRequestHeader = function (k, v) { try { if (this.__zh) this.__zh[String(k).toLowerCase()] = v; } catch (e) { /* ignore */ } return setH.apply(this, arguments); };
    X.send = function (b) { try { if (ours(this.__zu)) noteHeaders(this.__zh); } catch (e) { /* ignore */ } return send.apply(this, arguments); };
  } catch (e) { /* ignore */ }

  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const retryable = msg => Object.assign(new Error(msg), { retryable: true });
  const serverOnce = (method, path, body) => new Promise((resolve, reject) => {
    const key = GM_getValue("zk", "");
    if (!key) return reject(new Error("Нет ключа: нажмите «Ключ…» и вставьте ключ из вкладки «Импорт» раздела EDO платформы."));
    GM_xmlhttpRequest({ method, url: SERVER + path, headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" }, data: body ? JSON.stringify(body) : undefined, timeout: 120000,
      onload: r => { let j = null; try { j = JSON.parse(r.responseText); } catch (e) { /* ignore */ } if (r.status >= 200 && r.status < 300) resolve(j); else { const m = (j && j.error) || "Платформа ответила " + r.status; reject(r.status >= 500 || r.status === 429 ? retryable(m) : new Error(m)); } },
      onerror: () => reject(retryable("Нет связи с платформой " + SERVER)), ontimeout: () => reject(retryable("Платформа не отвечает")) });
  });
  const server = (method, path, body) => withRetry(() => serverOnce(method, path, body), { sleep });
  const client = () => makeClient({ pageFetch, getSession: () => state, apiBase: "https://edo.ijro.uz/api", sleep });

  let stop = false, running = false, edoMain = GM_getValue("main", "1") === "1";      // «Ижро учун»: only the tasks where the person is the main executor (the site's own switch)
  function panel() {
    const host = document.createElement("div");
    host.style.cssText = "position:fixed;left:16px;bottom:16px;z-index:2147483647;font:14px/1.4 system-ui,sans-serif";      // on the left: the collector of the tasks, if it is installed too, keeps the right corner
    const sh = host.attachShadow({ mode: "open" });
    sh.innerHTML = `<style>
      button{font:inherit;cursor:pointer;border:1px solid #cfd6e6;background:#fff;border-radius:10px;padding:8px 12px}button.pri{background:#0f766e;border-color:#0f766e;color:#fff}button:disabled{opacity:.5;cursor:default}
      .fab{box-shadow:0 8px 24px rgba(20,28,60,.25);border-radius:999px;padding:10px 16px;background:#0f766e;color:#fff;border:0}
      .box{display:none;width:340px;background:#fff;color:#151b2e;border:1px solid #e4e8f1;border-radius:14px;box-shadow:0 18px 50px rgba(20,28,60,.3);padding:14px}
      .box.on{display:block}.row{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}.bar{height:8px;background:#eef1f8;border-radius:8px;overflow:hidden;margin:10px 0}.bar i{display:block;height:100%;width:0;background:#0f766e;transition:width .3s}
      .log{max-height:170px;overflow:auto;font-size:12.5px;color:#56607a;white-space:pre-wrap}b{font-weight:600}</style>
      <div class="box" id="box"><b>EDO → дашборд «Задачи»</b>
        <div class="log" id="hint">Читает шесть списков раздела EDO (Ижро учун, Мурожаатлар, Юборилган × не выполнено / выполняется) и обновляет дашборд EDO в платформе. Список целиком заменяет такой же в платформе. На сайте ничего не меняется.</div>
        <div class="bar"><i id="bar"></i></div><div class="log" id="log"></div>
        <div class="row"><button class="pri" id="go">Обновить списки</button><button id="stop" disabled>Стоп</button><button id="key">Ключ…</button><button id="close">Закрыть</button></div>
        <div class="row"><button id="main"></button></div></div>
      <button class="fab" id="fab">⇄ EDO</button>`;
    const $ = id => sh.getElementById(id), log = t => { $("log").textContent = t; };
    $("fab").onclick = () => $("box").classList.toggle("on"); $("close").onclick = () => $("box").classList.remove("on");
    $("key").onclick = () => { const v = prompt("Ключ скрипта EDO (из вкладки «Импорт» раздела EDO платформы):", ""); if (v !== null) { GM_setValue("zk", v.trim()); log(v.trim() ? "Ключ сохранён в этом браузере." : "Ключ удалён."); } };
    const showMain = () => { $("main").textContent = "Ижро учун: " + (edoMain ? "только я основной исполнитель" : "все мои задачи"); };
    $("main").onclick = () => { edoMain = !edoMain; GM_setValue("main", edoMain ? "1" : "0"); showMain(); log(edoMain ? "«Ижро учун»: только задачи, где вы основной исполнитель (как переключатель сайта)." : "«Ижро учун»: все задачи, где вы исполнитель."); };
    showMain();
    $("stop").onclick = () => { stop = true; };
    $("go").onclick = async () => {
      if (running) return; running = true; stop = false; $("go").disabled = true; $("stop").disabled = false; $("bar").style.width = "0"; log("Читаю списки EDO…");
      try {
        const r = await runEdo({ server, client: client(), sleep, shouldStop: () => stop, mainOnly: edoMain, onProgress: p => { $("bar").style.width = Math.round(100 * p.i / p.n) + "%"; log(`Список ${p.i + 1} из ${p.n}: ${p.what}${p.total != null ? " — " + p.got + " из " + p.total : "…"}`); } });
        $("bar").style.width = "100%"; log(edoSummary(r));
      } catch (e) { log("Ошибка: " + e.message); }
      running = false; $("go").disabled = false; $("stop").disabled = true;
    };
    document.documentElement.appendChild(host);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", panel); else panel();
})(typeof globalThis !== "undefined" ? globalThis : this);
