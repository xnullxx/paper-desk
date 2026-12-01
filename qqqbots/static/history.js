"use strict";
// Paper Desk — Historial: Rendimiento (gráfico en %, calendario y meses), Operaciones (filtros, notas y etiquetas) y
// Comparar (los bots entre sí y la cartera simulada). Los datos por día salen de /api/v2/summary (S.sum).

const HTABS = [["perf", "Rendimiento"], ["ops", "Operaciones"], ["day", "Día a día"], ["cmp", "Comparar"]];
const HF0 = { bot: "", from: "", to: "", result: "", side: "", reason: "", tag: "", kind: "real", q: "", sort: "new" };
S.htab = localStorage.getItem("pd_htab") || "perf";
S.hf = { ...HF0 };
S.hpage = 1;
S.jEdit = null;
S.hoff = new Set();  // líneas ocultas del gráfico
S.hcal = null;
S.hcalBot = "";

// ¿hay una nota escrita y sin guardar?
function noteDirty() {
  const t = S.jEdit && $("#jNote");
  return !!t && (t.value !== t.defaultValue || $("#jTags").value !== $("#jTags").defaultValue);
}
const keepNote = () => noteDirty() && !confirm(LOSE);

async function loadHistorial() {
  if (S.jEdit && S.htab === "ops") return;  // no pisar una nota a medio escribir
  S.hist = sumKey();
  try { S.sum = await api("/api/v2/summary"); S.sumKey = sumKey(); S.sumAt = Date.now(); } catch (e) { /* se queda lo anterior */ }
  renderHist();
}
function renderHist() {
  $("#histTabs").innerHTML = HTABS.map(([k, l]) => `<button role="tab" aria-selected="${S.htab === k}" class="${S.htab === k ? "on" : ""}" data-htab="${k}">${l}</button>`).join("");
  for (const [k] of HTABS) $("#h-" + k).hidden = S.htab !== k;
  if (S.htab === "ops") return loadOps(true);
  if (S.htab === "day") return renderDaily();  // risk.js
  if (!S.sum) return;
  if (S.htab === "perf") { drawHist(); renderCal(); renderMonths(); }
  else { renderCompare(); if (typeof portfolioRender === "function" && !(S.pf && S.pf.status === "running")) portfolioRender(); }
}
$("#histTabs").addEventListener("click", (e) => {
  const b = e.target.closest("[data-htab]");
  if (!b) return;
  if (keepNote()) return;
  S.jEdit = null;
  S.htab = b.dataset.htab;
  localStorage.setItem("pd_htab", S.htab);
  renderHist();
});

