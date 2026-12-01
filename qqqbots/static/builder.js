// Paper Desk — constructor de bots con reglas propias (usa las utilidades de app.js: $, S, esc, api, post, usd, money, pct…)
const OP_GROUPS = [
  ["Precio", ["price", "open", "prev_close", "day_high", "day_low"]],
  ["Medias e indicadores", ["vwap", "ema", "sma", "rsi", "bb_upper", "bb_lower", "macd", "macd_signal", "macd_hist", "atr_pct", "atr_px"]],
  ["Zona de ruido y rangos", ["zone_high", "zone_low", "or_high", "or_low"]],
  ["Días anteriores", ["pd_high", "pd_low", "nd_high", "nd_low", "d_sma", "d_vol", "d_atr", "d_atr_px"]],
  ["Otros mercados", ["mkt_trend", "mkt_vol"]],
  ["Pre-apertura (4:00–9:15)", ["pre_high", "pre_low", "pre_chg", "pre_vol_rel"]],
  ["Cambios y volumen", ["chg_open", "chg_n", "gap", "relvol"]],
  ["Tiempo", ["time", "weekday"]],
  ["Operación abierta (solo para cerrar)", ["pos_gain", "pos_minutes"]],
  ["Valor", ["number"]],
  ["Fórmula", ["expr"]],
];
const EXPR_OPS = { "+": "+", "-": "−", "*": "×", "/": "÷" };
const WEEKDAYS = ["", "lunes", "martes", "miércoles", "jueves", "viernes"];
const GROUP_HELP = {
  long: (b) => `Si se cumplen, compra ${b} (gana si el índice sube).`,
  short: (b, s) => `Si se cumplen, compra ${s} (gana si el índice baja).`,
  exit_long: () => "Se comprueba con la compra abierta. Además siempre vende antes del cierre y con las protecciones de abajo.",
  exit_short: () => "Se comprueba con la apuesta a la baja abierta.",
};
S.cbPeriod = "1y";
S.cbCosts = "realista";
const clone = (x) => JSON.parse(JSON.stringify(x));
const low1 = (s) => (/^.[A-Z]/.test(s) ? s : s.charAt(0).toLowerCase() + s.slice(1));
const minToHHMM = (v) => `${Math.floor(v / 60)}:${String(Math.round(v) % 60).padStart(2, "0")}`;

async function loadCatalog() {
  if (!S.cat) S.cat = await api("/api/v2/builder/catalog");
  return S.cat;
}

// ------------------------------------------------------------------ textos (resumen que se ve mientras editas)
function opText(o, leftKind) {
  const t = opText0(o, leftKind);
  return o.ago ? `${t} (hace ${o.ago} min)` : t;
}
function opText0(o, leftKind) {
  const cat = S.cat.operands[o.kind];
  if (o.kind === "expr") return `[${opText(o.a)} ${EXPR_OPS[o.op]} ${o.m === 1 ? "" : o.m + " × "}${opText(o.b)}]`;
  if (o.kind === "atr_px") return `ATR en $ (${o.n} velas)`;
  if (o.kind === "d_atr_px") return `ATR diario en $ (${o.n} días)`;
  if (o.kind === "number") {
    if (leftKind === "time") return `las ${minToHHMM(o.value)}`;
    if (leftKind === "weekday") return WEEKDAYS[o.value] || o.value;
    const unit = S.cat.operands[leftKind] && S.cat.operands[leftKind].unit;
    return `${o.value}${unit === "%" ? " %" : unit === "×" ? "×" : unit === "min" ? " min" : ""}`;
  }
  if (o.kind === "ema" || o.kind === "sma") return `${o.kind.toUpperCase()} ${o.n}`;
  if (o.kind === "rsi") return `RSI ${o.n}`;
  if (o.kind === "zone_high" || o.kind === "zone_low") return `${low1(cat.label)} (${o.days} días ×${o.mult})`;
  if (o.kind === "or_high" || o.kind === "or_low") return `${o.kind === "or_high" ? "máximo" : "mínimo"} de los primeros ${o.n} min`;
  if (o.kind === "chg_n" || o.kind === "relvol") return `${low1(cat.label)} (${o.n} min)`;
  if (o.kind === "bb_upper" || o.kind === "bb_lower") return `Bollinger ${o.kind === "bb_upper" ? "superior" : "inferior"} (${o.n}, ${o.k})`;
  if (o.kind.startsWith("macd")) return `${cat.label} ${o.fast}/${o.slow}/${o.signal}`;
  if (o.kind === "atr_pct") return `ATR ${o.n} velas`;
  if (["nd_high", "nd_low", "d_sma", "d_vol", "d_atr"].includes(o.kind)) return `${low1(cat.label)} (${o.n} días)`;
  if (o.kind === "mkt_trend" || o.kind === "mkt_vol") return `${low1(cat.label)} de ${o.sym} (${o.n} días)`;
  return low1(cat.label);
}
function undOptions(selected) {  // <option>s de los mercados, agrupados (índices, sectores, oro y bonos, acciones)
  const groups = {};
  for (const [k, u] of Object.entries(S.cat.underlyings)) (groups[u.group || ""] = groups[u.group || ""] || []).push([k, u]);
  return Object.entries(groups).map(([g, items]) => `<optgroup label="${esc(g)}">${items.map(([k, u]) =>
    `<option value="${k}" ${selected === k ? "selected" : ""}>${esc(u.label)}</option>`).join("")}</optgroup>`).join("");
}
const condText = (c) => c.group
  ? `(${c.group.conds.map(condText).join(c.group.logic === "all" ? " <b>Y</b> " : " <b>O</b> ")})`
  : `${opText(c.left)} ${S.cat.ops[c.op]} ${opText(c.right, c.left.kind)}${c.for_n > 1 ? ` durante ${c.for_n} min` : ""}`;
const rulesText = (r) => rulesLines(r).map((x) => `<li>${x}</li>`).join("");
function rulesLines(r) {
  const pair = (S.cat.underlyings[r.und].pairs.find((p) => p.value === r.leverage) || {}).label || "";
  const [bull, bear] = pair.replace(/^\dx · /, "").replace(" (solo compras)", "").split(" / ");
  const ev = r.eval.mode === "times" ? `a las ${r.eval.times.join(", ")}` : `cada ${r.eval.every_min} min`;
  const tf = r.timeframe || 1;
  const lines = [`Mira ${r.und} ${ev}${tf > 1 ? ` (velas de ${tf} min)` : ""}; solo abre operaciones de ${r.entry_start} a ${r.entry_end}.`];
  const grp = (g, verb) => {
    const x = r[g];
    if (!x.enabled || !x.conds.length) return;
    lines.push(`${verb} si ${x.conds.map(condText).join(x.logic === "all" ? " <b>Y</b> " : " <b>O</b> ")}.`);
  };
  if (r.source === "python") {
    const pl = r.plugin || {}, ps = Object.entries(pl.params || {}).map(([k, v]) => `${esc(k)} ${v}`).join(", ");
    lines.push(`Decide el código Python <b>${esc(pl.name || "—")}</b>${ps ? ` (${ps})` : ""}: compra <b>${bull}</b>${bear && !/solo compras/.test(pair) ? ` o <b>${bear}</b> (apuesta a la baja)` : ""} y cierra cuando él lo diga.`);
  } else {
    grp("long", `Compra <b>${bull}</b>`);
    if (bear && !/solo compras/.test(pair)) grp("short", `Compra <b>${bear}</b> (apuesta a la baja)`);
    grp("exit_long", "Cierra la compra");
    grp("exit_short", "Cierra la apuesta a la baja");
  }
  const p = r.protect, prot = [];
  if (p.stop_loss) prot.push(`stop −${+(p.stop_loss * 100).toFixed(2)} %`);
  if (p.take_profit) prot.push(`take profit +${+(p.take_profit * 100).toFixed(2)} %`);
  if (p.trailing) prot.push(`trailing −${+(p.trailing * 100).toFixed(2)} %`);
  if (p.max_hold_min) prot.push(`máximo ${p.max_hold_min} min por operación`);
  if (p.stop_mode === "atr") prot[0] = `stop a ${p.stop_atr_mult} × ATR diario`;
  if (p.breakeven_at) prot.push(`stop a precio de compra al ganar +${+(p.breakeven_at * 100).toFixed(2)} %`);
  if (p.partial_tp) prot.push(`vende el ${Math.round(p.partial_frac * 100)} % al ganar +${+(p.partial_tp * 100).toFixed(2)} %${p.be_after_partial ? " (y el resto con stop a precio de compra)" : ""}`);
  if (p.tp_limit && p.take_profit) prot.push("objetivo con orden límite");
  prot.push(p.overnight ? `puede mantenerla hasta ${p.max_days} ${p.max_days === 1 ? "día" : "días"} más` : `vende ${p.close_before_min} min antes del cierre`);
  lines.push(`Protección: ${prot.join(", ")}.`);
  if (r.entry && r.entry.mode === "limit") lines.push(`Compra con orden límite un ${+(r.entry.limit_pct * 100).toFixed(2)} % por debajo del precio (la quita si no entra en ${r.entry.max_wait} min).`);
  if (r.entry && r.entry.mode === "pullback") lines.push(`Entra cuando, tras la señal, el precio vuelve a ${opText(r.entry.level)} (espera como mucho ${r.entry.max_wait} min).`);
  const l = r.limits, lim = [];
  if (l.max_trades_day) lim.push(`máximo ${l.max_trades_day} ${l.max_trades_day === 1 ? "operación" : "operaciones"} al día`);
  if (!l.reenter_after_stop) lim.push("no vuelve a entrar el día que salta un stop");
  if (l.cooldown_min) lim.push(`espera ${l.cooldown_min} min tras cerrar`);
  if (l.size_pct < 1) lim.push(`usa como máximo el ${Math.round(l.size_pct * 100)} % del capital`);
  if (l.size_mode === "vol") lim.push(`tamaño ajustado a una volatilidad del ${Math.round(l.vol_target * 100)} % (${l.vol_days} días)`);
  if (lim.length) lines.push(`Límites: ${lim.join(", ")}.`);
  const f = r.filters || {}, skip = [];
  if (f.skip_fomc) skip.push("los días de reunión de la Fed");
  if (f.skip_earnings) skip.push("los días de resultados");
  if (f.skip_cpi) skip.push("los días del IPC");
  if (f.skip_nfp) skip.push("los días del informe de empleo");
  if (f.skip_dates && f.skip_dates.length) skip.push(`${f.skip_dates.length} fecha(s) elegidas`);
  if (skip.length) lines.push(`No abre operaciones ${skip.join(" ni ")}.`);
  return lines;
}

