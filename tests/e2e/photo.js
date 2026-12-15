// The photo of a person in the browser: the dialog on the page Users (choose, move, zoom, save, delete), the avatars of the platform and the card of the EDO dashboard.
// Needs the app on BASE with the six EDO files loaded (tests/e2e/edo-seed.py) and an administrator with the password secret123; PIC is a picture file (any PNG or JPEG).
const { chromium } = require("playwright");
const BASE = process.env.BASE || "http://localhost:8792", OUT = process.env.OUT || "/tmp/zrun/shots", PIC = process.env.PIC || "/tmp/zrun/photo.png";
let fails = 0; const ok = (c, m) => { console.log((c ? "PASS " : "FAIL ") + m); if (!c) fails++; };
const login = async (p, user, pw) => { await p.goto(BASE + "/login"); await p.click("#to-manual").catch(() => {}); await p.fill("#login", user); await p.fill("#pw2", pw); await p.click("#s-manual button.btn"); await p.waitForSelector("#tabs a, #bottom a", { state: "attached" }); };
(async () => {
  const b = await chromium.launch(); const errs = [];
  const mk = async (lang, w) => { const c = await b.newContext({ storageState: { cookies: [], origins: [{ origin: BASE, localStorage: [{ name: "lang", value: lang }, { name: "edo.view", value: JSON.stringify({ view: "cards", group: false }) }] }] }, viewport: { width: w || 1400, height: 1000 } }); const p = await c.newPage();
    p.on("pageerror", e => errs.push(e.message)); p.on("console", m => { if (m.type() === "error") errs.push(m.text()); }); return p; };
  const p = await mk("ru"); await login(p, "admin", "secret123");
  const login_ = "ph.e2e";
  const have = (await (await p.request.get(BASE + "/api/users")).json()).items.find(u => u.login === login_);
  if (!have) { const r = await p.request.post(BASE + "/api/users", { data: { name: "Xalilov Shahzod Baxtiyor o'g'li", login: login_, password: "Passw0rd-e2e", role: "user" } }); ok(r.ok(), "a user with the name of an employee of the EDO list is created"); }
  await p.goto(BASE + "/#/users"); await p.waitForSelector(".ucard");
  const card = p.locator(".ucard", { hasText: login_ });
  ok(await card.locator(".av.ph").count() === 0, "no photo yet: the initials");
  await card.locator('[data-a="photo"]').click(); await p.waitForSelector("#ph-file", { state: "attached" });
  ok(await p.locator("#ph-save").isDisabled() && await p.locator("#ph-cv").isHidden(), "the dialog opens empty: «Сохранить» is off until a picture is chosen");
  await p.setInputFiles("#ph-file", PIC); await p.waitForSelector("#ph-cv", { state: "visible" });
  ok(await p.locator("#ph-save").isEnabled() && await p.locator("#ph-zw").isVisible(), "a picture is chosen: the frame and the zoom appear, «Сохранить» is on");
  const px = async () => p.evaluate(() => { const c = document.getElementById("ph-cv"), d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data; let s = 0; for (let i = 0; i < d.length; i += 40) s += d[i] + d[i + 1] + d[i + 2]; return s; });
  const before = await px(); const bb = await p.locator("#ph-cv").boundingBox();
  await p.fill("#ph-zoom", "2"); await p.dispatchEvent("#ph-zoom", "input");
  await p.mouse.move(bb.x + 120, bb.y + 120); await p.mouse.down(); await p.mouse.move(bb.x + 170, bb.y + 150, { steps: 5 }); await p.mouse.up();
  ok((await px()) !== before, "zoom and drag change what is in the frame");
  await p.screenshot({ path: OUT + "/90-photo-dialog.png" });
  await p.click("#ph-save"); await p.waitForSelector(".ucard .av.ph img", { timeout: 8000 });
  ok(await card.locator(".av.ph img").count() === 1, "after «Сохранить» the avatar of the card is the photo");
  const size = await p.evaluate(async () => { const u = document.querySelector(".ucard .av.ph img").src; const r = await fetch(u); const bl = await r.blob(); const im = await createImageBitmap(bl); return [bl.size, im.width, im.height, bl.type, r.headers.get("cache-control")]; });
  ok(size[1] === 360 && size[2] === 360 && size[0] < 120 * 1024 && size[3] === "image/jpeg" && /max-age/.test(size[4]), `a ready square JPEG of ${size[1]}x${size[2]}, ${Math.round(size[0] / 1024)} KB, cached by the browser`);
  /* the card of the EDO dashboard */
  await p.goto(BASE + "/#/edo?section=sent"); await p.waitForSelector(".edo-card");
  const withPhoto = p.locator(".edo-card", { hasText: "Xalilov" });
  await withPhoto.locator(".edo-av.ph img").waitFor({ timeout: 5000 });
  await p.waitForFunction(() => { const i = document.querySelector(".edo-card .edo-av.ph img"); return i && i.complete; }, null, { timeout: 5000 }).catch(() => {});
  ok(await p.locator(".edo-card .edo-av.ph img").count() === 1 && await withPhoto.locator(".edo-av.ph img").evaluate(i => i.complete && i.naturalWidth > 0), "the card of that employee in the EDO dashboard shows the photo; the others keep the initials");
  await withPhoto.screenshot({ path: OUT + "/91-photo-card.png" });
  /* the phone and Uzbek */
  const ph = await mk("ru", 390); await login(ph, "admin", "secret123"); await ph.goto(BASE + "/#/users"); await ph.waitForSelector(".ucard");
  await ph.locator(".ucard", { hasText: login_ }).locator('[data-a="photo"]').click(); await ph.waitForSelector("#ph-file", { state: "attached" });
  ok(await ph.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.querySelector("#ph-cv").getBoundingClientRect().right <= innerWidth), "the dialog fits the phone");
  await ph.screenshot({ path: OUT + "/92-photo-phone.png" });
  const uz = await mk("uz"); await login(uz, "admin", "secret123"); await uz.goto(BASE + "/#/users"); await uz.waitForSelector(".ucard");
  await uz.locator(".ucard", { hasText: login_ }).locator('[data-a="photo"]').click(); await uz.waitForSelector("#ph-file", { state: "attached" }); await uz.waitForTimeout(300);
  const t = await uz.textContent(".modal"); ok(/Ходим сурати/.test(t) && /Суратни ўчириш/.test(t) && !/Выбрать|Масштаб.*Выбер/.test(t), "Uzbek: the dialog is translated");
  /* seen by the others, deleted */
  const other = await mk("ru"); await login(other, login_, "Passw0rd-e2e"); await other.goto(BASE + "/#/dashboard"); await other.waitForTimeout(800);
  ok(await other.locator("#me-av.ph img, .av.ph img").count() > 0, "the person himself sees his photo in the header");
  await p.goto(BASE + "/#/users"); await p.waitForSelector(".ucard");
  await p.locator(".ucard", { hasText: login_ }).locator('[data-a="photo"]').click(); await p.waitForSelector("#ph-del"); await p.click("#ph-del");
  await p.waitForFunction(l => ![...document.querySelectorAll(".ucard")].find(c => c.textContent.includes(l)).querySelector(".av.ph"), login_, { timeout: 5000 });
  ok(true, "the photo is deleted: the initials are back");
  /* an employee of the EDO list who is not a user of the platform: the photo is loaded on the settings of the EDO */
  ok(await p.evaluate(() => getComputedStyle(document.querySelector(".av.lg:not(.ph)") || document.body).display) !== "inline-flex", "the initials in the big avatars are centered (the legend class .lg does not take them)");
  await p.goto(BASE + "/#/edo?tab=settings"); await p.waitForSelector("#p-det"); await p.click("#p-det summary");
  const row = p.locator("#s-people tbody tr", { has: p.locator('input[value*="NASIROVA" i]') }).first();
  ok(await row.locator(".ph-mini").count() === 1 && await row.locator(".ph-mini .av.ph").count() === 0, "every row of the staff has a button with the avatar; no photo yet");
  await row.locator(".ph-mini").click(); await p.waitForSelector("#ph-file", { state: "attached" });
  await p.setInputFiles("#ph-file", PIC); await p.waitForSelector("#ph-cv", { state: "visible" }); await p.click("#ph-save");
  await p.waitForSelector("#s-people .ph-mini .av.ph img", { timeout: 8000 });
  ok(await p.locator("#s-people .ph-mini .av.ph img").count() === 1, "the photo is saved: the row shows it");
  await p.goto(BASE + "/#/edo?section=sent"); await p.waitForSelector(".edo-card");
  const nas = p.locator(".edo-card", { hasText: "Nasirova" }); await nas.locator(".edo-av.ph img").waitFor({ timeout: 5000 });
  ok(await nas.locator(".edo-av.ph img").evaluate(i => i.complete && i.naturalWidth > 0 || new Promise(r => { i.onload = () => r(i.naturalWidth > 0); setTimeout(() => r(false), 3000); })), "the card of the employee without an account shows the photo");
  await p.goto(BASE + "/#/edo?tab=settings"); await p.waitForSelector("#p-det"); await p.click("#p-det summary");
  const row2 = p.locator("#s-people tbody tr", { has: p.locator('input[value*="NASIROVA" i]') }).first(); await row2.locator(".ph-mini").click(); await p.waitForSelector("#ph-del"); await p.click("#ph-del");
  await p.waitForFunction(() => !document.querySelector("#s-people .ph-mini .av.ph"), null, { timeout: 5000 });
  ok(true, "the photo is deleted: the initials are back");
  ok(errs.length === 0, "no JS errors" + (errs.length ? ": " + errs.slice(0, 3).join(" | ") : ""));
  console.log(fails ? `\n${fails} FAILED` : "\nALL PASS"); await b.close(); process.exit(fails ? 1 : 0);
})();
