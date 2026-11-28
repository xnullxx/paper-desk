// Paper Desk — piezas comunes de la simulación (creador de bots y editor de los bots fijos):
// modelo de costes, métricas de riesgo, comparación con comprar y mantener, comprobación en el tiempo y sensibilidad.
const COSTS = [
  ["simple", "Simple", "1 céntimo por orden, al momento"],
  ["realista", "Realista", "Horquilla según el ETF y la hora; la orden entra el minuto siguiente (como en vivo)"],
  ["pesimista", "Pesimista", "El doble de horquilla y algo de deslizamiento"],
];
const dYear = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });
const num2 = (x) => (x == null ? "—" : Number(x).toFixed(2));

function costsSeg(current, attr) {
  return `<div class="seg" title="Cómo se calculan los costes de cada compra y venta">${COSTS.map(([k, l, h]) =>
    `<button class="${current === k ? "on" : ""}" ${attr}="${k}" title="${esc(h)}">${l}</button>`).join("")}</div>`;
}
function costsNote(model) {
  const c = COSTS.find((x) => x[0] === model) || COSTS[1];
  return `Costes «${c[1].toLowerCase()}»: ${c[2].charAt(0).toLowerCase() + c[2].slice(1)}.`;
}

// filas extra de métricas para una tabla de resultados: f(x) recibe el resultado (con .metrics)
function metricRows(row, cmp) {
  const m = (x) => x.metrics || {};
  return [
    row("Ratio de Sharpe", (x) => num2(m(x).sharpe), (x, y) => cmp(m(x).sharpe, m(y).sharpe),
      "Rentabilidad frente al riesgo (día a día, anualizado). Más de 1 es bueno; menos de 0,5, flojo."),
    row("Ratio de Sortino", (x) => num2(m(x).sortino), (x, y) => cmp(m(x).sortino, m(y).sortino),
      "Como el Sharpe pero solo castiga los días malos."),
    row("Rentabilidad anual", (x) => pct(m(x).annual_pct), (x, y) => cmp(m(x).annual_pct, m(y).annual_pct)),
    row("Volatilidad anual", (x) => pct(m(x).vol_pct).replace("+", ""), (x, y) => cmp(m(x).vol_pct, m(y).vol_pct, false)),
    row("Días con operaciones", (x) => (m(x).exposure != null ? Math.round(m(x).exposure * 100) + " %" : "—"), () => ""),
    row("Mejor / peor día", (x) => `${money(m(x).best_day)} / ${money(m(x).worst_day)}`, () => ""),
  ].join("");
}

function benchHtml(a, capital) {
  const b = a && a.benchmark;
  if (!b) return `<div class="muted small">Comparación con comprar y mantener: no disponible (faltan las velas diarias).</div>`;
  const beat = a.pnl / capital > b.pct;
  return `<div class="bench small"><b>Comprar y mantener ${esc(b.sym)}</b> en el mismo periodo (sin hacer nada más):
    <span class="${cls(b.pct)}">${pct(b.pct)}</span> · Sharpe ${num2(b.sharpe)} · peor caída ${pct(b.max_dd_pct)}.
    ${beat ? `<span class="pos">La estrategia gana más.</span>` : `<span class="neg">La estrategia gana menos que no hacer nada.</span>`}</div>`;
}

function verdictClass(v) {
  return { pasa: "pos", constante: "pos", robusta: "pos", aceptable: "warnc", irregular: "warnc", "pocos datos": "warnc", "sin números": "warnc" }[v] || "neg";
}

function windowsHtml(w) {
  if (!w || !w.rows || !w.rows.length) return "";
  const max = Math.max(...w.rows.map((r) => Math.abs(r.pnl)), 1);
  const bars = w.rows.map((r) => {
    const h = `height:${Math.max(2, Math.round(Math.abs(r.pnl) / max * 40))}px`;
    return `<div class="wbar" title="${esc(r.period)}: ${money(r.pnl)} · ${r.n} operaciones">
      <div class="wtop">${r.pnl >= 0 ? `<i class="up" style="${h}"></i>` : ""}</div>
      <div class="wbot">${r.pnl < 0 ? `<i class="down" style="${h}"></i>` : ""}</div>
      <span>${esc(r.period.replace("-S1", "·1").replace("-S2", "·2").slice(2))}</span></div>`;
  }).join("");
  return `<div class="wblock"><div><b class="${verdictClass(w.verdict)}">En el tiempo: ${esc(w.verdict)}</b> · ${esc(w.why)}</div>
    <div class="wbars">${bars}</div><div class="muted small">Resultado de cada semestre con $100 fijos (toda la historia disponible).</div></div>`;
}