// ------------------------------------------------------------------ LISTA DE BOTS CREADOS
function verdictChip(b) {
  const v = b.validation;
  if (!v) return `<span class="badge">sin probar</span>`;
  if (!b.validation_fresh) return `<span class="badge" title="Has cambiado las reglas desde la última prueba">prueba antigua</span>`;
  const c = v.verdict === "pasa" ? "live" : v.verdict === "no pasa" ? "bad" : "paused";
  return `<span class="badge ${c}" title="${esc(v.why)}">${v.verdict === "pasa" ? "pasa la comprobación" : v.verdict === "no pasa" ? "no pasa la comprobación" : "pocos datos"}</span>`;
}
const CRTABS = [["mine", "Tus bots"], ["new", "Crear uno nuevo"], ["sims", "Simulaciones guardadas"], ["more", "Comunidad e importar"]];
S.crTab = null;
S.cbNew = { name: "", und: "QQQ", tpl: "blank" };
async function renderCrear() {
  await loadCatalog();
  $("#crList").hidden = !!S.cb;
  $("#crEditor").hidden = !S.cb;
  if (S.cb) return renderCbEditor();
  const list = await api("/api/v2/custom");
  if (S.cb) return;
  S.cbList = list;
  const tab = S.crTab || (list.length ? "mine" : "new");
  const tabs = CRTABS.map(([k, l]) => `<button role="tab" aria-selected="${tab === k}" class="${tab === k ? "on" : ""}" data-crtab="${k}">${l}${k === "mine" && list.length ? ` <span class="muted">${list.length}</span>` : ""}</button>`).join("");
  let body = "";
  if (tab === "mine") {
    body = list.length ? `<div class="cardhead sethead"><span class="muted small">Bots con reglas que defines tú. Cada uno tiene su propio dinero, historial y avisos.</span><div class="spacer"></div><button class="btn primary" data-crtab="new">+ Crear un bot</button></div>
      <div>${list.map(cbCard).join("")}</div>`
      : `<section class="card"><div class="sumempty"><b>Todavía no has creado ningún bot.</b><div class="muted">Elige una plantilla o empieza en blanco: se crea apagado y lo pruebas con precios reales del pasado antes de activarlo.</div><button class="btn primary" data-crtab="new" style="margin-top:12px">+ Crear un bot</button></div></section>`;
  } else if (tab === "new") {
    const n = S.cbNew;
    body = `<section class="card" id="wordsBox">${wordsHtml()}</section>
    <section class="card"><div class="cardhead"><h2>O desde una plantilla</h2></div><form id="cbNewForm">
      <div class="newrow">
        <label>Nombre <input class="txt" id="cbNewName" maxlength="40" placeholder="Por ejemplo: Mi ruptura" value="${esc(n.name)}"></label>
        <label>Mercado que vigila <select class="sel" id="cbNewUnd">${undOptions(n.und)}</select></label>
      </div>
      <fieldset class="tplset"><legend class="muted small">Empezar desde:</legend><div class="tplgrid">${Object.entries(S.cat.templates).map(([k, t]) => `<label class="tplcard"><input type="radio" name="tpl" value="${k}" ${n.tpl === k ? "checked" : ""}>
        <b>${esc(t.label)}</b><span class="muted small">${esc(t.help)}</span></label>`).join("")}</div></fieldset>
      <div class="cfgfoot"><span class="muted small">Se crea apagado: podrás editarlo y simularlo antes de activarlo.</span><div class="spacer"></div><button class="btn primary" type="submit">Crear y editar</button></div>
    </form></section>`;
  } else if (tab === "sims") body = `<section class="card" id="simsBox">${skel(5)}</section>`;
  else {
    body = `<section class="card" id="cbGallery"></section>
      <section class="card">
        <div class="cardhead"><h2>Importar un bot</h2><span class="muted small">Desde un archivo <span class="mono">.paperdesk.json</span> exportado con el botón «Exportar» (tuyo o de otra persona).</span></div>
        <div class="newrow"><input type="file" id="cbImportFile" accept=".json,application/json" aria-label="Archivo del bot"><button class="btn" id="cbImport">Importar</button></div>
        <div class="muted small">Se crea apagado. Revisa sus reglas y simúlalo antes de activarlo.</div>
      </section>`;
  }
  repaint($("#crList"), `<div class="subtabs" role="tablist" aria-label="Crear bots">${tabs}</div>${body}`);
  if (tab === "more") renderGallery();
  if (tab === "sims") renderSims();
  if ($("#cbImport")) $("#cbImport").onclick = async () => {
    const f = $("#cbImportFile").files[0];
    if (!f) return toast("Elige primero el archivo del bot.");
    try {
      const b = await post("/api/v2/import-bot", { bot: JSON.parse(await f.text()) });
      toast(`Importado: ${b.name} (apagado).`);
      openCb(b);
    } catch (err) { toast("No se pudo importar: " + (err instanceof SyntaxError ? "ese archivo no es un bot de Paper Desk." : err.message), 8000, true); }
  };
  const form = $("#cbNewForm");
  if (form) {
    const keep = () => { S.cbNew = { name: $("#cbNewName").value, und: $("#cbNewUnd").value, tpl: (document.querySelector("input[name=tpl]:checked") || {}).value || "blank" }; };
    form.addEventListener("input", keep);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      keep();
      const btn = form.querySelector("[type=submit]");
      btn.disabled = true;
      try {
        const b = await post("/api/v2/custom", { name: S.cbNew.name, template: S.cbNew.tpl, und: S.cbNew.und });
        S.cbNew = { name: "", und: "QQQ", tpl: "blank" };
        S.crTab = "mine";
        openCb(b);
      } catch (err) { toast("No se pudo crear: " + err.message, 8000, true); btn.disabled = false; }
    });
  }
}
$("#crList").addEventListener("click", (e) => { const t = e.target.closest("[data-crtab]"); if (t) { S.crTab = t.dataset.crtab; renderCrear(); } });
const cbSum = (b, k) => (b.markets || []).reduce((s, m) => s + m[k], b[k]);  // el bot y sus otros mercados
function cbCard(b) {
  const L = rulesLines(b.rules), bad = (b.issues || []).filter((x) => x.level === "error").length;
  return `<article class="crow"><div class="ctop">
      <div><span class="cname" data-noi18n>${esc(b.name)}</span> <span class="muted small">${esc(S.cat.underlyings[b.rules.und].label)}${(b.markets || []).length ? ` <span data-noi18n>+ ${b.markets.map((m) => esc(m.und)).join(", ")}</span>` : ""}</span>
        <div class="cmeta">${b.active ? `<span class="badge live">activo en paper</span>` : `<span class="badge">apagado</span>`}${b.signals_only ? `<span class="badge custom">solo avisa</span>` : ""}${verdictChip(b)}${bad ? `<span class="badge bad">${bad} ${bad === 1 ? "error" : "errores"}</span>` : ""}</div></div>
      <div class="cv"><span class="muted small">Capital</span><b>${usd(b.capital_now)}${(b.markets || []).length ? ` <span class="muted small">× ${b.markets.length + 1}</span>` : ""}</b></div>
      <div class="cv"><span class="muted small">Resultado</span><b class="${cls(cbSum(b, "realized_total"))}">${money(cbSum(b, "realized_total"))}</b></div>
      <div class="cv"><span class="muted small">Operaciones</span><b>${cbSum(b, "n_trades")}</b></div>
      <span class="btnrow"><button class="btn small" data-cb-edit="${b.id}">Editar</button>${b.active ? `<a class="btn small ghost" href="#${b.id}">Ver en directo</a>` : ""}
        <button class="btn small ghost" data-cb-act="${b.id}" data-on="${!b.active}">${b.active ? "Apagar" : "Activar en paper"}</button>
        <button class="btn ghost small" data-cb-dup="${b.id}">Duplicar</button><button class="btn ghost small danger" data-cb-del="${b.id}">Eliminar</button></span></div>
      <details class="morerules"><summary>Ver todas las reglas (${L.length})</summary><ul class="rulelist">${L.map((x) => `<li>${x}</li>`).join("")}</ul></details>
    </article>`;
}
const cbSaved = (data) => ({ name: data.name, color: data.color, rules: data.rules, capital: data.capital, compound: data.compound, signals_only: !!data.signals_only, markets: (data.markets || []).map((m) => m.und) });
// el mismo bot en más mercados: cada uno con su dinero, su historial y sus límites
function cbMarketsRow(data, draft) {
  const und = draft.rules.und, open = Object.fromEntries((data.markets || []).map((m) => [m.und, m]));
  const chips = Object.entries(S.cat.underlyings).filter(([k]) => k !== und).map(([k, u]) => `<button class="hchip ${draft.markets.includes(k) ? "on" : ""}" data-cb-market="${esc(k)}" aria-pressed="${draft.markets.includes(k)}" title="${esc(u.label)}">${esc(k)}</button>`).join("");
  const own = (data.markets || []).map((m) => `<li><span data-noi18n>${esc(m.und)} · ${esc(m.pair.filter(Boolean).join(" / "))}</span> · ${m.n_trades} op. · <b class="mono ${cls(m.realized_total)}">${money(m.realized_total)}</b>${m.open_position ? ` <span class="badge live">con operación abierta</span>` : ""}</li>`).join("");
  return `<div class="cfrow"><div class="cflab"><b>También en estos mercados</b><div class="muted small">Las mismas reglas a la vez en otros mercados (hasta 7 más). Cada uno opera por su cuenta, con su propio dinero e historial, y se edita todo desde aquí. Ojo: varios mercados que se mueven igual son la misma apuesta repetida.</div></div>
    <div class="cfctl cbmk"><div class="hours">${chips}</div>${own ? `<ul class="vlist">${own}</ul>` : ""}</div></div>`;
}
function cbDirty() { return !!S.cb && JSON.stringify(cbSaved(S.cb.data)) !== JSON.stringify(S.cb.draft); }
// números que el programa ha ajustado al guardar (fuera de sus límites): se dicen, no se cambian en silencio
function cbAdjusted(sent, got, path = "") {
  const out = [];
  for (const k of Object.keys(sent || {})) {
    const a = sent[k], b = (got || {})[k];
    if (a && typeof a === "object") out.push(...cbAdjusted(a, b, `${path}${k}.`));
    else if ((typeof a === "number" && typeof b === "number" && Math.abs(a - b) > 1e-9) || (/^entry_/.test(k) && a !== b)) out.push({ path: path + k, from: a, to: b });
  }
  return out;
}
function cbFieldLabel(path) {
  const el = document.querySelector(`#crEditor [data-cb-set="rules.${path}"], #crEditor [data-cb-hhmm="rules.${path}"]`), row = el && el.closest(".cfrow"), b = row && row.querySelector("b");
  return { label: b ? b.textContent : path, pct: !!(el && el.dataset.pct) };
}
function openCb(b) {
  if (b.parent) { api(`/api/v2/custom/${b.parent}`).then(openCb).catch((e) => toast(e.message, 8000, true)); return; }  // un mercado de más se edita en el bot principal
  const same = S.cb && S.cb.id === b.id;  // el mismo bot tras guardar: se queda donde estaba
  S.cb = { id: b.id, data: b, hist: [], last: null, issues: null, draft: { name: b.name, color: b.color, rules: clone(b.rules), capital: b.capital, compound: b.compound, signals_only: !!b.signals_only, markets: (b.markets || []).map((m) => m.und) } };
  if (!same) { S.cbSim = null; S.cbMk = null; S.cbSens = null; S.replay = null; S.wf = null; S.cbStep = "bot"; }
  wfLoadParams(b.id);
  goHash(`#crear/${b.id}`);
  renderCrear();
  if (!same) window.scrollTo(0, 0);
}

