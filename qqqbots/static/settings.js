"use strict";
// Paper Desk — Ajustes por secciones: menú con el estado de cada una, buscador, bots y apariencia. Cada sección tiene su
// dirección (#ajustes/riesgo). Las tarjetas las pintan conn.js, ops.js y product.js.

const SETSECS = [["conexiones", "Conexiones"], ["bots", "Bots"], ["riesgo", "Riesgo"], ["avisos", "Avisos e informes"], ["programa", "Programa"],
  ["movil", "Acceso desde el móvil"], ["apariencia", "Apariencia"]];
const isSec = (s) => SETSECS.some(([k]) => k === s);
S.setSec = isSec(localStorage.getItem("pd_setsec")) ? localStorage.getItem("pd_setsec") : "conexiones";

// [sección, fila (data-s), título, otras palabras para encontrarlo]
const SETS = [
  ["conexiones", "alpaca", "Alpaca", "claves api key cuenta paper broker secreto"], ["conexiones", "telegram", "Telegram", "token bot chat mensajes movil"],
  ["conexiones", "broker", "Bróker", "tradier simulado local ordenes cuenta broker"], ["conexiones", "fred", "Calendario de eventos", "fred ipc empleo resultados inflacion earnings cpi jobs"],
  ["bots", "bot-paused", "Operando", "pausa pausar reanudar parar bots pause"], ["bots", "bot-compound", "Reinvertir ganancias", "interes compuesto compound"],
  ["bots", "bot-signals", "Solo avisar (no operar)", "señales virtual signals"], ["bots", "bot-capital", "Capital inicial", "dinero invertir money"],
  ["bots", "bot-strategy", "Estrategia", "configurar reglas stop horas simular rules"],
  ["riesgo", "max_daily_loss", "Pérdida máxima del día", "limite riesgo stop diario loss"], ["riesgo", "max_weekly_loss", "Pérdida máxima de la semana", "limite semanal weekly loss"], ["riesgo", "max_monthly_loss", "Pérdida máxima del mes", "limite mensual monthly loss"], ["riesgo", "same_bet", "Apuestas repetidas", "correlacion mismo mercado same bet"], ["riesgo", "drift_pct", "Pausar un bot que se aleja de su simulación", "desviacion drift"], ["riesgo", "allocation", "Cómo repartir", "reparto dinero capital allocation"],
  ["bots", "bot-limits", "Límites de pérdida de este bot", "limite diario semanal mensual bot loss"], ["riesgo", "max_exposure", "Dinero invertido a la vez, como máximo", "exposicion limite exposure"],
  ["riesgo", "server_stops", "Dejar también el stop puesto en Alpaca", "orden stop servidor apagado server"],
  ["avisos", "browser", "Avisos en este navegador", "sonido notificaciones ventana sound"], ["avisos", "discord", "Discord", "webhook canal"],
  ["avisos", "push", "Avisos push en el móvil", "ntfy telefono notificacion sin telegram phone"], ["avisos", "email", "Correo", "smtp gmail mail email"], ["avisos", "reports", "Informes", "semanal mensual resumen weekly monthly"],
  ["avisos", "tgcmds", "Desde Telegram", "comandos estado pausa cerrar commands"],
  ["programa", "state", "Estado", "parado marcha version supervisor engine status"], ["programa", "update", "Actualizar", "version nueva actualizacion volver anterior rollback upgrade"], ["programa", "quit", "Cerrar Paper Desk", "apagar parar salir cerrar programa quit stop"], ["programa", "autostart", "Arrancar solo al encender el ordenador", "inicio windows automatico supervisor startup"],
  ["programa", "backups", "Copias de seguridad", "backup restaurar guardar recuperar restore"], ["programa", "logs", "Registro del programa", "log errores fallos"],
  ["movil", "secure", "Acceso seguro con Tailscale", "fuera de casa https cifrado vpn remoto internet secure"], ["movil", "remote", "Abrir el panel desde el móvil (misma Wi-Fi)", "telefono wifi codigo acceso remoto tailscale vpn phone"],
  ["apariencia", "theme", "Tema", "oscuro claro color dark light"], ["apariencia", "tz", "Hora que se enseña", "zona horaria local nueva york time zone"], ["avisos", "notifylang", "Idioma de los avisos", "ingles español telegram informes english"], ["apariencia", "lang", "Idioma", "ingles español english language"],
];

