"use strict";
/* The EDO dashboard (edo.ijro.uz): who of the employees has how many tasks of which type of the document.
   It lives apart from the dashboard of the tasks: its own page (#/edo), its own API (/api/edo), its own tables.
     «Дашборд»    the matrix employee × type of the document, for each of the three lists of the site
     «Импорт»     six Excel files (three lists × not done / in progress): every file is the whole list as it is now
     «Настройки»  the meaning of the codes of the documents, the list of the staff, clearing the data */

const EDO_SECTIONS = [["inbox", "Ижро учун", "Что пришло на исполнение руководителю"], ["appeal", "Мурожаатлар", "Обращения граждан"], ["sent", "Юборилган", "Что руководитель поручил сотрудникам"]];
const EDO_LISTS = [["overdue", "Не выполнено", "Бажарилмаган"], ["progress", "Выполняется", "Бажарилмоқда"]];
const EDO_LINKS = { "inbox/overdue": "https://edo.ijro.uz/workflow/inbox/for-execution/search?status=overdue", "inbox/progress": "https://edo.ijro.uz/workflow/inbox/for-execution/search?status=in_progress",
  "appeal/overdue": "https://edo.ijro.uz/workflow/inbox/for-appeal/search?status=overdue", "appeal/progress": "https://edo.ijro.uz/workflow/inbox/for-appeal/search?status=in_progress" };
const EDO_ST = { overdue: ["Просрочено", "no"], progress: ["В работе", "pg"], nodue: ["Без срока", "nd"] };
const edoStamp = v => v ? v.slice(8, 10) + "." + v.slice(5, 7) + "." + v.slice(0, 4) + " " + v.slice(11, 16) : "";
const edoDate = v => v ? v.slice(8, 10) + "." + v.slice(5, 7) + "." + v.slice(0, 4) : "";
/* «XALILOV SHAHZOD BAXTIYOR O‘G‘LI» -> «Xalilov Shahzod Baxtiyor o‘g‘li»; «M.M.Karimov» and the names of organizations stay as they are */
const edoName = n => /^[^a-z]*$/.test(n) && n.includes(" ") ? n.toLowerCase().replace(/(^|[\s-])(\S)/g, (m, a, b) => a + b.toUpperCase()).replace(/ O‘g‘li| O'g'li| Qizi/g, s => s.toLowerCase()) : n;

