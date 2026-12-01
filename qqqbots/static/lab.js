// Paper Desk — piezas comunes de la simulación (creador de bots y editor de los bots fijos):
// modelo de costes, métricas de riesgo, comparación con comprar y mantener, comprobación en el tiempo y sensibilidad.
const COSTS = [
  ["simple", "Simple", "1 céntimo por orden, al momento"],
  ["realista", "Realista", "Horquilla según el ETF y la hora; la orden entra el minuto siguiente (como en vivo)"],
  ["pesimista", "Pesimista", "El doble de horquilla y algo de deslizamiento"],
  ["medido", "Medido", "La horquilla real de cada ETF, medida con cotizaciones de los últimos días, y llenado parcial según el volumen"],
];
const dYear = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });
const num2 = (x) => (x == null ? "—" : Number(x).toFixed(2));

function costsSeg(current, attr) {
  return `<div class="seg" title="Cómo se calculan los costes de cada compra y venta">${COSTS.map(([k, l, h]) =>
    `<button class="${current === k ? "on" : ""}" ${attr}="${k}" title="${esc(h)}">${l}</button>`).join("")}</div>`;
}
// con costes «medido»: qué se ha medido de cada ETF (media horquilla, en % del precio)
function measuredHtml(list) {
  if (!list || !list.length) return "";
  const f = (v) => (v == null ? "—" : `${(v / 100).toFixed(3)} %`);
  return `<details class="labd simdet" open><summary><b>Horquillas medidas</b></summary><div class="tablewrap"><table class="tbl"><tr><th>ETF</th><th class="r">Al abrir</th><th class="r">Primeros 15 min</th><th class="r">Durante el día</th><th class="r">Al cerrar</th><th class="r">Supone «realista»</th></tr>
    ${list.map((x) => `<tr><td data-noi18n>${esc(x.sym)}</td>${x.bps ? ["open", "early", "mid", "late"].map((k) => `<td class="r mono">${f(x.bps[k])}</td>`).join("") : `<td colspan="4" class="muted">sin cotizaciones: se usa la del modelo realista</td>`}<td class="r mono">${f(x.assumed)}</td></tr>`).join("")}</table></div>
    <div class="muted small">Es lo que se pierde en cada compra y en cada venta (mitad de la diferencia entre el precio de compra y el de venta). Medido con cotizaciones reales de las 5 últimas sesiones; se repite cada 30 días. Nunca menos de medio céntimo por acción.</div></details>`;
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

const simLoading = (s) => `<div class="simload" role="status"><span class="spin" aria-hidden="true"></span><span>Simulando…</span> <b class="mono" data-secs="${s.at || Date.now()}">0 s</b><span class="muted small">Los periodos largos tardan unos segundos; la primera vez con un mercado nuevo, unos minutos.</span></div>`;
const staleHtml = (attr) => `<div class="stale"><span>Has cambiado algo desde esta simulación: el resultado es de antes.</span><button class="btn small primary" ${attr}>Simular otra vez</button></div>`;
// lo más importante, en fichas
function simCards(a, capital) {
  const b = a.benchmark, k = (v, l, c = "") => `<div><b class="mono ${c}">${v}</b><span>${l}</span></div>`;
  const diff = b ? a.pnl / capital - b.pct : null;
  return `<div class="statgrid opsk simk">${k(`${money(a.pnl)} (${pct(a.pct)})`, "resultado", cls(a.pnl))}${b ? k(pct(diff), "frente a comprar y mantener", cls(diff)) : ""}${k(pct(a.max_dd_pct), "peor caída", a.max_dd_pct < 0 ? "neg" : "")}
    ${k(a.n, a.n === 1 ? "operación" : "operaciones")}${k(a.win_rate != null ? Math.round(a.win_rate * 100) + " %" : "—", "ganadoras")}${k(a.pf != null ? a.pf.toFixed(2) : "—", "factor de beneficio")}</div>`;
}
// y qué significa, en frases
function simPlain(a, capital, v) {
  const li = [], add = (c, t) => li.push(`<li class="${c}"><span aria-hidden="true">${{ ok: "✓", mid: "!", bad: "✗" }[c]}</span><span>${t}</span></li>`);
  const b = a.benchmark, mc = a.monte_carlo, tr = a.trials;
  if (!a.n) add("bad", "No hizo ninguna operación en este periodo.");
  else if (a.n < 30) add("mid", `Solo ${a.n} operaciones: son muy pocas para fiarse del resultado.`);
  if (v) add(v.verdict === "pasa" ? "ok" : v.verdict === "no pasa" ? "bad" : "mid", v.verdict === "pasa" ? "Gana en los años antiguos y también en los 2 últimos." : v.verdict === "no pasa" ? "No gana en los dos tramos de la historia: puede haber sido suerte." : "Hay pocos datos para comprobar si aguanta en el tiempo.");
  if (b && a.n) add(a.pnl / capital > b.pct ? "ok" : "mid", a.pnl / capital > b.pct ? `Gana más que comprar y mantener ${esc(b.sym)} (${pct(a.pnl / capital)} frente a ${pct(b.pct)}).` : `Gana menos que comprar y mantener ${esc(b.sym)} (${pct(a.pnl / capital)} frente a ${pct(b.pct)}).`);
  const dd = Math.abs(a.max_dd_pct || 0) * 100;
  if (a.n) add(dd < 20 ? "ok" : dd < 35 ? "mid" : "bad", `En su peor momento llegó a caer un ${dd.toFixed(0)} % desde su máximo.`);
  if (mc) add(mc.prob_loss < 0.1 ? "ok" : mc.prob_loss < 0.3 ? "mid" : "bad", `Barajando los mismos días, acaba perdiendo en el ${Math.round(mc.prob_loss * 100)} % de los casos.`);
  if (tr && tr.prob != null && tr.trials > 1) add(tr.prob >= 0.95 ? "ok" : tr.prob >= 0.8 ? "mid" : "bad", `Has probado ${tr.trials} variantes: la probabilidad de que no sea suerte es del ${Math.round(tr.prob * 100)} %.`);
  return `<div class="plain"><h4>En pocas palabras</h4><ul>${li.join("")}</ul></div>`;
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
  return `<div class="verdict ${vc}"><b>${v.verdict === "pasa" ? "Pasa la comprobación" : v.verdict === "no pasa" ? "No pasa la comprobación" : "Pocos datos"}</b> · ${esc(v.why)}
      <table class="tbl"><tr><th>Tramo</th><th class="r">Operaciones</th><th class="r">Resultado ($100 fijos)</th><th class="r">Factor de beneficio</th></tr>
      <tr><td>Años antiguos (${dYear(v.old.from)} → ${dYear(v.old.to)})</td><td class="r mono">${v.old.n}</td><td class="r mono ${cls(v.old.pnl)}">${money(v.old.pnl)}</td><td class="r mono">${v.old.pf ?? "—"}</td></tr>
      <tr><td>2 últimos años (${dYear(v.recent.from)} → ${dYear(v.recent.to)})</td><td class="r mono">${v.recent.n}</td><td class="r mono ${cls(v.recent.pnl)}">${money(v.recent.pnl)}</td><td class="r mono">${v.recent.pf ?? "—"}</td></tr></table>
      ${windowsHtml(v.windows)}</div>`;
}

function sensBoxHtml(s, btnAttr) {
  const head = `<div class="cardhead"><h3>Prueba de sensibilidad</h3><div class="spacer"></div>
    <button class="btn" ${btnAttr} ${s && s.loading ? "disabled" : ""}>${s && !s.loading ? "Repetir" : "Probar"} (3 años)</button></div>
    <div class="muted small">Simula otra vez cambiando cada número importante (días, medias, stops…) un 25 % arriba y abajo. Si el resultado se hunde con retoques pequeños, la estrategia es frágil: probablemente se ajustó a la suerte del pasado.</div>`;
  if (!s) return head;
  if (s.loading) return head + `<div class="simload" role="status"><span class="spin" aria-hidden="true"></span><span>Probando variantes… (puede tardar medio minuto)</span> <b class="mono" data-secs="${s.at || Date.now()}">0 s</b></div>`;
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
  chart.addLineSeries({ color: cv("--bench"), lineWidth: 1, priceLineVisible: false, lastValueVisible: true, title: a.benchmark.sym })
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
    <div class="replaypick small"><span class="muted">O cualquier día:</span> <input class="num" type="date" id="replayDay" aria-label="Día que quieres ver" value="${a.to || ""}">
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
    <div id="replayChart" class="replaychart" role="img" aria-label="Velas del día con las entradas y salidas"></div>
    <input type="range" id="replaySlider" aria-label="Minuto del día" min="1" max="${v.bars.length}" value="${v.bars.length}" class="replayslider">
    <div class="legend small">${v.overlays.map((o) => `<span><i style="background:${o.color}"></i>${esc(o.label)}</span>`).join("")}<span><i style="background:var(--green)"></i>entrada / salida con ganancia</span><span><i style="background:var(--red)"></i>salida con pérdida</span></div>
    ${trades || `<div class="muted small">Ese día no operó.</div>`}
    <details class="small"><summary>Decisiones del día (${v.checks.length})</summary><ul class="checklist">${checks}</ul></details></div>`;
}

function drawReplay(v) {
  const el = $("#replayChart");
  if (!el || !v || !v.bars) return;
  const ch = C.createChart(el, { ...chartOpts(300), width: el.clientWidth, timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false } });
  const candles = ch.addCandlestickSeries({ upColor: cv("--green"), downColor: cv("--red"), wickUpColor: cv("--green"), wickDownColor: cv("--red"), borderVisible: false, priceLineVisible: false });
  const lines = v.overlays.map((o) => ({ o, s: ch.addLineSeries({ color: o.color, lineWidth: 1, lineType: o.step ? 1 : 0, priceLineVisible: false, lastValueVisible: false }) }));
  const marks = v.markers.map((m) => m.kind === "in"
    ? { time: m.time, position: m.side === "CALL" ? "belowBar" : "aboveBar", color: cv("--green"), shape: m.side === "CALL" ? "arrowUp" : "arrowDown", text: m.text }
    : { time: m.time, position: "aboveBar", color: m.win ? cv("--green") : cv("--red"), shape: "circle", text: m.text });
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
  const mine = (S.replay = { loading: true });
  rerender();
  let out;
  try { out = await post(url, body); }
  catch (err) { out = { error: "No se pudo preparar el día: " + err.message }; }
  if (S.replay !== mine) return;  // se ha pedido otro día o se ha cambiado de bot
  S.replay = out;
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


// ------------------------------------------------------------------ investigación: Monte Carlo, tipos de día, operaciones, pruebas
function extrasHtml(a) {
  if (!a) return "";
  const mc = a.monte_carlo, an = a.analysis || {}, tr = a.trials;
  const mcHtml = mc ? `<details class="small labd"><summary><b>Monte Carlo</b> · ${mc.runs} repeticiones con los mismos días en otro orden</summary>
      <table class="tbl"><tr><td>Capital final: 1 de cada 20 casos malos / normal / 1 de cada 20 buenos</td><td class="r mono">${usd(mc.final_p5)} / ${usd(mc.final_p50)} / ${usd(mc.final_p95)}</td></tr>
      <tr><td>Peor caída: normal / 1 de cada 20 casos</td><td class="r mono">${pct(mc.dd_p50)} / ${pct(mc.dd_p95)}</td></tr>
      <tr><td>Probabilidad de acabar perdiendo</td><td class="r mono">${Math.round(mc.prob_loss * 100)} %</td></tr>
      <tr><td>Probabilidad de una caída del 30 % o más</td><td class="r mono">${Math.round(mc.prob_dd30 * 100)} %</td></tr>
      <tr><td>Probabilidad de perder la mitad del capital</td><td class="r mono">${Math.round(mc.prob_half * 100)} %</td></tr></table></details>` : "";
  const dt = (a.day_types || []).length ? `<details class="small labd"><summary><b>Tipos de día</b> · dónde gana y dónde pierde</summary>
      <table class="tbl"><tr><th>Día del índice</th><th class="r">Días</th><th class="r">Resultado</th><th class="r">Por día</th><th class="r">Ganadoras</th></tr>
      ${a.day_types.map((x) => `<tr><td>${esc(x.type)}</td><td class="r mono">${x.days}</td><td class="r mono ${cls(x.pnl)}">${money(x.pnl)}</td><td class="r mono ${cls(x.per_day)}">${money(x.per_day)}</td><td class="r mono">${x.win_rate != null ? Math.round(x.win_rate * 100) + " %" : "—"}</td></tr>`).join("")}</table></details>` : "";
  const heat = (rows) => rows.map((x) => `<tr><td>${esc(x.label)}</td><td class="r mono">${x.n}</td><td class="r mono ${cls(x.pnl)}">${money(x.pnl)}</td><td class="r mono">${Math.round(x.win_rate * 100)} %</td></tr>`).join("");
  const anHtml = an.by_hour ? `<details class="small labd"><summary><b>Las operaciones por dentro</b> · cuánto fueron en contra y a favor, por hora y por día</summary>
      <table class="tbl"><tr><td>Lo peor que fueron en contra (media): ganadoras / perdedoras</td><td class="r mono">${pct(an.mae_win, 2)} / ${pct(an.mae_loss, 2)}</td></tr>
      <tr><td>Lo mejor que llegaron a ir (media): ganadoras / perdedoras</td><td class="r mono">${pct(an.mfe_win, 2)} / ${pct(an.mfe_loss, 2)}</td></tr>
      <tr><td>Perdedoras que llegaron a ganar +1 % o más</td><td class="r mono">${an.gave_back} de ${an.losses}</td></tr></table>
      ${an.gave_back > an.losses * 0.3 ? `<div class="warnc">Muchas perdedoras llegaron a ir ganando: un objetivo, un stop que sigue al precio o mover el stop a precio de compra podría ayudar (pruébalo).</div>` : ""}
      <div class="cols2 small"><table class="tbl"><tr><th>Hora de entrada</th><th class="r">Op.</th><th class="r">Resultado</th><th class="r">Gana</th></tr>${heat(an.by_hour)}</table>
      <table class="tbl"><tr><th>Día</th><th class="r">Op.</th><th class="r">Resultado</th><th class="r">Gana</th></tr>${heat(an.by_weekday)}</table></div></details>` : "";
  const trHtml = tr && tr.prob != null ? `<div class="bench small"><b>Has probado ${tr.trials} variante${tr.trials === 1 ? "" : "s"} distinta${tr.trials === 1 ? "" : "s"}</b> de este bot.
      Teniendo eso en cuenta, la probabilidad de que su Sharpe (${num2(tr.sharpe_annual)}) sea real y no suerte es <b class="${tr.prob >= 0.95 ? "pos" : tr.prob >= 0.8 ? "warnc" : "neg"}">${Math.round(tr.prob * 100)} %</b>
      ${tr.trials > 1 ? `(con tantas pruebas, un Sharpe de hasta ${num2(tr.threshold_annual)} puede salir por pura suerte)` : ""}. Por encima del 95 % es fiable.</div>` : (tr ? `<div class="muted small">Has probado ${tr.trials} variante(s) de este bot.</div>` : "");
  return trHtml + mcHtml + dt + anHtml;
}

// ------------------------------------------------------------------ tareas largas (walk-forward, cartera)
async function runJob(url, body, onUpdate) {
  const { job } = await post(url, body);
  for (;;) {
    await new Promise((r) => setTimeout(r, 1500));
    const j = await api(`/api/v2/jobs/${job}`);
    onUpdate(j);
    if (j.status !== "running") return j;
  }
}

function wfBoxHtml(st, params) {
  const head = `<div class="cardhead"><h3>Optimizar con avance en el tiempo (walk-forward)</h3></div>
    <div class="muted small">Prueba una rejilla de valores (de la mitad al 150 %) para 1 o 2 números y avanza por la historia: con los 2 años anteriores elige la mejor combinación y la aplica a los 6 meses siguientes, que no ha visto. Así sale lo que de verdad daría optimizar, comparado con dejarlo como está.</div>
    <div class="wfparams small">${(params || []).map((p) => `<label><input type="checkbox" data-wf-p="${p.i}" ${p.i < 2 ? "checked" : ""}> ${esc(p.label)} <span class="muted">(${p.base})</span></label>`).join("") || `<span class="muted">Cargando los números de la estrategia…</span>`}</div>
    <button class="btn" data-wf-run>${st && st.result ? "Repetir" : "Optimizar"}</button>`;
  if (!st) return head;
  if (st.status === "running") return head + `<div class="muted small" style="padding:8px 0">${esc(st.msg || "")} · ${Math.round((st.progress || 0) * 100)} %</div><div class="progress"><i style="width:${Math.round((st.progress || 0) * 100)}%"></i></div>`;
  if (st.status === "error") return head + `<div class="neg small">${esc(st.error)}</div>`;
  const r = st.result;
  return head + `<div class="verdict ${r.verdict === "ayuda" ? "pos" : r.verdict === "empeora" ? "neg" : "warnc"}"><b>Optimizar ${esc(r.verdict)}</b> · ${esc(r.why)}
    <table class="tbl"><tr><td>Tramos no vistos, reoptimizando cada vez</td><td class="r mono ${cls(r.oos_opt)}">${money(r.oos_opt)}</td></tr>
    <tr><td>Mismos tramos con la configuración actual, sin tocar</td><td class="r mono ${cls(r.oos_base)}">${money(r.oos_base)}</td></tr>
    <tr><td>La mejor combinación vista a toro pasado (${r.hindsight.values.join(" / ")}) — imposible de saber de antemano</td><td class="r mono ${cls(r.hindsight.pnl)}">${money(r.hindsight.pnl)}</td></tr></table>
    <details class="small"><summary>Tramo a tramo (${r.steps.length}) · ${esc(r.params.join(" y "))}</summary>
    <table class="tbl"><tr><th>Aprende con</th><th>Aplica en</th><th>Elige</th><th class="r">Resultado</th><th class="r">Sin tocar</th></tr>
    ${r.steps.map((x) => `<tr><td class="mono">${x.train}</td><td class="mono">${x.test}</td><td class="mono">${x.chosen ? x.chosen.join(" / ") : "—"}</td><td class="r mono ${cls(x.test_pnl)}">${money(x.test_pnl)}</td><td class="r mono ${cls(x.base_pnl)}">${money(x.base_pnl)}</td></tr>`).join("")}</table></details></div>`;
}

async function wfStart(mode, body, rerender) {
  const sel = [...document.querySelectorAll("[data-wf-p]:checked")].map((x) => +x.dataset.wfP).slice(0, 2);
  if (!sel.length) return toast("Marca 1 o 2 números para optimizar.");
  const run = (S.wfRun = {});
  const put = (x) => { if (S.wfRun === run && S.wf) { S.wf = x; rerender(); } };  // si se cambia de bot, S.wf se vacía
  S.wf = { status: "running", progress: 0, msg: "empezando…" };
  rerender();
  let last;
  try { last = await runJob(`/api/v2/research/walkforward/${mode}`, { ...body, params: sel }, put); }
  catch (err) { last = { status: "error", error: err.message }; }
  put(last);
}

function wfRender() {
  const box = $("#wfBox");
  if (box) box.innerHTML = wfBoxHtml(S.wf, S.wfParams);
}

async function wfLoadParams(mode) {
  S.wfParams = null;
  S.wfMode = mode;
  let p;
  try { p = await api(`/api/v2/research/params/${mode}`); } catch (e) { p = []; }
  if (S.wfMode !== mode) return;
  S.wfParams = p;
  wfRender();
}

document.addEventListener("click", async (e) => {
  const t = e.target.closest("[data-wf-run]");
  if (!t) return;
  e.preventDefault();
  if (S.cb && !$("#crEditor").hidden) return wfStart(S.cb.id, { rules: S.cb.draft.rules, costs: S.cbCosts }, wfRender);
  if (S.cfg) return wfStart(S.cfg.mode, { config: S.cfg.draft, costs: S.simCosts }, wfRender);
});

// ------------------------------------------------------------------ cartera de bots (Historial)
function portfolioHtml() {
  const bots = (S.ov ? S.ov.bots : []);
  const st = S.pf;
  const head = `<div class="cardhead"><h2>Cartera simulada</h2><span class="muted small">Varios bots juntos: cuánto se parecen y si conviene repartir el dinero según el riesgo de cada uno</span></div>
    <div class="wfparams small">${bots.map((b) => `<label><input type="checkbox" data-pf-m="${esc(b.mode)}" checked> <span class="bname2" style="--c:${b.color}" data-noi18n>${esc(b.name)}</span></label>`).join("")}</div>
    <div class="btnrow">${["1y", "3y", "10y"].map((k) => `<button class="btn small ${S.pfPeriod === k ? "primary" : "ghost"}" data-pf-period="${k}">${{ "1y": "1 año", "3y": "3 años", "10y": "10 años" }[k]}</button>`).join("")}
      <button class="btn" data-pf-run>Simular la cartera</button></div>`;
  if (!st) return head;
  if (st.status === "running") return head + `<div class="muted small" style="padding:8px 0">${esc(st.msg || "")}</div><div class="progress"><i style="width:${Math.round((st.progress || 0) * 100)}%"></i></div>`;
  if (st.status === "error") return head + `<div class="neg small">${esc(st.error)}</div>`;
  const r = st.result;
  const corr = r.names.length > 1 ? `<table class="tbl small"><tr><th></th>${r.names.map((n) => `<th class="r">${esc(n)}</th>`).join("")}</tr>
      ${r.corr.map((row, i) => `<tr><td>${esc(r.names[i])}</td>${row.map((c) => `<td class="r mono">${c == null ? "—" : c.toFixed(2)}</td>`).join("")}</tr>`).join("")}</table>` : "";
  return head + `<div class="bench small">${esc(r.note)}${r.avg_corr != null ? ` (correlación media ${r.avg_corr.toFixed(2)})` : ""}</div>
    <table class="tbl"><tr><th>Bot</th><th class="r">Capital</th><th class="r">Resultado</th><th class="r">Sharpe</th><th class="r">Peor caída</th><th class="r">Peso según riesgo</th></tr>
    ${r.bots.map((b) => `<tr><td class="bname2" style="--c:${b.color}" data-noi18n>${esc(b.name)}</td><td class="r mono">${usd(b.capital, 0)}</td><td class="r mono ${cls(b.pnl)}">${money(b.pnl)}</td><td class="r mono">${num2(b.sharpe)}</td><td class="r mono">${pct(b.max_dd_pct)}</td><td class="r mono">×${b.weight}</td></tr>`).join("")}
    <tr><td><b>Todos, mismo capital</b></td><td class="r mono">${usd(r.capital, 0)}</td><td class="r mono ${cls(r.equal.pnl)}"><b>${money(r.equal.pnl)}</b></td><td class="r mono">${num2(r.equal.sharpe)}</td><td class="r mono">${pct(r.equal.max_dd_pct)}</td><td></td></tr>
    <tr><td><b>Todos, repartido según el riesgo</b></td><td class="r mono">${usd(r.capital, 0)}</td><td class="r mono ${cls(r.risk.pnl)}"><b>${money(r.risk.pnl)}</b></td><td class="r mono">${num2(r.risk.sharpe)}</td><td class="r mono">${pct(r.risk.max_dd_pct)}</td><td></td></tr></table>
    <div id="pfChart" class="smallchart"></div>
    <div class="legend small"><span><i style="background:var(--accent)"></i>mismo capital</span><span><i style="background:var(--text)"></i>repartido según el riesgo</span></div>
    ${corr ? `<h4 class="labh">Cuánto se parecen (correlación del resultado diario: 1 = iguales, 0 = nada que ver)</h4>${corr}` : ""}
    <div class="muted small">${dYear(r.from)} → ${dYear(r.to)} · capital fijo · «según el riesgo» da más capital a los bots que se mueven menos, con el mismo capital total.</div>`;
}
function portfolioRender() {
  const box = $("#pfBox");
  if (!box) return;
  box.innerHTML = portfolioHtml();
  const r = S.pf && S.pf.result;
  if (r && $("#pfChart")) {
    const ch = C.createChart($("#pfChart"), { ...chartOpts(220), width: $("#pfChart").clientWidth, timeScale: { borderVisible: false } });
    ch.addLineSeries({ color: cv("--accent"), lineWidth: 2, priceLineVisible: false }).setData(r.equal.curve.map((e) => ({ time: e.day, value: e.capital })));
    ch.addLineSeries({ color: cv("--text"), lineWidth: 2, priceLineVisible: false }).setData(r.risk.curve.map((e) => ({ time: e.day, value: e.capital })));
    ch.timeScale().fitContent();
  }
}
S.pfPeriod = "3y";
document.addEventListener("click", async (e) => {
  const t = e.target.closest("[data-pf-run],[data-pf-period]");
  if (!t) return;
  e.preventDefault();
  if (t.dataset.pfPeriod) { S.pfPeriod = t.dataset.pfPeriod; return portfolioRender(); }
  const modes = [...document.querySelectorAll("[data-pf-m]:checked")].map((x) => x.dataset.pfM);
  if (!modes.length) return toast("Marca al menos un bot.");
  S.pf = { status: "running", progress: 0, msg: "empezando…" };
  portfolioRender();
  try { S.pf = await runJob("/api/v2/research/portfolio", { modes, period: S.pfPeriod, costs: "realista" }, (j) => { S.pf = j; portfolioRender(); }); }
  catch (err) { S.pf = { status: "error", error: err.message }; }
  portfolioRender();
});
