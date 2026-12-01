"use strict";
// Paper Desk — ayuda de términos: un «?» junto a las palabras técnicas y un glosario con buscador (menú).
// [clave, español, inglés, textos exactos que llevan «?», explicación, explicación en inglés]

const GLOSS = [
  ["paper", "Cuenta paper", "Paper account", [], "Cuenta de Alpaca con dinero simulado y precios reales: se compra y se vende de verdad en apariencia, pero no se gana ni se pierde dinero.", "An Alpaca account with simulated money and real prices: it looks like real trading, but no money is won or lost."],
  ["etf", "ETF apalancado", "Leveraged ETF", ["ETF"], "Un fondo que cotiza como una acción. Uno 3x se mueve cada día el triple que su índice: gana el triple y pierde el triple.", "A fund that trades like a stock. A 3x one moves three times its index each day: triple the gain and triple the loss."],
  ["inverse", "ETF inverso", "Inverse ETF", [], "Un ETF que sube cuando el índice baja. Comprarlo es apostar a la baja sin pedir acciones prestadas.", "An ETF that rises when the index falls. Buying it is betting on a drop without borrowing shares."],
  ["pf", "Factor de beneficio", "Profit factor", ["Factor de beneficio", "factor de beneficio"], "Todo lo ganado dividido entre todo lo perdido. 1 = ni gana ni pierde; 1,5 = por cada dólar perdido gana 1,5. Por debajo de 1 pierde.", "Everything won divided by everything lost. 1 = breakeven; 1.5 = it wins 1.5 for each dollar lost. Below 1 it loses."],
  ["dd", "Peor caída", "Worst drawdown", ["Peor caída desde un máximo", "peor caída", "Peor caída"], "La mayor bajada desde un punto alto hasta el siguiente punto bajo. Si tenías 120 y bajaste a 90, la caída es del 25 %, aunque empezaras con 100.", "The biggest drop from a high point to the following low. If you had 120 and fell to 90, the drawdown is 25 %, even if you started with 100."],
  ["win", "Ganadoras", "Winners", ["Ganadoras", "ganadoras"], "Qué parte de las operaciones acabó ganando. Por sí solo no dice mucho: se puede ganar el 30 % de las veces y acabar en positivo si lo que se gana es grande.", "Share of trades that ended up winning. On its own it says little: you can win 30 % of the time and still profit if the wins are big."],
  ["sharpe", "Ratio de Sharpe", "Sharpe ratio", ["Ratio de Sharpe", "Sharpe"], "Rentabilidad comparada con lo que se mueve día a día. Más de 1 es bueno; menos de 0,5, flojo. Muy alto en pocas operaciones suele ser suerte.", "Return compared with how much it moves day to day. Above 1 is good; below 0.5, weak. Very high on few trades is usually luck."],
  ["sortino", "Ratio de Sortino", "Sortino ratio", ["Ratio de Sortino"], "Como el Sharpe, pero solo castiga los días malos.", "Like Sharpe, but it only penalises bad days."],
  ["vol", "Volatilidad", "Volatility", ["Volatilidad anual", "Volatilidad objetivo (anual)"], "Cuánto se mueve el precio. Un 15 % anual es tranquilo (el S&P 500 normal); un 50 % es muy movido (un ETF 3x).", "How much the price moves. 15 % a year is calm (a normal S&P 500); 50 % is wild (a 3x ETF)."],
  ["bench", "Comprar y mantener", "Buy and hold", ["frente a comprar y mantener"], "Comprar el índice el primer día y no tocarlo. Es la vara de medir: si un bot gana menos que eso, no compensa.", "Buying the index on day one and not touching it. It is the yardstick: if a bot earns less, it isn't worth it."],
  ["stop", "Stop de pérdida", "Stop loss", ["Stop de pérdida", "Tipo de stop de pérdida"], "Vender si el precio cae un tanto desde la compra, para limitar lo que se puede perder en esa operación.", "Selling if the price falls by a set amount from the purchase, to limit what that trade can lose."],
  ["trailing", "Stop que sigue al precio", "Trailing stop", ["Stop que sigue al precio (trailing)"], "Un stop que sube con el precio: vende si cae un tanto desde el punto más alto. Deja correr las ganancias y las protege.", "A stop that rises with the price: it sells if it falls by a set amount from the high. It lets profits run and protects them."],
  ["tp", "Recoger beneficios", "Take profit", ["Recoger beneficios (take profit)"], "Vender al llegar a una ganancia fijada.", "Selling when a set gain is reached."],
  ["be", "Stop a precio de compra", "Breakeven stop", ["Mover el stop a precio de compra al ganar"], "Cuando la operación va ganando, el stop se sube hasta el precio de compra: desde ahí ya no puede acabar perdiendo (salvo saltos bruscos).", "Once the trade is winning, the stop moves up to the entry price: from there it can't end up losing (barring sudden jumps)."],
  ["exposure", "Dinero invertido a la vez", "Money invested at once", ["Dinero invertido a la vez, como máximo"], "La suma de lo que tienen comprado todos los bots en un momento dado.", "The sum of what all bots hold at a given time."],
  ["compound", "Reinvertir", "Compounding", ["Reinvertir ganancias"], "Operar con el capital inicial más lo ganado (o menos lo perdido). Crece más rápido y también cae más en dólares.", "Trading with the starting capital plus what was won (or minus what was lost). It grows faster and also falls more in dollars."],
  ["signals", "Solo avisar", "Alerts only", ["Solo avisar (no operar)"], "El bot decide igual pero no envía órdenes. Sus operaciones se apuntan como virtuales y no mueven dinero.", "The bot decides the same but sends no orders. Its trades are logged as virtual and move no money."],
  ["spread", "Horquilla", "Spread", [], "La diferencia entre el precio al que compras y al que vendes. Es un coste oculto de cada operación, mayor al abrir y en ETFs poco negociados.", "The difference between the price you buy at and sell at. It's a hidden cost of every trade, larger at the open and in thin ETFs."],
  ["costs", "Costes de la simulación", "Simulation costs", [], "«Simple» cuenta un céntimo por orden; «realista», la horquilla de cada ETF según la hora y un minuto de retraso; «pesimista», el doble.", "\"Simple\" charges a cent per order; \"realistic\" uses each ETF's spread by hour and a one-minute delay; \"pessimistic\", double."],
  ["vwap", "VWAP", "VWAP", ["VWAP del día"], "El precio medio del día, dando más peso a los minutos con más volumen. Por encima, los que compraron hoy van ganando de media.", "The day's average price, weighting minutes with more volume. Above it, today's buyers are winning on average."],
  ["ema", "Media móvil (EMA, SMA)", "Moving average (EMA, SMA)", [], "La media de las últimas velas. La exponencial (EMA) da más importancia a las más recientes.", "The average of the last candles. The exponential one (EMA) gives more weight to the latest."],
  ["rsi", "RSI", "RSI", [], "Mide de 0 a 100 la fuerza de las subidas recientes. Más de 70: ha subido mucho; menos de 30: ha bajado mucho.", "Measures from 0 to 100 the strength of recent rises. Above 70: it rose a lot; below 30: it fell a lot."],
  ["macd", "MACD", "MACD", [], "Diferencia entre una media rápida y una lenta. Positivo y creciendo = impulso al alza.", "Difference between a fast and a slow average. Positive and growing = upward momentum."],
  ["boll", "Bandas de Bollinger", "Bollinger bands", [], "Una media con una banda arriba y otra abajo que se ensanchan cuando el precio se mueve más.", "An average with a band above and below that widen when the price moves more."],
  ["atr", "ATR", "ATR", ["Stop a N × ATR diario"], "El recorrido medio de una vela o de un día. Sirve para poner stops más anchos cuando el mercado está movido.", "The average range of a candle or a day. Useful to set wider stops when the market is moving."],
  ["zone", "Zona de ruido", "Noise zone", [], "El margen en el que el índice suele moverse a esa hora del día según los días anteriores. Salirse de ella es moverse más de lo normal.", "The range the index usually moves in at that time of day based on previous days. Leaving it means moving more than usual."],
  ["orb", "Rango de apertura", "Opening range", [], "El máximo y el mínimo de los primeros minutos del día.", "The high and low of the first minutes of the day."],
  ["gap", "Hueco de apertura", "Opening gap", [], "La diferencia entre el cierre de ayer y la apertura de hoy.", "The difference between yesterday's close and today's open."],
  ["pullback", "Retroceso", "Pullback", [], "Cuando el precio vuelve un poco atrás tras moverse. Esperarlo da mejor precio, pero a veces no llega.", "When the price comes back a bit after moving. Waiting for it gives a better price, but sometimes it never comes."],
  ["check", "La comprobación", "The check", ["La comprobación, tramo a tramo"], "Prueba las reglas por separado en los años antiguos y en los 2 últimos. Unas reglas que solo ganan en un tramo pueden haber tenido suerte.", "Tests the rules separately on the older years and the last 2. Rules that only win in one part may have been lucky."],
  ["sens", "Prueba de sensibilidad", "Sensitivity test", ["Prueba de sensibilidad"], "Cambia cada número un 25 % arriba y abajo. Si el resultado se hunde con un retoque pequeño, probablemente se ajustó a la suerte.", "Changes each number 25 % up and down. If the result collapses with a small tweak, it was probably fitted to luck."],
  ["wf", "Avance en el tiempo (walk-forward)", "Walk-forward", ["Optimizar con avance en el tiempo (walk-forward)"], "Elige los números con los años anteriores y los aplica a los meses siguientes, que no ha visto. Enseña lo que de verdad daría optimizar.", "Picks the numbers with past years and applies them to the following months it hasn't seen. Shows what optimising would really give."],
  ["mc", "Monte Carlo", "Monte Carlo", ["Monte Carlo"], "Repite la historia cientos de veces con los mismos días en otro orden, para ver qué parte del resultado depende del orden en que tocaron.", "Replays history hundreds of times with the same days in another order, to see how much of the result depends on that order."],
  ["corr", "Correlación", "Correlation", [], "Cuánto se parecen dos bots día a día: 1 = iguales, 0 = nada que ver, −1 = al revés. Dos muy parecidos no reparten el riesgo.", "How alike two bots are day to day: 1 = the same, 0 = unrelated, −1 = opposite. Two very similar ones don't spread the risk."],
  ["sup", "Supervisor", "Supervisor", [], "Un segundo programa que vigila al principal y lo vuelve a arrancar si se cae o se queda colgado.", "A second program that watches the main one and restarts it if it crashes or hangs."],
];
const GL = Object.fromEntries(GLOSS.map((g) => [g[0], g]));
const glEn = () => I18N_LANG === "en";
const glTitle = (g) => (glEn() ? g[2] : g[1]), glText = (g) => (glEn() ? g[5] : g[4]);

