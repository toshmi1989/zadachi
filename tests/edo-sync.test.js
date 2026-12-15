// The EDO part of the browser collector: the questions asked to the site, the way a list is read page by page, the rows handed to the platform.
// Pure (no network): the site is a fake client. Run: node tests/edo-sync.test.js
const core = require("../app/static/edo-sync.user.js");
let fails = 0; const ok = (c, m) => { console.log((c ? "PASS " : "FAIL ") + m); if (!c) fails++; };
const b64 = u8 => Buffer.from(u8).toString("base64");

/* ---- the requests are the ones the site writes itself (captured from the page, no personal data in them) ---- */
const SITE = {
  inbox_all: "3gAepWxpbWl0MqRwYWdlAahzdGF0dXNlc5UBAAIDBKlkYXlzX2xlZnTAsGRvY3VtZW50X3R5cGVfaWTAtWludGVybmFsX2RvY190eXBlX2lkc5C1dGFza19kb2N1bWVudF9jb250ZW50wKpqb3VybmFsX2lkwNkhcm9vdF9kb2N1bWVudF9yZWdpc3RyYXRpb25fbnVtYmVywLtyb290X2RvY3VtZW50X3NlbmRlcl9udW1iZXLAr2RvY3VtZW50X251bWJlcsCuc2VuZGVyX2RiX25hbWXAqXNpZ25lZF9iecCna2V5d29yZMCrZGF0ZV9maWx0ZXLAp2Zyb21fYXTApXRvX2F0wK5zZW5kZXJfdXNlcl9pZMCsY2hpbGRfc3RhdHVzwKlsYWJlbF9pZHOQrWRvY19sYWJlbF9pZHOQqGlzX2V4YWN0wrFpc19tYWluX3JlY2lwaWVudMKtd2l0aF9kdWVfZGF0ZcKwd2l0aG91dF9kdWVfZGF0ZcK0bGFzdF9yZWNpcGllbnRfYWRkZWTCsmlzX3BhcmVudF9ub3Rfc2VudMKvZXhjbHVkZV9wZW5kaW5nwq9mcm9tX3ByZXZfeWVhcnPCpm9mZnNldAA=",
  inbox_main: "3gAepWxpbWl0MqRwYWdlAahzdGF0dXNlc5UBAAIDBKlkYXlzX2xlZnTAsGRvY3VtZW50X3R5cGVfaWTAtWludGVybmFsX2RvY190eXBlX2lkc5C1dGFza19kb2N1bWVudF9jb250ZW50wKpqb3VybmFsX2lkwNkhcm9vdF9kb2N1bWVudF9yZWdpc3RyYXRpb25fbnVtYmVywLtyb290X2RvY3VtZW50X3NlbmRlcl9udW1iZXLAr2RvY3VtZW50X251bWJlcsCuc2VuZGVyX2RiX25hbWXAqXNpZ25lZF9iecCna2V5d29yZMCrZGF0ZV9maWx0ZXLAp2Zyb21fYXTApXRvX2F0wK5zZW5kZXJfdXNlcl9pZMCsY2hpbGRfc3RhdHVzwKlsYWJlbF9pZHOQrWRvY19sYWJlbF9pZHOQqGlzX2V4YWN0wrFpc19tYWluX3JlY2lwaWVudMOtd2l0aF9kdWVfZGF0ZcKwd2l0aG91dF9kdWVfZGF0ZcK0bGFzdF9yZWNpcGllbnRfYWRkZWTCsmlzX3BhcmVudF9ub3Rfc2VudMKvZXhjbHVkZV9wZW5kaW5nwq9mcm9tX3ByZXZfeWVhcnPCpm9mZnNldAA=",
  appeal_all: "3gAapWxpbWl0MqRwYWdlAahzdGF0dXNlc5UBAAIDBKlkYXlzX2xlZnTAsGRvY3VtZW50X3R5cGVfaWTAqmpvdXJuYWxfaWTAtXRhc2tfZG9jdW1lbnRfY29udGVudMDZIXJvb3RfZG9jdW1lbnRfcmVnaXN0cmF0aW9uX251bWJlcsC7cm9vdF9kb2N1bWVudF9zZW5kZXJfbnVtYmVywK9kb2N1bWVudF9udW1iZXLArnNlbmRlcl9kYl9uYW1lwKlzaWduZWRfYnnAp2tleXdvcmTAq2RhdGVfZmlsdGVywKdmcm9tX2F0wKV0b19hdMCsY2hpbGRfc3RhdHVzwKhpc19leGFjdMKxaXNfbWFpbl9yZWNpcGllbnTCrXdpdGhfZHVlX2RhdGXCsHdpdGhvdXRfZHVlX2RhdGXCtGxhc3RfcmVjaXBpZW50X2FkZGVkwrJpc19wYXJlbnRfbm90X3NlbnTCr2V4Y2x1ZGVfcGVuZGluZ8KvZnJvbV9wcmV2X3llYXJzwqZvZmZzZXQA",
};
const same = (name, section, lst, main) => { const got = b64(core.encode(core.edoBody(section, lst, 1, 50, main, "page"))); ok(got === SITE[name], "the request «" + name + "» is byte for byte the one the site sends"); };
same("inbox_all", "inbox", "progress", false); same("inbox_main", "inbox", "progress", true); same("appeal_all", "appeal", "progress", false);
const sentBody = core.edoBody("sent", "overdue", 2, 50, true, "page");
ok(Object.keys(sentBody).length === 30 && sentBody.page === 2 && sentBody.offset === 0 && JSON.stringify(sentBody.statuses) === "[10,12,13,14,11]" && sentBody.from_prev_years === false, "«Юборилган»: the same 30 fields as the site, the second page");
const off = core.edoBody("inbox", "overdue", 3, 50, true, "offset");
ok(off.page === 1 && off.offset === 100, "the offset way: page 1, offset = 100 for the third page");

