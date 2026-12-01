"use strict";
// Paper Desk — centro de avisos (campana), guía de inicio (Resumen), simulaciones guardadas (Crear bots) y copias.

// ------------------------------------------------------------------ CENTRO DE AVISOS
const NTABS = [["", "Todo"], ["problem", "Problemas"], ["trade", "Operaciones"], ["change", "Cambios"]];
S.ntab = "";
S.notes = null;
const nSeen = () => localStorage.getItem("pd_nseen") || "";
const nNew = () => (S.notes || []).filter((x) => x.ts && Date.parse(x.ts) > Date.parse(nSeen() || 0) && (x.kind === "problem" || x.kind === "trade"));
async function loadNotes() {
  let x;
  try { x = await api("/api/v2/notices"); } catch (e) { return; }
  S.notes = x;
  if (!nSeen()) localStorage.setItem("pd_nseen", x.length ? x[0].ts : new Date().toISOString());  // la primera vez no hay nada "nuevo"
  renderBell();
  if (!$("#popNotes").hidden) renderNotes();
}
function renderBell() {
  const n = nNew().length, bad = nNew().some((x) => x.kind === "problem");
  const b = $("#bellN");
  b.hidden = !n;
  b.textContent = n > 99 ? "99+" : n;
  b.classList.toggle("bad", bad);
  $("#btnBell").setAttribute("aria-label", n ? `Avisos: ${n} sin ver` : "Avisos");
}
function noteHtml(x, fresh) {
  const ic = { problem: "⚠", trade: x.side === "sell" ? "↓" : "↑", change: "✎", signal: "◇" }[x.kind];
  const body = x.kind === "trade"
    ? `${x.side === "buy" ? "compró" : "vendió"} <span class="mono">${fq(x.qty)} ${esc(x.contract)}</span> <span>a</span> <span class="mono">${usd(x.price)}</span>${x.side === "sell" ? ` · <b class="mono ${cls(x.pnl)}">${money(x.pnl)}</b> · <span>${esc(x.reason)}</span>` : ""}${x.virtual ? ` <span class="badge">solo aviso</span>` : ""}`
    : `<span>${esc(x.text)}</span>`;
  const link = x.kind === "trade" ? `data-nday="${esc(x.day)}" data-nbot="${esc(x.mode)}"` : x.mode ? `data-ngo="${esc(x.mode)}"` : "";
  return `<li class="${x.kind} ${fresh ? "fresh" : ""}"><span class="nic" aria-hidden="true">${ic}</span><${link ? "button" : "div"} class="nbody" ${link}>${x.name ? `<b data-noi18n>${esc(x.name)}</b> ` : ""}${body}<time class="muted small">${showHm(x.ts)}</time></${link ? "button" : "div"}></li>`;
}
function renderNotes() {
  const rows = (S.notes || []).filter((x) => !S.ntab || x.kind === S.ntab || (S.ntab === "change" && x.kind === "signal")), seen = Date.parse(S.nOpenSeen || 0);
  let day = "", html = "";
  for (const x of rows.slice(0, 120)) {
    const d = x.ts.slice(0, 10);
    if (d !== day) { html += `${day ? "</ul>" : ""}<h3 class="nday">${dayLabel(d)}</h3><ul class="nlist">`; day = d; }
    html += noteHtml(x, Date.parse(x.ts) > seen && (x.kind === "problem" || x.kind === "trade"));
  }
  const box = $("#popNotes"), top = box.querySelector(".nscroll") ? box.querySelector(".nscroll").scrollTop : 0;
  repaint(box, `<div class="nhead"><b>Avisos</b><span class="muted small">últimos 30 días</span><div class="spacer"></div><button class="btn small ghost" data-nset>Ajustar avisos</button></div>
    <div class="seg nseg">${NTABS.map(([k, l]) => `<button class="${S.ntab === k ? "on" : ""}" data-ntab="${k}">${l}</button>`).join("")}</div>
    <div class="nscroll">${html ? html + "</ul>" : `<div class="empty muted">${S.notes ? "Nada por aquí." : skel(5)}</div>`}</div>`);
  box.querySelector(".nscroll").scrollTop = top;
}
$("#btnBell").addEventListener("click", () => {  // el menú lo abre y lo cierra app.js
  S.nOpenSeen = nSeen();
  renderNotes();
  setTimeout(() => {
    if ($("#popNotes").hidden || !S.notes) return;
    if (S.notes.length) localStorage.setItem("pd_nseen", S.notes[0].ts);
    renderBell();
  }, 600);
});
$("#popNotes").addEventListener("click", (e) => {
  const t = e.target.closest("[data-ntab]"), d = e.target.closest("[data-nday]"), g = e.target.closest("[data-ngo]");
  e.stopPropagation();
  if (t) { S.ntab = t.dataset.ntab; return renderNotes(); }
  if (e.target.closest("[data-nset]")) { closePops(); return goSec("avisos"); }
  if (d) { closePops(); setView("historial"); return openOps({ from: d.dataset.nday, to: d.dataset.nday, bot: d.dataset.nbot, kind: "all" }); }
  if (g) { closePops(); if (S.ov.bots.some((b) => b.mode === g.dataset.ngo)) setView("bot", g.dataset.ngo); }
});
// avisos de arriba: se pueden quitar (siguen en la campana)
S.hideAl = JSON.parse(localStorage.getItem("pd_hidealerts") || "[]");
const alertKey = (a) => a.ts + a.text;
$("#alerts").addEventListener("click", (e) => {
  const b = e.target.closest("[data-hideal]");
  if (!b) return;
  S.hideAl = [...S.hideAl, b.dataset.hideal].slice(-40);
  localStorage.setItem("pd_hidealerts", JSON.stringify(S.hideAl));
  renderHeader();
});

