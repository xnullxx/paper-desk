// Paper Desk — panel: bots fijos (strategies.py) y bots creados en el panel
const $ = (s) => document.querySelector(s);
const S = {
  view: "resumen", mode: null, ov: null, det: null, day: null, hist: null,
  notify: localStorage.getItem("mb_notify") === "1", seen: null, seenAlerts: null,
  charts: {},
};
const fixedBots = () => (S.ov ? S.ov.bots.filter((b) => b.kind !== "custom") : []);
const isBotMode = (m) => fixedBots().some((b) => b.mode === m) || /^cb_[0-9a-f]+$/.test(m || "");
const allModes = () => (S.ov ? S.ov.bots.map((b) => b.mode) : []);
const INDEX = { QQQ: "Nasdaq-100", SPY: "S&P 500", SOXX: "semiconductores", IWM: "small caps", DIA: "Dow Jones" };

// ------------------------------------------------------------------ formato
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const usd = (x, d = 2) => (x == null || isNaN(x) ? "—" : "$" + Number(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
const money = (x) => (x == null || isNaN(x) ? "—" : (x >= 0 ? "+" : "−") + usd(Math.abs(x)));
const pct = (x, d = 1) => (x == null || isNaN(x) ? "—" : (x >= 0 ? "+" : "−") + Math.abs(x * 100).toFixed(d) + " %");
const cls = (x) => (x > 0 ? "pos" : x < 0 ? "neg" : "");
const fq = (q) => (Number.isInteger(+q) ? String(+q) : (+q).toFixed(4).replace(/0+$/, ""));
const hm = (iso) => { const m = String(iso || "").match(/T(\d\d):(\d\d)/); return m ? `${+m[1]}:${m[2]}` : "—"; };
const toMin = (hhmm) => { const [h, m] = hhmm.split(":").map(Number); return h * 60 + m; };
const nowMin = () => toMin(hm(S.ov && S.ov.now));
const dayLabel = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("es-ES", { weekday: "short", day: "numeric", month: "short" });
const monthLabel = (ym) => new Date(ym + "-15T12:00:00").toLocaleDateString("es-ES", { month: "long", year: "numeric" });
const dur = (ms) => {
  if (ms == null || isNaN(ms)) return "—";
  const m = Math.max(0, Math.round(ms / 60000)), h = Math.floor(m / 60), d = Math.floor(h / 24);
  return d ? `${d} d ${h % 24} h` : h ? `${h} h ${m % 60} min` : `${m} min`;
};
const held = (s) => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h} h ${m} min` : `${m} min`; };
const REASON = { "End of day": "al cierre del día", "Emergency stop": "por el stop de pérdida", "Stop loss": "por el stop de pérdida",
  "Take profit": "al llegar al objetivo de ganancia", "Trailing stop": "por el stop que sigue al precio", "Time limit": "por el tiempo máximo",
  "Back in zone": "porque el índice volvió a su zona", "VWAP cross": "porque el índice cruzó su VWAP", "Reverse": "para darse la vuelta", "Rule exit": "porque se cumplió su regla de cierre",
  "Manual close": "a mano", "Reconciled (no position at broker)": "(ajuste: no estaba en Alpaca)" };
const reasonShort = { "End of day": "Cierre del día", "Emergency stop": "Stop de pérdida", "Stop loss": "Stop de pérdida", "Take profit": "Objetivo de ganancia",
  "Trailing stop": "Stop que sigue al precio", "Time limit": "Tiempo máximo", "Back in zone": "Volvió a la zona", "VWAP cross": "Cruzó el VWAP",
  "Reverse": "Se dio la vuelta", "Rule exit": "Regla de cierre", "Manual close": "Cierre manual", "Signal": "Señal de TradingView",
  "Breakeven stop": "Stop a precio de compra", "Partial take profit": "Venta parcial" };

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    let d = null;
    try { d = (await r.json()).detail; } catch (e) { /* sin detalle */ }
    if (typeof d === "string") throw new Error(d);
    throw new Error(r.status >= 500 ? "El programa ha fallado al hacer esto. Los detalles están en Ajustes → Programa." : `${path} ${r.status}`);
  }
  return r.json();
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
function toast(text, ms = 3500, bad = false) {
  const t = $("#toast");
  t.textContent = text; t.hidden = false;
  t.classList.toggle("bad", bad);
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), ms);
}

// ------------------------------------------------------------------ lenguaje: qué está haciendo cada bot
function tradeText(t) {
  let s = `compró ${fq(t.qty)} ${t.contract} ${t.side === "CALL" ? "▲" : "▼"} a las ${showHm(t.buy_time)} a ${usd(t.buy_price)}`;
  if (t.status === "closed") s += ` y vendió a las ${showHm(t.sell_time)} a ${usd(t.sell_price)} ${REASON[t.exit_reason] || ""}: <b class="${cls(t.pnl)}">${money(t.pnl)}</b> (${pct(t.pnl_pct)})`;
  else s += " (sigue abierta)";
  return s;
}
function nextMark(b, ov) {
  if (!ov.market.is_open || !b.cfg.checks.length) return null;
  const n = nowMin();
  return b.cfg.checks.find((m) => toMin(m) > n) || null;
}
function closeTimeText(b, ov) {
  const c = (ov.market.next_close ? toMin(hm(ov.market.next_close)) : 16 * 60) - b.cfg.close_before_min;
  return showTime(`${Math.floor(c / 60)}:${String(c % 60).padStart(2, "0")}`);
}
function openText(ov) {
  const o = ov.market.next_open;
  if (!o) return "";
  const ms = Date.parse(o) - Date.parse(ov.now);
  const d = new Date(o.slice(0, 10) + "T12:00:00").toLocaleDateString("es-ES", { weekday: "long" });
  return `Abre el ${d} a las ${showTime("9:30")} (en ${dur(ms)})`;
}
function exitText(b, p) {  // "o antes si TQQQ baja a $33,70 o sube a $38,00"
  const lv = p.levels || {}, parts = [];
  if (lv.stop) parts.push(`baja a ${usd(lv.stop)}`);
  if (lv.target) parts.push(`sube a ${usd(lv.target)}`);
  if (lv.trail) parts.push(`cae a ${usd(lv.trail)} (stop que sigue al precio)`);
  return parts.length ? `, o antes si ${p.contract} ${parts.join(" o ")}` : "";
}
function stateText(b, ov) {
  const p = b.position, today = ov.now.slice(0, 10);
  const closed = b.trades_today.filter((t) => t.status === "closed");
  const head = b.settings.paused ? "<b>En pausa</b>: no abrirá operaciones nuevas. " : "";
  if (p) {
    const bet = p.side === "CALL" ? `apuesta a que ${b.und} sube` : `apuesta a que ${b.und} baja`;
    return head + `Tiene <b>${fq(p.qty)} ${p.contract}</b> (${bet}) desde las ${showHm(p.entry_time)}. ` +
      `Va <b class="${cls(p.unreal)}">${pct(p.gain_pct)} (${money(p.unreal)})</b>. Lo venderá a las ${closeTimeText(b, ov)}${exitText(b, p)}.`;
  }
  if (!ov.market.is_open) {
    let s = head;
    if (closed.length) s += "Hoy " + closed.map(tradeText).join("; ") + ". ";
    else if (b.status_day === today && b.decisions.length) s += "Hoy no abrió ninguna operación. ";
    return s + `Mercado cerrado. ${openText(ov)}${b.cfg.checks.length ? `; la primera comprobación es a las ${showTime(b.cfg.checks[0])}` : ""}.`;
  }
  let s = head;
  if (closed.length) s += "Hoy ya " + closed.map(tradeText).join("; ") + ". ";
  if (b.day_note) return s + `Hoy no abrirá operaciones: ${esc(b.day_note)}.`;
  const nm = nextMark(b, ov);
  if (b.kind === "custom") {
    if (!b.cfg.checks.length) return s + `Vigilando: comprueba sus reglas cada ${b.cfg.every_min} min${b.und_price ? `; ${b.und} está en ${b.und_price.toFixed(2)}` : ""}.`;
    return s + (nm ? `Próxima comprobación a las <b>${showTime(nm)}</b>.` : "Ya no quedan comprobaciones hoy.");
  }
  if (!nm) return s + `Ya no quedan comprobaciones hoy (la última es a las ${showTime(b.cfg.checks[b.cfg.checks.length - 1])}).`;
  const z = (b.zones || []).find((x) => x.time === nm);
  s += `Esperando a las <b>${showTime(nm)}</b>. `;
  if (b.und_price) s += `${b.und} está en ${b.und_price.toFixed(2)}. `;
  const sides = b.sides || ["CALL", "PUT"];
  if (z) {
    const opts = [];
    if (sides.includes("CALL")) opts.push(`${b.bull} si a esa hora supera ${z.high.toFixed(2)}`);
    if (sides.includes("PUT")) opts.push(`${b.bear} si baja de ${z.low.toFixed(2)}`);
    s += opts.length ? `Comprará ${opts.join(", o ")}.` : "Hoy no puede abrir en ningún sentido (filtros).";
  }
  return s;
}

function ACTION(a) {
  a = a || "";
  if (a === "traded") return { icon: "", text: "compró", cls: "bought" };
  if (a.startsWith("inside zone")) return { icon: "·", text: "dentro", cls: "inside", tip: "El precio estaba dentro de su zona normal: no hace nada." };
  if (a.startsWith("holding")) return { icon: "=", text: "mantiene", cls: "inside", tip: "Tenía una posición y la mantiene." };
  if (a.startsWith("idle")) return { icon: "·", text: "nada", cls: "inside", tip: a.replace("idle: ", "") };
  if (a === "already in a trade") return { icon: "=", text: "ya dentro", cls: "inside", tip: "Salió de la zona, pero ya tenía una posición abierta." };
  if (a.startsWith("closed")) { const r = (a.match(/\((.*)\)/) || [])[1]; return { icon: "✕", text: "cerró", cls: "inside", tip: `Cerró la posición ${REASON[r] || r || ""}.` }; }
  if (a.startsWith("skipped")) return { icon: "⊘", text: "filtrado", cls: "skip", tip: "Salió de la zona pero un filtro lo impidió: " + a.replace("skipped: ", "") };
  if (a === "desk paused") return { icon: "⏸", text: "pausa", cls: "skip", tip: "Salió de la zona, pero el bot estaba en pausa." };
  if (a.startsWith("entries closed")) return { icon: "—", text: "tarde", cls: "skip", tip: "Demasiado cerca del cierre para entrar." };
  if (a.startsWith("no history")) return { icon: "?", text: "sin datos", cls: "skip", tip: "No tenía suficientes días de historia." };
  return { icon: "!", text: "error", cls: "skip", tip: a };
}
function decisionText(d, b) {
  const a = d.action || "";
  if (a === "traded") return b.kind === "custom" ? `se cumplieron las reglas ${d.side === "CALL" ? "de compra" : "de apostar a la baja"} → <b>compró ${d.side === "CALL" ? b.bull : b.bear}</b>`
    : `salió de su zona por ${d.side === "CALL" ? "arriba" : "abajo"} → <b>compró ${d.side === "CALL" ? b.bull : b.bear}</b>`;
  const m = a.match(/inside zone \(([\d.]+)–([\d.]+)\)/);
  if (m) return `dentro de su zona normal (${m[1]} – ${m[2]}): no hace nada`;
  if (a === "already in a trade") return `salió de la zona por ${d.side === "CALL" ? "arriba" : "abajo"}, pero ya tenía una posición`;
  if (a.startsWith("holding")) return "tenía una posición y la mantiene";
  if (a.startsWith("idle")) return esc(a.replace("idle: ", ""));
  if (a.startsWith("closed")) { const r = (a.match(/\((.*)\)/) || [])[1]; return `cerró la posición ${REASON[r] || esc(r || "")}`; }
  if (a.startsWith("skipped")) return `salió de la zona por ${d.side === "CALL" ? "arriba" : "abajo"}, pero no abrió: ${esc(a.replace("skipped: ", ""))}`;
  return esc(ACTION(a).tip || a);
}

function timeline(b, ov) {
  const nm = nextMark(b, ov), today = ov.now.slice(0, 10), n = nowMin();
  return `<div class="timeline">${b.cfg.checks.map((m) => {
    const ds = b.decisions.filter((x) => x.signal === `Noise check ${m}`);
    const d = ds.find((x) => x.action === "traded") || ds[0];
    if (d) {
      const a = ACTION(d.action);
      if (a.cls === "bought") {
        const etf = d.side === "CALL" ? b.bull : b.bear;
        return `<div class="step bought ${d.side === "PUT" ? "put" : ""}" title="Salió de la zona: compró ${etf}"><b>${showTime(m)}</b><i>${d.side === "CALL" ? "▲" : "▼"}</i>${etf}</div>`;
      }
      return `<div class="step ${a.cls}" title="${esc(a.tip || "")}"><b>${showTime(m)}</b><i>${a.icon}</i>${a.text}</div>`;
    }
    const past = ov.market.is_open && b.status_day === today && toMin(m) < n;
    const tip = m === nm ? "Próxima comprobación" : past ? "Sin comprobación (el programa no estaba en marcha)" : "Pendiente";
    return `<div class="step ${m === nm ? "next" : ""} ${past ? "skip" : ""}" title="${tip}"><b>${showTime(m)}</b><i>${m === nm ? "⏳" : past ? "–" : "○"}</i>${m === nm ? "siguiente" : past ? "—" : "pendiente"}</div>`;
  }).join("")}</div>`;
}

function gauge(b, ov) {
  const nm = nextMark(b, ov);
  const z = (nm && (b.zones || []).find((x) => x.time === nm)) || b.zone;
  const price = b.und_price || (b.zone && b.zone.price);
  if (!z || !price) return "";
  const span = z.high - z.low, lo = z.low - span * 0.6, hi = z.high + span * 0.6;
  const at = (v) => Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100));
  const a = at(z.low), c = at(z.high);
  return `<div><div class="gauge" title="Zona de las ${showTime(z.time)}: entre ${z.low.toFixed(2)} y ${z.high.toFixed(2)} lo considera ruido normal">
      <div class="gtrack"><span class="gz" style="width:${a}%"></span><span class="gm" style="width:${c - a}%"></span><span class="gh" style="width:${100 - c}%"></span></div>
      <div class="gmark" style="left:${at(price)}%"><span>${b.und} ${price.toFixed(2)}</span></div>
      <div class="glab" style="left:${a}%">${z.low.toFixed(2)}</div><div class="glab" style="left:${c}%">${z.high.toFixed(2)}</div>
    </div>
    <div class="gcap"><span>${b.cfg.allow_short ? `↓ compra ${b.bear}` : "↓ (desactivado)"}</span><span>zona normal de las ${showTime(z.time)}: no opera</span><span>${b.cfg.allow_long ? `compra ${b.bull} ↑` : "(desactivado) ↑"}</span></div></div>`;
}

function posBox(b, ov) {
  const p = b.position;
  if (!p) return "";
  const lv = p.levels || {}, parts = [`Invertido ${usd(p.cost)}`];
  if (lv.stop) parts.push(`stop en ${usd(lv.stop)}`);
  if (lv.target) parts.push(`objetivo en ${usd(lv.target)}`);
  if (lv.trail) parts.push(`stop que sigue al precio en ${usd(lv.trail)}`);
  parts.push(`se vende sola a las ${closeTimeText(b, ov)}`);
  return `<div class="posbox"><div class="grow"><b>${fq(p.qty)} ${p.contract}</b> · entró a las ${showHm(p.entry_time)} a ${usd(p.entry)} · ahora ${usd(p.bid)}
      <div class="small muted">${parts.join(" · ")}</div></div>
    <b class="mono ${cls(p.unreal)}">${money(p.unreal)} (${pct(p.gain_pct)})</b>
    <button class="btn danger small" data-close="${b.mode}" data-bot="${esc(b.name)}">Vender ya</button></div>`;
}

function botCard(b, ov, detail = false) {
  const today = b.today_realized + b.unrealized, tot = b.realized_total + b.unrealized;  // ganado desde el inicio, reinvierta o no
  const badge = (b.settings.signals_only ? `<span class="badge custom" title="Decide igual pero no envía órdenes: te avisa de cada señal">solo avisa</span>` : "")
    + (b.settings.paused ? `<span class="badge paused">en pausa</span>` : b.position ? `<span class="badge inpos">con posición</span>` : `<span class="badge live">activo</span>`);
  const st = b.stats;
  return `<article class="bot" style="--c:${b.color}">
    <div class="bothead"><span class="sw"></span><h3>${esc(b.name)}</h3><span class="tag">${INDEX[b.und] || b.und} · ${b.bull} / ${b.bear}</span><div class="spacer"></div>
      ${b.cfg_changed ? `<a href="#ajustes/bots" class="badge custom" title="${esc(b.rules)}">estrategia personalizada</a>` : ""}${badge}</div>
    <div class="botkpis">
      <div><b class="mono" data-live="cap:${b.mode}">${usd(b.capital_now)}</b><span>capital ${b.settings.compound ? "(reinvierte)" : "(fijo)"}</span></div>
      <div><b class="mono ${cls(today)}">${money(today)}</b><span>hoy</span></div>
      <div><b class="mono ${cls(tot)}">${money(tot)}</b><span>${b.settings.signals_only ? "virtual, sin dinero" : "desde el inicio"} (${pct(b.capital_start ? tot / b.capital_start : 0)})</span></div>
    </div>
    ${detail || !S.sum ? "" : spark((S.sum.bots.find((x) => x.mode === b.mode) || {}).spark, b.color)}
    <p class="state">${stateText(b, ov)}</p>
    ${b.cfg.checks.length ? timeline(b, ov) : `<div class="muted small">Comprueba sus reglas cada ${b.cfg.every_min} min · abre operaciones de ${showTime(b.cfg.entry_start)} a ${showTime(b.cfg.entry_end)}</div>`}
    ${b.kind === "custom" ? `<div class="muted small rulesmini" title="${esc(b.rules)}">${esc(b.rules)}</div>` : gauge(b, ov)}
    ${posBox(b, ov)}
    <div class="botfoot"><span class="muted">${st.n ? `${st.n} operaciones · ${Math.round(st.win_rate * 100)} % ganadoras` : "Todavía no ha operado"}</span>
      ${detail ? `<span>${b.settings.paused ? `<button class="btn small" data-resume="${b.mode}">Reanudar</button>` : `<button class="btn small" data-pause="${b.mode}">Pausar</button>`}</span>`
        : `<a href="#" data-go="${b.mode}">Ver detalle →</a>`}</div>
  </article>`;
}

// Resumen: una fila por bot (lo que hace, en la línea de debajo); la ficha completa está en su página
function botRows(bots, ov) {
  const row = (b) => {
    const today = b.today_realized + b.unrealized, tot = b.realized_total + b.unrealized, st = b.stats;
    const state = b.settings.paused ? `<span class="badge paused">en pausa</span>` : b.position ? `<span class="badge inpos">con posición</span>` : `<span class="badge live">activo</span>`;
    const sp = S.sum ? spark((S.sum.bots.find((x) => x.mode === b.mode) || {}).spark, "var(--muted)") : "";
    return `<tr class="b"><td><a class="bname" href="#${esc(b.mode)}" data-go="${esc(b.mode)}" data-noi18n>${esc(b.name)}</a> <span class="muted small">${INDEX[b.und] || esc(b.und)}</span></td>
      <td data-l="Estado">${state}${b.settings.signals_only ? ` <span class="badge custom" title="Decide igual pero no envía órdenes: te avisa de cada señal">solo avisa</span>` : ""}</td>
      <td class="sp">${sp}</td>
      <td class="r hm" data-l="Operaciones">${st.n ? `${st.n} <span class="muted">· ${Math.round(st.win_rate * 100)} %</span>` : `<span class="muted">—</span>`}</td>
      <td class="r" data-l="Capital"><span data-live="cap:${b.mode}">${usd(b.capital_now)}</span></td>
      <td class="r ${cls(today)}" data-l="Hoy"><span data-live="today:${b.mode}">${money(today)}</span></td>
      <td class="r ${cls(tot)}" data-l="Total"><span data-live="tot:${b.mode}">${money(tot)}</span> <span class="small">${pct(b.capital_start ? tot / b.capital_start : 0)}</span></td></tr>
      <tr class="s"><td colspan="7">${stateText(b, ov)}${posBox(b, ov)}</td></tr>`;
  };
  return `<thead><tr><th>Bot</th><th>Estado</th><th></th><th class="r">Operaciones</th><th class="r">Capital</th><th class="r">Hoy</th><th class="r">Total</th></tr></thead><tbody>${bots.map(row).join("") || `<tr><td class="empty" colspan="7">Todavía no hay bots en marcha.</td></tr>`}</tbody>`;
}

// ------------------------------------------------------------------ cabecera: mercado y salud del programa
function renderHeader() {
  const ov = S.ov, m = ov.market;
  const age = m.updated ? Date.parse(ov.now) - Date.parse(m.updated) : Infinity;
  const till = (iso) => dur(Date.parse(iso) - Date.parse(ov.now));
  const down = age > 90000;  // parado: no se sabe cómo están Alpaca y Telegram (no se enseña el último verde)
  const ok = (v) => (down || v === "off" ? "" : v === "ok" ? "green" : "red");
  const tip = (v) => (down ? "sin datos (el programa está parado)" : esc(v || "?"));
  const bad = !down && [m.alpaca, m.telegram].some((v) => v && v !== "ok" && v !== "off");
  const pill = down ? ["red", "Programa parado", ""] : m.is_open ? [bad ? "yellow" : "green", "Mercado abierto", m.next_close ? `cierra en ${till(m.next_close)}` : ""]
    : [bad ? "yellow" : "", "Mercado cerrado", m.next_open ? `abre en ${till(m.next_open)}` : ""];
  $("#market").innerHTML = `<span class="dot ${pill[0]}"></span><b class="mlong">${pill[1]}</b><b class="mshort">${pill[1].split(" ")[1].replace(/^./, (c) => c.toUpperCase())}</b>${pill[2] ? `<span class="mwhen">${pill[2]}</span>` : ""}`;
  $("#market").classList.toggle("bad", down);
  const line = (c, name, text) => `<div class="popitem stat"><span class="dot ${c}"></span><span><b>${name}</b><br><span class="muted small">${text}</span></span></div>`;
  $("#popStatus").innerHTML = line(down ? "red" : "green", "Programa", down ? (m.updated ? `parado · última señal hace ${dur(age)}` : "parado") : "en marcha")
    + line(m.is_open && !down ? "green" : "", "Mercado", m.is_open ? `abierto · cierra en ${m.next_close ? till(m.next_close) : "—"}` : `cerrado · ${openText(ov).replace("Abre", "abre")}`)
    + line(ok(m.alpaca), "Alpaca", tip(m.alpaca === "ok" ? "conectado" : m.alpaca)) + line(ok(m.telegram), "Telegram", tip(m.telegram === "ok" ? "conectado" : m.telegram === "off" ? "sin conectar" : m.telegram) + (down || !m.telegram_error ? "" : " · " + esc(m.telegram_error)));
  document.body.classList.toggle("haspos", ov.bots.some((b) => b.position));
  const recent = (ov.alerts || []).filter((a) => Date.parse(ov.now) - Date.parse(a.ts) < 2 * 3600e3 && !(S.hideAl || []).includes(a.ts + a.text));
  const alHtml = recent.slice(0, 2).map((a) => `<div class="alert"><span class="grow">⚠ ${showHm(a.ts)} · ${esc(a.text)}</span><button class="alx" data-hideal="${esc(a.ts + a.text)}" aria-label="Quitar este aviso" title="Quitar (sigue en la campana)">✕</button></div>`).join("");
  if (S.alHtml !== alHtml) { S.alHtml = alHtml; $("#alerts").innerHTML = alHtml; }  // sin repintar: el lector de pantalla no lo repite
  if (typeof renderSetupBar === "function") renderSetupBar();  // conn.js
  if (typeof renderWelcome === "function") renderWelcome();  // welcome.js
}

// ------------------------------------------------------------------ RESUMEN
const PERIOD_NAMES = { today: "Hoy", week: "Esta semana", month: "Este mes", all: "Desde el inicio" };
const RANGES = [["1m", "1 mes", 31], ["3m", "3 meses", 92], ["1y", "1 año", 366], ["all", "Todo", 1e6]];
S.sumRange = localStorage.getItem("pd_range") || "all";
// clave de lo que cambia el Resumen: si no cambia, no se vuelve a pedir hasta el minuto siguiente
const sumKey = () => JSON.stringify(S.ov.bots.map((b) => [b.mode, b.stats.n, b.settings.capital, b.settings.signals_only, !!b.position]));
async function loadSummary() {
  const key = sumKey();
  if (S.sumBusy || (S.sum && S.sumKey === key && Date.now() - S.sumAt < (S.ov.bots.some((b) => b.position) ? 10000 : 60000))) return;
  S.sumBusy = true;
  try { S.sum = await api("/api/v2/summary"); S.sumKey = key; S.sumAt = Date.now(); } catch (e) { /* se queda el anterior */ }
  S.sumBusy = false;
  if (S.view === "resumen" && S.sum) renderSummary();
}
function spark(pts, color) {  // línea pequeña con la evolución de un bot
  if (!pts || pts.length < 3) return "";
  const w = 120, h = 34, lo = Math.min(...pts), hi = Math.max(...pts), k = hi - lo || 1;
  const xy = pts.map((v, i) => `${((i / (pts.length - 1)) * w).toFixed(1)},${(h - 3 - ((v - lo) / k) * (h - 6)).toFixed(1)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Evolución de este bot"><polyline points="${xy}" fill="none" stroke="${esc(color)}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>`;
}
function renderSummary() {
  const s = S.sum, ov = S.ov;
  $("#tCapital").textContent = usd(s.total);
  markChanges($("#v-resumen"));
  $("#tSub").innerHTML = `Empezaste con ${usd(s.start)} · <span class="${cls(s.pnl)}">${money(s.pnl)} (${pct(s.pct)})</span> desde el inicio`;
  $("#tPeriods").innerHTML = s.periods.map((p) => `<div class="per"><span class="plab">${PERIOD_NAMES[p.key]}</span><b class="${cls(p.pnl)}">${money(p.pnl)}</b>
    <span class="small"><span class="${cls(p.pct)}">${pct(p.pct)}</span>${p.bench != null ? ` <span class="muted" title="Lo que ha hecho ${s.bench_sym} en ese tiempo, hasta su último cierre">· ${s.bench_sym} ${pct(p.bench)}</span>` : ""}</span></div>`).join("");
  const box = (v, l, c = "", tip = "") => `<div class="kpi"${tip ? ` title="${tip}"` : ""}><b class="mono ${c}">${v}</b><span>${l}</span></div>`;
  const open = ov.bots.filter((b) => b.position).length;
  $("#tKpis").innerHTML = box(open, open === 1 ? "posición abierta" : "posiciones abiertas") +
    (s.n ? box(Math.round((s.wins / s.n) * 100) + " %", `ganadoras de ${s.n} ${s.n === 1 ? "operación" : "operaciones"}`) +
      box(`${s.green_days} de ${s.days}`, "días en positivo") + box(pct(s.max_dd_pct), "peor caída", s.max_dd_pct < 0 ? "neg" : "", "La mayor bajada del capital total desde un máximo, día a día") +
      box(`${money(s.best_day)} / ${money(s.worst_day)}`, "mejor / peor día") : "") +
    (s.virtual ? box(s.virtual, s.virtual === 1 ? "señal virtual (no suma)" : "señales virtuales (no suman)", "", "Operaciones de los bots en «solo avisar»: no mueven dinero y no cuentan aquí") : "");
  const has = s.curve.length > 1;
  $("#sumBox").hidden = !has;
  $("#sumEmpty").hidden = has;
  if (!has) {
    const n = ov.bots.find((b) => b.cfg.checks.length);
    $("#sumEmpty").innerHTML = `<b>Aquí verás cómo crece (o baja) tu dinero, comparado con ${s.bench_sym}.</b><div class="muted">El gráfico empieza con la primera operación cerrada. ${ov.market.is_open ? "Los bots ya están mirando el mercado." : openText(ov) + (n ? `; la primera comprobación es a las ${showTime(n.cfg.checks[0])}.` : ".")}</div>`;
    return;
  }
  $("#sumRange").innerHTML = RANGES.map(([k, l]) => `<button class="${S.sumRange === k ? "on" : ""}" data-range="${k}">${l}</button>`).join("");
  drawSummary();
}
function drawSummary() {
  const s = S.sum, box = $("#sumChart");
  if (!box.clientWidth) return;
  if (!S.charts.sum) {
    const ch = C.createChart(box, { ...chartOpts(box.clientHeight || 260), width: box.clientWidth, rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.12, bottom: 0.08 } }, handleScroll: false, handleScale: false, timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true } });
    const b = ch.addLineSeries({ color: cv("--bench"), lineWidth: 1, lastValueVisible: true, priceLineVisible: false, crosshairMarkerVisible: false, title: s.bench_sym });
    const a = ch.addLineSeries({ color: cv("--accent"), lineWidth: 2, priceLineVisible: false, crosshairMarkerRadius: 3 });
    chartTip(box, ch, () => [{ s: a, name: i18nTr("tus bots"), color: cv("--accent"), f: (v) => usd(v) }, { s: b, name: i18nTr(`comprar ${s.bench_sym}`), color: cv("--bench"), f: (v) => usd(v) }]);
    S.charts.sum = ch; S.charts.sumA = a; S.charts.sumB = b;
    new ResizeObserver(() => { if (box.clientWidth) { ch.applyOptions({ width: box.clientWidth, height: box.clientHeight || 260 }); ch.timeScale().fitContent(); } }).observe(box);
  }
  const days = (RANGES.find((r) => r[0] === S.sumRange) || RANGES[3])[2], from = Date.parse(s.today + "T12:00:00Z") - days * 864e5;
  let pts = s.curve.filter((p) => Date.parse(p.day + "T12:00:00Z") >= from);
  if (pts.length < 2) pts = s.curve.slice(-2);
  const b0 = pts[0].bench, v0 = pts[0].value;  // el índice arranca con el mismo dinero que los bots al empezar el tramo
  const bench = b0 ? pts.filter((p) => p.bench != null).map((p) => ({ time: p.day, value: Math.round((v0 * p.bench / b0) * 100) / 100 })) : [];
  S.charts.sumA.setData(pts.map((p) => ({ time: p.day, value: p.value })));
  S.charts.sumB.setData(bench);
  S.charts.sum.timeScale().fitContent();
  const last = pts[pts.length - 1].value, rb = bench.length ? bench[bench.length - 1].value / v0 - 1 : null, ra = v0 ? last / v0 - 1 : 0;
  $("#sumLegend").innerHTML = `<span><i style="background:var(--accent)"></i>tus bots <b class="${cls(ra)}">${pct(ra)}</b></span>` +
    (rb != null ? `<span title="El mismo dinero comprado en ${s.bench_sym} al empezar este tramo, sin tocarlo"><i style="background:var(--bench)"></i>comprar ${s.bench_sym} <b class="${cls(rb)}">${pct(rb)}</b></span>` : "");
}
$("#sumRange").addEventListener("click", (e) => {
  const b = e.target.closest("[data-range]");
  if (!b) return;
  S.sumRange = b.dataset.range;
  localStorage.setItem("pd_range", S.sumRange);
  renderSummary();
});
function renderResumen() {
  const ov = S.ov;
  loadSummary();
  if (S.sum && !S.sumShown) { S.sumShown = true; renderSummary(); }
  const rows = botRows(ov.bots, ov);
  if (S.rowsHtml !== rows) { S.rowsHtml = rows; repaint($("#botGrid"), rows); markChanges($("#botGrid")); }
  const off = ov.bots.filter((b) => b.settings.paused).length;
  $("#botsNote").textContent = off ? `${off} en pausa` : "";
  renderFeed();
  $("#howBody").innerHTML = howTo(ov);
  if (typeof renderGuide === "function") renderGuide();  // extra.js
}
function renderFeed() {
  const ov = S.ov, items = [];
  for (const b of ov.bots) {
    for (const d of b.decisions) {
      if (d.action === "traded") continue;  // la compra sale abajo con sus precios
      items.push({ ts: d.ts, c: b.color, html: `<b>${esc(b.name)}</b> · comprobación de las ${showTime(d.signal.replace("Noise check ", ""))}: ${decisionText(d, b)}` });
    }
    for (const t of b.trades_today) {
      items.push({ ts: t.buy_time, c: b.color, html: `<b>${esc(b.name)}</b> · ${b.und} ${t.side === "CALL" ? "subió" : "bajó"} más de lo normal → compró <b>${fq(t.qty)} ${t.contract}</b> a ${usd(t.buy_price)} (${usd(t.qty * t.buy_price)})` });
      if (t.status === "closed") items.push({ ts: t.sell_time, c: b.color, html: `<b>${esc(b.name)}</b> · vendió ${t.contract} a ${usd(t.sell_price)} ${REASON[t.exit_reason] || ""}: <b class="${cls(t.pnl)}">${money(t.pnl)}</b> (${pct(t.pnl_pct)})` });
    }
  }
  items.sort((a, b) => (a.ts < b.ts ? 1 : -1));
  $("#feedDay").textContent = dayLabel(ov.now.slice(0, 10)) + "";
  $("#feed").innerHTML = items.length ? items.map((i) => `<li style="--c:${i.c}"><span class="mono muted">${showHm(i.ts)}</span><span class="fdot"></span><span>${i.html}</span></li>`).join("")
    : `<li class="empty">Todavía nada hoy. ${ov.market.is_open ? `La próxima comprobación es a las ${showTime(nextMark(ov.bots[0], ov) || "—")}.` : openText(ov) + "."}</li>`;
}
function howTo(ov) {
  const idx = [...new Set(fixedBots().map((b) => b.und))].map((u) => `<b>${esc(u)}</b>${INDEX[u] ? ` (${INDEX[u]})` : ""}`).join(", ");
  return `<p>Los bots fijos siguen la misma idea, cada uno con su índice: ${idx}. Cada uno tiene su propio dinero y su propia configuración (en <a href="#ajustes/bots">Ajustes</a> se puede cambiar todo).</p>
  <ol>
    <li><b>Zona normal.</b> Cada mañana miran cuánto suele moverse su índice desde la apertura hasta cada hora (media de los últimos días). Esa franja alrededor del precio de apertura es "ruido": movimientos normales que no significan nada.</li>
    <li><b>Comprobaciones a horas fijas</b> (hora de Nueva York): si el índice está <b>por encima</b> de la zona compran el ETF alcista del índice; si está <b>por debajo</b>, el inverso, que sube cuando el índice baja. Dentro de la zona no hacen nada.</li>
    <li><b>Salida.</b> Venden unos minutos antes del cierre: nunca se quedan nada de un día para otro. Antes, si salta el stop de pérdida u otra salida que hayas activado.</li>
    <li><b>Dinero.</b> Si "reinvertir" está activo, el capital de cada día es el inicial más todo lo ganado o perdido.</li>
  </ol>
  ${ov.bots.map((b) => `<p><b class="bname2" style="--c:${b.color}" data-noi18n>${esc(b.name)}</b> ${b.cfg_changed ? "(personalizada)" : "(por defecto)"}: ${esc(b.rules)}</p>`).join("")}
  <p class="muted">Una estrategia así puede pasar semanas o meses en negativo: simula antes de cambiar nada. Es una cuenta paper: dinero simulado.</p>`;
}

// ------------------------------------------------------------------ DETALLE DE UN BOT
// Sin internet (los gráficos vienen de fuera) el panel funciona igual, sin dibujos
const noChart = new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => "" : k === "then" ? undefined : noChart), apply: () => noChart });
const C = window.LightweightCharts || noChart;
if (!window.LightweightCharts) document.body.classList.add("nocharts");
const cv = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();  // colores del tema
const chartOpts = (h) => ({
  height: h, layout: { background: { color: "transparent" }, textColor: cv("--muted"), fontFamily: '"Plex", "Segoe UI", sans-serif', fontSize: 12, attributionLogo: false },
  grid: { vertLines: { visible: false }, horzLines: { color: cv("--grid") } },
  rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false, ...(tzLocalOn() ? { tickMarkFormatter: (t, type) => (typeof t === "number" && type >= 3 ? chartHm(t) : null) } : {}) },
  crosshair: { mode: 0, vertLine: { color: cv("--line2"), width: 1, style: 0, labelVisible: false }, horzLine: { visible: false, labelVisible: false } },
});
function dayTime(day, minute) {  // el gráfico trabaja con la hora de Nueva York escrita como UTC
  const [y, m, d] = day.split("-").map(Number);
  return Date.UTC(y, m - 1, d, 9, 30) / 1000 + minute * 60;
}
function ensureCharts() {
  if (S.charts.main) return;
  const up = cv("--green"), dn = cv("--red");
  const main = C.createChart($("#chart"), chartOpts($("#chart").clientHeight || 380));  // 300 en el móvil
  const candles = main.addCandlestickSeries({ upColor: up, downColor: dn, borderVisible: false, wickUpColor: up, wickDownColor: dn, priceLineVisible: false });
  const step = { lineWidth: 2, lineType: 1, lastValueVisible: false, priceLineVisible: false, lineStyle: 2 };
  const hiL = main.addLineSeries({ ...step, color: up });
  const loL = main.addLineSeries({ ...step, color: dn });
  const eq = C.createChart($("#equityChart"), { ...chartOpts(220), timeScale: { borderVisible: false } });
  const eqS = eq.addLineSeries({ color: cv("--accent"), lineWidth: 2, priceLineVisible: false });
  chartTip($("#chart"), main, () => [{ s: candles, name: S.det ? S.det.und : "", color: cv("--text"), f: (v) => v.toFixed(2) }, { s: hiL, name: i18nTr("techo"), color: up, f: (v) => v.toFixed(2) }, { s: loL, name: i18nTr("suelo"), color: dn, f: (v) => v.toFixed(2) }]);
  chartTip($("#equityChart"), eq, () => [{ s: eqS, name: i18nTr("capital"), color: cv("--accent"), f: (v) => usd(v) }]);
  S.charts = { ...S.charts, main, candles, hiL, loL, eq, eqS };
  new ResizeObserver(() => {
    main.applyOptions({ width: $("#chart").clientWidth, height: $("#chart").clientHeight || 380 }); eq.applyOptions({ width: $("#equityChart").clientWidth });
    main.timeScale().fitContent(); eq.timeScale().fitContent();  // si se dibujó oculto, encuadrar de nuevo
  }).observe($("#v-bot"));
}

async function loadDetail() {
  const d = await api(`/api/v2/bot/${S.mode}${S.day ? "?day=" + S.day : ""}`);
  S.det = d;
  if (!S.day) S.day = d.day;
  renderDetail();
  if (typeof renderLiveCheck === "function") renderLiveCheck(S.mode);  // ops.js
}
function renderDetail() {
  const d = S.det, ov = S.ov;
  const b = ov && ov.bots.find((x) => x.mode === S.mode);
  if (b) { S.oneHtml = botCard(b, ov, true); repaint($("#botOne"), S.oneHtml); markChanges($("#botOne")); }
  ensureCharts();
  const ch = S.charts;
  $("#chartTitle").textContent = d.kind === "custom" ? `${d.und} y los indicadores de sus reglas` : `${d.und} y su zona normal, hora a hora`;
  const i = d.days.indexOf(d.day);
  $("#dLabel").textContent = dayLabel(d.day);
  $("#dPrev").disabled = i <= 0;
  $("#dNext").disabled = i < 0 || i >= d.days.length - 1;
  $("#noChart").hidden = d.bars.length > 0;
  ch.candles.setData(d.bars);
  const last = d.bars.length ? d.bars[d.bars.length - 1].time : null;
  const steps = (k) => {  // solo las horas con velas (los días de cierre a las 13:00 no tienen 13:00–15:00)
    const pts = d.zones.filter((z) => last && dayTime(d.day, z.minute) <= last + 60).map((z) => ({ time: dayTime(d.day, z.minute), value: z[k] }));
    if (pts.length && last && last > pts[pts.length - 1].time) pts.push({ time: last, value: pts[pts.length - 1].value });
    return pts;
  };
  ch.hiL.setData(steps("high"));
  ch.loL.setData(steps("low"));
  const at = (iso) => dayTime(d.day, toMin(hm(iso)) - 570 - 1);  // vela que cerró en ese minuto
  const marks = [];
  for (const t of d.trades_day) {
    marks.push({ time: at(t.buy_time), position: t.side === "CALL" ? "belowBar" : "aboveBar", color: t.side === "CALL" ? cv("--green") : cv("--red"),
      shape: t.side === "CALL" ? "arrowUp" : "arrowDown", text: `compra ${t.contract}` });
    if (t.status === "closed") marks.push({ time: at(t.sell_time), position: t.side === "CALL" ? "aboveBar" : "belowBar", color: t.pnl >= 0 ? cv("--green") : cv("--red"), shape: "circle", text: `venta ${money(t.pnl)}` });
  }
  const times = new Set(d.bars.map((x) => x.time));
  ch.candles.setMarkers(marks.filter((m) => times.has(m.time)).sort((a, c) => a.time - c.time));
  for (const x of S.charts.extra || []) ch.main.removeSeries(x);
  S.charts.extra = (d.overlays || []).map((o) => {
    const ls = ch.main.addLineSeries({ color: o.color, lineWidth: 2, lastValueVisible: false, priceLineVisible: false });
    ls.setData(o.points);
    return ls;
  });
  ch.main.timeScale().fitContent();
  $("#chartLegend").innerHTML = (d.kind === "custom" ? (d.overlays || []).map((o) => `<span><i style="background:${o.color}"></i>${esc(o.label)}</span>`).join("") || `<span>${esc(d.rules)}</span>`
    : `<span><i style="background:var(--green)"></i>techo de la zona: por encima compra ${d.bull}</span><span><i style="background:var(--red)"></i>suelo de la zona: por debajo compra ${d.bear}</span>`) +
    (d.open ? `<span>apertura ${d.open.toFixed(2)} · cierre del día anterior ${d.prev_close.toFixed(2)}</span>` : "") + `<span>${tzLocalOn() ? "tu hora" : "horas de Nueva York"}</span>`;

  // decisiones de cada hora
  const priceAt = (minute) => { const t = dayTime(d.day, minute - 1); const x = d.bars.filter((y) => y.time <= t).pop(); return x ? x.close : null; };
  $("#decSub").textContent = d.cfg.checks.length ? `a las ${d.cfg.checks.map(showTime).join(", ")} (${tzName()})`
    : `comprueba cada ${d.cfg.every_min} min (${tzName()})`;
  if (d.kind === "custom" && !d.cfg.checks.length) {  // comprueba cada X minutos: lista de lo que hizo
    const rows2 = d.decisions.slice().reverse().map((x) => `<tr><td class="mono">${showHm(x.ts)}</td><td>${decisionText(x, d)}</td></tr>`).join("");
    $("#decTable").innerHTML = `<tr><th>Hora</th><th>Qué hizo (comprueba cada ${d.cfg.every_min} min; aquí solo lo que hizo algo)</th></tr>` +
      (rows2 || `<tr><td colspan="2" class="empty">Ninguna decisión este día.</td></tr>`);
  } else {
  const markList = d.cfg.checks;
  const lastMin = last ? (last - dayTime(d.day, 0)) / 60 + 1 : 999;
  const rows = markList.filter((m) => d.day === (ov && ov.now.slice(0, 10)) || toMin(m) - 570 < lastMin).map((m) => {
    const z = d.zones.find((x) => x.time === m), dec = d.decisions.find((x) => x.signal === `Noise check ${m}`);
    const px = z ? priceAt(z.minute) : d.kind === "custom" ? priceAt(toMin(m) - 570) : null;
    const where = z && px ? (px > z.high ? `<span class="chip up">por encima</span>` : px < z.low ? `<span class="chip down">por debajo</span>` : `<span class="chip">dentro</span>`) : "";
    return `<tr><td class="mono">${showTime(m)}</td><td class="r mono">${px ? px.toFixed(2) : "—"}</td><td class="r mono">${z ? z.low.toFixed(2) + " – " + z.high.toFixed(2) : "—"}</td><td>${where}</td><td>${dec ? decisionText(dec, d) : `<span class="muted">${d.day === (ov && ov.now.slice(0, 10)) && ov.market.is_open && toMin(m) > nowMin() ? "aún no" : "sin comprobación"}</span>`}</td></tr>`;
  }).join("");
  $("#decTable").innerHTML = `<tr><th>Hora</th><th class="r">${d.und}</th><th class="r">${d.kind === "custom" ? "" : "Zona normal"}</th><th>${d.kind === "custom" ? "" : "Dónde estaba"}</th><th>Qué hizo</th></tr>` + rows;
  }

  // capital
  ch.eqS.setData(d.equity.map((e) => ({ time: e.day, value: e.capital })));
  ch.eq.timeScale().fitContent();
  $("#equityNote").textContent = d.equity.length ? `Empezó con ${usd(d.capital_start)}; cada punto es el capital al final de un día con operación.` : "Aparecerá cuando cierre su primera operación.";
  const s = d.stats;
  const box = (v, l, c = "") => `<div><b class="mono ${c}">${v}</b><span>${l}</span></div>`;
  $("#statGrid").innerHTML = box(s.n, "operaciones") + box(s.win_rate != null ? Math.round(s.win_rate * 100) + " %" : "—", "ganadoras") +
    box(s.best != null ? money(s.best) : "—", "mejor operación", "pos") + box(s.worst != null ? money(s.worst) : "—", "peor operación", "neg") +
    box(s.avg != null ? money(s.avg) : "—", "media por operación", cls(s.avg)) + box(pct(s.max_dd_pct), "peor caída desde un máximo", s.max_dd_pct < 0 ? "neg" : "");
  $("#monthTable").innerHTML = `<tr><th>Mes</th><th class="r">Operaciones</th><th class="r">Ganadoras</th><th class="r">Resultado</th></tr>` +
    (d.monthly.length ? d.monthly.slice().reverse().map((m) => `<tr><td>${monthLabel(m.month)}</td><td class="r mono">${m.n}</td><td class="r mono">${m.wins}</td><td class="r mono ${cls(m.pnl)}">${money(m.pnl)}</td></tr>`).join("")
      : `<tr><td colspan="4" class="empty">Sin operaciones todavía.</td></tr>`);
  $("#tradeTable").innerHTML = `<tr><th>Día</th><th>Compró</th><th class="r">Entrada</th><th class="r">Salida</th><th class="r">Tiempo</th><th>Motivo de la venta</th><th class="r">%</th><th class="r">Resultado</th></tr>` +
    (d.trades.length ? d.trades.slice(0, S.trAll === S.mode ? 1e9 : 15).map((t) => `<tr><td data-l="Día">${dayLabel(t.day)}</td><td data-l="Compró"><span class="chip ${t.side === "CALL" ? "up" : "down"}">${t.side === "CALL" ? "▲" : "▼"} ${t.contract}</span> <span class="muted mono">${fq(t.qty)}</span></td>
      <td class="r mono" data-l="Entrada">${showHm(t.buy_time)} · ${usd(t.buy_price)}</td><td class="r mono" data-l="Salida">${t.sell_time ? showHm(t.sell_time) + " · " + usd(t.sell_price) : "abierta"}</td>
      <td class="r mono" data-l="Tiempo">${t.held_s != null ? held(t.held_s) : "—"}</td><td data-l="Motivo de la venta">${reasonShort[t.exit_reason] || esc(t.exit_reason || "—")}</td>
      <td class="r mono ${cls(t.pnl_pct)}" data-l="%">${t.status === "closed" ? pct(t.pnl_pct) : "—"}</td><td class="r mono ${cls(t.pnl)}" data-l="Resultado"><b>${t.status === "closed" ? money(t.pnl) : "—"}</b></td></tr>`).join("")
      + (d.trades.length > 15 && S.trAll !== S.mode ? `<tr class="more"><td colspan="8"><button class="btn" data-trall>Ver las ${d.trades.length} operaciones</button></td></tr>` : "")
      : `<tr><td colspan="8" class="empty">Todavía no hay operaciones. La primera llegará cuando ${d.und} salga de su zona normal en una de las comprobaciones.</td></tr>`);
  $("#csvLink").href = `/api/v2/trades.csv?bot=${encodeURIComponent(S.mode)}`;
}

$("#tradeTable").addEventListener("click", (e) => { if (e.target.closest("[data-trall]")) { S.trAll = S.mode; renderDetail(); } });

// Repinta una zona sin perder el foco del teclado (busca el mismo control por sus data-*)
function repaint(el, html) {
  const a = document.activeElement;
  let key = null;
  if (a && a !== el && el.contains(a)) key = a.id ? "#" + CSS.escape(a.id) : a.tagName + [...a.attributes].filter((x) => x.name.startsWith("data-") && x.name !== "data-on").map((x) => `[${x.name}="${CSS.escape(x.value)}"]`).join("");
  el.innerHTML = html;
  const x = key && /[#[]/.test(key) && el.querySelector(key);
  if (x) x.focus({ preventScroll: true });
}
// Repintar después de un cambio en una casilla: espera a que el clic termine (si no, el botón pulsado desaparece antes de
// recibirlo) y a que el tabulador llegue a la casilla siguiente.
let ptrDown = false, laterFn = null;
function later(fn) { laterFn = fn; if (!ptrDown) setTimeout(laterRun, 0); }
function laterRun() { const f = laterFn; laterFn = null; if (f) f(); }
addEventListener("pointerdown", () => { ptrDown = true; }, true);
for (const ev of ["pointerup", "pointercancel"]) addEventListener(ev, () => setTimeout(() => { ptrDown = false; laterRun(); }, 30), true);
setInterval(() => document.querySelectorAll("[data-secs]").forEach((x) => { x.textContent = `${Math.round((Date.now() - +x.dataset.secs) / 1000)} s`; }), 1000);
// Interruptor que también se maneja con el teclado
const tog = (on, attrs, label) => `<button type="button" role="switch" aria-checked="${!!on}" aria-label="${esc(label)}" class="tog ${on ? "on" : ""}" ${attrs}><span class="sw"></span></button>`;

// ------------------------------------------------------------------ EDITOR DE LA ESTRATEGIA DE UN BOT
S.simPeriod = "1y";
S.simCosts = "realista";
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
async function openEditor(mode) {
  const data = await api(`/api/v2/config/${mode}`);
  S.cfg = { mode, data, draft: JSON.parse(JSON.stringify(data.config)) };
  S.sim = null;
  S.sens = null;
  S.replay = null;
  S.wf = null;
  wfLoadParams(mode);
  $("#cfgEditor").hidden = false;
  renderEditor();
  renderSetMenu();
  $("#cfgEditor").scrollIntoView({ behavior: "smooth", block: "start" });
}
function fmtVal(f, v) {
  if (f.type === "bool") return v ? "sí" : "no";
  if (f.type === "pct") return v ? `${+(v * 100).toFixed(2)} %` : "apagado";
  if (f.type === "hours") return v.join(", ");
  if (f.type === "choice") return ((f.options || []).find((o) => o.value === v) || {}).label || v;
  if (f.off === 0 && !v) return "apagado";
  return `${v}${f.unit ? " " + f.unit : ""}`;
}
function fieldCtl(f, v) {
  const k = f.key;
  if (f.type === "bool") return tog(v, `data-cf-bool="${k}"`, f.label);
  if (f.type === "hours") return `<div class="hours">${S.cfg.data.check_times.map((t) => `<button class="hchip ${v.includes(t) ? "on" : ""}" data-cf-hour="${t}">${t}</button>`).join("")}</div>`;
  if (f.type === "choice") return `<div class="seg">${f.options.map((o) => `<button class="${o.value === v ? "on" : ""}" data-cf-choice="${k}" data-v="${o.value}">${esc(o.label)}</button>`).join("")}</div>`;
  const shown = f.type === "pct" ? +(v * 100).toFixed(2) : v;
  const step = f.step || (f.type === "pct" ? 0.5 : 1);
  return `<span class="numwrap"><input class="num" type="number" data-cf-num="${k}" data-type="${f.type}" min="${f.min}" max="${f.max}" step="${step}" value="${shown}"><span class="muted">${f.type === "pct" ? "%" : esc(f.unit || "")}</span></span>`;
}
function renderEditor() {
  const { data, draft } = S.cfg, dflt = data.defaults, saved = data.config;
  const dirty = Object.keys(draft).filter((k) => !same(draft[k], saved[k]));
  const nondef = Object.keys(draft).filter((k) => !same(draft[k], dflt[k]));
  const groups = data.schema.map((g) => `<div class="cfgroup"><h3>${esc(g.title)}</h3><div class="muted small">${esc(g.help || "")}</div>
    ${g.fields.map((f) => {
      const v = draft[f.key], isDef = same(v, dflt[f.key]);
      return `<div class="cfrow ${isDef ? "" : "changed"} ${same(v, saved[f.key]) ? "" : "dirty"}">
        <div class="cflab"><b>${esc(f.label)}</b><div class="muted small">${esc(f.help || "")}</div>
          ${isDef ? "" : `<div class="dflt">por defecto: ${esc(fmtVal(f, dflt[f.key]))} · <a href="#" data-cf-def="${f.key}">volver a este valor</a></div>`}</div>
        <div class="cfctl">${fieldCtl(f, v)}</div></div>`;
    }).join("")}</div>`).join("");
  repaint($("#cfgEditor"), `
    <div class="cardhead"><h2>Estrategia de ${esc(data.name)}</h2>
      <span class="badge ${nondef.length ? "custom" : ""}">${nondef.length ? `${nondef.length} ajuste${nondef.length > 1 ? "s" : ""} distinto${nondef.length > 1 ? "s" : ""} de los de por defecto` : "configuración por defecto"}</span>
      <div class="spacer"></div><button class="btn ghost small" data-cf-close>Cerrar</button></div>
    <div class="muted small cfnow">Guardada ahora: ${esc(data.describe)}</div>
    ${groups}
    <div class="cfgfoot"><span>${dirty.length ? `<b class="warnc">${dirty.length} cambio${dirty.length > 1 ? "s" : ""} sin guardar</b>` : `<span class="muted">Sin cambios pendientes</span>`}</span><div class="spacer"></div>
      <button class="btn ghost" data-versions="${S.cfg.mode}">Versiones</button><button class="btn" data-cf-reset ${nondef.length ? "" : "disabled"}>Volver a la configuración por defecto</button>
      <button class="btn" data-cf-discard ${dirty.length ? "" : "disabled"}>Descartar cambios</button>
      <button class="btn primary" data-cf-save ${dirty.length ? "" : "disabled"}>Guardar</button></div>
    <div class="simbox">
      <div class="cardhead"><h3>Probar en simulación</h3><div class="spacer"></div>
        <div class="seg">${[["3m", "3 meses"], ["6m", "6 meses"], ["1y", "1 año"], ["3y", "3 años"], ["10y", "10 años"]].map(([k, l]) => `<button class="${S.simPeriod === k ? "on" : ""}" data-cf-period="${k}">${l}</button>`).join("")}</div>
        ${costsSeg(S.simCosts, "data-cf-costs")}
        <button class="btn primary" data-cf-sim>${dirty.length ? "Simular estos cambios" : "Simular"}</button></div>
      <div class="muted small">Repite el pasado minuto a minuto con precios reales: la configuración de arriba (aunque no esté guardada) frente a la de por defecto, con el capital y la reinversión de este bot. Además la compara con comprar y mantener el índice y comprueba si aguanta en el tiempo.</div>
      <div id="simOut">${simHtml()}</div>
    </div>
    <div class="simbox">${sensBoxHtml(S.sens, "data-cf-sens")}</div>
    <div class="simbox" id="wfBox">${wfBoxHtml(S.wf, S.wfParams)}</div>`);
  if (S.sim) drawSimChart();
  if (S.replay && S.replay.bars) drawReplay(S.replay);
}
const cfgSimKey = () => JSON.stringify([S.cfg.draft, S.simPeriod, S.simCosts]);
function simHtml() {
  const r = S.sim;
  if (!r) return "";
  if (r.loading) return simLoading(r);
  if (r.error) return `<div class="neg" style="padding:14px 0">${esc(r.error)}</div>`;
  const a = r.config, d = r.default;
  const row = (l, f, better, tip) => `<tr><td${tip ? ` title="${esc(tip)}"` : ""}>${l}</td><td class="r mono">${f(a)}</td>${r.same ? "" : `<td class="r mono">${f(d)}</td>`}${r.same ? "" : `<td>${better(a, d)}</td>`}</tr>`;
  const cmp = (x, y, hi = true) => (x == null || y == null || x === y ? "" : (hi ? x > y : x < y) ? `<span class="pos">mejor</span>` : `<span class="neg">peor</span>`);
  const reasons = Object.entries(a.reasons || {}).sort((x, y) => y[1].n - x[1].n).map(([k, v]) => `${reasonShort[k] || k}: ${v.n} (${money(v.pnl)})`).join(" · ");
  const dY = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });
  const stale = r.key && S.cfg && r.key !== cfgSimKey();
  return `<div class="simacts">${saveSimBtn}</div>${stale ? staleHtml("data-cf-sim") : ""}${simCards(a, r.capital)}${simPlain(a, r.capital, r.validation)}
    <div id="simChart" class="smallchart" role="img" aria-label="Gráfico del capital durante la simulación"></div>
    <div class="legend small"><span><i style="background:var(--accent)"></i>${r.same ? "por defecto" : "tu configuración"}</span>${r.same ? "" : `<span><i style="background:var(--muted)"></i>por defecto</span>`}${a.benchmark ? `<span><i style="background:var(--bench)"></i>comprar y mantener ${esc(a.benchmark.sym)}</span>` : ""}</div>
    <details class="labd simdet" ${r.same ? "" : "open"}><summary><b>Todas las cifras</b></summary><div class="tablewrap"><table class="tbl simtbl"><tr><th>${dY(a.from)} → ${dY(a.to)} · capital ${usd(r.capital)} ${r.compound ? "reinvirtiendo" : "fijo"}</th><th class="r">${r.same ? "Por defecto" : "Tu configuración"}</th>${r.same ? "" : `<th class="r">Por defecto</th><th></th>`}</tr>
    ${row("Resultado", (x) => `<span class="${cls(x.pnl)}">${money(x.pnl)} (${pct(x.pct)})</span>`, (x, y) => cmp(x.pnl, y.pnl))}
    ${row("Capital final", (x) => usd(x.final), () => "")}
    ${row("Operaciones", (x) => x.n, () => "")}
    ${row("Ganadoras", (x) => (x.win_rate != null ? Math.round(x.win_rate * 100) + " %" : "—"), (x, y) => cmp(x.win_rate, y.win_rate))}
    ${row("Factor de beneficio", (x) => (x.pf != null ? x.pf.toFixed(2) : "—"), (x, y) => cmp(x.pf, y.pf))}
    ${row("Peor caída desde un máximo", (x) => pct(x.max_dd_pct), (x, y) => cmp(x.max_dd_pct, y.max_dd_pct))}
    ${row("Meses en positivo", (x) => `${x.months_pos} de ${x.months}`, (x, y) => cmp(x.months_pos / (x.months || 1), y.months_pos / (y.months || 1)))}
    ${metricRows(row, cmp)}
    </table></div>
    ${benchHtml(a, r.capital)}
    <div class="muted small">Cómo cerró sus operaciones: ${reasons || "—"}.</div></details>
    ${extrasHtml(a)}
    ${tradesTailHtml(a)}
    <h4 class="labh">¿Aguanta fuera del periodo en que se diseñó? (tu configuración, toda la historia)</h4>
    ${validationHtml(r.validation)}
    <div class="muted small simwarn">Ojo: que una configuración haya ganado más en el pasado no garantiza que lo haga en el futuro. Cuantas más combinaciones pruebes, más fácil es dar con una que solo tuvo suerte: fíate más de los periodos largos (3–10 años), de la comprobación en el tiempo y de la prueba de sensibilidad. ${costsNote(r.costs)}</div>${measuredHtml(r.measured)}`;
}
function drawSimChart() {
  const r = S.sim;
  if (!r || r.loading || r.error || !$("#simChart")) return;
  const ch = C.createChart($("#simChart"), { ...chartOpts(220), timeScale: { borderVisible: false }, width: $("#simChart").clientWidth });
  const a = ch.addLineSeries({ color: cv("--accent"), lineWidth: 2, priceLineVisible: false });
  chartTip($("#simChart"), ch, () => [{ s: a, name: i18nTr(r.same ? "por defecto" : "tu configuración"), color: cv("--accent"), f: (v) => usd(v) }]);
  a.setData(r.config.equity.map((e) => ({ time: e.day, value: e.capital })));
  if (!r.same) ch.addLineSeries({ color: cv("--muted"), lineWidth: 1, priceLineVisible: false }).setData(r.default.equity.map((e) => ({ time: e.day, value: e.capital })));
  addBenchLine(ch, r.config);
  ch.timeScale().fitContent();
}
$("#cfgEditor").addEventListener("click", async (e) => {
  const el = e.target.closest("[data-cf-bool],[data-cf-hour],[data-cf-choice],[data-cf-def],[data-cf-close],[data-cf-save],[data-cf-discard],[data-cf-reset],[data-cf-period],[data-cf-sim],[data-cf-costs],[data-cf-sens]");
  if (!el || !S.cfg) return;
  e.preventDefault();
  const ds = el.dataset, dr = S.cfg.draft;
  if (ds.cfBool) dr[ds.cfBool] = !dr[ds.cfBool];
  else if (ds.cfHour) {
    const set = new Set(dr.checks);
    set.has(ds.cfHour) ? set.delete(ds.cfHour) : set.add(ds.cfHour);
    if (!set.size) return toast("Tiene que haber al menos una hora de comprobación.");
    dr.checks = S.cfg.data.check_times.filter((t) => set.has(t));
  } else if (ds.cfChoice) dr[ds.cfChoice] = +ds.v;
  else if (ds.cfDef) dr[ds.cfDef] = JSON.parse(JSON.stringify(S.cfg.data.defaults[ds.cfDef]));
  else if (ds.cfClose !== undefined) { if (unsavedCfg() && !confirm(LOSE)) return; $("#cfgEditor").hidden = true; S.cfg = null; return; }
  else if (ds.cfDiscard !== undefined) S.cfg.draft = JSON.parse(JSON.stringify(S.cfg.data.config));
  else if (ds.cfSave !== undefined) {
    try { S.cfg.data = await post(`/api/v2/config/${S.cfg.mode}`, { config: dr }); }
    catch (err) { return toast("No se pudo guardar: " + err.message, 8000, true); }
    S.cfg.draft = JSON.parse(JSON.stringify(S.cfg.data.config));
    toast("Guardado. Se aplica desde la próxima comprobación (días de historia, ancho y horas: desde la próxima sesión).");
    refresh(true);
  } else if (ds.cfReset !== undefined) {
    if (!confirm("¿Volver a la configuración por defecto? Se pierden los ajustes guardados de este bot.")) return;
    S.cfg.data = await post(`/api/v2/config/${S.cfg.mode}/reset`, {});
    S.cfg.draft = JSON.parse(JSON.stringify(S.cfg.data.config));
    toast("Configuración por defecto restablecida.");
    refresh(true);
  } else if (ds.cfPeriod) { S.simPeriod = ds.cfPeriod; }
  else if (ds.cfCosts) { S.simCosts = ds.cfCosts; }
  else if (ds.cfSim !== undefined) {
    if (S.sim && S.sim.loading) return;
    const mode = S.cfg.mode, key = cfgSimKey();
    S.sim = { loading: true, at: Date.now() };
    renderEditor();
    let out;
    try { out = await post(`/api/v2/simulate/${mode}`, { config: dr, period: S.simPeriod, costs: S.simCosts }); }
    catch (err) { out = { error: "No se pudo simular: " + err.message }; }
    if (!S.cfg || S.cfg.mode !== mode) return;  // ya se está viendo otro bot
    S.sim = { ...out, key };
  } else if (ds.cfSens !== undefined) {
    if (S.sens && S.sens.loading) return;
    const mode = S.cfg.mode;
    S.sens = { loading: true, at: Date.now() };
    renderEditor();
    let out;
    try { out = await post(`/api/v2/simulate/${mode}/sensitivity`, { config: dr, period: "3y", costs: S.simCosts }); }
    catch (err) { out = { error: "No se pudo probar: " + err.message }; }
    if (!S.cfg || S.cfg.mode !== mode) return;
    S.sens = out;
  }
  renderEditor();
});
$("#cfgEditor").addEventListener("input", (e) => {  // al escribir ya se puede pulsar Guardar
  if (e.target.matches("[data-cf-num]") && e.target.value !== e.target.defaultValue) for (const b of $("#cfgEditor").querySelectorAll("[data-cf-save],[data-cf-discard]")) b.disabled = false;
});
$("#cfgEditor").addEventListener("change", (e) => {
  const el = e.target.closest("[data-cf-num]");
  if (!el || !S.cfg) return;
  const v = typedNumber(el);
  if (v === null) return later(renderEditor);
  const k = el.dataset.cfNum, t = el.dataset.type;
  S.cfg.draft[k] = t === "pct" ? Math.round(v * 100) / 10000 : t === "int" ? Math.round(v) : Math.round(v * 100) / 100;
  later(renderEditor);
});

// ------------------------------------------------------------------ avisos del navegador
let audioCtx;
function beep(good) {
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    const o = audioCtx.createOscillator(), g = audioCtx.createGain();
    o.frequency.value = good === false ? 330 : good === true ? 880 : 620;
    g.gain.setValueAtTime(0.15, audioCtx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + 0.35);
    o.connect(g).connect(audioCtx.destination); o.start(); o.stop(audioCtx.currentTime + 0.35);
  } catch (e) { /* sin audio */ }
}
function notify(title, body, good) {
  if (!S.notify) return;
  beep(good);
  if ("Notification" in window && Notification.permission === "granted") { try { new Notification(title, { body }); } catch (e) { /* */ } }
}
function notifyChanges() {
  const snap = {};
  for (const b of S.ov.bots) for (const t of b.trades_today) snap[b.mode + t.id] = { t, b };
  if (S.seen) {
    for (const [k, { t, b }] of Object.entries(snap)) {
      const was = S.seen[k];
      if (!was) notify(`${b.name}: compró ${t.contract}`, `${fq(t.qty)} a ${usd(t.buy_price)}`, null);
      if (t.status === "closed" && (!was || was.t.status !== "closed")) notify(`${b.name}: vendió ${t.contract} ${money(t.pnl)}`, reasonShort[t.exit_reason] || t.exit_reason || "", t.pnl >= 0);
    }
  }
  S.seen = snap;
  const ids = (S.ov.alerts || []).map((a) => a.ts + a.text);
  if (S.seenAlerts) ids.forEach((id, i) => { if (!S.seenAlerts.includes(id)) notify("⚠ Aviso de los bots", S.ov.alerts[i].text, false); });
  S.seenAlerts = ids;
}
function renderNotifyBtn() {
  $("#notifyText").textContent = S.notify ? "Quitar los avisos de este navegador" : "Activar avisos con sonido en este navegador";
  $("#btnNotify").classList.toggle("on", S.notify);
}
async function toggleNotify() {
  S.notify = !S.notify;
  localStorage.setItem("mb_notify", S.notify ? "1" : "0");
  if (S.notify && "Notification" in window && Notification.permission === "default") await Notification.requestPermission();
  renderNotifyBtn();
  if (S.notify) beep(true);
}

// ------------------------------------------------------------------ navegación y acciones
function goHash(h, replace) {  // replace: no añade un paso al botón Atrás
  if (location.hash === h) return;
  if (replace) history.replaceState(null, "", h); else history.pushState(null, "", h);
}
// Número escrito en una casilla: vacío o no válido = se queda el de antes (nunca 0: un stop en 0 es "sin stop");
// fuera de sus límites = el límite, y se dice. Devuelve null si no hay que cambiar nada.
function typedNumber(el) {
  const raw = el.value.trim(), x = raw === "" ? NaN : Number(raw);
  if (!isFinite(x)) { toast("Esa casilla no puede quedar vacía: se mantiene el valor de antes.", 6000, true); return null; }
  let v = x;
  if (el.min !== "") v = Math.max(+el.min, v);
  if (el.max !== "") v = Math.min(+el.max, v);
  if (v !== x) toast(`Ese valor no está permitido: lo he dejado en ${v}${el.min !== "" && el.max !== "" ? ` (entre ${el.min} y ${el.max})` : ""}.`, 8000, true);
  return v;
}
const unsavedCb = () => !!(S.cb && typeof cbDirty === "function" && cbDirty());
const unsavedCfg = () => !!(S.cfg && !same(S.cfg.draft, S.cfg.data.config));
const LOSE = "Tienes cambios sin guardar. ¿Descartarlos?";
window.addEventListener("beforeunload", (e) => { if (unsavedCb() || unsavedCfg()) { e.preventDefault(); e.returnValue = ""; } });
function setView(v, mode, replace = false) {
  S.view = v;
  if (mode && mode !== S.mode) { S.mode = mode; S.day = null; S.det = null; }
  ["resumen", "bot", "crear", "historial", "ajustes"].forEach((x) => ($("#v-" + x).hidden = x !== v));
  renderNav();
  const names = { resumen: "Resumen", bot: "Bots", crear: "Crear bots", historial: "Historial", ajustes: "Ajustes" };
  document.title = `${i18nTr(names[v])} · Paper Desk`;
  goHash(v === "crear" && S.cb ? `#crear/${S.cb.id}` : v === "bot" ? `#${S.mode}` : v === "ajustes" ? `#ajustes/${S.setSec}` : `#${v}`, replace);
  window.scrollTo(0, 0);
  refresh(true);
}
// una pestaña por bot en marcha (los fijos y los creados que estén activos); con más de 3, un menú
function renderNav() {
  const bots = S.ov ? S.ov.bots : [], key = JSON.stringify(bots.map((b) => [b.mode, b.name, b.tab, b.color]));
  if ($("#navBots").dataset.key !== key) {
    $("#navBots").dataset.key = key;
    $("#navBots").innerHTML = bots.map((b) => `<button data-v="bot" data-m="${esc(b.mode)}" data-noi18n title="${esc(b.name)}">${esc((b.kind === "custom" ? b.name : b.tab || b.und).slice(0, 16))}</button>`).join("");
  }
  $("#nav").classList.toggle("many", bots.length > 3 || bots.reduce((a, b) => a + (b.kind === "custom" ? Math.min(16, b.name.length) : (b.tab || b.und).length), 0) > 26);  // que quepan
  $("#popBots").innerHTML = bots.map((b) => {
    const today = b.today_realized + b.unrealized;
    return `<button class="popitem" data-v="bot" data-m="${esc(b.mode)}"><span class="dot" style="background:${esc(b.color)}"></span><span class="grow" data-noi18n>${esc(b.name)}</span>
      <span class="muted small">${b.settings.paused ? "en pausa" : b.position ? "con posición" : "activo"}</span><b class="mono ${cls(today)}">${money(today)}</b></button>`;
  }).join("") || `<div class="popitem muted">Todavía no hay bots en marcha.</div>`;
  const on = (b) => b.dataset.v === S.view && (S.view !== "bot" || b.dataset.m === S.mode);
  document.querySelectorAll("#nav button[data-v], #popBots button").forEach((b) => { b.classList.toggle("on", on(b)); if (on(b)) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  $("#navBotsBtn").classList.toggle("on", S.view === "bot");
}
// menús que se despliegan (en el móvil, desde abajo)
function closePops() {
  document.querySelectorAll(".pop").forEach((p) => (p.hidden = true));
  document.querySelectorAll("[data-pop]").forEach((b) => b.setAttribute("aria-expanded", "false"));
  $("#popBack").hidden = true;
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-pop]");
  if (b) {
    const p = $("#" + b.dataset.pop), open = p.hidden;
    closePops();
    if (open) {
      p.hidden = false;
      $("#popBack").hidden = false;
      b.setAttribute("aria-expanded", "true");
      const r = b.getBoundingClientRect();
      p.style.top = `${r.bottom + 8}px`;
      p.style.left = `${Math.max(8, Math.min(r.left, innerWidth - p.offsetWidth - 8))}px`;
      const f = p.querySelector("button, select");
      if (f && e.detail === 0) f.focus();  // abierto con el teclado
    }
  } else if (!e.target.closest(".pop") || e.target.closest("#popBots button, #popMenu button, #popMenu a")) closePops();
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  const o = document.querySelector('[data-pop][aria-expanded="true"]');
  closePops();
  if (o) o.focus();
});
window.addEventListener("resize", closePops);
$("#popBots").addEventListener("click", (e) => { const b = e.target.closest("button[data-m]"); if (b) setView("bot", b.dataset.m); });
$("#nav").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-v]");
  if (!b) return;
  if (b.dataset.v === "crear" && S.cb) {  // con cambios a medias: se vuelve a ellos; si ya se está ahí, se pregunta
    if (!unsavedCb() || (S.view === "crear" && confirm(LOSE))) S.cb = null;
    else if (S.view === "crear") return;
  }
  setView(b.dataset.v, b.dataset.m);
});
$("#dPrev").onclick = () => { const i = S.det.days.indexOf(S.det.day); if (i > 0) { S.day = S.det.days[i - 1]; loadDetail(); } };
$("#dNext").onclick = () => { const i = S.det.days.indexOf(S.det.day); if (i < S.det.days.length - 1) { S.day = S.det.days[i + 1]; loadDetail(); } };
$("#btnNotify").onclick = async () => { await toggleNotify(); if (S.view === "ajustes" && S.setSec === "avisos") renderBrowserAlerts(); };
$("#btnCloseAll2").onclick = () => $("#btnCloseAll").click();
$("#btnCloseAll").onclick = async () => {
  if (!confirm("¿Vender ya las posiciones abiertas de TODOS los bots y pausarlos?\n\nPara que vuelvan a operar, actívalos en Ajustes.")) return;
  const res = await Promise.all(S.ov.bots.map(async (b) => {
    try { return { b, ...(await sellResult(b.mode, await post(`/api/control?mode=${b.mode}`, { action: "flatten" }))) }; }
    catch (err) { return { b, bad: true, text: `no se pudo pedir (${err.message})` }; }
  }));
  const sold = res.filter((r) => r.sold), bad = res.filter((r) => r.bad);
  if (bad.length) toast(`NO se ha vendido todo. ${bad.map((r) => `${r.b.name}: ${r.text}`).join(" · ")}. ${sold.length ? `Sí se vendió: ${sold.map((r) => r.b.name).join(", ")}.` : ""}`, 30000, true);
  else toast(sold.length ? `Vendido: ${sold.map((r) => r.b.name).join(", ")}. Bots en pausa.` : "No había posiciones abiertas. Bots en pausa.", 8000);
  refresh(true);
};
// Qué pasó de verdad con una venta pedida desde el panel (espera la respuesta del programa hasta 60 s)
async function sellResult(mode, r) {
  if (r.sale === "nada") return { text: "no tenía posición" };
  if (r.sale === "parado") return { bad: true, text: "el programa está parado y no puede vender: arráncalo o vende en Alpaca" };
  if (r.sale === "cerrado") return { bad: true, text: "el mercado está cerrado: no se puede vender hasta que abra" };
  toast("Vendiendo… esperando la respuesta de Alpaca", 60000);
  for (let i = 0; i < 60; i++) {
    await new Promise((ok) => setTimeout(ok, 1000));
    let c = null;
    try { c = await api(`/api/control/${mode}/${r.command}`); } catch (e) { continue; }
    if (!c.done) continue;
    if (c.result === "closed") return { sold: true, text: "vendido" };
    if (c.result === "no open position") return { text: "no tenía posición" };
    if (c.result && c.result.startsWith("market closed")) return { bad: true, text: "el mercado está cerrado: no se puede vender hasta que abra" };
    return { bad: true, text: "la venta no ha entrado: míralo en Alpaca" };
  }
  return { bad: true, text: "el programa no ha contestado en 60 s: míralo en Alpaca" };
}
document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-go],[data-close],[data-pause],[data-resume],[data-set],[data-cf-open]");
  if (!el) return;
  e.preventDefault();
  const ds = el.dataset;
  if (ds.go) return setView("bot", ds.go);
  if (ds.cfOpen) { if (!unsavedCfg() || confirm(LOSE)) openEditor(ds.cfOpen); return; }
  try {
  if (ds.close) {
    if (!confirm(`¿Vender ya la posición de ${ds.bot}?`)) return;
    el.disabled = true;
    const r = await sellResult(ds.close, await post(`/api/control?mode=${ds.close}`, { action: "close", bot: ds.bot }));
    toast(r.bad ? `NO se ha vendido ${ds.bot}: ${r.text}.` : `${ds.bot}: ${r.text}.`, r.bad ? 30000 : 6000, !!r.bad);
  } else if (ds.pause) { await post(`/api/control?mode=${ds.pause}`, { action: "pause" }); toast("Bot en pausa."); }
  else if (ds.resume) { await post(`/api/control?mode=${ds.resume}`, { action: "resume" }); toast("Bot operando de nuevo."); }
  else if (ds.set === "paused") { await post(`/api/control?mode=${ds.mode}`, { action: ds.v === "true" ? "pause" : "resume" }); }
  else if (ds.set === "compound") { await post(`/api/desk?mode=${ds.mode}`, { compound: ds.v !== "true" }); }
  else if (ds.set === "signals_only") {
    if (!confirm(ds.v !== "true" ? "¿Pasar a solo avisar? El bot dejará de enviar órdenes." : "¿Volver a operar? El bot enviará órdenes a tu cuenta paper.")) return;
    try { await post(`/api/desk?mode=${ds.mode}`, { signals_only: ds.v !== "true" }); toast(ds.v !== "true" ? "Modo solo avisar: no enviará órdenes." : "Vuelve a operar de verdad (en paper)."); }
    catch (err) { toast(err.message); }
  }
  } catch (err) { toast("No se pudo: " + err.message, 8000, true); }
  refresh(true);
});