/* ---- the date inside an extension of MessagePack ---- */
const ext9 = ms => { const d = Buffer.alloc(9); d[0] = 0xcb; d.writeDoubleBE(ms, 1); return Buffer.concat([Buffer.from([0x91, 0xc7, 9, 13]), d]); };
ok(core.decode(ext9(1767657600000))[0] === 1767657600000, "a date written as MessagePack float64 inside the extension (9 bytes) is read as milliseconds");

/* ---- the rows ---- */
const incoming = { task_id: "T1", recipient_id: "R1", contents: "  Содержание   поручения ", task_due_date_ms: "1767657600000", status: 10, total: "1", main_recipients: [{ short_name: "A.A.Alijanov" }, { short_name: "B.B.Karimov" }],
  document: { registration_number: "55-04", document_date: "2026-01-05", document_number: "VW20912277", sender_db_json: { name_uz: "Мактабгача вазирлиги", name_ru: "Министерство" } } };
const r1 = core.edoRow("inbox", "overdue", incoming);
ok(r1.ext_id === "T1|R1" && r1.number === "55-04" && r1.doc_date === "2026-01-05" && r1.doc_id === "VW20912277" && r1.sender === "Мактабгача вазирлиги" && r1.content === "Содержание поручения" && r1.due === "2026-01-06" && r1.status === "overdue" && r1.main.join() === "A.A.Alijanov,B.B.Karimov", "a row of «Ижро учун» becomes a row of the platform");
ok(core.edoRow("inbox", "progress", Object.assign({}, incoming, { task_due_date_ms: null, due_date: null })).status === "nodue" && core.edoRow("inbox", "progress", incoming).status === "progress", "in progress: a task without a term is «no term»");
const appeal = { task_id: "T2", recipient_id: "R2", contents: "x", due_date: 1797033600000, main_recipients: [{ short_name: "M.M.Karimov" }], document: { registration_number: "01/12130", document_date: "2026-12-14", document_number: "BI13663058" }, root_document: { sender_db_json: { name_uz: "Халқ қабулхонаси" } } };
const r2 = core.edoRow("appeal", "progress", appeal);
ok(r2.sender === "Халқ қабулхонаси" && r2.due === "2026-12-12" && r2.number === "01/12130", "an appeal: the sender is from the root document, the term from the date of the task");
const sent = { task_id: "T3", contents: "c", due_date: 1797033600000, root_document: { registration_number: "3086--XDFU", document_date: "2026-12-14", document_number: "QH52789188", brief_content: "Краткое" },
  recipients: [{ is_main: false, recipient_user_json: { short_name: "A.A.Aliyev" } }, { is_main: true, recipient_user_json: { short_name: "S.I.Yuldashov", full_name: "Yuldashov Sanjarbek" } }, { is_main: false, recipient_db_json: { name_uz: "Вазирлик" } }] };
const r3 = core.edoRow("sent", "overdue", sent);
ok(r3.ext_id === "T3" && r3.number === "3086--XDFU" && r3.summary === "Краткое" && r3.main.join() === "S.I.Yuldashov" && r3.executors.join() === "A.A.Aliyev,S.I.Yuldashov,Вазирлик" && r3.due === "2026-12-12", "a row of «Юборилган»: the document is the root one, the main executor is the one marked main");