// ------------------------------------------------------------------ EDITOR
function pluginGroup(r, cat) {  // estrategia en un archivo .py (qqqbots/plugins.py)
  const list = cat.plugins || [], pl = r.plugin || { name: "", params: {} };
  const cur = list.find((p) => p.name === pl.name);
  const opts = list.map((p) => `<option value="${esc(p.name)}" ${p.name === pl.name ? "selected" : ""}>${esc(p.label || p.name)}${p.private ? "" : " (ejemplo)"}${p.error ? " ⚠" : ""}</option>`).join("");
  return `<div class="cfgroup"><h3>Código Python</h3>
    <div class="muted small">Un archivo <span class="mono">.py</span> con una función <span class="mono">decide(ctx, i, pos, p)</span> que dice en cada comprobación si comprar, apostar a la baja, cerrar o nada.
      Los tuyos van en <span class="mono">privado/python/</span> (no se suben a GitHub); hay un ejemplo en <span class="mono">qqqbots/ejemplos/python/</span>. El horario, las protecciones, los filtros de días y los límites de abajo siguen funcionando.
      Ejecuta código en tu ordenador: usa solo archivos tuyos o que hayas leído.</div>
    ${list.length ? `<div class="cfrow"><div class="cflab"><b>Archivo</b>${cur && cur.description ? `<div class="muted small">${esc(cur.description)}</div>` : ""}</div>
      <div class="cfctl"><select class="sel" data-cb-plugin>${opts}</select></div></div>
      ${cur && cur.error ? `<div class="alert">⚠ ${esc(cur.error)}</div>` : ""}
      ${Object.entries(pl.params || {}).map(([k, v]) => `<div class="cfrow"><div class="cflab"><b>${esc(k)}</b></div>
        <div class="cfctl"><input class="num" type="number" step="any" data-cb-set="rules.plugin.params.${esc(k)}" data-num="1" value="${v}"></div></div>`).join("")}`
      : `<div class="alert">⚠ No hay ningún archivo de Python. Copia el ejemplo de <span class="mono">qqqbots/ejemplos/python/</span> a <span class="mono">privado/python/</span> y vuelve a abrir el bot.</div>`}
  </div>`;
}
function operandCtl(path, o, leftKind, sub = false) {
  const opts = OP_GROUPS.filter(([g, keys]) => !(sub && keys.includes("expr"))).map(([g, keys]) => `<optgroup label="${esc(g)}">${keys.map((k) => `<option value="${k}" ${o.kind === k ? "selected" : ""}>${esc(S.cat.operands[k].label)}</option>`).join("")}</optgroup>`).join("");
  const spec = S.cat.operands[o.kind];
  if (o.kind === "expr") {
    return `<span class="operand expr"><select class="sel" data-cb-kind="${path}" title="${esc(spec.help || "")}">${opts}</select>
      <span class="exprbox">${operandCtl(`${path}.a`, o.a, null, true)}
      <select class="sel sm" data-cb-set="${path}.op">${Object.entries(EXPR_OPS).map(([k, l]) => `<option value="${k}" ${o.op === k ? "selected" : ""}>${l}</option>`).join("")}</select>
      <input class="num sm" type="number" step="any" data-cb-set="${path}.m" data-num="1" value="${o.m}" title="multiplicador">×
      ${operandCtl(`${path}.b`, o.b, null, true)}</span></span>`;
  }
  let params = (spec.params || []).map((p) => p.type === "choice"
    ? `<label class="pm">${esc(p.label)} <select class="sel sm" data-cb-set="${path}.${p.name}">${p.options.map((x) => `<option ${o[p.name] === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>`
    : `<label class="pm">${esc(p.label)} <input class="num sm" type="number" data-cb-set="${path}.${p.name}" data-num="1" min="${p.min}" max="${p.max}" step="${p.step || 1}" value="${o[p.name]}"></label>`).join("");
  if (o.kind === "number") {
    if (leftKind === "time") params = `<input class="num" type="time" step="60" min="09:30" max="16:00" data-cb-time="${path}.value" value="${minToHHMM(o.value).padStart(5, "0")}">`;
    else if (leftKind === "weekday") params = `<select class="sel" data-cb-set="${path}.value" data-num="1">${[1, 2, 3, 4, 5].map((d) => `<option value="${d}" ${o.value === d ? "selected" : ""}>${WEEKDAYS[d]}</option>`).join("")}</select>`;
    else {
      const u = S.cat.operands[leftKind] && S.cat.operands[leftKind].unit;
      params = `<input class="num" type="number" step="any" data-cb-set="${path}.value" data-num="1" value="${o.value}"><span class="muted">${u === "%" ? "%" : u === "×" ? "×" : u === "min" ? "min" : u === "0-100" ? "(0–100)" : ""}</span>`;
    }
  }
  const ago = !sub && o.kind !== "number" && !["pos_gain", "pos_minutes"].includes(o.kind)
    ? `<label class="pm" title="El valor de hace N minutos (0 = ahora)">hace <input class="num xs" type="number" min="0" max="390" step="1" data-cb-set="${path}.ago" data-num="1" value="${o.ago || 0}"> min</label>` : "";
  return `<span class="operand"><select class="sel" data-cb-kind="${path}" title="${esc(spec.help || "")}">${opts}</select>${params}${ago}</span>`;
}
function condRow(g, i, c, logic, path = `rules.${g}.conds.${i}`, del = `data-cb-delcond="${g}.${i}"`) {
  if (c.group) return groupRow(g, i, c, logic);
  const level = [">", "<", ">=", "<="].includes(c.op);
  return `<div class="cond"><span class="cjoin">${i === 0 ? "SI" : logic === "all" ? "Y" : "O"}</span>
    ${operandCtl(`${path}.left`, c.left)}
    <select class="sel opsel" data-cb-set="${path}.op">${Object.entries(S.cat.ops).map(([k, l]) => `<option value="${k}" ${c.op === k ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
    ${operandCtl(`${path}.right`, c.right, c.left.kind)}
    ${level ? `<label class="pm" title="Tiene que cumplirse en cada uno de los últimos N minutos (1 = solo ahora)">durante <input class="num xs" type="number" min="1" max="120" step="1" data-cb-set="${path}.for_n" data-num="1" value="${c.for_n || 1}"> min</label>` : ""}
    <button class="btn ghost small" ${del} title="Quitar esta condición" aria-label="Quitar esta condición">✕</button></div>`;
}
function groupRow(g, i, c, logic) {
  const path = `rules.${g}.conds.${i}.group`, x = c.group;
  return `<div class="cond"><span class="cjoin">${i === 0 ? "SI" : logic === "all" ? "Y" : "O"}</span>
    <div class="subgroup"><div class="rbhead"><b class="small">Grupo:</b>
      <div class="seg">${[["any", "se cumple ALGUNA"], ["all", "se cumplen TODAS"]].map(([k, l]) => `<button class="${x.logic === k ? "on" : ""}" data-cb-val="${path}.logic" data-v="${k}">${l}</button>`).join("")}</div>
      <div class="spacer"></div><button class="btn ghost small" data-cb-delcond="${g}.${i}" title="Quitar el grupo">✕ grupo</button></div>
      ${x.conds.map((sc, j) => condRow(g, j, sc, x.logic, `${path}.conds.${j}`, `data-cb-delsub="${g}.${i}.${j}"`)).join("")}
      <button class="btn small" data-cb-addsub="${g}.${i}">+ Añadir al grupo</button></div></div>`;
}
function ruleBlock(g, r, bull, bear) {
  const x = r[g];
  if (!bear && (g === "short" || g === "exit_short")) {
    return g === "short" ? `<div class="ruleblock off"><div class="rbhead"><h3>${esc(S.cat.groups[g])}…</h3></div>
      <div class="muted small">Este mercado no tiene ETF inverso con este apalancamiento: este bot solo puede comprar.</div></div>` : "";
  }
  return `<div class="ruleblock ${x.enabled ? "" : "off"}">
    <div class="rbhead">${tog(x.enabled, `data-cb-toggle="rules.${g}.enabled"`, S.cat.groups[g])}
      <h3>${esc(S.cat.groups[g])}…</h3><div class="spacer"></div>
      <div class="seg">${[["all", "se cumplen TODAS"], ["any", "se cumple ALGUNA"]].map(([k, l]) => `<button class="${x.logic === k ? "on" : ""}" data-cb-val="rules.${g}.logic" data-v="${k}">${l}</button>`).join("")}</div></div>
    <div class="muted small">${GROUP_HELP[g](bull, bear)}</div>
    ${x.conds.map((c, i) => condRow(g, i, c, x.logic)).join("") || `<div class="muted small" style="padding:8px 0">Sin condiciones${g.startsWith("exit") ? ": solo cierra con las protecciones o al final del día." : ": nunca abrirá en este sentido."}</div>`}
    <div class="btnrow"><button class="btn small" data-cb-addcond="${g}">+ Añadir condición</button>
      <button class="btn small ghost" data-cb-addgroup="${g}" title="Un grupo de condiciones con su propia lógica: por ejemplo A Y (B O C)">+ Añadir grupo</button></div></div>`;
}
const numRow = (label, help, path, v, unit, min, max, step = 1, pctv = false) => `<div class="cfrow"><div class="cflab"><b>${label}</b><div class="muted small">${help}</div></div>
  <div class="cfctl"><span class="numwrap"><input class="num" type="number" data-cb-set="${path}" data-num="1" ${pctv ? 'data-pct="1"' : ""} min="${min}" max="${max}" step="${step}" value="${pctv ? +(v * 100).toFixed(2) : v}"><span class="muted">${unit}</span></span></div></div>`;
const togRow = (label, help, path, v) => `<div class="cfrow"><div class="cflab"><b>${label}</b><div class="muted small">${help}</div></div>
  <div class="cfctl">${tog(v, `data-cb-toggle="${path}"`, label)}</div></div>`;

const CBSTEPS = [["bot", "El bot"], ["cuando", "Cuándo mira"], ["reglas", "Cuándo compra"], ["salida", "Cuándo vende"], ["limites", "Límites y tamaño"], ["probar", "Probar y activar"]];
const cbSteps = (r) => CBSTEPS.filter(([k]) => (r.source || "rules") !== "webhook" || !["cuando", "reglas"].includes(k));
function cbStepState(k) {  // [color, texto] de cada paso
  const { data, draft } = S.cb, r = draft.rules, src = r.source || "rules";
  const mine = cbIssues().filter((x) => x.step === k), err = mine.some((x) => x.level === "error");
  const dot = err ? "red" : mine.length ? "yellow" : "green";
  const n = (gs) => gs.reduce((a, g) => a + (r[g].enabled ? r[g].conds.length : 0), 0), cond = (x) => `${x} ${x === 1 ? "condición" : "condiciones"}`;
  if (err && k !== "probar") return [dot, mine.filter((x) => x.level === "error").length === 1 ? "1 error" : `${mine.filter((x) => x.level === "error").length} errores`];
  if (k === "bot") return [dot, { rules: "mis reglas", webhook: "TradingView", python: "código Python" }[src] + ` · ${r.und}`];
  if (k === "cuando") return [dot, r.eval.mode === "times" ? `${r.eval.times.length} ${r.eval.times.length === 1 ? "hora" : "horas"} al día` : `cada ${r.eval.every_min} min`];
  if (k === "reglas") return [dot, src === "python" ? "código Python" : cond(n(["long", "short"]))];
  if (k === "salida") return [dot, r.protect.stop_mode === "atr" ? "stop según el ATR" : r.protect.stop_loss ? `stop −${+(r.protect.stop_loss * 100).toFixed(2)} %` : r.protect.trailing ? "stop que sigue" : "sin stop"];
  if (k === "limites") return [dot, r.limits.max_trades_day ? `máx. ${r.limits.max_trades_day} al día` : `${Math.round(r.limits.size_pct * 100)} % del capital`];
  if (src === "webhook") return ["", data.active ? "activo" : "apagado"];
  const v = data.validation;
  return !v ? ["", "sin probar"] : !data.validation_fresh || cbRulesDirty() ? ["yellow", "prueba antigua"] : v.verdict === "pasa" ? ["green", "pasa"] : v.verdict === "no pasa" ? ["red", "no pasa"] : ["yellow", "pocos datos"];
}
const cbRulesDirty = () => JSON.stringify(S.cb.draft.rules) !== JSON.stringify(S.cb.data.rules);
const cbIssues = () => (S.cb.issues && S.cb.issues.key === JSON.stringify(S.cb.draft.rules) ? S.cb.issues.list : cbRulesDirty() ? (S.cb.issues || { list: S.cb.data.issues || [] }).list : S.cb.data.issues || []);
function cbCheck() {  // los avisos se calculan mientras se edita, sin guardar
  const key = JSON.stringify(S.cb.draft.rules);
  if (!cbRulesDirty() || (S.cb.issues && S.cb.issues.key === key) || S.cb.checking === key) return;
  const cb = S.cb;
  cb.checking = key;
  clearTimeout(S.cbCheckT);
  S.cbCheckT = setTimeout(async () => {
    try { cb.issues = { key, list: (await post("/api/v2/builder/check", { rules: JSON.parse(key) })).issues }; } catch (e) { /* al guardar se sabrá */ }
    cb.checking = null;
    if (S.cb === cb) cbPaintIssues();
  }, 300);
}
const cbMenuHtml = () => cbSteps(S.cb.draft.rules).map(([k, l], i) => {
  const [c, t] = cbStepState(k);
  return `<button data-step="${k}" class="${S.cbStep === k ? "on" : ""}" ${S.cbStep === k ? `aria-current="step"` : ""}><span class="stepn ${c}">${i + 1}</span><span class="sname">${l}</span><span class="sstat">${t}</span></button>`;
}).join("");
const cbIssuesHtml = (k) => cbIssues().filter((x) => k === "probar" || x.step === k).map((x) => `<div class="alert ${x.level === "error" ? "" : "soft"}">${x.level === "error" ? "⚠" : "ℹ"} <span>${esc(x.text)}</span>${k === "probar" ? ` <button class="linkbtn" data-step="${x.step}">Ir a arreglarlo</button>` : ""}</div>`).join("");
function cbPaintIssues() {
  const m = $("#cbMenu"), x = m.scrollLeft;
  repaint(m, cbMenuHtml());
  m.scrollLeft = x;
  document.querySelectorAll("#crEditor [data-issues]").forEach((b) => (b.innerHTML = cbIssuesHtml(b.dataset.issues)));
}
function renderCbEditor() {
  const { data, draft } = S.cb, r = draft.rules, cat = S.cat, src = r.source || "rules";
  const dirty = cbDirty(), steps = cbSteps(r);
  if (!steps.some(([k]) => k === S.cbStep)) S.cbStep = "bot";
  const pairs = cat.underlyings[r.und].pairs;
  const cur = pairs.find((p) => p.value === r.leverage) || pairs[0];
  const pair = cur.label.replace(/^\dx · /, "").replace(" (solo compras)", "").split(" / ");
  if (!cur.short) pair[1] = null;
  const tf = r.timeframe || 1;
  // para deshacer: se guarda cómo estaba antes de cada cambio
  const snap = JSON.stringify(draft);
  if (S.cb.last && S.cb.last !== snap) { S.cb.hist.push(S.cb.last); if (S.cb.hist.length > 60) S.cb.hist.shift(); }
  S.cb.last = snap;
  const at = steps.findIndex(([k]) => k === S.cbStep), prev = steps[at - 1], next = steps[at + 1];
  const step = (k, html) => `<section class="card cbstep" data-panel="${k}" ${S.cbStep === k ? "" : "hidden"}><div data-issues="${k}">${cbIssuesHtml(k)}</div>${html}</section>`;
  const menuX = $("#cbMenu") ? $("#cbMenu").scrollLeft : null;
  repaint($("#crEditor"), `
    <div class="card cbhead" style="--c:${draft.color}"><a href="#crear" class="btn ghost small" data-cb-back>← Tus bots</a><span class="sw"></span><h2 data-noi18n>${esc(draft.name)}</h2>
      ${data.active ? `<span class="badge live">activo en paper</span>` : `<span class="badge">apagado</span>`}<span id="cbChip">${verdictChip(data)}</span><div class="spacer"></div>
      <a class="btn ghost" href="/api/v2/custom/${data.id}/export" title="Descarga el bot (sus reglas) en un archivo para guardarlo o compartirlo">Exportar</a>
      <button class="btn ghost" data-versions="${data.id}">Versiones</button>
      <button class="btn ${data.active ? "" : "primary"}" data-cb-act="${data.id}" data-on="${!data.active}">${data.active ? "Apagar" : "Activar en paper"}</button></div>
    <div class="setwrap">
      <aside class="setside"><nav class="setmenu" id="cbMenu" aria-label="Pasos del bot">${cbMenuHtml()}</nav></aside>
      <div class="setbody stack">
    ${step("bot", `<h3>El bot</h3>
      <div class="cfrow"><div class="cflab"><b>Nombre</b></div><div class="cfctl"><input class="txt" maxlength="40" data-cb-set="name" value="${esc(draft.name)}"></div></div>
      <div class="cfrow"><div class="cflab"><b>Color</b></div><div class="cfctl swatches">${cat.palette.map((c, i) => `<button class="swatch ${draft.color === c ? "on" : ""}" style="background:${c}" data-cb-val="color" data-v="${c}" aria-label="Color ${i + 1}"></button>`).join("")}</div></div>
      <div class="cfrow"><div class="cflab"><b>Mercado que vigila</b><div class="muted small">Las reglas miran este índice, sector o acción; las compras se hacen con su ETF.</div></div>
        <div class="cfctl"><select class="sel" data-cb-set="rules.und" ${data.open_position ? "disabled" : ""}>${undOptions(r.und)}</select></div></div>
      ${cbMarketsRow(data, draft)}
      <div class="cfrow"><div class="cflab"><b>ETF</b><div class="muted small">3x se mueve el triple que el mercado: más ganancia y más pérdida. «Solo compras» = no hay ETF inverso.</div></div>
        <div class="cfctl"><div class="seg">${pairs.map((p) => `<button class="${r.leverage === p.value ? "on" : ""}" data-cb-val="rules.leverage" data-v="${p.value}" data-num="1">${esc(p.label)}</button>`).join("")}</div></div></div>
      <div class="cfrow"><div class="cflab"><b>Capital inicial</b><div class="muted small">Dinero propio de este bot en la cuenta paper.${draft.markets.length ? ` Es por mercado: en total, ${usd(draft.capital * (draft.markets.length + 1))}.` : ""}</div></div>
        <div class="cfctl"><span class="numwrap"><input class="num" type="number" min="10" max="1000000" step="10" data-cb-set="capital" data-num="1" value="${draft.capital}"><span class="muted">$</span></span></div></div>
      ${togRow("Reinvertir ganancias", "Cada día opera con el capital inicial más todo lo ganado o perdido.", "compound", draft.compound)}
      ${togRow("Solo avisar (no operar)", "Decide igual pero no envía órdenes: te avisa por Telegram de cada compra y venta que haría. Sus operaciones salen como virtuales.", "signals_only", draft.signals_only)}
      <div class="cfrow"><div class="cflab"><b>Quién decide</b><div class="muted small">Sus propias reglas (en los pasos siguientes), las alertas de una estrategia tuya en TradingView o un archivo de Python tuyo.</div></div>
        <div class="cfctl"><div class="seg">${[["rules", "mis reglas"], ["webhook", "señales de TradingView"], ["python", "código Python"]].map(([k, l]) => `<button class="${(r.source || "rules") === k ? "on" : ""}" data-cb-val="rules.source" data-v="${k}">${l}</button>`).join("")}</div></div></div>
    ${src === "python" ? pluginGroup(r, cat) : ""}
    <div class="cfgroup" id="cbHook" hidden></div>`)}

    ${src === "webhook" ? "" : step("cuando", `<h3>Cuándo mira el mercado</h3>
      <div class="cfrow"><div class="cflab"><b>Velas de los indicadores</b><div class="muted small">EMA, SMA, RSI, Bollinger, MACD y ATR se calculan con velas de este tamaño. Con 5 o 15 min decide al cerrar cada vela.</div></div>
        <div class="cfctl"><div class="seg">${cat.timeframes.map((n) => `<button class="${tf === n ? "on" : ""}" data-cb-val="rules.timeframe" data-v="${n}" data-num="1">${n} min</button>`).join("")}</div></div></div>
      <div class="cfrow"><div class="cflab"><b>Comprobar las reglas</b><div class="muted small">Con el cierre de cada vela (hora de Nueva York).</div></div>
        <div class="cfctl"><div class="seg">${[["every", "cada X minutos"], ["times", "a horas concretas"]].map(([k, l]) => `<button class="${r.eval.mode === k ? "on" : ""}" data-cb-val="rules.eval.mode" data-v="${k}">${l}</button>`).join("")}</div></div></div>
      ${r.eval.mode === "every"
        ? `<div class="cfrow"><div class="cflab"><b>Cada</b></div><div class="cfctl"><div class="seg">${cat.every.filter((n) => n % tf === 0).map((n) => `<button class="${r.eval.every_min === n ? "on" : ""}" data-cb-val="rules.eval.every_min" data-v="${n}" data-num="1">${n} min</button>`).join("")}</div></div></div>`
        : `<div class="cfrow"><div class="cflab"><b>Horas</b></div><div class="cfctl"><div class="hours">${cat.check_times.map((t) => `<button class="hchip ${r.eval.times.includes(t) ? "on" : ""}" data-cb-hour="${t}">${t}</button>`).join("")}</div></div></div>`}
      <div class="cfrow"><div class="cflab"><b>Horario para abrir operaciones</b><div class="muted small">Fuera de este horario no abre nada nuevo (cerrar sí puede).</div></div>
        <div class="cfctl"><input class="num" type="time" step="60" min="09:31" max="15:59" data-cb-hhmm="rules.entry_start" value="${r.entry_start}"> a <input class="num" type="time" step="60" min="09:32" max="15:59" data-cb-hhmm="rules.entry_end" value="${r.entry_end}"></div></div>
    <div class="cfgroup"><h3>Días sin operar</h3>
      ${togRow("No abrir operaciones los días de reunión de la Fed", `Esos días el mercado suele dar bandazos a las 14:00 con el anuncio de tipos. Calendario oficial ${cat.fomc.from.slice(0, 4)}–${cat.fomc.to.slice(0, 4)} (${cat.fomc.n} reuniones).`, "rules.filters.skip_fomc", (r.filters || {}).skip_fomc)}
      ${(cat.underlyings[r.und] || {}).group === "Acciones" ? togRow("No abrir operaciones el día que reacciona a sus resultados", `Si la empresa publica después del cierre, es la sesión siguiente; si publica antes de abrir, ese mismo día. Fechas de Yahoo Finance${cat.events.earnings[r.und] ? ` (${cat.events.earnings[r.und]} fechas de ${esc(r.und)})` : " (todavía sin descargar: Ajustes → Conexiones)"}.`, "rules.filters.skip_earnings", (r.filters || {}).skip_earnings) : ""}
      ${togRow("No abrir operaciones los días del IPC (inflación)", cat.events.cpi ? `Fechas oficiales de publicación (FRED): ${cat.events.cpi} días.` : "Necesita la clave gratuita de FRED (Ajustes → Conexiones); sin ella no hay fechas y el filtro no hace nada.", "rules.filters.skip_cpi", (r.filters || {}).skip_cpi)}
      ${togRow("No abrir operaciones los días del informe de empleo", cat.events.nfp ? `Fechas oficiales de publicación (FRED): ${cat.events.nfp} días.` : "Necesita la clave gratuita de FRED (Ajustes → Conexiones).", "rules.filters.skip_nfp", (r.filters || {}).skip_nfp)}
      <div class="cfrow"><div class="cflab"><b>Otras fechas</b><div class="muted small">Cualquier día que quieras evitar. Una fecha por línea (AAAA-MM-DD).</div></div>
        <div class="cfctl"><textarea class="txt dates" rows="3" data-cb-dates placeholder="2026-12-10">${esc(((r.filters || {}).skip_dates || []).join("\n"))}</textarea></div></div>
    </div>`)}

    ${src === "webhook" ? "" : step("reglas", `${src === "python" ? `<h3>Cómo entra</h3>` : `<h3>Cuándo compra</h3><div class="muted small">Cada regla compara dos cosas. Elige qué mirar a la izquierda, la comparación y con qué compararlo a la derecha (otro indicador o un valor fijo).</div>
      ${["long", "short"].map((g) => ruleBlock(g, r, pair[0], pair[1])).join("")}
      <div class="cfgroup"><h3>Cómo entra</h3></div>`}
      <div class="cfrow"><div class="cflab"><b>Al cumplirse las reglas para abrir</b><div class="muted small">Entrar al momento; esperar a que el precio vuelva a un nivel (un retroceso), o dejar una orden límite puesta un poco por debajo. Si el precio no llega a tiempo, no entra.</div></div>
        <div class="cfctl"><div class="seg">${[["market", "al momento"], ["pullback", "esperar un retroceso"], ...(/\//.test(r.und) ? [] : [["limit", "orden límite"]])].map(([k, l]) => `<button class="${((r.entry || {}).mode || "market") === k ? "on" : ""}" data-cb-val="rules.entry.mode" data-v="${k}">${l}</button>`).join("")}</div></div></div>
      ${r.entry.mode === "limit" ? numRow("Cuánto por debajo del precio", "Del ETF que va a comprar, al cumplirse las reglas. Cuanto más abajo, mejor precio pero menos veces entra.", "rules.entry.limit_pct", r.entry.limit_pct, "%", 0.05, 5, 0.05, true)
        + numRow("Esperar como mucho", "Si no ha entrado, quita la orden.", "rules.entry.max_wait", r.entry.max_wait, "min", 1, 120) : ""}
      ${(r.entry || {}).mode === "pullback" ? `<div class="cfrow"><div class="cflab"><b>Nivel</b><div class="muted small">Compra si el precio baja hasta aquí (apuesta a la baja si sube hasta aquí).</div></div><div class="cfctl">${operandCtl("rules.entry.level", r.entry.level)}</div></div>`
        + numRow("Esperar como mucho", "", "rules.entry.max_wait", r.entry.max_wait, "min", 1, 120) : ""}
`)}

    ${step("salida", `<h3>Cuándo vende</h3>${src === "rules" ? `<div class="muted small">Puede vender por tus reglas, por una protección o, como tarde, al final del día.</div>
      ${["exit_long", "exit_short"].map((g) => ruleBlock(g, r, pair[0], pair[1])).join("")}` : ""}
    <div class="cfgroup"><h3>Protecciones (se vigilan cada pocos segundos)</h3>
      <div class="cfrow"><div class="cflab"><b>Tipo de stop de pérdida</b><div class="muted small">Un % fijo, o según cuánto se mueve el mercado (N × ATR diario del índice × apalancamiento): más ancho los días movidos.</div></div>
        <div class="cfctl"><div class="seg">${[["pct", "% fijo"], ["atr", "según el ATR"]].map(([k, l]) => `<button class="${(r.protect.stop_mode || "pct") === k ? "on" : ""}" data-cb-val="rules.protect.stop_mode" data-v="${k}">${l}</button>`).join("")}</div></div></div>
      ${r.protect.stop_mode === "atr"
        ? numRow("Stop a N × ATR diario", "Por ejemplo 2: con un índice que se mueve un 1 % al día y un ETF 3x, el stop queda a un 6 %. Si un día no hay datos, usa el % fijo.", "rules.protect.stop_atr_mult", r.protect.stop_atr_mult, "× ATR", 0.2, 10, 0.1)
          + numRow("Stop % de reserva", "Se usa si no hay datos del ATR.", "rules.protect.stop_loss", r.protect.stop_loss, "%", 0, 50, 0.5, true)
        : numRow("Stop de pérdida", "Vende si el ETF cae este % desde la compra. 0 = sin stop.", "rules.protect.stop_loss", r.protect.stop_loss, "%", 0, 50, 0.5, true)}
      ${numRow("Mover el stop a precio de compra al ganar", "Cuando la operación gana este %, el stop sube al precio de compra: ya no puede acabar perdiendo. 0 = apagado.", "rules.protect.breakeven_at", r.protect.breakeven_at, "%", 0, 200, 0.5, true)}
      ${numRow("Venta parcial al ganar", "Al ganar este %, vende una parte y deja correr el resto. 0 = apagado.", "rules.protect.partial_tp", r.protect.partial_tp, "%", 0, 200, 0.5, true)}
      ${r.protect.partial_tp ? numRow("Parte que vende", "", "rules.protect.partial_frac", r.protect.partial_frac, "%", 10, 90, 5, true)
        + togRow("Tras la venta parcial, stop a precio de compra", "El resto ya no puede acabar perdiendo.", "rules.protect.be_after_partial", r.protect.be_after_partial) : ""}
      ${numRow("Recoger beneficios (take profit)", "Vende si el ETF sube este %. 0 = apagado.", "rules.protect.take_profit", r.protect.take_profit, "%", 0, 200, 0.5, true)}
      ${r.protect.take_profit && !/\//.test(r.und) ? togRow("Dejar el objetivo puesto como orden límite", "La venta espera en Alpaca al precio exacto y entra aunque solo lo toque un instante. Si tienes activado el stop en Alpaca (Ajustes → Riesgo), manda el stop y el objetivo lo vigila el programa: no se pueden tener los dos a la vez.", "rules.protect.tp_limit", r.protect.tp_limit) : ""}
      ${numRow("Stop que sigue al precio (trailing)", "Vende si el ETF cae este % desde su máximo desde la compra. 0 = apagado.", "rules.protect.trailing", r.protect.trailing, "%", 0, 50, 0.5, true)}
      ${numRow("Tiempo máximo en una operación", "0 = sin límite.", "rules.protect.max_hold_min", r.protect.max_hold_min, "min", 0, 390)}
      ${togRow("Mantener de un día para otro", "Si está apagado, vende siempre antes del cierre. Encendido, la operación puede seguir abierta: con la bolsa cerrada ningún stop funciona y puede abrir muy por debajo.", "rules.protect.overnight", r.protect.overnight)}
      ${r.protect.overnight ? numRow("Días que puede mantenerla", "Sesiones después de la compra. Al llegar al último, vende antes del cierre.", "rules.protect.max_days", r.protect.max_days, "días", 1, 20) : ""}
      ${numRow("Vender antes del cierre", r.protect.overnight ? "El último día que puede mantenerla." : "Nunca se queda nada de un día para otro.", "rules.protect.close_before_min", r.protect.close_before_min, "min", 1, 30)}
    </div>`)}

    ${step("limites", `<h3>Límites y tamaño</h3>
      ${numRow("Máximo de operaciones al día", "0 = sin límite.", "rules.limits.max_trades_day", r.limits.max_trades_day, "", 0, 20)}
      ${togRow("Volver a entrar el mismo día tras un stop", "Si salta el stop de pérdida, puede abrir otra operación más tarde ese día.", "rules.limits.reenter_after_stop", r.limits.reenter_after_stop)}
      ${numRow("Pausa después de cerrar", "Minutos sin abrir nada tras cerrar una operación. 0 = sin pausa.", "rules.limits.cooldown_min", r.limits.cooldown_min, "min", 0, 390)}
      ${numRow("Parte del capital en cada operación", "100 % = todo el capital del bot. Con el ajuste por volatilidad, es el máximo.", "rules.limits.size_pct", r.limits.size_pct, "%", 5, 100, 5, true)}
      <div class="cfrow"><div class="cflab"><b>Tamaño de la posición</b><div class="muted small">Ajustado a la volatilidad: los días en que el mercado está muy movido usa menos dinero y los tranquilos más, para que el riesgo sea parecido cada día.</div></div>
        <div class="cfctl"><div class="seg">${[["fixed", "fijo"], ["vol", "según la volatilidad"]].map(([k, l]) => `<button class="${r.limits.size_mode === k ? "on" : ""}" data-cb-val="rules.limits.size_mode" data-v="${k}">${l}</button>`).join("")}</div></div></div>
      ${r.limits.size_mode === "vol" ? numRow("Volatilidad objetivo (anual)", "Cuánto quieres que se mueva la posición al año. 20–30 % es moderado.", "rules.limits.vol_target", r.limits.vol_target, "%", 2, 100, 1, true)
        + numRow("Días para medir la volatilidad", "", "rules.limits.vol_days", r.limits.vol_days, "días", 5, 60) : ""}
`)}

    ${step("probar", src === "webhook" ? `<h3>Probar y activar</h3><div class="muted small">Este bot recibe sus decisiones de TradingView: la estrategia se prueba allí. Aquí puedes enviarle una señal de prueba desde el paso «El bot» y activarlo arriba.</div>` : `
      <div class="cardhead"><h3>Probar en simulación</h3><div class="spacer"></div>
        <div class="seg" role="group" aria-label="Periodo">${[["3m", "3 meses"], ["6m", "6 meses"], ["1y", "1 año"], ["3y", "3 años"], ["10y", "10 años"]].map(([k, l]) => `<button class="${S.cbPeriod === k ? "on" : ""}" data-cb-period="${k}">${l}</button>`).join("")}</div>
        ${costsSeg(S.cbCosts, "data-cb-costs")}
        <button class="btn primary" data-cb-sim ${S.cbSim && S.cbSim.loading ? "disabled" : ""}>Simular</button></div>
      <details class="small labd"><summary class="muted">Qué hace la simulación</summary><div class="muted">Repite el pasado minuto a minuto con precios reales y exactamente estas reglas (aunque no estén guardadas), la compara con comprar y mantener el mercado y hace la <b>comprobación</b>: si las reglas ganan en los años antiguos y en los 2 últimos, y en cuántos semestres. La primera vez con un mercado nuevo descarga años de datos (puede tardar unos minutos).</div></details>
      <div id="cbSimOut">${cbSimHtml()}</div>
    ${draft.markets.length ? `<div class="simbox" id="cbMkBox">${cbMkHtml()}</div>` : ""}
    <div class="simbox" id="cbSensBox">${sensBoxHtml(S.cbSens, "data-cb-sens")}</div>
    <div class="simbox" id="wfBox">${wfBoxHtml(S.wf, S.wfParams)}</div>`)}

    <div class="stepnav">${prev ? `<button class="btn" data-step="${prev[0]}">← ${prev[1]}</button>` : "<span></span>"}${next ? `<button class="btn" data-step="${next[0]}">${next[1]} →</button>` : "<span></span>"}</div>
    <details class="card cbsum" ${(S.cbSum == null ? innerWidth > 900 : S.cbSum) ? "open" : ""}><summary><h3>Resumen de lo que hará</h3></summary><ul class="rulelist">${rulesText(r)}</ul></details>
    <div class="cfgfoot cbfoot"><span>${dirty ? `<b class="warnc">Cambios sin guardar</b>` : `<span class="muted">Todo guardado</span>`}</span><div class="spacer"></div>
      <button class="btn ghost" data-cb-undo ${S.cb.hist.length ? "" : "disabled"} title="Deshacer el último cambio (Ctrl+Z)">↶ Deshacer</button>
      <button class="btn" data-cb-discard ${dirty ? "" : "disabled"}>Descartar cambios</button>
      <button class="btn primary" data-cb-save ${dirty ? "" : "disabled"}>Guardar</button></div>
      </div>
    </div>`);
  const menu = $("#cbMenu"), on = menu.querySelector(".on");
  if (menuX != null) menu.scrollLeft = menuX;
  if (on && innerWidth <= 900 && (on.offsetLeft < menu.scrollLeft || on.offsetLeft + on.offsetWidth > menu.scrollLeft + menu.clientWidth)) menu.scrollLeft = on.offsetLeft - 20;
  if (S.cbStep === "probar") cbDrawSim();
  if (src === "webhook") renderHook(data);
  cbCheck();
}
// pinta solo los resultados (no toca lo que se esté escribiendo en otro paso)
function cbPaintSim() {
  if (!S.cb || !$("#cbSimOut")) return;
  $("#cbSimOut").innerHTML = cbSimHtml();
  $("#cbSensBox").innerHTML = sensBoxHtml(S.cbSens, "data-cb-sens");
  const b = document.querySelector(".cbstep .cardhead [data-cb-sim]");
  if (b) b.disabled = !!(S.cbSim && S.cbSim.loading);
  $("#cbChip").innerHTML = verdictChip(S.cb.data);
  cbPaintIssues();
  if (S.cbStep === "probar") cbDrawSim();
}
function cbDrawSim() {
  if (S.cbSim && S.cbSim.result) drawCbChart();
  if (S.replay && S.replay.bars && S.cbSim && S.cbSim.result) drawReplay(S.replay);
}
function cbGo(k) {
  S.cbStep = k;
  renderCbEditor();
  const y = $("#crEditor").getBoundingClientRect().top + scrollY - 70;
  if (scrollY > y) window.scrollTo(0, y);
}
function cbUndo() {
  if (!S.cb || !S.cb.hist.length) return;
  const x = S.cb.hist.pop();
  S.cb.draft = JSON.parse(x);
  S.cb.last = x;
  renderCbEditor();
}
$("#crEditor").addEventListener("toggle", (e) => { if (e.target.matches(".cbsum")) S.cbSum = e.target.open; }, true);
document.addEventListener("keydown", (e) => {
  if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.key.toLowerCase() !== "z" || S.view !== "crear" || !S.cb || (e.target.closest && e.target.closest("input, textarea"))) return;
  e.preventDefault();
  cbUndo();
});
const cbSimKey = () => JSON.stringify([S.cb.draft.rules, S.cb.draft.capital, S.cb.draft.compound, S.cbPeriod, S.cbCosts]);
function cbSimHtml() {
  const s = S.cbSim;
  if (!s) return "";
  if (s.loading) return simLoading(s);
  if (s.error) return `<div class="neg" style="padding:14px 0">${esc(s.error)}</div>`;
  const a = s.result, v = s.validation;
  const dY = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });
  const reasons = Object.entries(a.reasons || {}).sort((x, y) => y[1].n - x[1].n).map(([k, x]) => `${reasonShort[k] || (k === "Rule exit" ? "Regla de cierre" : k)}: ${x.n} (${money(x.pnl)})`).join(" · ");
  const row = (l, f, _b, tip) => `<tr><td${tip ? ` title="${esc(tip)}"` : ""}>${l}</td><td class="r mono">${f(a)}</td></tr>`;
  return `<div class="simacts">${saveSimBtn}</div>${s.key && s.key !== cbSimKey() ? staleHtml("data-cb-sim") : ""}${simCards(a, s.capital)}${simPlain(a, s.capital, v)}
    <div id="cbSimChart" class="smallchart" role="img" aria-label="Gráfico del capital durante la simulación"></div>
    ${a.benchmark ? `<div class="legend small"><span><i style="background:${S.cb.draft.color}"></i>este bot</span><span><i style="background:var(--bench)"></i>comprar y mantener ${esc(a.benchmark.sym)}</span></div>` : ""}
    <details class="labd simdet"><summary><b>Todas las cifras</b></summary><div class="tablewrap"><table class="tbl simtbl"><tr><th>${dY(a.from)} → ${dY(a.to)} · ${a.etfs} · capital ${usd(s.capital)} ${s.compound ? "reinvirtiendo" : "fijo"}</th><th class="r"></th></tr>
      <tr><td>Resultado</td><td class="r mono ${cls(a.pnl)}">${money(a.pnl)} (${pct(a.pct)})</td></tr>
      <tr><td>Capital final</td><td class="r mono">${usd(a.final)}</td></tr>
      <tr><td>Operaciones</td><td class="r mono">${a.n}</td></tr>
      <tr><td>Ganadoras</td><td class="r mono">${a.win_rate != null ? Math.round(a.win_rate * 100) + " %" : "—"}</td></tr>
      <tr><td>Factor de beneficio</td><td class="r mono">${a.pf != null ? a.pf.toFixed(2) : "—"}</td></tr>
      <tr><td>Peor caída desde un máximo</td><td class="r mono">${pct(a.max_dd_pct)}</td></tr>
      <tr><td>Meses en positivo</td><td class="r mono">${a.months_pos} de ${a.months}</td></tr>
      ${metricRows(row, () => "")}</table></div>
    ${benchHtml(a, s.capital)}
    <div class="muted small">Cómo cerró sus operaciones: ${reasons || "—"}.</div></details>
    <details class="labd simdet"><summary><b>La comprobación, tramo a tramo</b></summary>${validationHtml(v)}</details>
    ${extrasHtml(a)}
    ${tradesTailHtml(a)}
    <div class="muted small simwarn">Que unas reglas hayan ganado en el pasado no garantiza que lo hagan en el futuro. Cuantas más pruebas hagas, más fácil es encontrar unas que solo tuvieron suerte: por eso la comprobación mira por separado los 2 últimos años y cada semestre, y la prueba de sensibilidad retoca los números. ${costsNote(s.costs)}</div>${measuredHtml(s.measured)}`;
}
// las mismas reglas simuladas en cada mercado del bot
function cbMkHtml() {
  const m = S.cbMk, d = S.cb.draft, unds = [d.rules.und, ...d.markets];
  const key = JSON.stringify([d.rules, d.markets, S.cbPeriod, S.cbCosts, d.capital]);
  const rows = m ? unds.map((u) => { const x = m.rows[u]; return `<tr><td data-noi18n>${esc(u)}</td>${!x ? `<td colspan="5" class="muted">${m.busy === u ? "Simulando…" : "—"}</td>` : x.error ? `<td colspan="5" class="neg">${esc(x.error)}</td>`
    : `<td class="r mono ${cls(x.pnl)}">${money(x.pnl)} (${pct(x.pct)})</td><td class="r mono">${x.n}</td><td class="r mono">${x.pf != null ? x.pf.toFixed(2) : "—"}</td><td class="r mono">${pct(x.dd)}</td><td>${verdictChip({ validation: { verdict: x.verdict, why: x.why }, validation_fresh: true })}</td>`}</tr>`; }).join("") : "";
  return `<div class="cardhead"><h3>En todos sus mercados</h3><div class="spacer"></div><button class="btn" data-cb-mksim ${m && m.busy ? "disabled" : ""}>Simular en los ${unds.length}</button></div>
    <div class="muted small">Las mismas reglas, periodo y costes en cada mercado. Si solo funciona en uno, desconfía: suele ser suerte.</div>
    ${m && m.key !== key && !m.busy ? `<div class="stale"><span>Has cambiado algo desde esta prueba.</span></div>` : ""}
    ${m ? `<div class="tablewrap"><table class="tbl"><tr><th>Mercado</th><th class="r">Resultado</th><th class="r">Operaciones</th><th class="r">Factor de beneficio</th><th class="r">Peor caída</th><th></th></tr>${rows}</table></div>` : ""}`;
}
async function cbSimMarkets() {
  const d = clone(S.cb.draft), id = S.cb.id, unds = [d.rules.und, ...d.markets];
  const m = S.cbMk = { key: JSON.stringify([d.rules, d.markets, S.cbPeriod, S.cbCosts, d.capital]), rows: {}, busy: null };
  const paint = () => { if (S.cb && S.cb.id === id && S.cbMk === m && $("#cbMkBox")) $("#cbMkBox").innerHTML = cbMkHtml(); };
  for (const u of unds) {
    if (!S.cb || S.cb.id !== id || S.cbMk !== m) return;
    m.busy = u;
    paint();
    const ps = S.cat.underlyings[u].pairs.map((p) => p.value), lev = ps.reduce((a, b) => (Math.abs(b - d.rules.leverage) < Math.abs(a - d.rules.leverage) || (Math.abs(b - d.rules.leverage) === Math.abs(a - d.rules.leverage) && b < a) ? b : a));
    try {
      const r = await post(`/api/v2/custom/${id}/simulate`, { rules: { ...d.rules, und: u, leverage: lev }, period: S.cbPeriod, capital: d.capital, compound: d.compound, costs: S.cbCosts });
      m.rows[u] = { pnl: r.result.pnl, pct: r.result.pct, n: r.result.n, pf: r.result.pf, dd: r.result.max_dd_pct, verdict: r.validation.verdict, why: r.validation.why };
    } catch (e) { m.rows[u] = { error: e.message }; }
  }
  m.busy = null;
  paint();
}
function drawCbChart() {
  const el = $("#cbSimChart");
  if (!el) return;
  const ch = C.createChart(el, { ...chartOpts(220), timeScale: { borderVisible: false }, width: el.clientWidth });
  const bs = ch.addLineSeries({ color: S.cb.draft.color, lineWidth: 2, priceLineVisible: false });
  chartTip(el, ch, () => [{ s: bs, name: S.cb ? S.cb.draft.name : "", color: S.cb ? S.cb.draft.color : cv("--accent"), f: (v) => usd(v) }]);
  bs.setData(S.cbSim.result.equity.map((e) => ({ time: e.day, value: e.capital })));
  addBenchLine(ch, S.cbSim.result);
  ch.timeScale().fitContent();
}

// ------------------------------------------------------------------ edición: rutas tipo "rules.long.conds.0.left.n"
function getAt(obj, path) { return path.split(".").reduce((o, k) => (o == null ? o : o[k]), obj); }
function setAt(obj, path, v) { const ks = path.split("."); const last = ks.pop(); ks.reduce((o, k) => o[k], obj)[last] = v; }
function newOperand(kind) {
  const o = { kind };
  for (const p of S.cat.operands[kind].params || []) o[p.name] = p.default;
  if (kind === "number") o.value = 0;
  if (kind === "expr") return { kind: "expr", a: { kind: "open" }, op: "+", m: 2, b: { kind: "atr_px", n: 14 } };
  return o;
}
function fixRight(c) {  // el valor de la derecha cambia de sentido según lo de la izquierda
  if (c.right.kind !== "number") return;
  if (c.left.kind === "time" && (c.right.value < 570 || c.right.value > 960)) c.right.value = 600;
  if (c.left.kind === "weekday" && !(c.right.value >= 1 && c.right.value <= 5)) c.right.value = 1;
}

// al escribir ya se puede pulsar Guardar (si no, el primer clic caería en un botón todavía apagado)
$("#crEditor").addEventListener("input", (e) => {
  if (!e.target.matches("[data-cb-set],[data-cb-time],[data-cb-hhmm],[data-cb-dates]") || e.target.value === e.target.defaultValue) return;
  for (const b of $("#crEditor").querySelectorAll("[data-cb-save],[data-cb-discard]")) b.disabled = false;
});
$("#crEditor").addEventListener("change", (e) => {
  if (!S.cb) return;
  const t = e.target, d = S.cb.draft;
  if (t.dataset.cbKind) {
    setAt(d, t.dataset.cbKind, newOperand(t.value));
    if (/\.(left|right)$/.test(t.dataset.cbKind)) fixRight(getAt(d, t.dataset.cbKind.replace(/\.(left|right)$/, "")));
  } else if (t.dataset.cbSet) {
    let v = t.value;
    if (t.dataset.num) { v = typedNumber(t); if (v === null) return later(cbRender); }
    if (t.dataset.pct) v = Math.round(v * 100) / 10000;
    setAt(d, t.dataset.cbSet, v);
    if (t.dataset.cbSet === "rules.und") d.rules.leverage = S.cat.underlyings[v].pairs[0].value;
    if (t.dataset.cbSet === "rules.und" && !S.cat.underlyings[v].pairs[0].short) { d.rules.short.enabled = false; d.rules.exit_short.enabled = false; }
    if (/\.left$/.test(t.dataset.cbSet)) fixRight(getAt(d, t.dataset.cbSet.replace(/\.left$/, "")));
  } else if (t.dataset.cbTime) {
    const [h, m] = t.value.split(":").map(Number);
    if (!isNaN(h)) setAt(d, t.dataset.cbTime, h * 60 + m);
  } else if (t.dataset.cbHhmm) {
    if (/^\d\d:\d\d$/.test(t.value)) setAt(d, t.dataset.cbHhmm, t.value);
  } else if (t.dataset.cbPlugin !== undefined) {
    const p = (S.cat.plugins || []).find((x) => x.name === t.value);
    d.rules.plugin = { name: t.value, params: { ...((p && p.params) || {}) } };
  } else if (t.dataset.cbDates !== undefined) {
    const ok = [], bad = [];
    for (const x of t.value.split(/[\s,;]+/).filter(Boolean)) (/^\d{4}-\d{2}-\d{2}$/.test(x) && !isNaN(Date.parse(x)) ? ok : bad).push(x);
    d.rules.filters = d.rules.filters || { skip_fomc: false, skip_dates: [], skip_earnings: false, skip_cpi: false, skip_nfp: false };
    d.rules.filters.skip_dates = [...new Set(ok)].sort();
    if (bad.length) toast(`No entiendo estas fechas (usa AAAA-MM-DD): ${bad.join(", ")}`);
  } else return;
  later(cbRender);
});
const cbRender = () => { if (S.cb) renderCbEditor(); };
$("#crEditor").addEventListener("click", async (e) => {
  const el = e.target.closest("[data-cb-toggle],[data-cb-val],[data-cb-hour],[data-cb-addcond],[data-cb-delcond],[data-cb-addgroup],[data-cb-addsub],[data-cb-delsub],[data-cb-save],[data-cb-discard],[data-cb-period],[data-cb-sim],[data-cb-back],[data-cb-costs],[data-cb-sens],[data-step],[data-cb-undo],[data-cb-market],[data-cb-mksim]");
  if (!el || !S.cb) return;
  e.preventDefault();
  const ds = el.dataset, d = S.cb.draft;
  if (ds.step) return cbGo(ds.step);
  if (ds.cbUndo !== undefined) return cbUndo();
  if (ds.cbMksim !== undefined) return cbSimMarkets();
  if (ds.cbMarket) {
    const on = d.markets.includes(ds.cbMarket);
    if (!on && d.markets.length >= 7) return toast("Como mucho 8 mercados por bot.");
    d.markets = on ? d.markets.filter((x) => x !== ds.cbMarket) : [...d.markets, ds.cbMarket];
    return renderCbEditor();
  }
  if (ds.cbToggle) setAt(d, ds.cbToggle, !getAt(d, ds.cbToggle));
  else if (ds.cbAddgroup) {
    const g = d.rules[ds.cbAddgroup];
    if (g.conds.length >= 12) return toast("Máximo 12 condiciones por regla.");
    g.conds.push({ group: { logic: "any", conds: [{ left: { kind: "price" }, op: ">", right: newOperand("vwap") }, { left: { kind: "price" }, op: ">", right: newOperand("open") }] } });
    g.enabled = true;
  } else if (ds.cbAddsub) {
    const [g, i] = ds.cbAddsub.split(".");
    const sub = d.rules[g].conds[+i].group.conds;
    if (sub.length >= 8) return toast("Máximo 8 condiciones por grupo.");
    sub.push({ left: { kind: "price" }, op: ">", right: newOperand("vwap") });
  } else if (ds.cbDelsub) {
    const [g, i, j] = ds.cbDelsub.split(".");
    const grp = d.rules[g].conds[+i].group;
    grp.conds.splice(+j, 1);
    if (!grp.conds.length) d.rules[g].conds.splice(+i, 1);
  }
  else if (ds.cbVal) {
    setAt(d, ds.cbVal, ds.num ? +ds.v : ds.v);
    if (ds.cbVal === "rules.timeframe" && d.rules.eval.every_min % d.rules.timeframe) d.rules.eval.every_min = d.rules.timeframe;
    if (ds.cbVal === "rules.source" && ds.v === "python" && !(d.rules.plugin && d.rules.plugin.name)) {
      const p = (S.cat.plugins || []).find((x) => !x.error) || (S.cat.plugins || [])[0];
      if (p) d.rules.plugin = { name: p.name, params: { ...(p.params || {}) } };
    }
    if (ds.cbVal === "rules.leverage") {
      const p = S.cat.underlyings[d.rules.und].pairs.find((x) => x.value === +ds.v);
      if (p && !p.short) { d.rules.short.enabled = false; d.rules.exit_short.enabled = false; }
    }
  }
  else if (ds.cbHour) {
    const set = new Set(d.rules.eval.times);
    set.has(ds.cbHour) ? set.delete(ds.cbHour) : set.add(ds.cbHour);
    if (!set.size) return toast("Tiene que haber al menos una hora.");
    d.rules.eval.times = S.cat.check_times.filter((t) => set.has(t));
  } else if (ds.cbAddcond) {
    const g = d.rules[ds.cbAddcond];
    if (g.conds.length >= 12) return toast("Máximo 12 condiciones por regla.");
    g.conds.push({ left: { kind: "price" }, op: ">", right: newOperand("vwap") });
    g.enabled = true;
  } else if (ds.cbDelcond) {
    const [g, i] = ds.cbDelcond.split(".");
    d.rules[g].conds.splice(+i, 1);
  } else if (ds.cbDiscard !== undefined) { if (!confirm("¿Descartar todos los cambios sin guardar?")) return; S.cb.draft = { ...clone(cbSaved(S.cb.data)) }; return renderCbEditor(); }
  else if (ds.cbSave !== undefined) {
    if ((d.rules.source || "rules") !== "webhook" && d.rules.entry_start >= d.rules.entry_end) {
      cbGo("cuando");
      return toast("No se ha guardado: la hora de inicio del horario tiene que ser anterior a la de fin.", 8000, true);
    }
    try {
      const b = await post(`/api/v2/custom/${S.cb.id}`, { name: d.name, color: d.color, rules: d.rules, capital: d.capital, compound: d.compound, signals_only: d.signals_only, markets: d.markets.filter((x) => x !== d.rules.und) });
      const adj = cbAdjusted(d.rules, b.rules).map((x) => {
        const f = cbFieldLabel(x.path), n = (v) => (typeof v === "string" ? v : f.pct ? `${+(v * 100).toFixed(2)} %` : `${v}`);
        return `${f.label}: ${n(x.from)} → ${n(x.to)}`;
      });
      openCb(b);
      const live = b.active ? " El bot aplica las reglas nuevas desde la próxima comprobación." : "";
      if (adj.length) toast(`Guardado, pero he ajustado valores que no estaban permitidos. ${adj.slice(0, 4).join(" · ")}.${live}`, 12000, true);
      else toast("Guardado." + live);
    } catch (err) { toast("No se pudo guardar: " + err.message, 8000, true); }
    return;
  } else if (ds.cbPeriod) S.cbPeriod = ds.cbPeriod;
  else if (ds.cbCosts) S.cbCosts = ds.cbCosts;
  else if (ds.cbSens !== undefined) {
    if (S.cbSens && S.cbSens.loading) return;
    const id = S.cb.id;
    S.cbSens = { loading: true, at: Date.now() };
    cbPaintSim();
    let out;
    try { out = await post(`/api/v2/custom/${id}/sensitivity`, { rules: d.rules, period: "3y", costs: S.cbCosts }); }
    catch (err) { out = { error: "No se pudo probar: " + err.message }; }
    if (!S.cb || S.cb.id !== id) return;
    S.cbSens = out;
    return cbPaintSim();
  } else if (ds.cbSim !== undefined) {
    if (S.cbSim && S.cbSim.loading) return;
    const id = S.cb.id, key = cbSimKey();
    S.cbSim = { loading: true, at: Date.now() };
    S.replay = null;
    cbPaintSim();
    let out;
    try { out = await post(`/api/v2/custom/${id}/simulate`, { rules: d.rules, period: S.cbPeriod, capital: d.capital, compound: d.compound, costs: S.cbCosts }); }
    catch (err) { out = { error: "No se pudo simular: " + err.message }; }
    if (!S.cb || S.cb.id !== id) return;  // ya se está viendo otro bot
    S.cbSim = { ...out, key };
    if (out.saved_rules) { try { S.cb.data = { ...S.cb.data, ...(({ validation, validation_fresh }) => ({ validation, validation_fresh }))(await api(`/api/v2/custom/${id}`)) }; } catch (e) { /* el resultado se enseña igual */ } }
    return cbPaintSim();
  } else if (ds.cbBack !== undefined) { if (cbDirty() && !confirm(LOSE)) return; S.cb = null; goHash("#crear"); return renderCrear(); }
  renderCbEditor();
});
// acciones de la lista y de la cabecera del editor
document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-cb-edit],[data-cb-act],[data-cb-dup],[data-cb-del]");
  if (!el) return;
  e.preventDefault();
  const ds = el.dataset;
  try {
    if (ds.cbEdit) return openCb(await api(`/api/v2/custom/${ds.cbEdit}`));
    if (ds.cbAct) {
      const on = ds.on === "true";
      if (on) {
        if (S.cb && S.cb.id === ds.cbAct && JSON.stringify(S.cb.draft.rules) !== JSON.stringify(S.cb.data.rules)) return toast("Guarda los cambios antes de activarlo.");
        const b = await api(`/api/v2/custom/${ds.cbAct}`);
        const v = b.validation;
        let warn = "";
        if (!v || !b.validation_fresh) warn = "Todavía no has simulado estas reglas.";
        else if (v.verdict !== "pasa") warn = `La comprobación dice: ${v.verdict.toUpperCase()}. ${v.why}`;
        if (!confirm(`¿Activar "${b.name}" en la cuenta paper con ${usd(b.capital_now)}?${warn ? "\n\n⚠ " + warn : ""}\n\nEmpezará a operar en la próxima comprobación con el mercado abierto.`)) return;
      } else if (!confirm("¿Apagar este bot? Si tiene una operación abierta, la seguirá gestionando hasta cerrarla, pero no abrirá ninguna nueva.")) return;
      const b = await post(`/api/v2/custom/${ds.cbAct}/activate`, { active: on });
      toast(on ? "Activado: aparecerá en el Resumen. El programa lo arranca en menos de un minuto." : "Apagado.");
      if (S.cb && S.cb.id === b.id) { S.cb.data = b; renderCbEditor(); } else renderCrear();
      refresh();
    } else if (ds.cbDup) {
      if (cbDirty() && !confirm(LOSE)) return;
      openCb(await post(`/api/v2/custom/${ds.cbDup}/duplicate`, {}));
      toast("Copia creada (apagada).");
    } else if (ds.cbDel) {
      if (!confirm("¿Eliminar este bot? Se apaga y desaparece de la lista; su historial se conserva en el disco.")) return;
      await post(`/api/v2/custom/${ds.cbDel}/delete`, {});
      S.cb = null;
      toast("Bot eliminado.");
      renderCrear();
    }
  } catch (err) { toast("No se pudo: " + err.message); }
});

// ------------------------------------------------------------------ señales de TradingView
async function renderHook(data) {
  const box = $("#cbHook");
  box.hidden = false;
  let info = null;
  try { info = await api("/api/v2/hook-info"); } catch (e) { /* abajo */ }
  const msg = JSON.stringify({ bot: data.id, position: "{{strategy.market_position}}" });
  box.innerHTML = `<h3>Conectar con TradingView</h3>
    <div class="muted small">El bot abre y cierra cuando lo diga tu estrategia de TradingView, con su dinero, sus protecciones (stop, objetivo, venta antes del cierre) y sus avisos. Las señales que lleguen con el mercado cerrado se ignoran.</div>
    <div class="alert">💳 TradingView solo envía estas señales con un plan de pago (desde Essential, a noviembre de 2026; compruébalo en su web) y con la verificación en dos pasos activada. El resto de Paper Desk no necesita cuenta de TradingView.</div>
    <ol class="steps small">
      <li>TradingView necesita una dirección pública que llegue a este ordenador. La forma más sencilla es <b>Cloudflare Tunnel</b> (gratis): instala <span class="mono">cloudflared</span> y ejecuta <span class="mono">cloudflared tunnel --url http://127.0.0.1:${location.port || 8050}</span>. Te dará una dirección como <span class="mono">https://algo.trycloudflare.com</span>. Por ese túnel solo se acepta esta ruta de señales: el resto del panel sigue siendo solo de tu ordenador.</li>
      <li>En TradingView, crea una <b>alerta</b> de tu estrategia → Notificaciones → <b>Webhook URL</b>:<br><span class="mono hookurl">https://TU-TUNEL${info ? esc(info.path) : "/api/v2/hook/…"}</span></li>
      <li>En el <b>mensaje</b> de la alerta pega exactamente:<br><span class="mono hookurl">${esc(msg)}</span><br>(<span class="mono">long</span> = comprar, <span class="mono">short</span> = apostar a la baja, <span class="mono">flat</span> = cerrar.)</li>
      <li>Guarda y <b>activa</b> el bot (arriba). Puedes dejarlo en «solo avisar» mientras compruebas que las señales llegan bien.</li>
    </ol>
    <div class="btnrow"><button class="btn" data-hook-test>Enviar señal de prueba</button><button class="btn ghost small" data-hook-rotate title="La dirección anterior deja de funcionar">Cambiar la clave secreta</button></div>
    <div class="muted small">La clave secreta de la dirección es lo único que protege las señales: no la compartas.</div>`;
}
$("#crEditor").addEventListener("click", async (e) => {
  const t = e.target.closest("[data-hook-test],[data-hook-rotate]");
  if (!t || !S.cb) return;
  e.preventDefault();
  try {
    if (t.dataset.hookTest !== undefined) {
      if (JSON.stringify(S.cb.draft.rules) !== JSON.stringify(S.cb.data.rules)) return toast("Guarda los cambios antes de probar.");
      const r = await post(`/api/v2/custom/${S.cb.id}/hook-test`, { position: "long" });
      toast(r.ok ? "Señal de prueba aceptada (no opera). Para probar desde TradingView, usa una alerta con «test»: true." : "No se aceptó.");
    } else {
      if (!confirm("¿Cambiar la clave secreta? Tendrás que poner la dirección nueva en tus alertas de TradingView.")) return;
      await post("/api/v2/hook-info/rotate", {});
      renderHook(S.cb.data);
    }
  } catch (err) { toast("No se pudo: " + err.message); }
});

// ------------------------------------------------------------------ galería de la comunidad (comunidad/bots/)
async function renderGallery() {
  const box = $("#cbGallery");
  if (!box) return;
  let list = [];
  try { list = await api("/api/v2/gallery"); } catch (e) { /* sin galería */ }
  if (!list.length) { box.hidden = true; return; }
  box.innerHTML = `<div class="cardhead"><h2>Bots de la comunidad</h2><span class="muted small">Ejemplos compartidos en el repositorio (carpeta <span class="mono">comunidad/bots</span>). Se importan apagados: simúlalos antes.</span><div class="spacer"></div><button class="btn small" data-galall>Comprobar todos</button></div>
    <div class="botgrid">${list.map((g) => `<article class="bot" style="--c:${esc(g.color || "#38bdf8")}">
      <div class="bothead"><span class="sw"></span><h3 data-noi18n>${esc(g.name)}</h3><span class="tag">${esc((S.cat.underlyings[g.und] || {}).label || g.und)}</span></div>
      <div class="small">${esc(g.notes)}</div>
      <div class="muted small" style="margin-top:6px">${esc(g.describe)}</div>
      <div data-galres="${esc(g.file)}"></div>
      <div class="botfoot"><span class="muted small">${esc(g.author)}</span><div class="spacer"></div><button class="btn small" data-gallery="${esc(g.file)}">Importar</button></div>
    </article>`).join("")}</div>`;
  paintGalChecks();  // more.js
}
document.addEventListener("click", async (e) => {
  const t = e.target.closest("[data-gallery]");
  if (!t) return;
  e.preventDefault();
  try {
    const b = await post("/api/v2/gallery/import", { file: t.dataset.gallery });
    toast(`Importado: ${b.name} (apagado).`);
    openCb(b);
  } catch (err) { toast("No se pudo importar: " + err.message); }
});