// ------------------------------------------------------------------ bucle
async function refresh(full = false) {
  try {
    S.ov = await api("/api/v2/overview");
  } catch (e) {
    $("#market").innerHTML = `<span class="dot red"></span><b>Sin respuesta</b><span class="mwhen">¿está cerrado el programa?</span>`;
    $("#market").classList.add("bad");
    S.offline = true;
    return;
  }
  if (S.offline) { S.offline = false; full = true; }  // vuelve tras un corte: redibujar la vista entera
  renderHeader();
  renderNav();
  notifyChanges();
  if (S.view === "resumen") renderResumen();
  else if (S.view === "bot") {
    const b = S.ov.bots.find((x) => x.mode === S.mode);
    if (b && S.det) { const h = botCard(b, S.ov, true); if (S.oneHtml !== h) { S.oneHtml = h; repaint($("#botOne"), h); markChanges($("#botOne")); } }
    if (full || !S.det || (S.det.day === S.ov.now.slice(0, 10) && Date.now() - (S.detAt || 0) > 20000)) { S.detAt = Date.now(); await loadDetail(); }
  } else if (S.view === "historial" && (full || S.hist !== sumKey())) await loadHistorial();
  else if (S.view === "ajustes") {
    if (full) { await renderAjustes(); flashRow(); }
    else { renderSetMenu(); if (S.setSec === "programa") renderSysState(); }
  }
  else if (S.view === "crear" && full) await renderCrear();
}