routes.edo = async function (page, params) {
  const admin = isAdmin();
  const tabs = [["dash", "Дашборд", "dash"]].concat(admin ? [["import", "Импорт", "upload"], ["settings", "Настройки", "gear"]] : []);
  let tab = tabs.some(t => t[0] === params.tab) ? params.tab : "dash";
  page.innerHTML = `<div class="pagehead rise" style="--i:0"><div><h1>EDO</h1><p>Задачи с edo.ijro.uz: сколько и каких задач у каждого сотрудника</p></div></div>
    <section class="card rise dboard edo" style="--i:1"><div class="dtabs" role="tablist">${tabs.map(t => `<button type="button" role="tab" class="dtab" data-t="${t[0]}">${icon(t[2])}${t[1]}</button>`).join("")}</div><div id="edo-body"></div></section>`;
  const body = $("#edo-body", page);
  const paint = async () => {
    $$(".dtab", page).forEach(b => b.classList.toggle("on", b.dataset.t === tab));
    body.innerHTML = '<div class="skel" style="height:240px"></div>';
    try { await ({ dash: edoDash, import: edoImport, settings: edoSettings })[tab](body, params); } catch (e) { body.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  };
  $$(".dtab", page).forEach(b => b.onclick = () => { tab = b.dataset.t; history.replaceState(null, "", "#/edo?tab=" + tab); paint(); });
  await paint();
};
routes.edo.title = "EDO";

/* ───────────────────────── the dashboard ───────────────────────── */
async function edoDash(box, params) {
  const admin = isAdmin();
  const saved = (() => { try { return JSON.parse(localStorage.getItem("edo.view") || "{}"); } catch (e) { return {}; } })();
  const st = { section: EDO_SECTIONS.some(s => s[0] === (params.section || saved.section)) ? (params.section || saved.section) : "inbox",
    status: ["overdue", "progress", "nodue"].includes(saved.status) ? saved.status : "", q: "", empty: !!saved.empty,
    view: saved.view === "cards" ? "cards" : "matrix", sort: ["over", "total", "name"].includes(saved.sort) ? saved.sort : "over", group: saved.group === true };
  const keep = () => { try { localStorage.setItem("edo.view", JSON.stringify({ section: st.section, status: st.status, empty: st.empty, view: st.view, sort: st.sort, group: st.group })); } catch (e) { /* not kept */ } };
  let M = null;
  box.innerHTML = `<div class="dtools edo-tools"><div id="e-sec"></div><div class="ctl edo-view"><span>Вид:</span><div id="e-view"></div></div></div>
    <section class="dkpis edo-kpis" id="e-kpi"></section>
    <div class="dtools"><input type="search" id="e-q" placeholder="Найти сотрудника…" aria-label="Найти сотрудника"><div class="ctl"><span>Статус:</span><div id="e-st"></div></div>
      <label class="switchrow" style="margin:0"><input type="checkbox" id="e-empty"><span>Показывать сотрудников без задач</span></label>
      <div class="ctl" id="e-sortw"><span>Сортировка:</span><div id="e-sort"></div></div><label class="switchrow" id="e-grpw" style="margin:0"><input type="checkbox" id="e-grp"><span>По отделам</span></label></div>
    <p class="dhelp" id="e-help"></p>
    <div class="tablewrap"><table class="dbt um edo-table" id="e-table"></table></div>
    <div class="edo-cards" id="e-cards" hidden></div>
    <div id="e-note"></div>`;
  $("#e-sec", box).appendChild(seg(EDO_SECTIONS.map(s => [s[0], s[1]]), st.section, v => { st.section = v; keep(); load(); }));
  $("#e-st", box).appendChild(seg([["", "Все"], ["overdue", "Просрочено"], ["progress", "В работе"], ["nodue", "Без срока"]], st.status, v => { st.status = v; keep(); draw(); }));
  $("#e-view", box).appendChild(seg([["matrix", "Матрица"], ["cards", "Карточки"]], st.view, v => { st.view = v; keep(); draw(); }));
  $("#e-sort", box).appendChild(seg([["over", "Просрочено"], ["total", "Всего"], ["name", "Имя"]], st.sort, v => { st.sort = v; keep(); draw(); }));
  $("#e-grp", box).checked = st.group;
  $("#e-grp", box).onchange = e => { st.group = e.target.checked; keep(); draw(); };
  $("#e-empty", box).checked = st.empty;
  $("#e-empty", box).onchange = e => { st.empty = e.target.checked; keep(); draw(); };
  $("#e-q", box).oninput = e => { st.q = e.target.value.trim().toLowerCase(); draw(); };

  const pick = (c, status) => !c ? 0 : status === "overdue" ? c.o : status === "progress" ? c.p : status === "nodue" ? c.n : c.t;
  const bar = c => { const s = c.t; return `<span class="bar" aria-hidden="true">${s ? [[c.o, "no"], [c.p, "pg"], [c.n, "nd"]].filter(x => x[0] > 0).map(x => `<i class="${x[1]}" style="width:${(100 * x[0] / s).toFixed(2)}%"></i>`).join("") : ""}</span>`; };
  const attrs = a => Object.entries(a).filter(([, v]) => v !== undefined && v !== "").map(([k, v]) => `data-${k}="${esc(v)}"`).join(" ");

  /* one cell: the number of tasks, a bar of the statuses and a button for each status that is there */
  function cell(c, a, tip) {
    if (!c || !pick(c, st.status)) return `<td class="dc z"><span class="dash">—</span></td>`;
    const chips = (st.status ? [st.status] : ["overdue", "progress", "nodue"]).filter(s => pick(c, s)).map(s => `<button type="button" class="n ${EDO_ST[s][1]}" ${attrs({ ...a, st: s })} data-tip="${esc(tip)}: ${esc(EDO_ST[s][0].toLowerCase())} ${pick(c, s)}">${pick(c, s)}</button>`).join("");
    return `<td class="dc"><span class="cl"><button type="button" class="pc edo-tot" ${attrs({ ...a, st: st.status })} data-tip="${esc(tip)}: открыть список">${pick(c, st.status)}</button></span>${st.status ? "" : bar(c)}<span class="cnt">${chips}</span></td>`;
  }
  function kpis() {
    const T = M.totals, sec = EDO_SECTIONS.find(s => s[0] === st.section);
    const k = (cls, label, n, sub, status) => `<button type="button" class="dk ${cls}" data-go="${status}"><span class="go">открыть список →</span><span class="l">${label}</span><b class="v">${n}</b><small>${sub}</small></button>`;
    $("#e-kpi", box).innerHTML = k("", "Всего задач", T.t, esc(sec[2]), "") + k("no", "Просрочено", T.o, T.t ? Math.round(100 * T.o / T.t) + "% от всех" : "—", "overdue")
      + k("pg", "В работе", T.p, T.t ? Math.round(100 * T.p / T.t) + "% от всех" : "—", "progress") + k("nd", "Без срока", T.n, "муддати белгиланмаган", "nodue");
    $$("#e-kpi .dk", box).forEach(b => b.onclick = () => openList({ status: b.dataset.go }, "Все сотрудники"));
  }
  function draw() {
    const T = M.totals, cardsOn = st.view === "cards";
    $(".tablewrap", box).hidden = cardsOn; $("#e-cards", box).hidden = !cardsOn; $("#e-sortw", box).hidden = !cardsOn; $("#e-grpw", box).hidden = !cardsOn;
    if (!T.t) {
      $("#e-table", box).innerHTML = ""; $("#e-cards", box).innerHTML = ""; $("#e-help", box).innerHTML = "";
      $("#e-note", box).innerHTML = `<div class="card empty" style="margin-top:14px"><div class="big">📋</div><h2 style="justify-content:center">В этом разделе задач пока нет</h2><p>${admin ? "Для загрузки файлов Excel откройте вкладку <a href=\"#/edo?tab=import\">Импорт</a>, там шесть полей по спискам." : "Данные загружает администратор."}</p></div>`;
      return;
    }
    $("#e-help", box).innerHTML = "Задача относится к сотруднику из колонки «Асосий ижрочи» файла. Основные исполнители не из нашей структуры собраны в одну строку внизу. Тип документа берётся из кода после номера (05 — Vazirlik va idoralar). Нажмите на число: откроется список именно этих задач.";
    if (cardsOn) {
      $("#e-help", box).innerHTML = "Карточка — один сотрудник: сколько у него задач, как они распределены по статусам и какие типы документов преобладают. Нажмите на число или на тип: откроется список именно этих задач. Кольцо вокруг аватарки — доли статусов: красное — просрочено, синее — в работе, серое — без срока. Полоска слева показывает риск: зелёная — просрочек нет, жёлтая — есть, красная — 30% и больше.";
      note(drawCards()); return;
    }
    const cols = M.types;
    const head = `<thead><tr><th>Сотрудник</th>${cols.map(t => `<th data-tip="${esc(t.code === "~" ? "Код не расшифрован или номер без кода" : "Код " + t.code)}">${t.code === "~" ? "Прочие" : `<span data-notr>${esc(t.name)}</span>`}</th>`).join("")}<th class="sumc">Всего</th></tr></thead>`;
    const total = `<tr class="r total"><td><div class="um-n"><span class="chev off"></span><span class="pname-t"><b>Все задачи раздела</b></span><small class="rt">без повторов</small></div></td>${cols.map(t => cell(M.by_type[t.code], { t: t.code }, "Все задачи · " + t.name)).join("")}${cell(M.totals, {}, "Все задачи").replace('class="dc', 'class="dc sumc')}</tr>`;
    let rows = "", shown = 0;
    M.groups.forEach(g => {
      const list = g.rows.filter(r => (st.empty || r.sum.t) && (!st.q || r.name.toLowerCase().includes(st.q) || edoName(r.name).toLowerCase().includes(st.q)));
      if (!list.length) return;
      rows += `<tr class="r grp"><td colspan="${cols.length + 2}">${g.name ? `<span data-notr>${esc(g.name)}</span>` : "Без отдела"}<small>${list.length}</small></td></tr>`;
      list.forEach(r => {
        shown++;
        rows += `<tr class="r"><td><div class="um-n"><span class="chev off"></span><span class="pname-t" data-notr title="${esc(r.name)}">${esc(edoName(r.name))}</span></div></td>${cols.map(t => cell(r.cells[t.code], { p: r.key, t: t.code }, edoName(r.name) + " · " + t.name)).join("")}${cell(r.sum, { p: r.key }, edoName(r.name)).replace('class="dc', 'class="dc sumc')}</tr>`;
      });
    });
    const R = M.rest;                                                                 // everybody who is not in our structure (or has no main executor): one line
    if (R && R.sum.t && !st.q) rows += `<tr class="r grp"><td colspan="${cols.length + 2}">Не наша структура</td></tr><tr class="r rest"><td><div class="um-n"><span class="chev off"></span><span class="pname-t">Остальные исполнители</span><small class="rt">${R.people ? "исполнителей: " + R.people : "без основного исполнителя"}</small></div></td>${cols.map(t => cell(R.cells[t.code], { p: "x", t: t.code }, "Остальные исполнители · " + t.name)).join("")}${cell(R.sum, { p: "x" }, "Остальные исполнители").replace('class="dc', 'class="dc sumc')}</tr>`;
    $("#e-table", box).innerHTML = head + `<tbody>${total}${rows}</tbody>`;
    note(shown);
  }
  function note(shown) {
    const unk = M.unknown_codes;
    const loaded = EDO_LISTS.map(l => `${l[1]}: ${M.loaded[l[0]].rows ? `<b>${M.loaded[l[0]].rows}</b>, загружено ${edoStamp(M.loaded[l[0]].at)}` : "<b>не загружено</b>"}`).join(" · ");
    $("#e-note", box).innerHTML = `<p class="hint dnote">${loaded}</p>` + (unk.length ? `<p class="hint dnote">Коды без расшифровки (идут в колонку «Прочие»): ${unk.map(u => `<b>${esc(u[0])}</b> — ${u[1]}`).join(", ")}${admin ? `. Добавить расшифровку можно во вкладке <a href="#/edo?tab=settings">Настройки</a>: тогда код станет отдельной колонкой.` : "."}</p>` : "")
      + (!shown ? `<p class="hint dnote">${st.q ? "Нет сотрудников по этому фильтру." : "У сотрудников нашей структуры в этом разделе задач нет. Включите «Показывать сотрудников без задач», чтобы увидеть весь список."}</p>` : "");
  }

  /* ───── the cards: one employee = one card (the same numbers as the matrix, looked at from the side of the person) ───── */
  const hueOf = name => { let h = 0; for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) % 360; return h; };
  const initials = name => { const w = edoName(name).replace(/\./g, ". ").split(/[\s-]+/).filter(Boolean); return ((w[0] || "")[0] + (w.length > 1 ? w[1][0] : "")).toUpperCase() || "?"; };
  const typeName = code => code === "~" ? "Прочие" : (M.types.find(t => t.code === code) || {}).name || code;
  function card(r, dept, rest) {
    const c = r.sum, v = pick(c, st.status), share = c.t ? c.o / c.t : 0, lvl = !c.o ? 0 : share >= 0.3 ? 2 : 1;
    const who = rest ? "Остальные исполнители" : edoName(r.name), a = { p: rest ? "x" : r.key };
    const stack = st.status ? "" : `<span class="edo-stack" aria-hidden="true">${[[c.o, "no"], [c.p, "pg"], [c.n, "nd"]].filter(x => x[0] > 0).map(x => `<i class="${x[1]}" style="width:${(100 * x[0] / c.t).toFixed(2)}%"></i>`).join("")}</span>`;
    const tiles = (st.status ? [st.status] : ["overdue", "progress", "nodue"]).filter(s => pick(c, s)).map(s => `<button type="button" class="n ${EDO_ST[s][1]}" ${attrs({ ...a, st: s })} data-tip="${esc(who)}: ${esc(EDO_ST[s][0].toLowerCase())} ${pick(c, s)}"><b>${pick(c, s)}</b><span>${EDO_ST[s][0].toLowerCase()}</span><em>${c.t ? Math.round(100 * pick(c, s) / c.t) : 0}%</em></button>`).join("");
    const deg = c.t ? [360 * c.o / c.t, 360 * (c.o + c.p) / c.t] : [0, 0], hue = rest ? 215 : hueOf(r.name);
    const types = Object.entries(r.cells || {}).map(([code, cc]) => [code, cc, pick(cc, st.status)]).filter(x => x[2]).sort((x, y) => y[2] - x[2]);
    const max = types.length ? types[0][1].t : 1;
    const row = ([code, cc, n]) => `<li><button type="button" class="edo-ty" ${attrs({ ...a, t: code, st: st.status })} data-tip="${esc(who)} · ${esc(typeName(code))}"><span class="tn"${code === "~" ? "" : " data-notr"}>${esc(typeName(code))}</span><span class="tc">${n}</span>
      <span class="edo-stack mini" aria-hidden="true">${(st.status ? [[n, EDO_ST[st.status][1]]] : [[cc.o, "no"], [cc.p, "pg"], [cc.n, "nd"]]).filter(x => x[0] > 0).map(x => `<i class="${x[1]}" style="width:${(100 * x[0] / max).toFixed(2)}%"></i>`).join("")}</span></button></li>`;
    const top = types.slice(0, 4), more = types.slice(4);
    const badge = rest ? `<span class="edo-badge l${lvl}">${c.o ? `${c.o} <span>просрочено</span>` : "<span>без просрочек</span>"}</span>`
      : `<span class="edo-badge l${lvl}">${c.o ? `${c.o} <span>просрочено</span> · ${Math.round(100 * share)}%` : "<span>без просрочек</span>"}</span>`;
    return `<article class="edo-card l${lvl}${rest ? " rest" : ""}" data-who="${esc(who)}" style="--h:${hue}">
      <div class="edo-ch"><span class="edo-ring" style="--a:${deg[0].toFixed(1)}deg;--b:${deg[1].toFixed(1)}deg" aria-hidden="true">${r.photo ? `<span class="edo-av ph"><img src="${esc(r.photo)}" alt="" loading="lazy" decoding="async"></span>` : `<span class="edo-av">${rest ? "∑" : esc(initials(r.name))}</span>`}</span>
        <div class="edo-who"><b${rest ? "" : " data-notr"} title="${esc(rest ? "" : r.name)}">${esc(who)}</b><small${rest || !dept ? "" : " data-notr"}>${rest ? (R_people(r) ? `<span>исполнителей:</span> ${R_people(r)}` : "<span>без основного исполнителя</span>") : esc(dept || "")}</small></div></div>
      <div class="edo-big"><button type="button" class="edo-tot" ${attrs({ ...a, st: st.status })} data-tip="${esc(who)}: открыть список">${v}</button><span>задач</span>${badge}</div>
      ${stack}<div class="edo-tiles edo-chips">${tiles}</div>
      ${types.length ? `<div class="edo-th">Типы документов</div><ul class="edo-types">${top.map(row).join("")}${more.length ? `<li class="edo-more"><details><summary><span>Ещё типов:</span> <b>${more.length}</b></summary><ul>${more.map(row).join("")}</ul></details></li>` : ""}</ul>` : ""}
    </article>`;
  }
  const R_people = r => r && r.people ? r.people : 0;
  function drawCards() {
    const match = r => (st.empty || pick(r.sum, st.status)) && (!st.q || r.name.toLowerCase().includes(st.q) || edoName(r.name).toLowerCase().includes(st.q));
    const people = []; M.groups.forEach(g => g.rows.filter(match).forEach(r => people.push({ r, g: g.name })));
    const cmp = st.sort === "name" ? (x, y) => edoName(x.r.name).localeCompare(edoName(y.r.name)) : st.sort === "total" ? (x, y) => pick(y.r.sum, st.status) - pick(x.r.sum, st.status) || y.r.sum.o - x.r.sum.o
      : (x, y) => y.r.sum.o - x.r.sum.o || y.r.sum.t - x.r.sum.t;
    let html = "";
    const withTasks = people.filter(x => x.r.sum.t), hot = withTasks.filter(x => x.r.sum.o).sort((x, y) => y.r.sum.o - x.r.sum.o).slice(0, 3);
    if (!st.q) html += `<div class="edo-strip"><span><b>${withTasks.length}</b> <span>сотрудников с задачами</span></span><span><b class="${hot.length ? "noc" : "okc"}">${withTasks.filter(x => x.r.sum.o).length}</b> <span>с просрочкой</span></span>${hot.length
      ? `<span class="edo-hot"><span>Больше всего просрочено:</span> ${hot.map(x => `<button type="button" class="n no" ${attrs({ p: x.r.key, st: "overdue" })} data-tip="${esc(edoName(x.r.name))}: открыть просроченные">${esc(edoName(x.r.name))} · ${x.r.sum.o}</button>`).join("")}</span>` : ""}</div>`;
    const grid = list => `<div class="edo-grid">${list.map(x => card(x.r, st.group ? "" : x.g)).join("")}</div>`;
    if (st.group) {
      M.groups.forEach(g => {
        const list = people.filter(x => x.g === g.name).sort(cmp); if (!list.length) return;
        html += `<h3 class="edo-gh">${g.name ? `<span data-notr>${esc(g.name)}</span>` : "Без отдела"}<small>${list.length}</small></h3>${grid(list)}`;
      });
    } else if (people.length) html += grid(people.sort(cmp));
    const R = M.rest;
    if (R && R.sum.t && (!st.status || pick(R.sum, st.status)) && !st.q) html += `<h3 class="edo-gh"><span>Не наша структура</span></h3><div class="edo-grid">${card(R, "", true)}</div>`;
    $("#e-cards", box).innerHTML = html;
    return people.length;
  }
  async function openList(a, who) {
    $("#tip").classList.remove("on");
    const q = { section: st.section, person: a.p || "", type: a.t || "", status: a.st || "" };
    let r; try { r = await api("/api/edo/tasks?" + qs(q)); } catch (e) { toast(e.message, "error"); return; }
    const typeName = a.t ? (a.t === "~" ? "Прочие" : (M.types.find(t => t.code === a.t) || {}).name || a.t) : "Все типы";
    const title = `${who || "Все сотрудники"} · ${typeName}${a.st ? " · " + EDO_ST[a.st][0] : ""}`;
    const rowsHtml = r.items.map(t => `<tr><td class="nw" data-notr><b>${esc(t.number || "—")}</b>${t.doc_date ? `<br><span class="hint">${edoDate(t.doc_date)}</span>` : ""}</td><td data-notr>${esc(t.sender || t.applicant || "—")}</td><td class="wide" data-notr>${esc(t.summary || "—")}${t.content ? `<br><span class="hint">${esc(t.content.slice(0, 160))}</span>` : ""}</td>
      <td class="nw">${t.due ? edoDate(t.due) : "—"}</td><td><span class="chip edo-s ${EDO_ST[t.status][1]}">${EDO_ST[t.status][0]}</span></td><td data-notr>${t.executors.map(e => `<div${e === t.main_exec ? " class=\"b\"" : ""}>${esc(e)}</div>`).join("") || "—"}</td></tr>`).join("");
    const m = layer("modal wide edo-modal", `<h2>${esc(title)}</h2><p class="hint" style="margin:-6px 0 10px">Задач: <b>${r.total}</b>${r.total > r.items.length ? `, показаны первые ${r.items.length}` : ""}. Основной исполнитель (колонка «Асосий ижрочи») выделен.</p>
      <div class="scroll-x"><table class="plain"><thead><tr><th>Номер</th><th>Отправитель</th><th>Содержание</th><th>Срок</th><th>Статус</th><th>Исполнители</th></tr></thead><tbody>${rowsHtml || '<tr><td colspan="6">Нет задач</td></tr>'}</tbody></table></div>
      <div class="acts"><button class="btn pri" data-x>Закрыть</button></div>`);
    $("[data-x]", m).onclick = () => m.close();
  }
  box.addEventListener("click", e => {
    const b = e.target.closest("#e-table button[data-st], #e-table button.edo-tot, #e-cards button[data-p]"); if (!b) return;
    const card = b.closest(".edo-card"), row = b.closest("tr"), nm = row && row.querySelector(".pname-t");
    openList({ p: b.dataset.p, t: b.dataset.t, st: b.dataset.st }, card ? card.dataset.who : nm ? nm.textContent : "");
  });
  async function load() {
    $("#e-table", box).style.opacity = .5;
    M = await api("/api/edo/dashboard?" + qs({ section: st.section }));
    $("#e-table", box).style.opacity = 1;
    kpis(); draw();
  }
  await load();
}

