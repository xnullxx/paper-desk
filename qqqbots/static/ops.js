"use strict";
// Ajustes → Riesgo (límites de toda la cuenta, stop en Alpaca) y Ajustes → Programa (estado, arranque automático, copias
// y registro); en la ficha de cada bot, el informe "real frente a simulado" del último día.

async function renderOps() {  // después de cambiar algo: vuelve a leer y pinta la sección abierta
  await loadSetInfo();
  renderSetMenu();
  if (S.setSec === "riesgo") renderRisk();
  if (S.setSec === "programa") await renderSys();
}
function renderRisk() {
  const o = S.ops;
  if (!o) return;
  const r = o.risk, cap = S.ov.totals.capital_now;
  const lossRow = (key, kind, title, help, now) => {
    const v = r[key], p = (o.pnl || {})[kind] ?? (kind === "day" ? o.today_pnl : 0);
    return `<div class="setrow" data-s="${key}"><div><b>${title}</b><div class="muted small">${help}</div><div class="small"><span>${now}</span> <span class="${cls(p)}">${v ? `${money(p)} de −${usd(v, 0)}` : money(p)}</span></div>${share(v)}${bar(-p, v)}</div>
      <span class="numwrap"><input class="num" type="number" min="0" step="10" data-risk="${key}" value="${v}" aria-label="${title}"><span class="muted">$</span></span></div>`;
  };
  const share = (v) => (v && cap ? `<div class="muted small full">${usd(v, 0)} es el ${+((v / cap) * 100).toFixed(1)} % del capital de los bots.</div>` : "");
  const bar = (v, max) => (max ? `<div class="meter" aria-hidden="true"><i class="${v / max >= 0.8 ? "hot" : ""}" style="width:${Math.max(0, Math.min(100, (v / max) * 100)).toFixed(0)}%"></i></div>` : "");
  paint($("#riskCard"), `<div class="cardhead"><h2>Riesgo</h2><span class="muted small">para toda la cuenta, sumando todos los bots</span></div>
    ${(o.tripped_periods || []).filter((k) => k !== "day").map((k) => `<div class="alert">⛔ <span>${k === "week" ? "Esta semana se alcanzó el límite de pérdida de la cuenta: los bots no abren más operaciones hasta la semana que viene." : "Este mes se alcanzó el límite de pérdida de la cuenta: los bots no abren más operaciones hasta el mes que viene."}</span></div>`).join("")}
    ${o.tripped ? `<div class="alert">⛔ Hoy se alcanzó el límite de pérdida de la cuenta: se vendió todo y los bots no abren más operaciones hasta mañana.</div>` : ""}
    ${lossRow("max_daily_loss", "day", "Pérdida máxima del día", "Si la suma de todos los bots (cerrado + abierto) pierde esto en un día, vende todo y los pausa. 0 = sin límite.", "Hoy:")}
    ${lossRow("max_weekly_loss", "week", "Pérdida máxima de la semana", "Igual, sumando desde el lunes. Al llegar no se abre nada más hasta la semana siguiente (o hasta que subas el límite). 0 = sin límite.", "Esta semana:")}
    ${lossRow("max_monthly_loss", "month", "Pérdida máxima del mes", "Igual, sumando desde el día 1. Al llegar no se abre nada más hasta el mes siguiente (o hasta que subas el límite). 0 = sin límite.", "Este mes:")}
    <div class="setrow" data-s="max_exposure"><div><b>Dinero invertido a la vez, como máximo</b><div class="muted small">Ningún bot abre una operación si con ella se pasaría de esta cantidad entre todos. 0 = sin límite.</div><div class="small">Ahora: ${usd(o.invested)}</div>${share(r.max_exposure)}${bar(o.invested, r.max_exposure)}</div>
      <span class="numwrap"><input class="num" type="number" min="0" step="10" data-risk="max_exposure" value="${r.max_exposure}" aria-label="Dinero invertido a la vez, como máximo"><span class="muted">$</span></span></div>
    <div class="setrow" data-s="same_bet"><div><b>Apuestas repetidas</b><div class="muted small">Qué hacer si un bot va a abrir algo que gana y pierde igual que lo que ya tiene otro (el mismo mercado, o dos que se mueven casi a la vez): nada, avisar o no dejarle abrir.</div></div>
      <div class="seg" role="group" aria-label="Apuestas repetidas">${[["nada", "Nada"], ["avisar", "Avisar"], ["bloquear", "No abrir"]].map(([k, l]) => `<button class="${r.same_bet === k ? "on" : ""}" data-risk-set="same_bet" data-v="${k}">${l}</button>`).join("")}</div></div>
    <div class="setrow" data-s="drift_pct"><div><b>Pausar un bot que se aleja de su simulación</b><div class="muted small">Tras el cierre compara sus últimos 10 días con operaciones con la simulación. Si va peor que ella por más de este % de su capital, lo pausa y te avisa. Hacen falta al menos 5 días. 0 = apagado.</div></div>
      <span class="numwrap"><input class="num" type="number" min="0" max="100" step="1" data-risk="drift_pct" value="${r.drift_pct}" aria-label="Pausar un bot que se aleja de su simulación"><span class="muted">%</span></span></div>
    <div class="setrow" data-s="server_stops"><div><b>Dejar también el stop puesto en Alpaca</b><div class="muted small">Además de vigilarlo el programa, deja una orden stop en Alpaca al comprar: si el ordenador o el programa se apagan, el stop de pérdida se ejecuta igual. (No cubre la venta al final del día.) Si Alpaca no la acepta, avisa y el programa sigue vigilándolo como siempre.</div></div>
      ${tog(r.server_stops, `data-risk-tog="server_stops"`, "Dejar también el stop puesto en Alpaca")}</div>
    <p class="muted small">Los límites de cada bot (stop, operaciones al día…) están en su estrategia: <a href="#ajustes/bots">Bots</a>.</p>`);
}
function sysStateHtml() {
  const o = S.ops, m = S.ov.market;
  const ago = m.updated ? dur(Date.parse(S.ov.now) - Date.parse(m.updated)) : "";
  if (engineDown()) return `<span class="dot red"></span><b class="neg">Parado.</b> Los bots no están vigilando ni operando. Arráncalo con <span class="mono">qqq.cmd supervise</span>.${ago ? `<br><span>Última señal hace ${ago}.</span>` : ""}`;
  return o && o.supervised ? `<span class="dot green"></span><b>En marcha con supervisor.</b> Si se cae o se queda colgado, se vuelve a arrancar solo y te avisa.`
    : `<span class="dot yellow"></span><b>En marcha sin supervisor.</b> Si se cae, nadie lo vuelve a arrancar. Es mejor abrirlo con <span class="mono">qqq.cmd supervise</span>.`;
}
function renderSysState() {
  const el = $("#sysState"), html = sysStateHtml();
  if (el && S.sysHtml !== html) { S.sysHtml = html; el.innerHTML = html; }
}
async function renderSys() {
  const o = S.ops;
  if (!o) return;
  S.sysHtml = sysStateHtml();
  paint($("#sysCard"), `<div class="cardhead"><h2>Programa</h2><span class="muted small">Paper Desk ${esc(o.version)}</span></div>
    <div class="setrow" data-s="state"><div><b>Estado</b><div class="muted small" id="sysState">${S.sysHtml}</div></div></div>
    <div class="setrow" data-s="autostart"><div><b>Arrancar solo al encender el ordenador</b><div class="muted small">Al iniciar sesión en Windows arranca el programa con el <b>supervisor</b>, que lo vuelve a arrancar y te avisa por Telegram si se cae o se queda colgado. Mientras el mercado está abierto, el programa impide que Windows se suspenda.</div></div>
      ${tog(o.autostart.on, "data-autostart", "Arrancar solo al encender el ordenador")}</div>
    <div class="setrow" data-s="backups"><div><b>Copias de seguridad</b><div class="muted small">Cada día tras el cierre se copian las operaciones, los bots creados y tus estrategias privadas en
        <span class="mono">qqqbots_data/backups</span> (se guardan las 14 últimas).</div><div class="small">${o.backups.last ? `Última: <span class="mono">${esc(o.backups.last.folder)}</span> (${(o.backups.last.bytes / 1e6).toFixed(1)} MB).` : "Todavía no hay ninguna."}
</div></div>
      <span class="btnrow"><button class="btn small" data-bkshow aria-expanded="${!!S.showBk}">${S.showBk ? "Ocultar las copias" : "Ver y restaurar"}</button><button class="btn small" data-backup>Hacer una copia ahora</button></span></div>
    ${S.showBk ? `<div id="bkList">${skel(3)}</div>` : ""}
    <div class="setrow" data-s="logs"><div><b>Registro del programa</b><div class="muted small">Lo que va haciendo, con fecha y hora (<span class="mono">qqqbots_data/logs</span>, sin claves).</div></div>
      <button class="btn small" data-logs aria-expanded="${!!S.showLogs}">${S.showLogs ? "Ocultar" : "Ver las últimas líneas"}</button></div>
    ${S.showLogs ? `<pre class="logbox" id="logBox">Cargando…</pre>` : ""}`);
  $("#appVersion").textContent = `Paper Desk ${o.version}`;
  if (S.showBk) renderBackups();  // extra.js
  if (S.showLogs) {
    try {
      const l = await api("/api/v2/logs?lines=150");
      if (!$("#logBox")) return;
      $("#logBox").textContent = l.lines.join("\n") || "Todavía no hay registro (se crea al arrancar con qqq.cmd run).";
      $("#logBox").scrollTop = 1e9;
    } catch (e) { if ($("#logBox")) $("#logBox").textContent = e.message; }
  }
}
$("#riskCard").addEventListener("change", async (e) => {
  const el = e.target.closest("[data-risk]");
  if (!el) return;
  const key = el.dataset.risk, raw = el.value.trim(), v = raw === "" ? null : Number(raw);
  if (v === null || !isFinite(v) || v < 0) toast("No se ha cambiado: escribe un número igual o mayor que 0. Para quitar el límite, escribe 0.", 8000, true);
  else if (v === 0 && +el.defaultValue > 0 && !confirm("¿Quitar este límite? Con 0 no hay ninguna protección de ese tipo para toda la cuenta.")) toast("Se mantiene el límite.");
  else {
    try { await post("/api/v2/risk", { [key]: v }); toast(v ? "Límite guardado." : "Guardado: sin límite."); }
    catch (err) { toast("No se pudo guardar: " + err.message, 8000, true); }
  }
  renderOps();
});
$("#riskCard").addEventListener("click", async (e) => {
  const t = e.target.closest("[data-risk-tog],[data-risk-set]");
  if (!t) return;
  try { await post("/api/v2/risk", t.dataset.riskSet ? { [t.dataset.riskSet]: t.dataset.v } : { [t.dataset.riskTog]: !t.classList.contains("on") }); }
  catch (err) { toast("No se pudo: " + err.message, 8000, true); }
  renderOps();
});
$("#sysCard").addEventListener("click", async (e) => {
  if (e.target.closest("[data-bkshow]")) { S.showBk = !S.showBk; return renderSys(); }
  if (e.target.closest("[data-logs]")) { S.showLogs = !S.showLogs; return renderSys(); }
  const bk = e.target.closest("[data-backup]"), t = e.target.closest("[data-autostart]");
  if (bk) {
    bk.disabled = true; bk.textContent = "Copiando…";
    try { const r = await post("/api/v2/backup", {}); toast(`Copia hecha: ${r.dbs.length} bases y ${r.files.length} archivos`); }
    catch (err) { toast(err.message, 8000, true); }
    return renderOps();
  }
  if (!t) return;
  const on = !t.classList.contains("on");
  if (on && !confirm("¿Arrancar Paper Desk solo al iniciar sesión en Windows?\n\nSe añade un acceso en tu carpeta Inicio (puedes quitarlo aquí mismo).")) return;
  try {
    await post("/api/v2/autostart", { on });
    toast(on ? "Arranque automático activado." : "Arranque automático desactivado.");
  } catch (err) { toast("No se pudo: " + err.message, 8000, true); }
  renderOps();
});

