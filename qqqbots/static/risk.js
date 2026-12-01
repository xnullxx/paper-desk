"use strict";
// Paper Desk — Ajustes → Riesgo: reparto del dinero entre los bots. Historial → Día a día: lo que hizo cada bot, lo que se
// esperaba y por qué difiere.

// ------------------------------------------------------------------ REPARTO
S.al = { method: "igual", total: null };
async function renderAlloc(force) {
  const box = $("#allocCard");
  if (!force && halfTyped(box)) return;
  let d;
  try { d = await api(`/api/v2/allocation?method=${S.al.method}${S.al.total != null ? `&total=${S.al.total}` : ""}`); }
  catch (e) { box.innerHTML = `<div class="neg">${esc(e.message)}</div>`; return; }
  S.alData = d;
  if (!d.bots.length) { box.hidden = true; return; }
  box.hidden = false;
  const same = d.pairs.filter((p) => p.same);
  repaint(box, `<div class="cardhead"><h2>Reparto del dinero</h2><span class="muted small">entre los bots que operan de verdad</span></div>
    ${same.length ? `<div class="alert soft"><span>⚠ ${same.slice(0, 3).map((p) => `<span data-noi18n>${esc(p.a)}</span> <span>y</span> <span data-noi18n>${esc(p.b)}</span> <span>se mueven casi igual</span> <span class="muted">(${p.corr.toFixed(2)})</span>`).join(" · ")}. <span>Si uno pierde, lo normal es que el otro también.</span></span></div>` : ""}
    <div class="setrow" data-s="allocation"><div><b>Cómo repartir</b><div class="muted small">A partes iguales, o más dinero al que menos se mueve (para que cada bot arriesgue parecido). Solo propone: nada cambia hasta que lo apliques.</div></div>
      <div class="seg" role="group" aria-label="Cómo repartir">${[["igual", "A partes iguales"], ["riesgo", "Según el riesgo"]].map(([k, l]) => `<button class="${S.al.method === k ? "on" : ""}" data-almethod="${k}">${l}</button>`).join("")}</div></div>
    <div class="setrow"><div><b>Dinero total</b><div class="muted small">Lo que suman ahora los bots, o la cantidad que quieras repartir.</div></div>
      <span class="numwrap"><input class="num" type="number" min="10" max="10000000" step="10" id="alTotal" value="${d.total}" aria-label="Dinero total"><span class="muted">$</span></span></div>
    ${d.error ? `<div class="neg small" style="padding:12px 0">${esc(d.error)}</div>` : ""}
    <div class="tablewrap"><table class="tbl"><thead><tr><th>Bot</th><th class="r">Se mueve al año</th><th class="r">Ahora</th><th class="r">Propuesta</th></tr></thead><tbody>${d.bots.map((b) => `<tr><td><span data-noi18n>${esc(b.name)}</span>${b.busy ? ` <span class="badge inpos">con posición</span>` : ""}</td><td class="r">${b.vol ? Math.round(b.vol * 100) + " %" : "—"}</td><td class="r">${usd(b.now)}</td><td class="r">${b.amount == null ? "—" : `<b>${usd(b.amount)}</b>`}</td></tr>`).join("")}</tbody></table></div>
    <div class="btnrow" style="margin-top:16px"><button class="btn" data-alapply ${d.error || d.busy || !d.bots.some((b) => Math.abs((b.amount ?? b.now) - b.now) >= 0.01) ? "disabled" : ""}>Aplicar este reparto</button>${d.busy ? `<span class="muted small">Espera a que no haya operaciones abiertas.</span>` : ""}</div>`);
}
$("#allocCard").addEventListener("click", async (e) => {
  const m = e.target.closest("[data-almethod]"), a = e.target.closest("[data-alapply]");
  if (m) { S.al.method = m.dataset.almethod; return renderAlloc(true); }
  if (!a) return;
  const rows = S.alData.bots.map((b) => ({ mode: b.mode, amount: b.amount }));
  if (!confirm(`¿Aplicar este reparto?\n\n${S.alData.bots.map((b) => `${b.name}: ${usd(b.now)} → ${usd(b.amount)}`).join("\n")}\n\nSe aplica desde el día siguiente.`)) return;
  a.disabled = true;
  try { await post("/api/v2/allocation", { rows }); toast("Reparto aplicado."); S.al.total = null; }
  catch (err) { toast("No se pudo: " + err.message, 8000, true); }
  renderAlloc(true);
  refresh(false);
});
$("#allocCard").addEventListener("change", (e) => {
  if (e.target.id !== "alTotal") return;
  const v = typedNumber(e.target);
  if (v !== null) S.al.total = v;
  later(() => renderAlloc(true));
});