/* ───────────────────────── the import ───────────────────────── */
async function edoImport(box) {
  let state = await api("/api/edo/state");
  const slotOf = (s, l) => state.slots.find(x => x.section === s && x.list === l) || { rows: 0, loaded_at: "" };
  const paint = () => {
    box.innerHTML = `<p class="dhelp">Загрузите шесть файлов Excel с сайта: три списка, в каждом два файла (не выполнено и выполняется). <b>Каждый файл — весь список таким, каким он на сайте сейчас:</b> задачи, которых в новом файле нет, уходят с дашборда, остальные добавляются и обновляются. Другие списки и ничего из дашборда задач эта загрузка не трогает.</p>
      <div class="card" id="i-auto" style="margin-top:16px;box-shadow:none"></div>
      ${EDO_SECTIONS.map(s => `<div class="edo-sec"><h3>${esc(s[1])} <small>${esc(s[2])}</small></h3><div class="edo-slots">${EDO_LISTS.map(l => { const sl = slotOf(s[0], l[0]); const link = EDO_LINKS[s[0] + "/" + l[0]];
        return `<div class="edo-slot" data-s="${s[0]}" data-l="${l[0]}"><b>${l[1]} <small>${l[2]}</small></b>
          <span class="hint">${sl.rows ? `Сейчас в базе: <b>${sl.rows}</b> · загружено ${edoStamp(sl.loaded_at)}` : "Пока не загружено"}</span>
          ${link ? `<a class="hint" href="${link}" target="_blank" rel="noopener">${icon("ext")}открыть список на сайте</a>` : ""}
          <label class="btn sm">${icon("upload")}Выбрать файл Excel<input type="file" accept=".xlsx" hidden></label><div class="res"></div></div>`; }).join("")}</div></div>`).join("")}
      <div class="card" style="margin-top:16px;box-shadow:none"><div class="card-head"><h2>Последние загрузки</h2></div>${state.history.length ? `<div class="scroll-x"><table class="plain"><thead><tr><th>Когда</th><th>Список</th><th>Файл</th><th>Кто</th><th>Строк</th><th>Новых</th><th>Обновлено</th><th>Ушло</th></tr></thead><tbody>${state.history.map(h => `<tr><td class="nw">${edoStamp(h.created_at)}</td><td>${esc((state.sections[h.section] || h.section) + " · " + (h.list === "overdue" ? "не выполнено" : "выполняется"))}</td><td data-notr>${esc(h.filename)}</td><td data-notr>${esc(h.who || "—")}</td><td>${h.rows}</td><td>${h.created}</td><td>${h.updated}</td><td>${h.removed}</td></tr>`).join("")}</tbody></table></div>` : '<p class="hint">Загрузок ещё не было.</p>'}</div>`;
    $$(".edo-slot", box).forEach(slot => {
      const input = $("input", slot), res = $(".res", slot);
      const send = async (file, dry) => { const f = new FormData(); f.append("file", file); f.append("section", slot.dataset.s); f.append("list", slot.dataset.l); f.append("dry", dry ? "1" : "0"); return api("/api/edo/import", { method: "POST", form: f }); };
      input.onchange = async () => {
        const file = input.files[0]; if (!file) return;
        res.innerHTML = '<span class="hint">Читаю файл…</span>';
        try {
          const r = await send(file, true);
          const unk = r.unknown_codes.length ? `<br>Коды без расшифровки: ${r.unknown_codes.map(u => `<b>${esc(u[0])}</b> (${u[1]})`).join(", ")}` : "";
          const out = r.outside.length ? `<br>Основные исполнители не из нашей структуры: ${r.outside.slice(0, 4).map(u => `${esc(u[0])} (${u[1]})`).join(", ")}${r.outside.length > 4 ? "…" : ""}` : "";
          res.innerHTML = `<div class="edo-prev"><b>${esc(file.name)}</b>: строк ${r.rows}<br>Новых: <b>${r.created}</b> · обновится: <b>${r.updated}</b> · без изменений: ${r.unchanged} · <span class="${r.removed ? "noc" : ""}">уйдёт с дашборда: <b>${r.removed}</b></span>
            <br>Просрочено ${r.statuses.overdue} · в работе ${r.statuses.progress} · без срока ${r.statuses.nodue}${unk}${out}
            <div class="acts" style="justify-content:flex-start;margin-top:8px"><button class="btn sm pri" data-ok>Загрузить</button><button class="btn sm" data-no>Отмена</button></div></div>`;
          $("[data-no]", res).onclick = () => { res.innerHTML = ""; input.value = ""; };
          $("[data-ok]", res).onclick = async e => { e.target.disabled = true; try { const x = await send(file, false); toast(`Загружено: ${x.rows} (новых ${x.created}, ушло ${x.removed})`); state = await api("/api/edo/state"); paint(); paintAuto(); } catch (er) { toast(er.message, "error"); e.target.disabled = false; } };
        } catch (e) { res.innerHTML = `<p class="err">${esc(e.message)}</p>`; input.value = ""; }
      };
    });
  };
  /* the script of the browser: installed once, it reads the six lists from the site itself; it has its own key (it opens the loading of EDO and nothing of the tasks) */
  const paintAuto = async () => {
    const card = $("#i-auto", box); if (!card) return;
    let keys = []; try { keys = (await api("/api/edo/keys")).items; } catch (e) { /* only not shown */ }
    card.innerHTML = `<div class="card-head"><div><h2>Без файлов: скрипт для браузера</h2><p class="sub">Отдельный скрипт Tampermonkey со своей кнопкой «⇄ EDO» на сайте edo.ijro.uz. Он читает те же шесть списков и обновляет их здесь; на сайте ничего не меняется. К дашборду задач и его скрипту это отношения не имеет.</p></div></div>
      <ol class="how"><li><a class="btn sm pri" href="/edo-sync.user.js" target="_blank" rel="noopener">${icon("download")}Установить скрипт</a> Tampermonkey предложит подтвердить установку.</li>
        <li><button class="btn sm" id="k-new">${icon("plus")}Создать ключ</button> Ключ показывается один раз.<div id="k-shown"></div></li>
        <li>Откройте edo.ijro.uz, нажмите «⇄ EDO» → «Ключ…», вставьте ключ, затем «Обновить списки».</li></ol>
      <div id="k-list"></div>
      <p class="hint">Список от скрипта и список из файла заменяют друг друга целиком; строки скрипта подписаны «edo.ijro.uz (автоматически)».</p>`;
    const paintKeys = () => {
      $("#k-list", card).innerHTML = keys.length ? `<table class="plain"><thead><tr><th>Ключ</th><th>Создан</th><th>Последний раз</th><th></th></tr></thead><tbody>${keys.map(k => `<tr><td data-notr>${esc(k.name)}</td><td class="nw">${edoStamp(k.created_at)}</td><td class="nw">${k.last_used ? edoStamp(k.last_used) : "—"}</td><td><button class="btn sm" data-rev="${k.id}">Отозвать</button></td></tr>`).join("")}</tbody></table>` : "";
      $$("[data-rev]", card).forEach(b => b.onclick = async () => { try { await api("/api/edo/keys/" + b.dataset.rev, { method: "DELETE" }); toast("Ключ отозван"); keys = (await api("/api/edo/keys")).items; paintKeys(); } catch (e) { toast(e.message, "error"); } });
    };
    paintKeys();
    $("#k-new", card).onclick = async () => {
      try { const r = await api("/api/edo/keys", { method: "POST", json: { name: "Скрипт EDO" } }); $("#k-shown", card).innerHTML = `<p class="hint">Скопируйте сейчас: <code data-notr style="user-select:all;word-break:break-all">${esc(r.key)}</code></p>`; keys = (await api("/api/edo/keys")).items; paintKeys(); }
      catch (e) { toast(e.message, "error"); }
    };
  };
  paint(); paintAuto();
}

