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