// ------------------------------------------------------------------ GUÍA DE INICIO
function guideSteps() {
  const su = S.ov.setup, o = S.ops, bots = S.ov.bots;
  return [
    ["Conecta tu cuenta de Alpaca", "Gratis y con dinero simulado: es donde operan los bots.", !!su.alpaca.configured, "conexiones/alpaca", "Conectar"],
    ["Ten un bot en marcha", "Usa los que vienen o crea uno con tus reglas y pruébalo con el pasado.", bots.some((b) => !b.settings.paused), bots.length ? "bots/bot-paused" : "crear", bots.length ? "Ver los bots" : "Crear un bot"],
    ["Deja el programa en marcha", "Si está parado, los bots no miran el mercado ni pueden vender.", !engineDown() && !!o && o.supervised, "programa/state", "Ver el estado"],
    ["Que arranque solo", "Así no se pierde una sesión si se reinicia el ordenador o se cierra la ventana.", !!o && o.autostart.on, "programa/autostart", "Activarlo"],
    ["Recibe avisos", "En Telegram o en este navegador: cada compra, cada venta y cualquier problema.", !!su.telegram.ready || S.notify, su.telegram.ready ? "avisos/browser" : "conexiones/telegram", "Activarlos"],
    ["Pon un límite de pérdida", "Si entre todos pierden más de eso en un día, venden todo y paran hasta mañana.", !!o && (o.risk.max_daily_loss > 0 || o.risk.max_exposure > 0), "riesgo/max_daily_loss", "Ponerlo"],
  ];
}
async function renderGuide(force) {
  const box = $("#guide"), off = localStorage.getItem("pd_guide") === "off";
  if (off && !force) { box.hidden = true; return; }
  if (!S.ops || Date.now() - (S.opsAt || 0) > 60000) {
    if (S.guideBusy) return;
    S.guideBusy = true;
    await loadSetInfo();
    S.opsAt = Date.now();
    S.guideBusy = false;
  }
  if (!S.ops) return;
  const st = guideSteps(), done = st.filter((x) => x[2]).length, all = done === st.length;
  if (all && !S.guideForce) { box.hidden = true; return; }
  const html = `<div class="cardhead"><h2>${all ? "Todo listo" : "Guía de inicio"}</h2><span class="muted small">${done} de ${st.length} pasos</span><div class="spacer"></div><button class="btn small ghost" data-guideoff>Ocultar</button></div>
    <div class="meter gmeter" aria-hidden="true"><i style="width:${(done / st.length) * 100}%"></i></div>
    <ol class="gsteps">${st.map(([t, h, ok, to, l]) => `<li class="${ok ? "ok" : ""}"><span class="gck" aria-hidden="true">${ok ? "✓" : ""}</span><div><b>${t}</b>${ok ? `<span class="sr">hecho</span>` : `<div class="muted small">${h}</div>`}</div>${ok ? "" : `<button class="btn small" data-guide="${to}">${l}</button>`}</li>`).join("")}</ol>`;
  box.hidden = false;
  if (S.guideHtml !== html) { S.guideHtml = html; repaint(box, html); }
}
$("#guide").addEventListener("click", (e) => {
  const b = e.target.closest("[data-guide]");
  if (b) { if (b.dataset.guide === "crear") { S.crTab = "new"; return setView("crear"); } const [sec, row] = b.dataset.guide.split("/"); return goSec(sec, row); }
  if (e.target.closest("[data-guideoff]")) { S.guideForce = false; localStorage.setItem("pd_guide", "off"); $("#guide").hidden = true; toast("Puedes volver a verla en el menú: Guía de inicio."); }
});
$("#btnGuide").addEventListener("click", async () => {
  localStorage.removeItem("pd_guide");
  S.guideForce = true;
  S.opsAt = 0;
  setView("resumen");
  await renderGuide(true);
  $("#guide").scrollIntoView({ block: "center" });
});