// ------------------------------------------------------------------ RENDIMIENTO
function histSeries() {  // rentabilidad acumulada en % (todos en el mismo eje)
  const s = S.sum, days = s.curve.map((p) => p.day);
  const pc = (v, b) => (b ? Math.round((v / b - 1) * 1e4) / 100 : 0);
  const out = s.bots.map((b) => {
    const by = Object.fromEntries(b.daily.map(([d, p]) => [d, p]));
    let eq = b.capital;
    return { id: b.mode, name: b.name, own: true, color: b.color, data: days.map((d, i) => { eq += by[d] || 0; return { time: d, value: pc(i === days.length - 1 ? b.value : eq, b.capital) }; }) };
  });
  out.push({ id: "_total", name: "total", color: cv("--text"), width: 3, data: s.curve.map((p) => ({ time: p.day, value: pc(p.value, s.start) })) });
  if (s.curve.some((p) => p.bench != null)) out.push({ id: "_bench", name: `comprar ${s.bench_sym}`, color: cv("--bench"), style: 0, w1: true, data: s.curve.filter((p) => p.bench != null).map((p) => ({ time: p.day, value: pc(p.bench, s.start) })) });
  return out;
}
function drawHist() {
  const has = S.sum.curve.length > 1, box = $("#histChart");
  box.hidden = !has;
  $("#histEmpty").hidden = has;
  if (!has) { $("#histLegend").innerHTML = ""; return; }
  const ser = histSeries(), key = ser.map((x) => x.id + x.color).join();
  if (S.charts.hist && S.charts.histKey !== key) { S.charts.hist.remove(); S.charts.hist = null; delete box.dataset.tip; box.querySelectorAll(".tip").forEach((x) => x.remove()); }
  if (!S.charts.hist) {
    const ch = C.createChart(box, { ...chartOpts(box.clientHeight || 320), width: box.clientWidth, handleScroll: false, handleScale: false,
      localization: { priceFormatter: (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)} %` }, timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true } });
    S.charts.hist = ch;
    S.charts.histKey = key;
    S.charts.histS = ser.map((x) => ch.addLineSeries({ color: x.color, lineWidth: x.width || (x.w1 ? 1 : 2), lineStyle: x.style || 0, priceLineVisible: false, lastValueVisible: true, title: shortName(i18nTr(x.name), 14) }));
    const look = ser.map((x) => ({ name: x.own ? x.name : i18nTr(x.name), color: x.color }));
    chartTip(box, ch, () => S.charts.histS.map((s, i) => ({ s: S.hoff.has(ser[i].id) ? null : s, ...look[i], f: (v) => pct(v / 100) })));
    if (!S.histRO) {
      S.histRO = new ResizeObserver(() => { if (S.charts.hist && box.clientWidth) { S.charts.hist.applyOptions({ width: box.clientWidth, height: box.clientHeight || 320 }); S.charts.hist.timeScale().fitContent(); } });
      S.histRO.observe(box);
    }
  }
  ser.forEach((x, i) => { S.charts.histS[i].setData(x.data); S.charts.histS[i].applyOptions({ visible: !S.hoff.has(x.id) }); });
  S.charts.hist.timeScale().fitContent();
  $("#histLegend").innerHTML = ser.map((x) => {
    const v = x.data[x.data.length - 1].value / 100;
    return `<button class="lgd ${S.hoff.has(x.id) ? "off" : ""}" data-line="${esc(x.id)}" aria-pressed="${!S.hoff.has(x.id)}" title="Pulsa para mostrar u ocultar esta línea"><i style="background:${x.color}"></i><span ${x.own ? "data-noi18n" : ""}>${esc(x.name)}</span> <b class="${cls(v)}">${pct(v)}</b></button>`;
  }).join("");
}
$("#histLegend").addEventListener("click", (e) => {
  const b = e.target.closest("[data-line]");
  if (!b) return;
  if (S.hoff.has(b.dataset.line)) S.hoff.delete(b.dataset.line); else S.hoff.add(b.dataset.line);
  drawHist();
});

// días de un bot (o de todos): {día: {pnl, n}}
function dayMap(mode) {
  const m = {};
  for (const b of S.sum.bots) if (!mode || b.mode === mode) for (const [d, p, n] of b.daily) { const x = (m[d] = m[d] || { pnl: 0, n: 0 }); x.pnl = cents(x.pnl + p); x.n += n; }
  return m;
}
const cents = (x) => Math.round(x * 100) / 100 || 0;  // sin restos de coma flotante (−$0.00)
const ymAdd = (ym, k) => { const [y, m] = ym.split("-").map(Number), d = new Date(Date.UTC(y, m - 1 + k, 1)); return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`; };
function renderCal() {
  const m = dayMap(S.hcalBot), days = Object.keys(m).sort(), today = S.sum.today;
  const first = (days[0] || today).slice(0, 7), lastM = today.slice(0, 7);
  S.hcal = S.hcal && S.hcal >= first && S.hcal <= lastM ? S.hcal : (days.length ? days[days.length - 1] : today).slice(0, 7);
  const ym = S.hcal, [y, mo] = ym.split("-").map(Number), nd = new Date(Date.UTC(y, mo, 0)).getUTCDate();
  const max = Math.max(0.01, ...Object.values(m).map((x) => Math.abs(x.pnl)));
  const cells = [];
  let week = { pnl: 0, n: 0 }, mon = { pnl: 0, n: 0, green: 0, days: 0 }, row = [];
  const flush = () => {
    if (!row.length) return;
    while (row.length < 5) row.push(`<span class="cday none"></span>`);
    cells.push(...row, `<span class="cweek mono ${cls(week.pnl)}">${week.n ? money(week.pnl) : ""}</span>`);
    row = []; week = { pnl: 0, n: 0 };
  };
  for (let d = 1; d <= nd; d++) {
    const wd = (new Date(Date.UTC(y, mo - 1, d)).getUTCDay() + 6) % 7;
    if (wd > 4) { flush(); continue; }
    if (!row.length) for (let k = 0; k < wd; k++) row.push(`<span class="cday none"></span>`);
    const iso = `${ym}-${String(d).padStart(2, "0")}`, x = m[iso];
    if (x) {
      week.pnl = cents(week.pnl + x.pnl); week.n += x.n; mon.pnl = cents(mon.pnl + x.pnl); mon.n += x.n; mon.days++; mon.green += x.pnl > 0;
      const a = (0.16 + 0.5 * Math.min(1, Math.abs(x.pnl) / max)).toFixed(2);
      row.push(`<button class="cday ${cls(x.pnl)}" style="--a:${a}" data-day="${iso}" title="${dayLabel(iso)}: ver sus operaciones"><span>${d}</span><b class="mono">${money(x.pnl)}</b><i>${x.n} op.</i></button>`);
    } else row.push(`<span class="cday ${iso > today ? "fut" : ""} ${iso === today ? "now" : ""}"><span>${d}</span></span>`);
  }
  flush();
  const opts = `<option value="">todos los bots</option>` + S.sum.bots.map((b) => `<option value="${esc(b.mode)}" ${S.hcalBot === b.mode ? "selected" : ""} data-noi18n>${esc(b.name)}</option>`).join("");
  $("#histCal").innerHTML = `<div class="cardhead"><h2>Calendario</h2><select class="sel" data-calbot aria-label="Bot del calendario">${opts}</select><div class="spacer"></div>
      <div class="daynav"><button data-cal="-1" aria-label="Mes anterior" ${ym <= first ? "disabled" : ""}>◀</button><span class="calm">${monthLabel(ym)}</span><button data-cal="1" aria-label="Mes siguiente" ${ym >= lastM ? "disabled" : ""}>▶</button></div></div>
    <div class="cal"><span class="cwd">lun</span><span class="cwd">mar</span><span class="cwd">mié</span><span class="cwd">jue</span><span class="cwd">vie</span><span class="cwd">semana</span>${cells.join("")}</div>
    <div class="muted small calsum">${mon.n ? `<b class="${cls(mon.pnl)}">${money(mon.pnl)}</b> en el mes · ${mon.green} de ${mon.days} días en positivo · ${mon.n} ${mon.n === 1 ? "operación" : "operaciones"}` : "Sin operaciones cerradas este mes."}</div>`;
}
$("#histCal").addEventListener("click", (e) => {
  const n = e.target.closest("[data-cal]"), d = e.target.closest("[data-day]");
  if (n) { S.hcal = ymAdd(S.hcal, +n.dataset.cal); renderCal(); }
  if (d) openOps({ from: d.dataset.day, to: d.dataset.day, bot: S.hcalBot });
});
$("#histCal").addEventListener("change", (e) => { if (e.target.dataset.calbot !== undefined) { S.hcalBot = e.target.value; renderCal(); } });

function renderMonths() {
  const bots = S.sum.bots, per = bots.map((b) => { const m = {}; for (const [d, p] of b.daily) m[d.slice(0, 7)] = cents((m[d.slice(0, 7)] || 0) + p); return m; });
  const months = [...new Set(per.flatMap((m) => Object.keys(m)))].sort().reverse();
  $("#histMonths").innerHTML = `<tr><th>Mes</th>${bots.map((b) => `<th class="r" data-noi18n>${esc(b.name)}</th>`).join("")}<th class="r">Total</th></tr>` +
    (months.length ? months.map((mo) => {
      const v = per.map((m) => m[mo]), tot = cents(v.reduce((a, b) => a + (b || 0), 0));
      return `<tr><td>${monthLabel(mo)}</td>${v.map((x) => `<td class="r mono ${cls(x || 0)}">${x == null ? `<span class="muted">—</span>` : money(x)}</td>`).join("")}<td class="r mono ${cls(tot)}"><b>${money(tot)}</b></td></tr>`;
    }).join("") : `<tr><td colspan="${bots.length + 2}" class="empty">Sin operaciones todavía.</td></tr>`);
}

// ------------------------------------------------------------------ OPERACIONES
function openOps(f) {  // abre la pestaña con estos filtros
  S.hf = { ...HF0, ...f };
  S.hpage = 1;
  S.htab = "ops";
  localStorage.setItem("pd_htab", "ops");
  renderHist();
  window.scrollTo(0, 0);
}
const opsQuery = (extra) => new URLSearchParams(Object.entries({ ...S.hf, ...extra }).filter(([, v]) => v !== "" && v != null)).toString();
const REASON_FULL = (r) => reasonShort[r] || r || "—";
async function loadOps(withForm) {
  const seq = (S.opsSeq = (S.opsSeq || 0) + 1);
  let d;
  if (!S.trd) $("#opsList").innerHTML = skel(6);
  try { d = await api("/api/v2/trades?" + opsQuery({ page: S.hpage })); }
  catch (e) { $("#opsList").innerHTML = `<div class="neg" style="padding:14px 0">${esc(e.message)}</div>`; return; }
  if (seq !== S.opsSeq) return;  // llegó una respuesta vieja
  S.trd = d;
  S.hpage = d.page;
  if ((withForm && !$("#opsForm").contains(document.activeElement)) || !$("#opsForm").innerHTML) renderOpsForm();
  renderOpsList();
}
function renderOpsForm() {
  const f = S.hf, o = S.trd.options;
  const sel = (k, label, opts) => `<label class="fl"><span>${label}</span><select class="sel" data-f="${k}">${opts.map(([v, l, own]) => `<option value="${esc(v)}" ${f[k] === v ? "selected" : ""} ${own ? "data-noi18n" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  const keep = (list, v) => (v && !list.some((x) => x[0] === v) ? [...list, [v, v, true]] : list);
  $("#opsForm").innerHTML = `<details class="filters" ${innerWidth > 900 || S.fopen ? "open" : ""}><summary><b>Filtros</b> <span class="muted small" id="fCount"></span></summary>
    <div class="fgrid">
      <label class="fl wide"><span>Buscar</span><input class="txt" type="search" data-f="q" value="${esc(f.q)}" maxlength="80" placeholder="nota, etiqueta, bot o ETF"></label>
      ${sel("bot", "Bot", keep([["", "todos"], ...o.bots.map((b) => [b.mode, b.name, true])], f.bot))}
      ${sel("result", "Resultado", [["", "todos"], ["win", "ganadoras"], ["loss", "perdedoras"], ["open", "abiertas"]])}
      ${sel("side", "Apuesta", [["", "las dos"], ["long", "sube ▲"], ["short", "baja ▼"]])}
      ${sel("reason", "Motivo de la venta", keep([["", "todos"], ...o.reasons.map((r) => [r, REASON_FULL(r)])], f.reason))}
      ${sel("tag", "Etiqueta", keep([["", "todas"], ["(sin etiqueta)", "(sin etiqueta)"], ...o.all_tags.map((t) => [t, t, true])], f.tag))}
      ${o.virtual || f.kind !== "real" ? sel("kind", "Tipo", [["real", "en la cuenta"], ["virtual", "solo aviso"], ["all", "todas"]]) : ""}
      <label class="fl"><span>Desde</span><input class="txt" type="date" data-f="from" value="${esc(f.from)}"></label>
      <label class="fl"><span>Hasta</span><input class="txt" type="date" data-f="to" value="${esc(f.to)}"></label>
      ${sel("sort", "Orden", [["new", "más recientes"], ["old", "más antiguas"], ["best", "mayor ganancia"], ["worst", "mayor pérdida"]])}
    </div></details>`;
}
function renderOpsList() {
  const d = S.trd, s = d.stats, f = S.hf;
  const nf = Object.keys(HF0).filter((k) => k !== "sort" && f[k] !== HF0[k]).length;
  if ($("#fCount")) $("#fCount").textContent = nf ? `${nf} ${nf === 1 ? "activo" : "activos"}` : "";
  const kpi = (v, l, c = "") => `<div><b class="mono ${c}">${v}</b><span>${l}</span></div>`;
  const chips = d.options.tags.slice(0, 10).map((t) => `<button class="hchip ${f.tag === t.tag ? "on" : ""}" data-jtag="${esc(t.tag)}" aria-pressed="${f.tag === t.tag}">
    <b ${t.tag === "(sin etiqueta)" ? "" : "data-noi18n"}>${esc(t.tag)}</b> · ${t.n} op. · <span class="${cls(t.pnl)}">${money(t.pnl)}</span> · ${Math.round((t.wins / t.n) * 100)} % ganadoras</button>`).join("");
  const rows = d.rows.map((t) => {
    const key = `${t.mode}:${t.id}`, editing = S.jEdit === key, done = t.status === "closed";
    const main = `<tr class="${editing ? "jediting" : ""}"><td class="mono" data-l="Cuándo">${t.day ? dayLabel(t.day) : "—"} ${showHm(t.buy_time)}</td><td data-l="Bot" data-noi18n>${esc(t.bot)}</td>
      <td data-l="Operación"><span class="chip ${t.side === "CALL" ? "up" : "down"}">${t.side === "CALL" ? "▲" : "▼"} ${esc(t.contract)}</span> <span class="muted mono">${fq(t.qty)}</span>${t.virtual ? ` <span class="badge">solo aviso</span>` : ""}</td>
      <td class="r mono" data-l="Entrada → salida">${usd(t.buy_price)} → ${done ? usd(t.sell_price) : "—"}</td><td data-l="Motivo">${done ? esc(REASON_FULL(t.exit_reason)) : `<span class="muted">abierta</span>`}</td>
      <td class="r mono" data-l="Resultado">${done ? `<b class="${cls(t.pnl)}">${money(t.pnl)}</b> <span class="muted">${pct(t.pnl_pct)}</span>` : "—"}</td>
      <td class="jnote" data-l="Nota y etiquetas" data-noi18n>${t.tags.map((x) => `<span class="chip">${esc(x)}</span>`).join(" ")}${t.tags.length && t.note ? "<br>" : ""}${esc(t.note)}</td>
      <td><button class="btn ghost small" data-jedit="${key}" title="Escribir una nota o poner etiquetas" aria-label="Escribir una nota o poner etiquetas">✎</button></td></tr>`;
    if (!editing) return main;
    return main + `<tr class="jform"><td colspan="8"><div class="jformbox">
      <label class="small muted" for="jNote">Nota: ¿por qué entró? ¿qué aprendiste? (solo la ves tú)</label>
      <textarea class="txt" id="jNote" rows="3" maxlength="2000" placeholder="Por ejemplo: entró justo antes del dato de empleo; el hueco de apertura era enorme…">${esc(t.note)}</textarea>
      <label class="small muted" for="jTags">Etiquetas, separadas por comas (máximo 8)</label>
      <input class="txt" id="jTags" maxlength="200" value="${esc(t.tags.join(", "))}" placeholder="fed, hueco grande, error mío" list="jTagList">
      <datalist id="jTagList">${d.options.all_tags.map((x) => `<option value="${esc(x)}">`).join("")}</datalist>
      <div class="btnrow"><button class="btn primary small" data-jsave="${key}">Guardar</button><button class="btn ghost small" data-jcancel>Cancelar</button></div>
    </div></td></tr>`;
  }).join("");
  const pager = d.pages > 1 ? `<div class="pager"><button class="btn small" data-page="${d.page - 1}" ${d.page <= 1 ? "disabled" : ""}>◀ Anterior</button><span class="muted small">Página ${d.page} de ${d.pages}</span><button class="btn small" data-page="${d.page + 1}" ${d.page >= d.pages ? "disabled" : ""}>Siguiente ▶</button></div>` : "";
  $("#opsList").innerHTML = `${chips ? `<div class="hchips">${chips}</div>` : ""}
    ${s.n ? `<div class="statgrid opsk">${kpi(s.n, s.virtual_only ? "virtuales cerradas" : "cerradas")}${kpi(money(s.pnl), s.virtual_only ? "resultado virtual" : "resultado", cls(s.pnl))}${kpi(Math.round((s.wins / s.n) * 100) + " %", "ganadoras")}${kpi(money(s.avg), "media por operación", cls(s.avg))}${kpi(s.pf == null ? "—" : s.pf.toFixed(2), "factor de beneficio")}${kpi(`${money(s.best)} / ${money(s.worst)}`, "mejor / peor")}</div>` : ""}
    <div class="cardhead opshead"><span class="muted small">${d.total} ${d.total === 1 ? "operación" : "operaciones"}${nf ? ` con estos filtros (de ${d.all} en total)` : ""}</span><div class="spacer"></div>
      ${nf ? `<button class="btn small ghost" data-fclear>Quitar filtros</button>` : ""}<a class="btn small" href="/api/v2/trades.csv?${esc(opsQuery())}">Descargar CSV</a><button class="btn small" data-reports>Informe PDF e impuestos</button></div>
    <div class="tablewrap"><table class="tbl jtable opstable cardsm"><tr><th>Cuándo</th><th>Bot</th><th>Operación</th><th class="r">Entrada → salida</th><th>Motivo</th><th class="r">Resultado</th><th>Nota y etiquetas</th><th></th></tr>
    ${rows || `<tr><td colspan="8" class="empty">${d.all ? "Ninguna operación con estos filtros." : "Todavía no hay operaciones. Aparecerán aquí cuando los bots empiecen a operar."}</td></tr>`}</table></div>${pager}`;
}
$("#opsForm").addEventListener("toggle", (e) => { if (e.target.matches("details")) S.fopen = e.target.open; }, true);
function setFilter(k, v) {
  if (S.hf[k] === v) return;
  if (keepNote()) return renderOpsForm();
  S.jEdit = null;
  S.hf[k] = v;
  S.hpage = 1;
  loadOps(false);
}
$("#opsForm").addEventListener("change", (e) => { if (e.target.dataset.f && e.target.dataset.f !== "q") setFilter(e.target.dataset.f, e.target.value); });
$("#opsForm").addEventListener("input", (e) => {
  if (e.target.dataset.f !== "q") return;
  clearTimeout(S.qT);
  const v = e.target.value;
  S.qT = setTimeout(() => setFilter("q", v.trim()), 350);
});
$("#opsList").addEventListener("click", async (e) => {
  const at = (s) => e.target.closest(s);
  const ed = at("[data-jedit]"), sv = at("[data-jsave]"), tg = at("[data-jtag]"), pg = at("[data-page]");
  if ((ed || pg || at("[data-fclear]")) && keepNote()) return;
  if (ed) { S.jEdit = S.jEdit === ed.dataset.jedit ? null : ed.dataset.jedit; return renderOpsList(); }
  if (at("[data-jcancel]")) { S.jEdit = null; return renderOpsList(); }
  if (at("[data-fclear]")) { S.jEdit = null; S.hf = { ...HF0 }; S.hpage = 1; return loadOps(true); }
  if (tg) { setFilter("tag", S.hf.tag === tg.dataset.jtag ? "" : tg.dataset.jtag); return renderOpsForm(); }
  if (pg) { S.jEdit = null; S.hpage = +pg.dataset.page; await loadOps(false); $("#h-ops").scrollIntoView({ block: "start" }); return; }
  if (sv) {
    const i = sv.dataset.jsave.lastIndexOf(":"), mode = sv.dataset.jsave.slice(0, i), id = sv.dataset.jsave.slice(i + 1);
    sv.disabled = true;
    try {
      await post(`/api/v2/journal/${mode}/${id}`, { note: $("#jNote").value, tags: $("#jTags").value });
      S.jEdit = null;
      toast("Guardado en el diario");
    } catch (err) { toast(err.message, 8000, true); sv.disabled = false; return; }
    loadOps(true);
  }
});

// ------------------------------------------------------------------ COMPARAR
function renderCompare() {
  const b = S.sum.bots, row = (label, f) => `<tr><td>${label}</td>${b.map((x) => `<td class="r mono">${f(x)}</td>`).join("")}</tr>`;
  const col = (v, t) => `<span class="${cls(v)}">${t}</span>`;
  $("#histStats").innerHTML = `<tr><th></th>${b.map((x) => `<th class="r" data-noi18n>${esc(x.name)}</th>`).join("")}</tr>` +
    row("Capital inicial", (x) => usd(x.capital)) + row("Valor ahora", (x) => usd(x.value)) +
    row("Resultado", (x) => col(x.value - x.capital, `${money(x.value - x.capital)} (${pct(x.capital ? x.value / x.capital - 1 : 0)})`)) +
    row("Operaciones", (x) => x.n) + row("Ganadoras", (x) => (x.n ? Math.round((x.wins / x.n) * 100) + " %" : "—")) +
    row("Media por operación", (x) => (x.n ? col(x.avg, money(x.avg)) : "—")) + row("Factor de beneficio", (x) => (x.pf == null ? "—" : x.pf.toFixed(2))) +
    row("Días en positivo", (x) => (x.days ? `${x.green_days} de ${x.days}` : "—")) + row("Mejor / peor operación", (x) => (x.n ? `${money(x.best)} / ${money(x.worst)}` : "—")) +
    row("Peor caída desde un máximo", (x) => (x.days ? pct(x.max_dd_pct) : "—"));
}
