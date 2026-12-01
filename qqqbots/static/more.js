"use strict";
// Paper Desk — versiones de los bots, informes para guardar (PDF y CSV) y galería comprobada.

// ------------------------------------------------------------------ VERSIONES
const VER_LAB = {
  und: "Mercado", leverage: "ETF", timeframe: "Velas de los indicadores", source: "Quién decide", "eval.mode": "Comprobar las reglas", "eval.every_min": "Cada cuántos minutos", "eval.times": "Horas", entry_start: "Abrir desde", entry_end: "Abrir hasta",
  long: "Reglas para comprar al alza", short: "Reglas para apostar a la baja", exit_long: "Reglas para cerrar las de alza", exit_short: "Reglas para cerrar las de baja",
  "protect.stop_loss": "Stop de pérdida", "protect.take_profit": "Objetivo de ganancia", "protect.trailing": "Stop que sigue al precio", "protect.max_hold_min": "Tiempo máximo dentro", "protect.close_before_min": "Cerrar antes del final",
  "protect.stop_mode": "Tipo de stop", "protect.stop_atr_mult": "Stop en veces el ATR", "protect.breakeven_at": "Stop a la entrada", "protect.partial_tp": "Vender una parte", "protect.partial_frac": "Cuánto se vende de esa parte", "protect.be_after_partial": "Stop a la entrada tras vender una parte",
  "entry.mode": "Forma de entrar", "entry.level": "Nivel de entrada", "entry.max_wait": "Espera máxima", "limits.max_trades_day": "Operaciones al día", "limits.reenter_after_stop": "Volver a entrar tras un stop", "limits.cooldown_min": "Descanso entre operaciones",
  "limits.size_pct": "Parte del capital", "limits.size_mode": "Tamaño", "limits.vol_target": "Volatilidad objetivo", "limits.vol_days": "Días de volatilidad", "filters.skip_fomc": "Días de la Fed", "filters.skip_dates": "Días concretos sin operar", "filters.skip_earnings": "Días de resultados", "filters.skip_cpi": "Días del IPC", "filters.skip_nfp": "Días de empleo",
};
function verLabel(path, labels) {
  if (labels[path]) return labels[path];
  let p = path;
  while (p) { if (VER_LAB[p]) return VER_LAB[p]; p = p.includes(".") ? p.slice(0, p.lastIndexOf(".")) : ""; }
  return path;
}
const verVal = (v) => (v === null || v === undefined ? "—" : v === true ? "sí" : v === false ? "no" : typeof v === "object" ? null : String(v));
function verChanges(list, labels) {
  const seen = new Set(), out = [];
  for (const c of list) {
    const l = verLabel(c.path, labels), a = verVal(c.from), b = verVal(c.to), rich = a === null || b === null || /conds|left|right|logic/.test(c.path);
    const k = rich ? l : l + c.path;
    if (seen.has(k)) continue;
    seen.add(k);
    out.push(`<li><span>${esc(l)}</span>${rich ? "" : ` <span class="mono muted" data-noi18n>${esc(a)} → ${esc(b)}</span>`}</li>`);
  }
  return out.length ? `<ul class="vlist">${out.join("")}</ul>` : "";
}
async function openVersions(mode) {
  const d = $("#verDlg");
  let r;
  try { r = await api(`/api/v2/versions/${mode}`); } catch (e) { return toast(e.message, 8000, true); }
  const when = (v) => (v.at ? `${dayLabel(v.at.slice(0, 10))} ${showHm(v.at)}` : "Al principio");
  const rows = r.list.map((v) => `<article class="vrow ${v.current ? "on" : ""}"><div class="vhead"><b>${esc(when(v))}</b>${v.current ? `<span class="badge live">en uso</span>` : ""}${v.note ? `<span class="muted small">${esc(v.note)}</span>` : ""}<div class="spacer"></div>
      ${v.n ? `<span class="small">${v.n} op. · <span class="mono ${cls(v.pnl)}">${money(v.pnl)}</span> · ${Math.round((v.wins / v.n) * 100)} % ganadoras</span>` : `<span class="muted small">sin operaciones</span>`}
      ${v.current ? "" : `<button class="btn small" data-vback="${esc(v.id)}">Volver a esta</button>`}</div>
    ${verChanges(v.changes, r.labels)}<details class="small"><summary class="muted">Cómo era</summary><p>${esc(v.text)}</p></details></article>`).join("");
  d.dataset.mode = mode;
  d.innerHTML = `<div class="cardhead"><h2 id="verT">Versiones de <span data-noi18n>${esc(r.bot)}</span></h2><div class="spacer"></div><button class="btn small" data-dlgx>Cerrar</button></div>
    <p class="muted small">Cada vez que guardas reglas distintas se apunta una versión, con lo que ganó o perdió mientras estuvo en uso. Volver a una no borra las demás.</p>
    ${rows || `<p>Todavía no hay ninguna: se apuntará la primera cuando guardes un cambio en las reglas.</p>`}`;
  if (!d.open) d.showModal();
}
$("#verDlg").addEventListener("click", async (e) => {
  const d = $("#verDlg"), mode = d.dataset.mode;
  if (e.target === d || e.target.closest("[data-dlgx]")) return d.close();
  const b = e.target.closest("[data-vback]");
  if (!b) return;
  if ((unsavedCb() || unsavedCfg()) && !confirm(LOSE)) return;
  if (!confirm("¿Volver a esta versión? Se aplica desde la próxima comprobación del bot.")) return;
  b.disabled = true;
  try { await post(`/api/v2/versions/${mode}/restore`, { id: b.dataset.vback }); }
  catch (err) { b.disabled = false; return toast("No se pudo: " + err.message, 8000, true); }
  toast("Hecho: el bot usa otra vez esas reglas.");
  if (S.cb && S.cb.id === mode) openCb(await api(`/api/v2/custom/${mode}`));
  else if (S.cfg && S.cfg.mode === mode) await openEditor(mode);
  refresh(true);
  openVersions(mode);
});
document.addEventListener("click", (e) => { const b = e.target.closest("[data-versions]"); if (b) { e.preventDefault(); openVersions(b.dataset.versions); } });