function validationHtml(v) {
  if (!v) return "";
  const vc = verdictClass(v.verdict);
  return `<div class="verdict ${vc}"><b>${v.verdict === "pasa" ? "✓ Pasa la comprobación" : v.verdict === "no pasa" ? "✗ No pasa la comprobación" : "Pocos datos"}</b> · ${esc(v.why)}
      <table class="tbl"><tr><th>Tramo</th><th class="r">Operaciones</th><th class="r">Resultado ($100 fijos)</th><th class="r">Factor de beneficio</th></tr>
      <tr><td>Años antiguos (${dYear(v.old.from)} → ${dYear(v.old.to)})</td><td class="r mono">${v.old.n}</td><td class="r mono ${cls(v.old.pnl)}">${money(v.old.pnl)}</td><td class="r mono">${v.old.pf ?? "—"}</td></tr>
      <tr><td>2 últimos años (${dYear(v.recent.from)} → ${dYear(v.recent.to)})</td><td class="r mono">${v.recent.n}</td><td class="r mono ${cls(v.recent.pnl)}">${money(v.recent.pnl)}</td><td class="r mono">${v.recent.pf ?? "—"}</td></tr></table>
      ${windowsHtml(v.windows)}</div>`;
}

function sensBoxHtml(s, btnAttr) {
  const head = `<div class="cardhead"><h3>Prueba de sensibilidad</h3><div class="spacer"></div>
    <button class="btn" ${btnAttr}>${s && !s.loading ? "Repetir" : "Probar"} (3 años)</button></div>
    <div class="muted small">Simula otra vez cambiando cada número importante (días, medias, stops…) un 25 % arriba y abajo. Si el resultado se hunde con retoques pequeños, la estrategia es frágil: probablemente se ajustó a la suerte del pasado.</div>`;
  if (!s) return head;
  if (s.loading) return head + `<div class="muted" style="padding:10px 0">Probando variantes… (puede tardar medio minuto)</div>`;
  if (s.error) return head + `<div class="neg" style="padding:10px 0">${esc(s.error)}</div>`;
  const rows = s.rows.map((r) => `<tr><td>${esc(r.param)}</td><td>${esc(r.change)}</td><td class="r mono ${cls(r.pnl)}">${money(r.pnl)}</td>
      <td class="r mono">${r.n}</td><td class="r mono">${r.pf ?? "—"}</td></tr>`).join("");
  return head + `<div class="verdict ${verdictClass(s.verdict)}"><b>Sensibilidad: ${esc(s.verdict)}</b> · ${esc(s.why)}
    <table class="tbl"><tr><th>Número</th><th>Cambio</th><th class="r">Resultado</th><th class="r">Operaciones</th><th class="r">Factor</th></tr>
    <tr><td><b>Tal cual</b></td><td></td><td class="r mono ${cls(s.base.pnl)}"><b>${money(s.base.pnl)}</b></td><td class="r mono">${s.base.n}</td><td class="r mono">${s.base.pf ?? "—"}</td></tr>
    ${rows}</table><div class="muted small">${dYear(s.from)} → ${dYear(s.to)} · capital fijo de ${usd(s.capital)}.</div></div>`;
}

function addBenchLine(chart, a) {
  if (!a || !a.benchmark || !a.benchmark.curve) return;
  chart.addLineSeries({ color: "#5b6478", lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false })
    .setData(a.benchmark.curve.map((e) => ({ time: e.day, value: e.capital })));
}


// ------------------------------------------------------------------ ver un día de la simulación (repetición)
function tradesTailHtml(a) {
  const rows = (a.trades_tail || []).slice(0, 15).map((t) => `<tr><td class="mono">${dYear(t.day)}</td>
      <td>${t.side === "CALL" ? "compra" : "a la baja"} ${esc(t.etf)}</td><td class="r mono">${usd(t.buy)} → ${usd(t.sell)}</td>
      <td class="r mono ${cls(t.pnl)}">${money(t.pnl)}</td><td class="small">${esc(reasonShort[t.reason] || t.reason)}</td>
      <td><button class="btn ghost small" data-replay="${t.day}">Ver el día</button></td></tr>`).join("");
  return `<h4 class="labh">Últimas operaciones simuladas</h4>
    <div class="tablewrap"><table class="tbl">${rows || `<tr><td class="muted">Sin operaciones en este periodo.</td></tr>`}</table></div>
    <div class="replaypick small"><span class="muted">O cualquier día:</span> <input class="num" type="date" id="replayDay" value="${a.to || ""}">
      <button class="btn small" data-replay-pick>Ver ese día</button></div>
    <div id="replayBox">${replayHtml(S.replay)}</div>`;
}