// ------------------------------------------------------------------ SIMULACIONES GUARDADAS
const PER = { "3m": "3 meses", "6m": "6 meses", "1y": "1 año", "3y": "3 años", "10y": "10 años" };
const COST = { simple: "simple", realista: "realista", pesimista: "pesimista", medido: "medido" };
S.simSel = new Set();
const saveSimBtn = `<button class="btn small" data-sim-save>Guardar este resultado</button>`;
async function saveSim() {
  const cb = S.view === "crear" && S.cb, s = cb ? S.cbSim : S.sim;
  const a = s && (s.result || s.config);
  if (!a) return;
  const bot = cb ? S.cb.draft.name : S.cfg.data.name, mode = cb ? S.cb.id : S.cfg.mode;
  const name = prompt(i18nTr("Nombre para reconocerla:"), `${bot} · ${i18nTr(PER[s.period] || s.period)}`.slice(0, 60));
  if (name === null) return;
  const key = s.key ? JSON.parse(s.key)[0] : null;  // las reglas con las que se simuló, no las de ahora
  const m = a.metrics || {}, und = cb ? (key || S.cb.draft.rules).und : (S.ov.bots.find((b) => b.mode === mode) || {}).und;
  try {
    await post("/api/v2/sims", { name, bot, mode, und, period: s.period, costs: s.costs, capital: s.capital, compound: s.compound, verdict: (s.validation || {}).verdict,
      describe: cb ? rulesLines(key || S.cb.draft.rules).map((x) => x.replace(/<[^>]+>/g, "")).join("\n") : "", rules: cb ? key || S.cb.draft.rules : null,
      curve: a.equity.map((e) => [e.day, (e.capital / s.capital - 1) * 100]),
      stats: { pnl: a.pnl, pct: a.pnl / s.capital, final: a.final, n: a.n, win_rate: a.win_rate, pf: a.pf, max_dd_pct: a.max_dd_pct, sharpe: m.sharpe, annual_pct: m.annual_pct,
        months_pos: a.months_pos, months: a.months, bench_pct: a.benchmark ? a.benchmark.pct : null, prob_loss: a.monte_carlo ? a.monte_carlo.prob_loss : null } });
    toast("Guardada: la tienes en Crear bots → Simulaciones guardadas.");
  } catch (err) { toast("No se pudo guardar: " + err.message, 8000, true); }
}
document.addEventListener("click", (e) => { if (e.target.closest("[data-sim-save]")) { e.preventDefault(); saveSim(); } });
async function renderSims() {
  const box = $("#simsBox");
  if (!box) return;
  let rows;
  try { rows = await api("/api/v2/sims"); } catch (e) { box.innerHTML = `<div class="neg">${esc(e.message)}</div>`; return; }
  S.sims = rows;
  for (const id of [...S.simSel]) if (!rows.some((x) => x.id === id)) S.simSel.delete(id);
  if (!S.simSel.size) rows.slice(0, 3).forEach((x) => S.simSel.add(x.id));
  paintSims();
}
const SIMCOL = ["#e3a63b", "#7f9fc2", "#c07f9a", "#6fae95", "#a89f8e"];
function paintSims() {
  const box = $("#simsBox"), rows = S.sims, sel = rows.filter((x) => S.simSel.has(x.id));
  if (!rows.length) {
    repaint(box, `<div class="sumempty"><b>Todavía no has guardado ninguna simulación.</b><div class="muted">Al simular un bot, pulsa «Guardar este resultado». Aquí podrás comparar varias.</div></div>`);
    return;
  }
  const color = (x) => SIMCOL[sel.indexOf(x) % SIMCOL.length];
  const row = (label, f) => `<tr><td>${label}</td>${sel.map((x) => `<td class="r mono">${f(x, x.stats)}</td>`).join("")}</tr>`;
  const col = (v, t) => (v == null ? "—" : `<span class="${cls(v)}">${t}</span>`), same = new Set(sel.map((x) => `${x.period}${x.costs}${x.to}`)).size <= 1;
  repaint(box, `<div class="simlist">${rows.map((x) => `<div class="simrow ${S.simSel.has(x.id) ? "on" : ""}"><label><input type="checkbox" data-simsel="${x.id}" ${S.simSel.has(x.id) ? "checked" : ""}><span class="sdot" style="background:${S.simSel.has(x.id) ? color(x) : "var(--line)"}"></span>
        <span><b data-noi18n>${esc(x.name)}</b><br><span class="muted small"><span>${PER[x.period] || esc(x.period)}</span> · <span>${COST[x.costs] || esc(x.costs)}</span> · <span data-noi18n>${esc(x.und)}</span> · ${dayLabel(x.at.slice(0, 10))}</span></span></label>
        <b class="mono ${cls(x.stats.pct)}">${pct(x.stats.pct)}</b>
        <span class="btnrow">${x.mode.startsWith("cb_") ? `<button class="btn small" data-simload="${x.id}" title="Abre el bot con las reglas de esta simulación, sin guardar">Usar estas reglas</button>` : ""}<button class="btn small ghost danger" data-simdel="${x.id}" aria-label="Borrar esta simulación">Borrar</button></span></div>`).join("")}</div>
    ${sel.length ? `${sel.length > 1 && !same ? `<div class="stale"><span>Ojo: no son del mismo periodo o con los mismos costes; la comparación no es justa.</span></div>` : ""}
      <div id="simsChart" class="midchart" role="img" aria-label="Gráfico de las simulaciones elegidas"></div>
      <div class="legend small">${sel.map((x) => `<span><i style="background:${color(x)}"></i><span data-noi18n>${esc(x.name)}</span></span>`).join("")}</div>
      <div class="tablewrap"><table class="tbl"><tr><th></th>${sel.map((x) => `<th class="r" data-noi18n>${esc(x.name)}</th>`).join("")}</tr>
      ${row("Resultado", (x, s) => col(s.pct, pct(s.pct)))}${row("frente a comprar y mantener", (x, s) => (s.bench_pct == null ? "—" : col(s.pct - s.bench_pct, pct(s.pct - s.bench_pct))))}${row("Peor caída desde un máximo", (x, s) => (s.max_dd_pct == null ? "—" : pct(s.max_dd_pct)))}
      ${row("Operaciones", (x, s) => s.n ?? "—")}${row("Ganadoras", (x, s) => (s.win_rate == null ? "—" : Math.round(s.win_rate * 100) + " %"))}${row("Factor de beneficio", (x, s) => num2(s.pf))}${row("Ratio de Sharpe", (x, s) => num2(s.sharpe))}
      ${row("Meses en positivo", (x, s) => (s.months ? `${s.months_pos} de ${s.months}` : "—"))}${row("Comprobación", (x) => (x.verdict ? `<span>${esc(x.verdict)}</span>` : "—"))}</table></div>` : `<div class="muted small" style="padding:10px 0">Marca una o varias para compararlas.</div>`}`);
  if (sel.length) {
    const el = $("#simsChart"), ch = C.createChart(el, { ...chartOpts(300), width: el.clientWidth, timeScale: { borderVisible: false }, localization: { priceFormatter: (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)} %` } });
    const ss = sel.map((x) => { const l = ch.addLineSeries({ color: color(x), lineWidth: 2, priceLineVisible: false }); l.setData(x.curve.map(([d, v]) => ({ time: d, value: v }))); return l; });
    chartTip(el, ch, () => ss.map((l, i) => ({ s: l, name: shortName(sel[i].name, 28), color: color(sel[i]), f: (v) => pct(v / 100) })));
    ch.timeScale().fitContent();
  }
}
$("#crList").addEventListener("change", (e) => {
  const c = e.target.closest("[data-simsel]");
  if (!c) return;
  if (c.checked) { if (S.simSel.size >= 5) { c.checked = false; return toast("Como máximo 5 a la vez."); } S.simSel.add(c.dataset.simsel); } else S.simSel.delete(c.dataset.simsel);
  paintSims();
});
$("#crList").addEventListener("click", async (e) => {
  const d = e.target.closest("[data-simdel]"), l = e.target.closest("[data-simload]");
  if (!d && !l) return;
  try {
    if (d) {
      if (!confirm("¿Borrar esta simulación guardada?")) return;
      await post(`/api/v2/sims/${d.dataset.simdel}/delete`, {});
      return renderSims();
    }
    const x = await api(`/api/v2/sims/${l.dataset.simload}`);
    let b;
    try { b = await api(`/api/v2/custom/${x.mode}`); } catch (err) { return toast("Ese bot ya no existe: no se pueden cargar sus reglas.", 8000, true); }
    openCb(b);
    S.cb.last = JSON.stringify(S.cb.draft);
    S.cb.draft.rules = clone(x.rules);
    S.cbStep = "probar";
    renderCbEditor();
    toast("Reglas cargadas sin guardar. Pulsa Guardar si quieres quedarte con ellas.", 8000);
  } catch (err) { toast("No se pudo: " + err.message, 8000, true); }
});

// ------------------------------------------------------------------ COPIAS DE SEGURIDAD (Ajustes → Programa)
async function renderBackups() {
  const box = $("#bkList");
  if (!box) return;
  let r;
  try { r = await api("/api/v2/backups"); } catch (e) { box.innerHTML = `<div class="neg small">${esc(e.message)}</div>`; return; }
  const when = (f) => { const m = f.match(/^(\d{4}-\d{2}-\d{2})_(\d{2})(\d{2})/); return m ? `${dayLabel(m[1])} ${m[2]}:${m[3]}` : f; };
  box.innerHTML = r.list.length ? `${r.supervised ? "" : `<div class="warnc small">El programa no funciona con supervisor: para restaurar, ciérralo y usa <span class="mono">qqq.cmd restore</span>.</div>`}
    <ul class="bklist">${r.list.map((b) => `<li><span><b>${when(b.folder)}</b>${/antes-de-restaurar/.test(b.folder) ? ` <span class="badge">antes de restaurar</span>` : ""}<br><span class="muted small">${b.dbs} bases · ${(b.bytes / 1e6).toFixed(1)} MB</span></span>
      <button class="btn small" data-bkrestore="${esc(b.folder)}" ${r.supervised ? "" : "disabled"}>Restaurar</button></li>`).join("")}</ul>` : `<div class="muted small">Todavía no hay ninguna copia.</div>`;
}
$("#sysCard").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-bkrestore]");
  if (!b) return;
  if (!confirm("¿Restaurar esta copia?\n\nLas operaciones, los ajustes y los bots creados vuelven a como estaban ese día. Los bots que estuvieran activos entonces volverán a estarlo. Antes se guarda una copia de lo actual y el programa se reinicia (menos de un minuto).")) return;
  b.disabled = true;
  try { await post("/api/v2/backups/restore", { folder: b.dataset.bkrestore }); }
  catch (err) { toast(err.message, 12000, true); b.disabled = false; return; }
  toast("Restaurando: el programa se reinicia…", 60000);
  for (let i = 0; i < 40; i++) {
    await new Promise((ok) => setTimeout(ok, 1500));
    if (i < 2) continue;  // primero tiene que cerrarse
    try {
      const n = (await api("/api/v2/notices")).find((x) => !x.mode && /copia/i.test(x.text || "") && Date.now() - Date.parse(x.ts) < 120000);
      if (!n) continue;
      alert(n.text);
      return location.reload();
    } catch (err) { /* aún arrancando */ }
  }
  toast("El programa no ha vuelto a arrancar: mira la ventana de Paper Desk.", 30000, true);
});

loadNotes();
setInterval(loadNotes, 60000);