/* ───────────────────────── the settings ───────────────────────── */
async function edoSettings(box) {
  let [types, people, state] = await Promise.all([api("/api/edo/types"), api("/api/edo/people"), api("/api/edo/state")]);
  box.innerHTML = `<div class="edo-set"><div class="card" id="s-types" style="box-shadow:none"></div><div class="card" id="s-people" style="box-shadow:none"></div><div class="card" id="s-clear" style="box-shadow:none"></div></div>`;

  /* the types of the documents: the code after the number of the document and what it means */
  const tc = $("#s-types", box); let T = types.items.map(x => ({ ...x }));
  const paintTypes = () => {
    tc.innerHTML = `<div class="card-head"><div><h2>Типы документов</h2><p class="sub">Код после номера документа: «14058-<b>05</b>» — тип 05. Номера вида «01/11826» — обращения (код «/»). Все остальные коды идут в колонку «Прочие».</p></div></div>
      <div class="scroll-x"><table class="plain edo-edit"><thead><tr><th style="width:110px">Код</th><th>Название (колонка дашборда)</th><th></th></tr></thead><tbody>${T.map((t, i) => `<tr><td><input data-i="${i}" data-f="code" value="${esc(t.code)}" maxlength="12" aria-label="Код"></td><td><input data-i="${i}" data-f="name" value="${esc(t.name)}" maxlength="120" aria-label="Название"></td><td><button class="btn sm" data-del="${i}" aria-label="Удалить">${icon("trash")}</button></td></tr>`).join("")}</tbody></table></div>
      <div class="acts" style="justify-content:flex-start;flex-wrap:wrap"><button class="btn sm" id="t-add">${icon("plus")}Добавить код</button><button class="btn sm" id="t-paste">Вставить списком</button><button class="btn sm pri" id="t-save">Сохранить</button></div>`;
    $$("input", tc).forEach(inp => inp.oninput = () => { T[+inp.dataset.i][inp.dataset.f] = inp.value; });
    $$("[data-del]", tc).forEach(b => b.onclick = () => { T.splice(+b.dataset.del, 1); paintTypes(); });
    $("#t-add", tc).onclick = () => { T.push({ code: "", name: "" }); paintTypes(); const ins = $$("input", tc); ins[ins.length - 2].focus(); };
    $("#t-paste", tc).onclick = async () => {
      const m = layer("modal", `<h2>Вставить список</h2><p class="mt">По одной строке: код, пробел, название. Например: <span class="code">05 Vazirlik va idoralar</span>. Коды, которые уже есть, обновятся.</p><textarea id="t-area" rows="10" style="width:100%"></textarea><div class="acts"><button class="btn" data-x>Отмена</button><button class="btn pri" data-ok>Добавить</button></div>`);
      $("[data-x]", m).onclick = () => m.close();
      $("[data-ok]", m).onclick = () => {
        $("#t-area", m).value.split("\n").forEach(line => { const x = line.trim().match(/^-*([A-Za-z0-9/]{1,12})\s+(.+)$/); if (!x) return; const code = x[1].toUpperCase(), cur = T.find(t => t.code.toUpperCase() === code); if (cur) cur.name = x[2].trim(); else T.push({ code, name: x[2].trim() }); });
        m.close(); paintTypes();
      };
    };
    $("#t-save", tc).onclick = async () => { try { await api("/api/edo/types", { method: "PUT", json: { items: T } }); toast("Сохранено"); types = await api("/api/edo/types"); T = types.items.map(x => ({ ...x })); paintTypes(); } catch (e) { toast(e.message, "error"); } };
  };
  paintTypes();

  /* the staff: the executors of the tasks are found in this list by the surname and the initials */
  /* a person without a photo: what is known about the users of the platform with the same surname (the photo is looked for there, too) */
  const why = p => !p.why ? "" : p.why.kind === "nouser" ? '<small class="ph-why"><span>в «Пользователях» такой фамилии нет: загрузите фото кнопкой слева</span></small>'
    : `<small class="ph-why"><span>${p.why.kind === "nophoto" ? "в «Пользователях» есть, но без фото:" : "в «Пользователях» только другой человек с этой фамилией:"}</span> <b data-notr>${esc(p.why.user)}</b></small>`;
  const pc = $("#s-people", box); let P = people.items.map(x => ({ ...x })), pOpen = false;
  const paintPeople = () => {
    const groups = [...new Set(P.map(p => p.grp))];
    pc.innerHTML = `<div class="card-head"><div><h2>Сотрудники</h2><p class="sub">Исполнитель задачи («M.M.Karimov») ищется в этом списке по фамилии и инициалам. Кого в списке нет, тот показан отдельно, под таблицей сотрудников. Фото сотрудника: кнопка с аватаркой в его строке; если фото уже загружено в разделе «Пользователи» на платформе, оно подтянется само. Всего: <b>${P.length}</b></p></div></div>
      <div class="inl" style="margin-bottom:10px;flex-wrap:wrap"><label class="btn sm">${icon("upload")}Загрузить список из Excel<input type="file" id="p-file" accept=".xlsx" hidden></label><span class="hint">Колонки «№» и «Ф.И.Ш»; над сотрудниками — название отдела. Список в файле заменит текущий.</span></div>
      <div id="p-res"></div>
      <details id="p-det"${pOpen ? " open" : ""}><summary class="btn sm" style="margin-bottom:10px">Показать и изменить список</summary>
      <div class="scroll-x"><table class="plain edo-edit"><thead><tr><th>Фото</th><th>Отдел</th><th>Сотрудник (ФАМИЛИЯ ИМЯ ОТЧЕСТВО или «M.M.Karimov» латиницей, как на сайте)</th><th></th></tr></thead><tbody>${P.map((p, i) => `<tr><td><button type="button" class="ph-mini" data-ph="${i}" data-tip="Загрузить фото" aria-label="Фото">${p.photo ? `<span class="av ph"><img src="${esc(p.photo)}" alt="" loading="lazy"></span>` : avatar(i + 1, p.name || "?", "")}</button></td><td><input data-i="${i}" data-f="grp" value="${esc(p.grp)}" list="p-groups" aria-label="Отдел"></td><td><input data-i="${i}" data-f="name" value="${esc(p.name)}" aria-label="Сотрудник">${why(p)}</td><td><button class="btn sm" data-del="${i}" aria-label="Удалить">${icon("trash")}</button></td></tr>`).join("")}</tbody></table></div>
      <datalist id="p-groups">${groups.map(g => `<option value="${esc(g)}">`).join("")}</datalist>
      <div class="acts" style="justify-content:flex-start"><button class="btn sm" id="p-add">${icon("plus")}Добавить сотрудника</button><button class="btn sm pri" id="p-save">Сохранить</button></div></details>`;
    $("#p-det", pc).ontoggle = e => { pOpen = e.target.open; };
    $$("input[data-f]", pc).forEach(inp => inp.oninput = () => { P[+inp.dataset.i][inp.dataset.f] = inp.value; });
    $$("[data-del]", pc).forEach(b => b.onclick = () => { P.splice(+b.dataset.del, 1); paintPeople(); });
    $$("[data-ph]", pc).forEach(b => b.onclick = () => {
      const p = P[+b.dataset.ph], nm = String(p.name || "").trim();
      if (!/\S+\s+\S+/.test(nm) && !/\./.test(nm)) return toast("Сначала впишите имя сотрудника", "error");
      photoDialog({ name: nm, empty: avatar(+b.dataset.ph + 1, nm, "lg"), has: !!p.own,
        save: async blob => { const f = new FormData(); f.append("name", nm); f.append("file", blob, "photo.jpg"); await api("/api/edo/photo", { method: "POST", form: f }); },
        del: async () => { await api("/api/edo/photo?name=" + encodeURIComponent(nm), { method: "DELETE" }); } },
        async () => { const fresh = await api("/api/edo/people"); P.forEach(x => { const m = fresh.items.find(y => y.name === x.name); if (m) { x.photo = m.photo; x.own = m.own; } }); paintPeople(); });
    });
    $("#p-add", pc).onclick = () => { P.push({ name: "", grp: P.length ? P[P.length - 1].grp : "" }); paintPeople(); const ins = $$("input[data-f]", pc); ins[ins.length - 1].focus(); };
    $("#p-save", pc).onclick = async () => { try { await api("/api/edo/people", { method: "PUT", json: { items: P } }); toast("Сохранено"); people = await api("/api/edo/people"); P = people.items.map(x => ({ ...x })); paintPeople(); } catch (e) { toast(e.message, "error"); } };
    $("#p-file", pc).onchange = async e => {
      const file = e.target.files[0]; if (!file) return;
      const send = dry => { const f = new FormData(); f.append("file", file); f.append("dry", dry ? "1" : "0"); return api("/api/edo/people/import", { method: "POST", form: f }); };
      try {
        const r = await send(true);
        $("#p-res", pc).innerHTML = `<div class="edo-prev">В файле <b>${esc(file.name)}</b>: сотрудников <b>${r.count}</b>, отделов ${r.groups.length}. Текущий список (${P.length}) будет заменён.<div class="acts" style="justify-content:flex-start;margin-top:8px"><button class="btn sm pri" data-ok>Заменить список</button><button class="btn sm" data-no>Отмена</button></div></div>`;
        $("[data-no]", pc).onclick = () => { $("#p-res", pc).innerHTML = ""; };
        $("[data-ok]", pc).onclick = async () => { try { await send(false); toast("Список сотрудников загружен"); people = await api("/api/edo/people"); P = people.items.map(x => ({ ...x })); paintPeople(); } catch (er) { toast(er.message, "error"); } };
      } catch (er) { $("#p-res", pc).innerHTML = `<p class="err">${esc(er.message)}</p>`; }
    };
  };
  paintPeople();

  /* clearing the data of the dashboard */
  const cc = $("#s-clear", box);
  cc.innerHTML = `<div class="card-head"><div><h2>Очистить данные EDO</h2><p class="sub">Удаляются только загруженные задачи EDO. Типы документов, список сотрудников и дашборд задач не затрагиваются.</p></div></div>
    <div class="inl" style="flex-wrap:wrap"><select id="c-sec" aria-label="Раздел"><option value="">Все разделы</option>${EDO_SECTIONS.map(s => `<option value="${s[0]}">${esc(s[1])}</option>`).join("")}</select><button class="btn sm" id="c-go">${icon("trash")}Очистить</button></div>`;
  $("#c-go", cc).onclick = async () => {
    const sec = $("#c-sec", cc).value, name = sec ? "раздела «" + (EDO_SECTIONS.find(s => s[0] === sec) || [])[1] + "»" : "всех разделов";
    if (!confirm(I18N.tr("Удалить загруженные задачи EDO " + name + "? Их можно загрузить заново из файлов."))) return;
    try { const r = await api("/api/edo/data?" + qs({ section: sec }), { method: "DELETE" }); toast("Удалено задач: " + r.removed); } catch (e) { toast(e.message, "error"); }
  };
}