function replayHtml(v) {
  if (!v) return "";
  if (v.loading) return `<div class="muted" style="padding:10px 0">Preparando el día…</div>`;
  if (v.error) return `<div class="neg" style="padding:10px 0">${esc(v.error)}</div>`;
  const checks = v.checks.map((c) => `<li data-t="${c.time}"><span class="mono muted">${c.hhmm}</span> ${c.price ? `<span class="mono">${c.price}</span>` : ""}${c.zone ? ` <span class="muted small">(zona ${c.zone[0]}–${c.zone[1]})</span>` : ""} · ${esc(c.text)}</li>`).join("");
  const trades = v.trades.map((t) => `<div class="small mono">${t.in} ${t.side === "CALL" ? "compra" : "a la baja"} ${esc(t.etf)} ${usd(t.buy)} → ${t.out} ${usd(t.sell)} · <b class="${cls(t.pnl)}">${money(t.pnl)}</b> (${esc(reasonShort[t.reason] || t.reason)})</div>`).join("");
  return `<div class="replay"><div class="cardhead"><h3>${dayLabel(v.day)}</h3><span class="mono ${cls(v.pnl)}">${money(v.pnl)}</span><div class="spacer"></div>
      <button class="btn small" data-replay-play>▶ Repetir minuto a minuto</button><button class="btn ghost small" data-replay-close>Cerrar</button></div>
    <div id="replayChart" class="replaychart"></div>
    <input type="range" id="replaySlider" min="1" max="${v.bars.length}" value="${v.bars.length}" class="replayslider">
    <div class="legend small">${v.overlays.map((o) => `<span><i style="background:${o.color}"></i>${esc(o.label)}</span>`).join("")}<span><i style="background:#3ddc84"></i>entrada / salida con ganancia</span><span><i style="background:#ff4d6a"></i>salida con pérdida</span></div>
    ${trades || `<div class="muted small">Ese día no operó.</div>`}
    <details class="small"><summary>Decisiones del día (${v.checks.length})</summary><ul class="checklist">${checks}</ul></details></div>`;
}

function drawReplay(v) {
  const el = $("#replayChart");
  if (!el || !v || !v.bars) return;
  const ch = C.createChart(el, { ...chartOpts(300), width: el.clientWidth, timeScale: { borderColor: "#232a3b", timeVisible: true, secondsVisible: false } });
  const candles = ch.addCandlestickSeries({ upColor: "#22c55e", downColor: "#f05252", wickUpColor: "#22c55e", wickDownColor: "#f05252", borderVisible: false });
  const lines = v.overlays.map((o) => ({ o, s: ch.addLineSeries({ color: o.color, lineWidth: 1, lineType: o.step ? 1 : 0, priceLineVisible: false, lastValueVisible: false }) }));
  const marks = v.markers.map((m) => m.kind === "in"
    ? { time: m.time, position: m.side === "CALL" ? "belowBar" : "aboveBar", color: "#3ddc84", shape: m.side === "CALL" ? "arrowUp" : "arrowDown", text: m.text }
    : { time: m.time, position: "aboveBar", color: m.win ? "#3ddc84" : "#ff4d6a", shape: "circle", text: m.text });
  const show = (n) => {
    const last = v.bars[Math.max(0, n - 1)].time;
    candles.setData(v.bars.slice(0, n));
    lines.forEach(({ o, s }) => s.setData(o.points.filter((p) => p.time <= last)));
    candles.setMarkers(marks.filter((m) => m.time <= last));
    document.querySelectorAll(".checklist li").forEach((li) => li.classList.toggle("past", +li.dataset.t <= last));
  };
  show(v.bars.length);
  ch.timeScale().fitContent();
  S.rp = { show, n: v.bars.length, timer: null };
  const sl = $("#replaySlider");
  if (sl) sl.oninput = () => { clearInterval(S.rp.timer); show(+sl.value); };
}

function replayPlay() {
  if (!S.rp) return;
  clearInterval(S.rp.timer);
  let i = 30;
  const sl = $("#replaySlider");
  S.rp.timer = setInterval(() => {
    i = Math.min(S.rp.n, i + 2);
    S.rp.show(i);
    if (sl) sl.value = i;
    if (i >= S.rp.n) clearInterval(S.rp.timer);
  }, 40);
}

// `url` y `body` los pone cada editor (bot fijo o creado); `rerender` vuelve a dibujar su caja de resultados
async function loadReplay(url, body, rerender) {
  if (S.rp) clearInterval(S.rp.timer);
  S.replay = { loading: true };
  rerender();
  try { S.replay = await post(url, body); }
  catch (err) { S.replay = { error: "No se pudo preparar el día: " + err.message }; }
  rerender();
  const box = $("#replayBox");
  if (box) box.scrollIntoView({ behavior: "smooth", block: "start" });
}

function replayRender() {
  const box = $("#replayBox");
  if (!box) return;
  box.innerHTML = replayHtml(S.replay);
  if (S.replay && S.replay.bars) drawReplay(S.replay);
}

// botones de la repetición (en cualquiera de los dos editores)
document.addEventListener("click", async (e) => {
  const t = e.target.closest("[data-replay],[data-replay-pick],[data-replay-play],[data-replay-close]");
  if (!t) return;
  e.preventDefault();
  if (t.dataset.replayPlay !== undefined) return replayPlay();
  if (t.dataset.replayClose !== undefined) { if (S.rp) clearInterval(S.rp.timer); S.replay = null; return replayRender(); }
  const day = t.dataset.replay || ($("#replayDay") || {}).value;
  if (!day) return toast("Elige un día.");
  if (S.cb && !$("#crEditor").hidden) {
    const d = S.cb.draft;
    return loadReplay(`/api/v2/custom/${S.cb.id}/replay`, { rules: d.rules, day, costs: S.cbCosts }, replayRender);
  }
  if (S.cfg) return loadReplay(`/api/v2/simulate/${S.cfg.mode}/replay`, { config: S.cfg.draft, day, costs: S.simCosts }, replayRender);
});
