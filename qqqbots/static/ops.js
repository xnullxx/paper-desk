"use strict";
// Ajustes → Funcionamiento y riesgo (límites de toda la cuenta, stop en Alpaca, arranque automático)
// y, en la ficha de cada bot, el informe "real frente a simulado" del último día.

async function renderOps() {
  let o;
  try { o = await api("/api/v2/ops"); } catch (e) { return; }
  const r = o.risk;
  const lim = r.max_daily_loss ? `${money(o.today_pnl)} de −${usd(r.max_daily_loss, 0)}` : money(o.today_pnl);
  $("#ops").innerHTML = `<div class="cardhead"><h2>Funcionamiento y riesgo</h2><span class="muted small">para toda la cuenta, sumando todos los bots</span></div>
    ${o.tripped ? `<div class="alert">⛔ Hoy se alcanzó el límite de pérdida de la cuenta: se vendió todo y los bots no abren más operaciones hasta mañana.</div>` : ""}
    <div class="setrow"><div><b>Pérdida máxima del día</b><div class="muted small">Si la suma de todos los bots (cerrado + abierto) pierde esto en un día, vende todo y los pausa. 0 = sin límite. Hoy: <span class="${cls(o.today_pnl)}">${lim}</span>.</div></div>
      <span class="numwrap"><input class="num" type="number" min="0" step="10" data-risk="max_daily_loss" value="${r.max_daily_loss}"><span class="muted">$</span></span></div>
    <div class="setrow"><div><b>Dinero invertido a la vez, como máximo</b><div class="muted small">Ningún bot abre una operación si con ella se pasaría de esta cantidad entre todos. 0 = sin límite. Ahora: ${usd(o.invested)}.</div></div>
      <span class="numwrap"><input class="num" type="number" min="0" step="10" data-risk="max_exposure" value="${r.max_exposure}"><span class="muted">$</span></span></div>
    <div class="setrow"><div><b>Dejar también el stop puesto en Alpaca</b><div class="muted small">Además de vigilarlo el programa, deja una orden stop en Alpaca al comprar: si el ordenador o el programa se apagan, el stop de pérdida se ejecuta igual. (No cubre la venta al final del día.) Si Alpaca no la acepta, avisa y el programa sigue vigilándolo como siempre.</div></div>
      <span class="tog ${r.server_stops ? "on" : ""}" data-risk-tog="server_stops"><span class="sw"></span></span></div>
    <div class="setrow"><div><b>Arrancar solo al encender el ordenador</b><div class="muted small">Al iniciar sesión en Windows arranca el programa con el <b>supervisor</b>, que lo vuelve a arrancar y te avisa por Telegram si se cae o se queda colgado. Mientras el mercado está abierto, el programa impide que Windows se suspenda.
        ${o.supervised ? `<br><span class="pos">Ahora mismo funciona con supervisor.</span>` : `<br>Ahora mismo funciona sin supervisor (arrancado con <span class="mono">qqq.cmd run</span>).`}</div></div>
      <span class="tog ${o.autostart.on ? "on" : ""}" data-autostart><span class="sw"></span></span></div>
    <div class="setrow"><div><b>Copias de seguridad</b><div class="muted small">Cada día tras el cierre se copian las operaciones, los bots creados y tus estrategias privadas en
        <span class="mono">qqqbots_data/backups</span> (se guardan las 14 últimas). ${o.backups.last ? `Última: <span class="mono">${esc(o.backups.last.folder)}</span> (${(o.backups.last.bytes / 1e6).toFixed(1)} MB).` : "Todavía no hay ninguna."}
        Para volver a una: <span class="mono">qqq.cmd restore</span> con el programa parado.</div></div>
      <button class="btn small" data-backup>Hacer una copia ahora</button></div>
    <div class="setrow"><div><b>Registro del programa</b><div class="muted small">Lo que va haciendo, con fecha y hora (<span class="mono">qqqbots_data/logs</span>, sin claves).</div></div>
      <button class="btn small" data-logs>${S.showLogs ? "Ocultar" : "Ver las últimas líneas"}</button></div>
    ${S.showLogs ? `<pre class="logbox" id="logBox">Cargando…</pre>` : ""}`;
  $("#appVersion").textContent = `Paper Desk ${o.version}`;
  if (S.showLogs) {
    try {
      const l = await api("/api/v2/logs?lines=150");
      $("#logBox").textContent = l.lines.join("\n") || "Todavía no hay registro (se crea al arrancar con qqq.cmd run).";
      $("#logBox").scrollTop = 1e9;
    } catch (e) { $("#logBox").textContent = e.message; }
  }
}
$("#ops").addEventListener("change", async (e) => {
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
$("#ops").addEventListener("click", async (e) => {
  if (e.target.closest("[data-logs]")) { S.showLogs = !S.showLogs; return renderOps(); }
  const bk = e.target.closest("[data-backup]");
  if (bk) {
    bk.disabled = true; bk.textContent = "Copiando…";
    try { const r = await post("/api/v2/backup", {}); toast(`Copia hecha: ${r.dbs.length} bases y ${r.files.length} archivos`); }
    catch (err) { toast(err.message); }
    return renderOps();
  }
  const t = e.target.closest("[data-risk-tog],[data-autostart]");
  if (!t) return;
  try {
    if (t.dataset.riskTog) await post("/api/v2/risk", { [t.dataset.riskTog]: !t.classList.contains("on") });
    else {
      const on = !t.classList.contains("on");
      if (on && !confirm("¿Arrancar Paper Desk solo al iniciar sesión en Windows?\n\nSe añade un acceso en tu carpeta Inicio (puedes quitarlo aquí mismo).")) return;
      await post("/api/v2/autostart", { on });
      toast(on ? "Arranque automático activado." : "Arranque automático desactivado.");
    }
  } catch (err) { toast("No se pudo: " + err.message); }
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