// Pinta sin perder el foco del teclado (vuelve a la misma fila)
function paint(el, html) {
  const a = document.activeElement, row = a && el.contains(a) ? a.closest("[data-s]") : null, key = row && row.dataset.s, tag = a && a.tagName;
  el.innerHTML = html;
  if (key) { const x = el.querySelector(`[data-s="${CSS.escape(key)}"] ${tag}`); if (x) x.focus({ preventScroll: true }); }
}
// ¿hay algo escrito y sin guardar en esta tarjeta? (no se repinta sola)
const halfTyped = (el) => [...el.querySelectorAll("input, textarea")].some((x) => x.type !== "checkbox" && x.value !== x.defaultValue);
const engineDown = () => { const m = S.ov.market; return !m.updated || Date.parse(S.ov.now) - Date.parse(m.updated) > 90000; };

async function loadSetInfo() {
  const [o, r] = await Promise.all([api("/api/v2/ops").catch(() => null), api("/api/v2/remote").catch(() => null)]);
  if (o) S.ops = o;
  if (r) S.remote = r;
}
async function renderAjustes() {
  showSec();
  await loadSetInfo();
  renderSetMenu();
  await renderSec();
}
function showSec() {
  for (const [k] of SETSECS) $("#s-" + k).hidden = k !== S.setSec;
  renderSetMenu();
}
async function renderSec() {
  const idle = (id) => !halfTyped($(id));
  if (S.setSec === "conexiones") { if (idle("#conn")) await renderConn(); if (idle("#brokerCard")) await renderBroker(); }
  else if (S.setSec === "bots" && idle("#setGrid")) renderSetBots();
  else if (S.setSec === "riesgo") { if (idle("#riskCard")) renderRisk(); await renderAlloc(); }
  else if (S.setSec === "avisos") { renderBrowserAlerts(); if (idle("#notifyCard")) await renderNotifyCard(); }
  else if (S.setSec === "programa") { await renderSys(); await renderUpdate(); }
  else if (S.setSec === "movil") { await renderRemoteCard(); await renderSecure(); }
  else if (S.setSec === "apariencia") renderLook();
}
function goSec(sec, row) {
  if (!isSec(sec)) return;
  S.setSec = sec;
  S.setRow = row || null;
  localStorage.setItem("pd_setsec", sec);
  if (S.view !== "ajustes") return setView("ajustes");
  goHash(`#ajustes/${sec}`);
  showSec();
  window.scrollTo(0, 0);
  renderSec().then(flashRow);
}
// lleva a la fila buscada y la marca un momento
function flashRow() {
  const el = S.setRow && document.querySelector(`#s-${S.setSec} [data-s^="${CSS.escape(S.setRow)}"]`);
  S.setRow = null;
  if (!el) return;
  el.scrollIntoView({ block: "center" });
  el.classList.add("flash");
  setTimeout(() => el.classList.remove("flash"), 2200);
}