function fromHash() {
  const h = location.hash.slice(1);
  if (isBotMode(h)) { if (S.view !== "bot" || S.mode !== h) setView("bot", h, true); }
  else if (h.startsWith("crear/")) {
    const id = h.slice(6);
    if (!S.cb || S.cb.id !== id) api(`/api/v2/custom/${id}`).then((b) => { S.view = null; openCb(b); setView("crear", null, true); }).catch(() => setView("crear", null, true));
    else if (S.view !== "crear") setView("crear", null, true);
  } else if (h === "crear") {
    if (unsavedCb() && S.view === "crear") { if (!confirm(LOSE)) return history.pushState(null, "", `#crear/${S.cb.id}`); S.cb = null; }
    else if (!unsavedCb()) S.cb = null;
    setView("crear", null, true);
  } else if (h.startsWith("ajustes/")) {
    const sec = h.slice(8);
    if (!isSec(sec)) return setView("ajustes", null, true);
    if (S.view === "ajustes") { if (S.setSec !== sec) goSec(sec); }
    else { S.setSec = sec; setView("ajustes", null, true); }
  } else if (["historial", "ajustes", "resumen"].includes(h)) { if (S.view !== h) setView(h, null, true); }
  else if (!S.view) setView("resumen", null, true);
}
window.addEventListener("hashchange", fromHash);

(async function boot() {
  if (document.readyState === "loading") await new Promise((ok) => document.addEventListener("DOMContentLoaded", ok, { once: true }));  // con todos los .js cargados
  renderNotifyBtn();
  S.view = null;
  try { S.ov = await api("/api/v2/overview"); } catch (e) { /* refresh() lo dirá */ }
  if (S.ov) { S.mode = fixedBots()[0] ? fixedBots()[0].mode : null; renderNav(); }
  fromHash();
  setInterval(() => refresh(false), 5000);
})();