// ------------------------------------------------------------------ ficha del bot: real frente a simulado
async function renderLiveCheck(mode) {
  const box = $("#liveCheck");
  let r = null;
  try { r = await api(`/api/v2/livecheck/${mode}`); } catch (e) { /* sin informe */ }
  if (!r) { box.hidden = true; return; }
  box.hidden = false;
  if (r.error) {
    box.innerHTML = `<div class="cardhead"><h2>Real frente a simulado</h2><span class="muted small">${dayLabel(r.day)}</span></div><div class="muted">No se pudo hacer el informe: ${esc(r.error)}</div>`;
    return;
  }
  const side = (x) => (x ? `${x.time} ${esc(x.etf)} ${usd(x.buy)} → ${x.out} ${usd(x.sell)} · <b class="${cls(x.pnl)}">${money(x.pnl)}</b>` : `<span class="muted">—</span>`);
  box.innerHTML = `<div class="cardhead"><h2>Real frente a simulado</h2><span class="muted small">${dayLabel(r.day)} · la simulación repite el día con las mismas reglas y costes realistas</span></div>
    <div class="botkpis"><div><b class="mono ${cls(r.live.pnl)}">${money(r.live.pnl)}</b><span>real (${r.live.n} op.)</span></div>
      <div><b class="mono ${cls(r.sim.pnl)}">${money(r.sim.pnl)}</b><span>simulado (${r.sim.n} op.)</span></div>
      <div><b class="mono ${cls(r.diff)}">${money(r.diff)}</b><span>diferencia</span></div></div>
    <div class="${r.same_trades ? "muted" : "warnc"} small" style="margin:8px 0">${esc(r.note)}</div>
    ${r.pairs.length ? `<div class="tablewrap"><table class="tbl"><tr><th>Real</th><th>Simulado</th></tr>${r.pairs.map((p) => `<tr><td class="mono small">${side(p.live)}</td><td class="mono small">${side(p.sim)}</td></tr>`).join("")}</table></div>` : ""}`;
}