// ------------------------------------------------------------------ menú y buscador
function secState(sec) {  // [color, texto]
  const su = S.ov && S.ov.setup, o = S.ops, bots = S.ov ? S.ov.bots : [];
  if (sec === "conexiones" && su) return !su.alpaca.configured ? ["red", "falta Alpaca"] : !su.telegram.ready ? ["green", "sin Telegram"] : ["green", "todo conectado"];
  if (sec === "bots") {
    if (unsavedCfg()) return ["yellow", "cambios sin guardar"];
    const off = bots.filter((b) => b.settings.paused).length;
    return off ? ["yellow", `${off} en pausa`] : bots.length ? ["green", `${bots.length} operando`] : ["", "ninguno"];
  }
  if (sec === "riesgo" && o) return o.tripped ? ["red", "límite alcanzado hoy"] : (o.tripped_periods || []).length ? ["red", "límite alcanzado"] : o.risk.max_daily_loss || o.risk.max_weekly_loss || o.risk.max_monthly_loss || o.risk.max_exposure ? ["green", "con límites"] : ["yellow", "sin límites"];
  if (sec === "avisos" && su) return su.telegram.ready ? ["green", "por Telegram"] : S.notify ? ["green", "en el navegador"] : ["yellow", "sin avisos"];
  if (sec === "programa" && S.ov) return engineDown() ? ["red", "parado"] : o && !o.supervised ? ["yellow", "sin supervisor"] : o && !o.autostart.on ? ["yellow", "sin arranque automático"] : ["green", "en marcha"];
  if (sec === "movil" && S.remote) return S.remote.enabled ? ["green", "activado"] : ["", "apagado"];
  if (sec === "apariencia") return ["", `${{ dark: "oscuro", light: "claro", auto: "como el sistema" }[themePref()]} · ${I18N_LANG === "en" ? "English" : "español"}`];
  return ["", ""];
}
function renderSetMenu() {
  if (!S.ov) return;
  const html = SETSECS.map(([k, l]) => {
    const [c, t] = secState(k);
    return `<button data-sec="${k}" class="${S.setSec === k ? "on" : ""}" ${S.setSec === k ? `aria-current="page"` : ""}><span class="dot ${c}"></span><span class="sname">${l}</span><span class="sstat">${t}</span></button>`;
  }).join("");
  if (S.setMenuHtml === html) return;
  S.setMenuHtml = html;
  const had = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.sec;
  $("#setMenu").innerHTML = html;
  const on = $("#setMenu .on");
  if (had) { const x = $(`#setMenu [data-sec="${had}"]`); if (x) x.focus({ preventScroll: true }); }
  if (on && innerWidth <= 900) $("#setMenu").scrollLeft = on.offsetLeft - 20;
}
$("#setMenu").addEventListener("click", (e) => { const b = e.target.closest("[data-sec]"); if (b) goSec(b.dataset.sec); });

const plain = (s) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
function setFind() {
  const q = plain($("#setQ").value.trim()), box = $("#setHits");
  box.hidden = !q;
  if (!q) return;
  const name = Object.fromEntries(SETSECS), words = q.split(/\s+/);
  const hits = SETS.filter(([sec, , title, extra]) => { const t = plain([title, i18nTr(title), name[sec], i18nTr(name[sec]), extra].join(" ")); return words.every((w) => t.includes(w)); });
  box.innerHTML = hits.length ? hits.slice(0, 8).map(([sec, row, title]) => `<button class="popitem" data-hit="${sec}/${row}"><span class="grow"><span>${esc(title)}</span><br><span class="muted small">${name[sec]}</span></span></button>`).join("")
    : `<div class="popitem muted">No hay ningún ajuste con esas palabras.</div>`;
}
$("#setQ").addEventListener("input", setFind);
$("#setQ").addEventListener("keydown", (e) => {
  if (e.key === "Escape") { e.target.value = ""; setFind(); }
  if (e.key === "Enter") { const b = $("#setHits [data-hit]"); if (b && !$("#setHits").hidden) b.click(); }
});
$("#setHits").addEventListener("click", (e) => {
  const b = e.target.closest("[data-hit]");
  if (!b) return;
  const [sec, row] = b.dataset.hit.split("/");
  $("#setQ").value = "";
  setFind();
  goSec(sec, row);
});
document.addEventListener("click", (e) => { if (!e.target.closest("#setSearch")) $("#setHits").hidden = true; });