// ------------------------------------------------------------------ INFORMES (PDF y CSV para impuestos)
async function openReportDlg() {
  const d = $("#repDlg");
  let y;
  try { y = await api("/api/v2/report-years"); } catch (e) { return toast(e.message, 8000, true); }
  const years = y.years.length ? y.years : [y.today.slice(0, 4)];
  d.innerHTML = `<div class="cardhead"><h2 id="repT">Informes para guardar</h2><div class="spacer"></div><button class="btn small" data-dlgx>Cerrar</button></div>
    <div class="cfgroup"><h3>Informe en PDF</h3><p class="muted small">Resultado, gráfico, reparto por bot y por mes, y todas las operaciones cerradas. Solo las hechas en la cuenta: las de «solo avisar» no entran.</p>
      <div class="connform"><label class="small muted">Desde <input class="num" type="date" id="repFrom" value="${y.today.slice(0, 4)}-01-01"></label><label class="small muted">Hasta <input class="num" type="date" id="repTo" value="${y.today}"></label>
      <button class="btn primary" data-rep-pdf>Descargar PDF</button></div></div>
    <div class="cfgroup"><h3>CSV para impuestos</h3><p class="muted small">Una fila por operación vendida ese año: compra, venta, coste, ingreso y ganancia, en dólares. Se abre con Excel. Ahora son operaciones de una cuenta de prueba, así que no hay nada que declarar: sirve para tener el formato listo. Cada país tiene sus reglas (cambio a tu moneda, recompras); consúltalo con un asesor.</p>
      <div class="connform"><label class="small muted">Año <select class="sel" id="repYear" data-noi18n>${years.map((x) => `<option>${esc(x)}</option>`).join("")}</select></label><button class="btn" data-rep-csv>Descargar CSV</button></div></div>`;
  if (!d.open) d.showModal();
}
$("#repDlg").addEventListener("click", (e) => {
  const d = $("#repDlg");
  if (e.target === d || e.target.closest("[data-dlgx]")) return d.close();
  if (e.target.closest("[data-rep-pdf]")) {
    const a = $("#repFrom").value, b = $("#repTo").value;
    if (!a || !b || a > b) return toast("Revisa las fechas: la primera tiene que ser anterior a la segunda.", 6000, true);
    location.href = `/api/v2/report.pdf?date_from=${a}&date_to=${b}&lang=${I18N_LANG === "en" ? "en" : "es"}`;
  }
  if (e.target.closest("[data-rep-csv]")) location.href = `/api/v2/taxes.csv?year=${encodeURIComponent($("#repYear").value)}`;
});
document.addEventListener("click", (e) => { if (e.target.closest("[data-reports]")) { e.preventDefault(); openReportDlg(); } });

// ------------------------------------------------------------------ GALERÍA COMPROBADA
S.galBusy = new Set();
function galCheckHtml(file, c) {
  const busy = S.galBusy.has(file);
  const btn = `<button class="linkbtn" data-galcheck="${esc(file)}" ${busy ? "disabled" : ""}>${busy ? "Comprobando…" : c ? "Volver a comprobar" : "Comprobar aquí"}</button>`;
  if (!c) return `<div class="galchk"><span class="muted small">Sin comprobar en este ordenador.</span> ${btn}</div>`;
  const k = c.verdict === "pasa" ? "live" : c.verdict === "no pasa" ? "bad" : "paused";
  const lab = c.verdict === "pasa" ? "pasa la comprobación" : c.verdict === "no pasa" ? "no pasa la comprobación" : "pocos datos";
  return `<div class="galchk"><div><span class="badge ${k}">${lab}</span> <span class="small">3 años con $100 y costes realistas: <b class="mono ${cls(c.pnl)}">${money(c.pnl)}</b> · ${c.n} op.${c.win_rate != null ? ` · ${Math.round(c.win_rate * 100)} % ganadoras` : ""} · peor caída ${pct(c.max_dd_pct)}${c.bench_pct != null ? ` · comprar y mantener ${pct(c.bench_pct)}` : ""}</span></div>
    <div class="muted small">${esc(c.why)}</div><div class="muted small">${c.demo ? "Precios inventados de la demo." : `Comprobado por la app con precios reales hasta el ${dayLabel(c.to)}.`} ${btn}</div></div>`;
}
async function paintGalChecks() {
  let m = {};
  try { m = await api("/api/v2/gallery/checks"); } catch (e) { /* sin comprobar */ }
  document.querySelectorAll("[data-galres]").forEach((x) => (x.innerHTML = galCheckHtml(x.dataset.galres, m[x.dataset.galres])));
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-galcheck]"), all = e.target.closest("[data-galall]");
  if (!b && !all) return;
  e.preventDefault();
  const files = b ? [b.dataset.galcheck] : [...document.querySelectorAll("[data-galres]")].map((x) => x.dataset.galres);
  if (all) all.disabled = true;
  for (const f of files) {  // de uno en uno: cada simulación usa bastante ordenador
    if (S.galBusy.has(f)) continue;
    S.galBusy.add(f);
    await paintGalChecks();
    try { await post("/api/v2/gallery/check", { file: f }); } catch (err) { toast(err.message, 8000, true); }
    S.galBusy.delete(f);
    await paintGalChecks();
  }
  if (all) all.disabled = false;
});