/* ---- reading a list page by page ---- */
const mk = (n, section = "inbox") => Array.from({ length: n }, (_, i) => ({ task_id: "t" + i, recipient_id: "r" + i, total: String(n), contents: "c" + i, main_recipients: [{ short_name: "A.A.Alijanov" }], document: { registration_number: i + "-05", document_date: "2026-01-01", document_number: "D" + i }, due_date: 1797033600000 }));
const siteWith = (all, how) => { const calls = []; return { calls, call: async (path, body) => { calls.push(JSON.parse(JSON.stringify(body))); const from = how === "offset" ? body.offset : how === "stuck" ? 0 : (body.page - 1) * body.limit; return all.slice(from, from + body.limit); } }; };
(async () => {
  let site = siteWith(mk(120), "page"), r = await core.edoReadList(site, "inbox", "overdue", { limit: 50 });
  ok(r.items.length === 120 && r.total === 120 && site.calls.length === 3 && site.calls.map(c => c.page).join() === "1,2,3", "120 rows are read in three pages of 50");
  site = siteWith(mk(50), "page"); r = await core.edoReadList(site, "inbox", "overdue", { limit: 50 });
  ok(r.items.length === 50 && site.calls.length === 1, "exactly one full page: the count of the site stops the reading, no extra request");
  site = siteWith(mk(130), "offset"); r = await core.edoReadList(site, "inbox", "overdue", { limit: 50 });
  ok(r.items.length === 130 && site.calls.some(c => c.offset === 100), "a site that pages by offset is detected and read to the end");
  site = siteWith(mk(130), "stuck");
  let err = null; try { await core.edoReadList(site, "inbox", "overdue", { limit: 50 }); } catch (e) { err = e; }
  ok(err && /вторую страницу/.test(err.message), "a site that gives the first page again is reported, not read in a loop");
  site = siteWith([], "page"); r = await core.edoReadList(site, "inbox", "overdue", { limit: 50 });
  ok(r.items.length === 0 && r.total === 0, "an empty list is empty");
  const dup = mk(60); dup[55] = dup[3];     // the list moved between two pages: a task is seen twice
  site = siteWith(dup, "page"); r = await core.edoReadList(site, "inbox", "overdue", { limit: 50 });
  ok(r.items.length === 59, "a task seen twice is counted once");

  // the site gives a row twice and the tasks are fewer than the site counts: the list is NOT sent (it would take the missed tasks off the dashboard)
  const rep = mk(60); rep[55] = rep[3]; rep[56] = rep[4];
  let pfr = { posts: [], server: async (m_, path, body) => { pfr.posts.push(body); return { created: body.rows.length, updated: 0, removed: 0, rows: body.rows.length }; } };
  let rr = await core.runEdo({ server: pfr.server, client: { call: async (path, body) => rep.slice((body.page - 1) * body.limit, body.page * body.limit) }, sleep: async () => {}, limit: 50 });
  ok(pfr.posts.length === 0 && rr.errors.length === 6 && /58 задач из 60/.test(rr.errors[0]), "repeats and fewer tasks than the site counts: nothing is sent");
  // the same, but the tasks of the other readings fill the list: it is sent, the repeats are named in the summary
  const real2 = mk(60), shaky2 = { call: async (path, body) => { const L = body.limit, from = (body.page - 1) * L; return L === 50 && body.page === 1 ? real2.slice(0, 49).concat([real2[3]]) : real2.slice(from, from + L); } };
  pfr = { posts: [], server: async (m_, path, body) => { pfr.posts.push(body); return { created: body.rows.length, updated: 0, removed: 0, rows: body.rows.length }; } };
  rr = await core.runEdo({ server: pfr.server, client: shaky2, sleep: async () => {}, limit: 50 });
  ok(rr.errors.length === 0 && pfr.posts[0].rows.length === 60 && pfr.posts[0].total === 60 && rr.lists[0].dups === 1 && rr.lists[0].tasks === 60 && /повторов строки на сайте: 1/.test(core.edoSummary(rr)), "the readings are united: all 60 tasks are sent, the repeat is named in the summary");
  // the same ids but a different row (another document under the same task and recipient): both are kept, the second under its own key
  const var2 = mk(10); var2[7] = Object.assign({}, var2[2], { contents: "another content" });
  site = siteWith(var2, "page"); r = await core.edoReadList(site, "inbox", "overdue", { limit: 50 });
  ok(r.items.length === 10 && r.items.filter(x => x.ext_id === "t2|r2").length === 1 && r.items.filter(x => x.ext_id === "t2|r2#2").length === 1 && r.dups === 0, "the same ids with a different row are two tasks");
  // rows without an id cannot be told apart: they are counted as read and named in the summary
  const noid = mk(10); noid[4] = { total: "10", contents: "no id" };
  site = siteWith(noid, "page"); r = await core.edoReadList(site, "inbox", "overdue", { limit: 50 });
  ok(r.items.length === 9 && r.noid === 1, "a row without an id is counted, not sent");

  // a site that pages unstably: with a page of 50 a task is seen twice and another one is missed; with a page of 30 the list is right. The second reading brings the missed task back.
  const real = mk(120); const shaky = { call: async (path, body) => { const L = body.limit, from = (body.page - 1) * L; let rows = real.slice(from, from + L); if (L === 50 && body.page === 2) rows = [real[49]].concat(real.slice(51, 100)); return rows; } };
  let chk = await core.edoReadChecked(shaky, "inbox", "overdue", { limit: 50 });
  ok(chk.items.length === 120 && chk.dups === 1 && chk.found === 1, "a task that slipped between two pages is found by the second reading (" + chk.items.length + ")");
  // a repeat that stays a repeat: the other reading finds nothing new
  const stable = mk(60); stable[55] = stable[3]; let calls0 = 0;
  chk = await core.edoReadChecked({ call: async (p_, b) => { calls0++; return stable.slice((b.page - 1) * b.limit, b.page * b.limit); } }, "inbox", "overdue", { limit: 50 });
  ok(chk.items.length === 59 && chk.found === 0 && chk.dups >= 1, "a repeat of the site itself stays a repeat; nothing is added");
  // a list without repeats is read once
  calls0 = 0; await core.edoReadChecked({ call: async (p_, b) => { calls0++; return mk(60).slice((b.page - 1) * b.limit, b.page * b.limit); } }, "inbox", "overdue", { limit: 50 });
  ok(calls0 === 2, "no repeats: no second reading");

  /* ---- all six lists ---- */
  const sleep = async () => {};
  const platform = () => { const posts = []; return { posts, server: async (method, path, body) => { posts.push({ method, path, body }); return { created: body.rows.length, updated: 0, removed: 0, rows: body.rows.length }; } }; };
  const bySection = { inbox: { overdue: 4, progress: 3 }, appeal: { overdue: 2, progress: 2 }, sent: { overdue: 1, progress: 5 } };
  const router = (fail) => ({ call: async (path, body) => {
    const section = Object.keys(core.EDO.paths).find(k => core.EDO.paths[k] === path), lst = body.statuses[0] === 10 ? "overdue" : "progress";
    if (fail && fail(section, lst)) throw new Error("сайт не ответил");
    return mk(bySection[section][lst]).slice((body.page - 1) * body.limit, body.page * body.limit);
  } });
  let pf = platform(), res = await core.runEdo({ server: pf.server, client: router(), sleep });
  ok(res.errors.length === 0 && res.lists.length === 6 && pf.posts.length === 6 && pf.posts.every(p => p.method === "POST" && p.path === "/api/edo/ingest"), "six lists are sent to the platform");
  ok(pf.posts.map(p => p.body.section + "/" + p.body.list + ":" + p.body.rows.length + "/" + p.body.total).join(" ") === "inbox/overdue:4/4 inbox/progress:3/3 appeal/overdue:2/2 appeal/progress:2/2 sent/overdue:1/1 sent/progress:5/5", "each list goes with the site's own total");
  pf = platform(); res = await core.runEdo({ server: pf.server, client: router((s, l) => s === "appeal" && l === "overdue"), sleep });
  ok(res.errors.length === 1 && /Мурожаатлар/.test(res.errors[0]) && pf.posts.length === 5 && !pf.posts.some(p => p.body.section === "appeal" && p.body.list === "overdue"), "a list that could not be read is not sent; the others are");
  pf = platform(); res = await core.runEdo({ server: pf.server, client: { call: async () => { throw new core.SessionError("Сессия закончилась"); } }, sleep });
  ok(res.stopped === "Сессия закончилась" && pf.posts.length === 0 && /Сессия/.test(core.edoSummary(res)), "an ended session stops the run at once");
  let n = 0; pf = platform(); res = await core.runEdo({ server: pf.server, client: router(), sleep, shouldStop: () => ++n > 2 });
  ok(res.stopped === "Остановлено вами" && pf.posts.length === 2, "the stop button is obeyed between lists");
  // a list that is longer than what was read (rows are fewer than the site's total) is retried once and then NOT sent
  const short = { call: async (path, body) => (body.page === 1 ? mk(10).map(x => Object.assign(x, { total: "12" })) : []) };
  pf = platform(); res = await core.runEdo({ server: pf.server, client: short, sleep });
  ok(pf.posts.length === 0 && res.errors.length === 6 && /10 задач из 12/.test(res.errors[0]), "fewer rows than the site counts: nothing is sent");
  console.log(fails ? "\nFAILED: " + fails : "\nALL PASS");
  process.exit(fails ? 1 : 0);
})();