// ------------------------------------------------------------------ BOTS
function renderSetBots() {
  const bots = S.ov.bots, off = bots.filter((b) => b.settings.paused).length;
  $("#setBotsHead").innerHTML = `<h2>Bots en marcha</h2><span class="muted small">cada uno con su propio dinero</span><div class="spacer"></div>
    <button class="btn small" data-allbots="pause" ${off === bots.length ? "disabled" : ""}>Pausar todos</button><button class="btn small" data-allbots="resume" ${off ? "" : "disabled"}>Reanudar todos</button>`;
  paint($("#setGrid"), bots.map((b) => {
    const row = (id, title, help, ctl) => `<div class="setrow" data-s="${id}:${esc(b.mode)}"><div><b>${title}</b><div class="muted small">${help}</div></div>${ctl}</div>`;
    const sw = (key, on, label) => tog(on, `data-set="${key}" data-mode="${esc(b.mode)}" data-v="${b.settings[key]}"`, label);
    return `<article class="bot" style="--c:${b.color}">
    <div class="bothead"><span class="sw"></span><h3 data-noi18n>${esc(b.name)}</h3><span class="tag">${INDEX[b.und] || esc(b.und)}${b.bull ? ` · ${esc(b.bull)}${b.bear ? ` / ${esc(b.bear)}` : ""}` : ""}</span>${b.kind === "custom" ? `<span class="badge">creado por ti</span>` : ""}</div>
    <div>${row("bot-paused", "Operando", "Apagado = en pausa: no abre operaciones nuevas (si tiene una abierta, la sigue gestionando).", sw("paused", !b.settings.paused, "Operando"))}
    ${row("bot-compound", "Reinvertir ganancias", "Cada día opera con el capital inicial más todo lo ganado o perdido. Apagado: siempre con el capital inicial.", sw("compound", b.settings.compound, "Reinvertir ganancias"))}
    ${row("bot-signals", "Solo avisar (no operar)", "Decide exactamente igual pero no envía órdenes: te avisa por Telegram de cada compra y venta que haría, para operar a mano o vigilarlo antes de dejarle el dinero. Sus operaciones salen como virtuales.", sw("signals_only", b.settings.signals_only, "Solo avisar (no operar)"))}
    ${row("bot-capital", "Capital inicial", `Ahora opera con ${usd(b.capital_now)}${b.settings.compound ? " (inicial + resultado acumulado)" : ""}.`, `<span class="numwrap"><input class="num" type="number" min="10" max="1000000" step="10" value="${b.settings.capital}" data-capnum="${esc(b.mode)}" aria-label="Capital inicial"><span class="muted">$</span></span>`)}
    ${botLimits(b)}
    ${b.kind === "custom" ? row("bot-strategy", "Reglas", "Este bot lo creaste tú: sus reglas se cambian en su editor.", `<a class="btn" href="#crear/${esc(b.mode)}">Editar reglas</a>`)
      : `<div class="setrow" data-s="bot-strategy:${esc(b.mode)}"><div><b>Estrategia</b> ${b.cfg_changed ? `<span class="badge custom">personalizada</span>` : `<span class="badge">por defecto</span>`}<div class="muted small">${esc(b.rules)}</div></div>
        <button class="btn primary" data-cf-open="${esc(b.mode)}">Configurar estrategia</button></div>`}</div>
  </article>`;
  }).join("") || `<div class="card muted">Todavía no hay bots en marcha.</div>`);
}
$("#setGrid").addEventListener("change", async (e) => {
  const el = e.target.closest("[data-capnum]");
  if (!el) return;
  const v = typedNumber(el), now = +el.defaultValue;
  if (v !== null && v !== now && confirm(`¿Cambiar el capital inicial a ${usd(v)}? Se aplica desde el día siguiente.`)) {
    try { await post(`/api/desk?mode=${el.dataset.capnum}`, { capital: v }); toast("Capital guardado."); el.defaultValue = v; }
    catch (err) { toast("No se pudo: " + err.message, 8000, true); }
  }
  el.value = el.defaultValue;
  refresh(true);
});
$("#setBotsHead").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-allbots]");
  if (!b) return;
  const act = b.dataset.allbots, list = S.ov.bots.filter((x) => x.settings.paused === (act === "resume"));
  if (!confirm(act === "pause" ? "¿Pausar todos los bots? No abrirán operaciones nuevas; las que estén abiertas se siguen gestionando." : "¿Reanudar todos los bots? Volverán a abrir operaciones.")) return;
  b.disabled = true;
  const bad = [];
  for (const x of list) { try { await post(`/api/control?mode=${x.mode}`, { action: act }); } catch (err) { bad.push(x.name); } }
  if (bad.length) toast(`No se pudo con: ${bad.join(", ")}.`, 15000, true);
  else toast(act === "pause" ? "Todos los bots en pausa." : "Todos los bots vuelven a operar.");
  refresh(true);
});