// límites de cada bot (Ajustes → Bots)
function botLimits(b) {
  const f = (k, l) => `<label class="fl"><span>${l}</span><span class="numwrap"><input class="num" type="number" min="0" step="5" value="${b.settings[k] || 0}" data-botlim="${k}" data-mode="${esc(b.mode)}" aria-label="${l}"><span class="muted">$</span></span></label>`;
  return `<div class="setrow" data-s="bot-limits:${esc(b.mode)}"><div><b>Límites de pérdida de este bot</b><div class="muted small">Al llegar, vende lo que tenga y se pausa solo él; no abre nada más en ese periodo. 0 = sin límite. Cuenta lo cerrado y lo abierto.</div></div>
    <div class="limrow">${f("max_loss_day", "Día")}${f("max_loss_week", "Semana")}${f("max_loss_month", "Mes")}</div></div>`;
}
$("#setGrid").addEventListener("change", async (e) => {
  const el = e.target.closest("[data-botlim]");
  if (!el) return;
  const raw = el.value.trim(), v = raw === "" ? NaN : Number(raw);
  if (!isFinite(v) || v < 0) toast("No se ha cambiado: escribe un número igual o mayor que 0. Para quitar el límite, escribe 0.", 8000, true);
  else if (v === 0 && +el.defaultValue > 0 && !confirm("¿Quitar este límite del bot?")) toast("Se mantiene el límite.");
  else {
    try { await post(`/api/desk?mode=${el.dataset.mode}`, { [el.dataset.botlim]: v }); toast(v ? "Límite guardado." : "Guardado: sin límite."); el.defaultValue = v; }
    catch (err) { toast("No se pudo guardar: " + err.message, 8000, true); }
  }
  el.value = el.defaultValue;
  refresh(true);
});

// ------------------------------------------------------------------ DÍA A DÍA
S.dday = null;
async function renderDaily() {
  const box = $("#dailyBox");
  if (!S.daily) box.innerHTML = skel(5);
  let d;
  try { d = await api(`/api/v2/daily${S.dday ? `?day=${S.dday}` : ""}`); }
  catch (e) { box.innerHTML = `<div class="neg">${esc(e.message)}</div>`; return; }
  S.daily = d;
  if (!d.day || !d.days.length) {
    repaint(box, `<div class="sumempty"><b>Todavía no hay ningún resumen.</b><div class="muted">Cada día, unos 25 minutos después del cierre, se repite la sesión con la simulación y se compara con lo que hizo cada bot.</div></div>`);
    return;
  }
  const i = d.days.indexOf(d.day), side = (x) => (x ? `${showTime(x.time)} <b>${esc(x.etf)}</b> ${usd(x.buy)} → ${showTime(x.out)} ${usd(x.sell)} · <b class="${cls(x.pnl)}">${money(x.pnl)}</b>` : `<span class="muted">—</span>`);
  repaint(box, `<div class="cardhead"><h2>${dayLabel(d.day)}</h2><span class="muted small">lo que hizo cada bot y lo que se esperaba</span><div class="spacer"></div>
      <div class="daynav"><button data-dday="${i > 0 ? d.days[i - 1] : ""}" ${i > 0 ? "" : "disabled"} aria-label="Día anterior" title="Día anterior">◀</button><button data-dday="${i >= 0 && i < d.days.length - 1 ? d.days[i + 1] : ""}" ${i >= 0 && i < d.days.length - 1 ? "" : "disabled"} aria-label="Día siguiente" title="Día siguiente">▶</button></div></div>
    <div class="statgrid opsk"><div><b class="${cls(d.live)}">${money(d.live)}</b><span>real</span></div><div><b class="${cls(d.sim)}">${money(d.sim)}</b><span>esperado (simulación)</span></div><div><b class="${cls(d.live - d.sim)}">${money(d.live - d.sim)}</b><span>diferencia</span></div></div>
    ${d.bots.map((r) => `<section class="dbot"><h3 data-noi18n>${esc(r.bot)}</h3>${r.error ? `<p class="muted">No se pudo hacer el informe: ${esc(r.error)}</p>` : `<p class="muted">${esc(r.note)}</p>
      ${r.pairs.length ? `<div class="tablewrap"><table class="tbl dtbl"><thead><tr><th>Real</th><th>Esperado</th><th>Por qué</th></tr></thead><tbody>${r.pairs.map((p) => `<tr><td>${side(p.live)}</td><td>${side(p.sim)}</td><td class="why">${esc(p.why || "")}</td></tr>`).join("")}</tbody></table></div>` : ""}`}</section>`).join("")}`);
}
$("#dailyBox").addEventListener("click", (e) => { const b = e.target.closest("[data-dday]"); if (b && b.dataset.dday) { S.dday = b.dataset.dday; renderDaily(); } });
