// The EDO dashboard in the browser: the matrix, the filters, the list behind a number, the import page, the settings, the roles and the Uzbek texts.
// Needs the app on BASE with the six EDO files loaded (tests/e2e/edo-seed.py does it from the folder with the files) and an administrator with the password secret123.
const { chromium } = require("playwright");
const BASE = process.env.BASE || "http://localhost:8792", OUT = process.env.OUT || "/tmp/zrun/shots";
let fails = 0; const ok = (c, m) => { console.log((c ? "PASS " : "FAIL ") + m); if (!c) fails++; };
const login = async (p, user, pw) => { await p.goto(BASE + "/login"); await p.click("#to-manual").catch(() => {}); await p.fill("#login", user); await p.fill("#pw2", pw); await p.click("#s-manual button.btn"); await p.waitForSelector("#tabs a, #bottom a", { state: "attached" }); };
(async () => {
  const b = await chromium.launch(); const errs = [];
  const mk = async (lang, w) => { const c = await b.newContext({ storageState: { cookies: [], origins: [{ origin: BASE, localStorage: [{ name: "lang", value: lang }] }] }, viewport: { width: w || 1400, height: 1000 } }); const p = await c.newPage();
    p.on("pageerror", e => errs.push(e.message)); p.on("console", m => { if (m.type() === "error") errs.push(m.text()); }); return p; };
  const p = await mk("ru");
  await login(p, "admin", "secret123");
  ok(await p.locator('#tabs a[data-r="edo"]').count() === 1, "the administrator has EDO in the menu");
  await p.goto(BASE + "/#/edo?section=sent"); await p.waitForSelector("#e-table tbody tr", { timeout: 8000 }); await p.waitForTimeout(500);
  const num = async sel => +(await p.locator(sel).first().textContent()).replace(/\D/g, "");
  const total = await num("#e-kpi .dk:nth-child(1) .v"), over = await num("#e-kpi .dk.no .v"), prog = await num("#e-kpi .dk.pg .v"), nod = await num("#e-kpi .dk.nd .v");
  ok(total > 0 && total === over + prog + nod, `four tiles add up: ${total} = ${over} + ${prog} + ${nod}`);
  ok((await p.locator("#e-table thead th").count()) >= 4 && /Все задачи раздела/.test(await p.textContent("#e-table tbody tr.total")), "a column for every type of the document and the row of all tasks");
  const fit = await p.evaluate(() => { const w = document.querySelector(".tablewrap"); return [w.scrollWidth, w.clientWidth, document.documentElement.scrollWidth, innerWidth]; });
  ok(fit[0] <= fit[1] + 1 && fit[2] <= fit[3], `the table fits the page without sideways scroll (${fit})`);
  ok((await p.locator("#e-table tr.grp").count()) >= 2 && /не из списка сотрудников/.test(await p.textContent("#e-table")), "departments as groups; the executors that are not in the staff list are shown apart");
  /* a number opens exactly its list */
  const chip = p.locator("#e-table tbody tr.r:not(.total):not(.grp) button.n.no").first(); const n = +(await chip.textContent());
  await chip.click(); await p.waitForSelector(".edo-modal tbody tr");
  const modalRows = await p.locator(".edo-modal tbody tr").count();
  ok(modalRows === n && (await p.locator(".edo-modal .edo-s.no").count()) === n && !(await p.textContent(".edo-modal")).includes("В работе"), `the list behind the number has exactly its ${n} overdue tasks`);
  await p.keyboard.press("Escape"); await p.waitForTimeout(500);
  /* the filter of the status changes the numbers */
  await p.click('#e-st button[data-v="overdue"]'); await p.waitForTimeout(200);
  ok((await p.locator("#e-table button.n.pg, #e-table button.n.nd").count()) === 0 && (await p.locator("#e-table button.n.no").count()) > 0, "the status filter leaves only the overdue numbers");
  await p.click('#e-st button[data-v=""]');
  await p.fill("#e-q", "xalilov"); await p.waitForTimeout(200);
  ok((await p.locator("#e-table tbody tr.r:not(.total):not(.grp)").count()) === 1, "the search finds one employee");
  await p.fill("#e-q", "");
  await p.click('#e-who button[data-v="all"]'); await p.waitForTimeout(500);
  ok(/каждого из исполнителей/.test(await p.textContent("#e-help")) && (await num("#e-kpi .dk:nth-child(1) .v")) === total, "all the executors: the total of tasks stays the same");
  await p.click('#e-sec button[data-v="appeal"]'); await p.waitForTimeout(600);
  ok(/Мурожаат/.test(await p.textContent("#e-sec .seg button.on")) && (await p.locator("#e-table thead th").count()) >= 3, "the other section is drawn");
  await p.screenshot({ path: OUT + "/80-edo.png", fullPage: true });
  /* import + settings */
  await p.goto(BASE + "/#/edo?tab=import"); await p.waitForSelector(".edo-slot");
  ok(await p.locator(".edo-slot").count() === 6 && await p.locator(".edo-slot input[type=file]").count() === 6, "six places for the six files");
  await p.goto(BASE + "/#/edo?tab=settings"); await p.waitForSelector("#s-types .edo-edit");
  ok(/XDFU/.test(await p.$eval("#s-types", e => [...e.querySelectorAll("input")].map(i => i.value).join(" "))) && await p.locator("#p-det").count() === 1, "the dictionary of the codes and the staff are on the settings");
  /* the phone */
  const ph = await mk("ru", 390); await login(ph, "admin", "secret123"); await ph.goto(BASE + "/#/edo?section=inbox"); await ph.waitForSelector("#e-table tbody tr"); await ph.waitForTimeout(400);
  ok(await ph.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "no horizontal page scroll on the phone");
  /* Uzbek: the texts of the page are translated, the data is not */
  const uz = await mk("uz"); await login(uz, "admin", "secret123"); await uz.goto(BASE + "/#/edo?section=sent"); await uz.waitForSelector("#e-table tbody tr"); await uz.waitForTimeout(500);
  const t = await uz.textContent("#view");
  ok(/ҳар бир ходимда/.test(t) && /Топшириқсиз ходимларни/.test(t) && !/Показывать сотрудников/.test(t) && !/Чьи задачи/.test(t), "Uzbek: the page is translated");
  ok(/Xizmatda foydalanish uchun/.test(t) && /Муддатсиз|Муддати ўтган/.test(t), "Uzbek: the names of the types stay as in the dictionary");
  await uz.goto(BASE + "/#/edo?tab=import"); await uz.waitForSelector(".edo-slot"); await uz.waitForTimeout(300);
  ok(/Excel файлини танлаш/.test(await uz.textContent("#view")) && !/Выбрать файл/.test(await uz.textContent("#view")), "Uzbek: the import page is translated");
  ok(errs.length === 0, "no JS errors" + (errs.length ? ": " + errs.slice(0, 3).join(" | ") : ""));
  console.log(fails ? `\n${fails} FAILED` : "\nALL PASS"); await b.close(); process.exit(fails ? 1 : 0);
})();