// ------------------------------------------------------------------ AVISOS DEL NAVEGADOR Y APARIENCIA
function renderBrowserAlerts() {
  const perm = "Notification" in window ? Notification.permission : "none";
  const note = !S.notify ? "" : perm === "denied" ? `<div class="warnc small">Este navegador tiene bloqueadas las ventanas emergentes de esta página: solo sonará. Se cambia en el candado de la barra de direcciones.</div>`
    : perm === "default" ? `<div class="warnc small">Falta dar permiso al navegador para las ventanas emergentes: apágalo y vuelve a encenderlo.</div>` : "";
  paint($("#browserCard"), `<div class="cardhead"><h2>En este navegador</h2></div>
    <div class="setrow" data-s="browser"><div><b>Avisos en este navegador</b><div class="muted small">Sonido y ventana emergente en cada compra, venta o problema. Telegram avisa siempre.</div>${note}</div>
    <span class="btnrow">${S.notify ? `<button class="btn small" data-beep>Probar</button>` : ""}${tog(S.notify, "data-notify", "Avisos en este navegador")}</span></div>`);
}
$("#browserCard").addEventListener("click", async (e) => {
  if (e.target.closest("[data-beep]")) return notify("Paper Desk", "Así te llegarán los avisos.", true);
  if (e.target.closest("[data-notify]")) { await toggleNotify(); renderBrowserAlerts(); renderSetMenu(); }
});
const themePref = () => localStorage.getItem("pd_theme") || "dark";
function renderLook() {
  const seg = (attr, now, opts) => `<div class="seg">${opts.map(([v, l]) => `<button class="${v === now ? "on" : ""}" aria-pressed="${v === now}" ${attr}="${v}" ${attr === "data-lang" ? "data-noi18n" : ""}>${l}</button>`).join("")}</div>`;
  paint($("#lookCard"), `<div class="cardhead"><h2>Apariencia</h2><span class="muted small">solo en este navegador</span></div>
    <div class="setrow" data-s="theme"><div><b>Tema</b><div class="muted small">«Como el sistema» usa el claro u oscuro de tu ordenador o móvil.</div></div>${seg("data-theme-set", themePref(), [["dark", "Oscuro"], ["light", "Claro"], ["auto", "Como el sistema"]])}</div>
    <div class="setrow" data-s="tz"><div><b>Hora que se enseña</b><div class="muted small">La bolsa va con la hora de Nueva York. Con «mi hora» el panel enseña la tuya; lo que se configura (horas de comprobación, horarios) sigue en Nueva York.</div><div class="small">${zoneMin(TZ_LOCAL, new Date()) === zoneMin("America/New_York", new Date()) ? "Ahora mismo tu hora y la de Nueva York son la misma." : `<span>Las 9:30 de Nueva York son las</span> <b>${mmhh(570 + zoneMin(TZ_LOCAL, new Date()) - zoneMin("America/New_York", new Date()))}</b> <span>tuyas.</span>`}</div></div>${seg("data-tz-set", tzLocalOn() ? "local" : "ny", [["ny", "Nueva York"], ["local", "Mi hora"]])}</div>
    <div class="setrow" data-s="lang"><div><b>Idioma</b><div class="muted small">El del panel. El de los avisos se elige en «Avisos e informes».</div></div>${seg("data-lang", I18N_LANG, [["es", "Español"], ["en", "English"]])}</div>`);
}
$("#lookCard").addEventListener("click", (e) => {
  const t = e.target.closest("[data-theme-set]"), l = e.target.closest("[data-lang]"), z = e.target.closest("[data-tz-set]");
  if (z && (z.dataset.tzSet === "local") !== tzLocalOn()) { localStorage.setItem("pd_tz", z.dataset.tzSet); location.reload(); }
  if (t && t.dataset.themeSet !== themePref()) { localStorage.setItem("pd_theme", t.dataset.themeSet); location.reload(); }
  if (l && l.dataset.lang !== I18N_LANG) { localStorage.setItem("pd_lang", l.dataset.lang); location.reload(); }
});