(function () {
  const BY = new Map();
  for (const g of GLOSS) for (const t of g[3]) { BY.set(t, g[0]); BY.set(i18nTr(t), g[0]); }
  const WHERE = ".kpi span, .statgrid span, .tbl td:first-child, .cflab b, .setrow b, .cardhead h3, .simdet summary b, .labd summary b, .tkpis span";
  const name = (g) => (glEn() ? `What is: ${g[2]}` : `Qué es: ${g[1]}`);
  function mark(root) {
    if (root.nodeType !== 1) return;
    for (const el of [...(root.matches(WHERE) ? [root] : []), ...root.querySelectorAll(WHERE)]) {
      if (el.childElementCount || el.closest("[data-noi18n], button, .fl")) continue;
      const k = BY.get(el.textContent.trim());
      if (k) el.insertAdjacentHTML("beforeend", ` <button type="button" class="gl" data-gl="${k}" data-noi18n aria-label="${esc(name(GL[k]))}">?</button>`);
    }
  }
  mark(document.body);
  new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach(mark))).observe(document.body, { childList: true, subtree: true });

  const pop = $("#popGl");
  let from = null;
  function close(back) {
    if (pop.hidden) return;
    pop.hidden = true;
    if (back && from && from.isConnected) from.focus();
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-gl]");
    if (!b) { if (!e.target.closest("#popGl")) close(); return; }
    e.preventDefault();  // dentro de un <summary> no lo abre ni lo cierra
    e.stopPropagation();
    const g = GL[b.dataset.gl];
    if (!g) return;
    from = b;
    pop.innerHTML = `<b>${esc(glTitle(g))}</b><p>${esc(glText(g))}</p><button class="linkbtn small" data-glall>${glEn() ? "See the whole glossary" : "Ver todo el glosario"}</button>`;
    pop.hidden = false;
    const r = b.getBoundingClientRect(), w = pop.offsetWidth, h = pop.offsetHeight;
    pop.style.left = `${Math.max(8, Math.min(r.left - 20, innerWidth - w - 8))}px`;
    pop.style.top = `${r.bottom + 8 + h > innerHeight - 8 ? Math.max(8, r.top - h - 8) : r.bottom + 8}px`;
    if (e.detail === 0) pop.querySelector("button").focus();
  }, true);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(true); });
  addEventListener("scroll", () => close(), true);

  // glosario entero
  const dlg = $("#glDlg");
  function list(q) {
    const w = plain(q || "").split(/\s+/).filter(Boolean);
    const hits = GLOSS.filter((g) => { const t = plain([glTitle(g), glText(g)].join(" ")); return w.every((x) => t.includes(x)); }).sort((a, b) => glTitle(a).localeCompare(glTitle(b)));
    $("#glList").innerHTML = hits.map((g) => `<dt>${esc(glTitle(g))}</dt><dd>${esc(glText(g))}</dd>`).join("") || `<dd class="muted">${glEn() ? "No term matches." : "Ningún término coincide."}</dd>`;
  }
  window.openGlossary = () => {
    close();
    closePops();
    $("#glQ").value = "";
    list("");
    if (!dlg.open) dlg.showModal();
  };
  $("#glQ").addEventListener("input", (e) => list(e.target.value));
  $("#btnGloss").addEventListener("click", openGlossary);
  pop.addEventListener("click", (e) => { if (e.target.closest("[data-glall]")) openGlossary(); });
  dlg.addEventListener("click", (e) => { if (e.target === dlg || e.target.closest("[data-dlgclose]")) dlg.close(); });
})();
