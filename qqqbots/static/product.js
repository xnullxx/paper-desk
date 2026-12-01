"use strict";
// Paper Desk — diario de operaciones, informes, avisos por Discord/correo, acceso desde el móvil, tema claro/oscuro
// y app instalable. Usa las utilidades de app.js ($, S, esc, api, post, money, usd, pct, cls, toast, dayLabel, hm…).

// ------------------------------------------------------------------ tema claro / oscuro
function applyThemeBtn() {
  const light = document.documentElement.dataset.theme === "light";
  $("#themeText").textContent = light ? "Cambiar a tema oscuro" : "Cambiar a tema claro";
  const m = document.querySelector('meta[name="theme-color"]');
  if (m) m.content = light ? "#f4f6fa" : "#0b0d12";
}
$("#btnTheme").addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  localStorage.setItem("pd_theme", next);
  location.reload();  // los gráficos se vuelven a crear con los colores del tema
});
applyThemeBtn();

// ------------------------------------------------------------------ app instalable: basta el manifiesto
// Versiones anteriores instalaban un service worker que podía dejar el panel en "Sin conexión": se quita si sigue ahí.
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.getRegistrations().then((rs) => rs.forEach((r) => r.unregister())).catch(() => { /* nada que quitar */ });
}

// ------------------------------------------------------------------ DIARIO DE OPERACIONES (Historial)
S.jTag = "";
S.jEdit = null;
async function renderJournal() {
  let j;
  try { j = await api("/api/v2/journal" + (S.jTag ? `?tag=${encodeURIComponent(S.jTag)}` : "")); } catch (e) { return; }
  S.journal = j;
  const tagOpts = [`<option value="">todas las etiquetas</option>`, ...[...new Set([...j.all_tags, ...j.tags.map((t) => t.tag)])].sort()
    .map((t) => `<option value="${esc(t)}" ${S.jTag === t ? "selected" : ""} ${t === "(sin etiqueta)" ? "" : "data-noi18n"}>${esc(t)}</option>`)].join("");
  const chips = j.tags.filter((t) => t.n).slice(0, 12).map((t) => `<button class="hchip ${S.jTag === t.tag ? "on" : ""}" data-jtag="${esc(t.tag)}">
    <b ${t.tag === "(sin etiqueta)" ? "" : "data-noi18n"}>${esc(t.tag)}</b> · ${t.n} op. · <span class="${cls(t.pnl)}">${money(t.pnl)}</span> · ${Math.round((t.wins / t.n) * 100)} % ganadoras</button>`).join("");
  const jmax = S.jTag || S.jAll ? j.trades.length : 20;
  const rows = j.trades.slice(0, jmax).map((t) => {
    const key = `${t.mode}:${t.id}`, editing = S.jEdit === key;
    const res = t.status === "closed" ? `<span class="${cls(t.pnl)}">${money(t.pnl)}</span> <span class="muted">(${pct(t.pnl_pct)})</span>` : `<span class="muted">abierta</span>`;
    const main = `<tr class="${editing ? "jediting" : ""}"><td class="mono" data-l="Cuándo">${t.day ? dayLabel(t.day) : "—"} ${hm(t.buy_time)}</td><td data-l="Bot">${esc(t.bot)}</td>
      <td data-l="Operación">${t.side === "CALL" ? "▲" : "▼"} ${fq(t.qty)} ${esc(t.contract)}${t.virtual ? ` <span class="badge">solo aviso</span>` : ""}</td><td class="r mono" data-l="Resultado">${res}</td>
      <td class="jtags" data-l="Etiquetas">${t.tags.map((x) => `<span class="chip" data-noi18n>${esc(x)}</span>`).join(" ")}</td>
      <td class="jnote" data-l="Nota" data-noi18n>${t.note ? esc(t.note) : `<span class="muted">—</span>`}</td>
      <td><button class="btn ghost small" data-jedit="${key}" title="Escribir una nota o poner etiquetas">✎</button></td></tr>`;
    if (!editing) return main;
    return main + `<tr class="jform"><td colspan="7"><div class="jformbox">
      <label class="small muted">Nota: ¿por qué entró? ¿qué aprendiste? (solo la ves tú)</label>
      <textarea class="txt" id="jNote" rows="3" maxlength="2000" placeholder="Por ejemplo: entró justo antes del dato de empleo; el hueco de apertura era enorme…">${esc(t.note)}</textarea>
      <label class="small muted">Etiquetas, separadas por comas (máximo 8)</label>
      <input class="txt" id="jTags" maxlength="200" value="${esc(t.tags.join(", "))}" placeholder="fed, hueco grande, error mío" list="jTagList">
      <datalist id="jTagList">${j.all_tags.map((x) => `<option value="${esc(x)}">`).join("")}</datalist>
      <div class="btnrow"><button class="btn primary small" data-jsave="${key}">Guardar</button><button class="btn ghost small" data-jcancel>Cancelar</button></div>
    </div></td></tr>`;
  }).join("");
  $("#journal").innerHTML = `<div class="cardhead"><h2>Diario de operaciones</h2><span class="muted small">notas y etiquetas para aprender de cada operación</span>
      <div class="spacer"></div><select class="sel" id="jTagSel">${tagOpts}</select></div>
    ${chips ? `<div class="hchips">${chips}</div>` : `<div class="muted small">Pon etiquetas a tus operaciones (✎) y aquí verás cuánto ganas o pierdes con cada una.</div>`}
    <div class="tablewrap"><table class="tbl jtable cardsm"><tr><th>Cuándo</th><th>Bot</th><th>Operación</th><th class="r">Resultado</th><th>Etiquetas</th><th>Nota</th><th></th></tr>
    ${rows || `<tr><td colspan="7" class="empty">Todavía no hay operaciones${S.jTag ? " con esa etiqueta" : ""}.</td></tr>`}</table></div>
    ${j.trades.length > jmax ? `<div class="more"><button class="btn" data-jall>Ver las ${j.trades.length} operaciones</button></div>` : ""}
    ${j.total > j.trades.length ? `<div class="muted small">Se ven las ${j.trades.length} más recientes de ${j.total}.</div>` : ""}`;
}
$("#journal").addEventListener("click", async (e) => {
  const ed = e.target.closest("[data-jedit]"), sv = e.target.closest("[data-jsave]"), tg = e.target.closest("[data-jtag]");
  if (ed) { S.jEdit = S.jEdit === ed.dataset.jedit ? null : ed.dataset.jedit; renderJournal(); return; }
  if (e.target.closest("[data-jall]")) { S.jAll = true; renderJournal(); return; }
  if (e.target.closest("[data-jcancel]")) { S.jEdit = null; renderJournal(); return; }
  if (tg) { S.jTag = S.jTag === tg.dataset.jtag ? "" : tg.dataset.jtag; renderJournal(); return; }
  if (sv) {
    const [mode, id] = sv.dataset.jsave.split(":");
    sv.disabled = true;
    try {
      await post(`/api/v2/journal/${mode}/${id}`, { note: $("#jNote").value, tags: $("#jTags").value });
      S.jEdit = null;
      toast("Guardado en el diario");
    } catch (err) { toast(err.message); sv.disabled = false; return; }
    renderJournal();
  }
});
$("#journal").addEventListener("change", (e) => {
  if (e.target.id === "jTagSel") { S.jTag = e.target.value; renderJournal(); }
});

// ------------------------------------------------------------------ AVISOS POR DISCORD / CORREO E INFORMES (Ajustes)
S.ntEdit = { discord: false, email: false };
S.ntMsg = {};
const ntMsg = (k) => (S.ntMsg[k] ? `<div class="connmsg ${S.ntMsg[k].ok ? "pos" : "neg"}">${esc(S.ntMsg[k].text)}</div>` : "");
async function renderNotifyCard() {
  let a, rep;
  try { [a, rep] = await Promise.all([api("/api/v2/alerts"), api("/api/v2/reports?kind=week")]); } catch (e) { return; }
  const d = a.discord, m = a.email, rs = rep.settings;
  const editD = !d.url || S.ntEdit.discord, editE = !m.ready || S.ntEdit.email;
  const discord = `<div class="connblock"><div class="connhead"><span class="dot ${d.url ? "green" : ""}"></span><b>Discord</b>
      <span class="muted small">opcional · los mismos avisos que Telegram, en un canal tuyo</span></div>
    ${!editD ? `<div class="setrow"><div>Conectado · webhook <span class="mono">${esc(d.url)}</span>${a.errors.discord ? ` · <span class="neg">último error: ${esc(a.errors.discord)}</span>` : ""}</div>
      <div class="btnrow"><button class="btn small" data-nt="discord-edit">Cambiar</button><button class="btn small ghost danger" data-nt="discord-remove">Quitar</button></div></div>` : `
    <ol class="steps small"><li>En Discord, en tu servidor: <b>ajustes del canal → Integraciones → Webhooks → Nuevo webhook</b>.</li>
      <li>Pulsa <b>Copiar URL del webhook</b> y pégala aquí. Se enviará un mensaje de prueba.</li></ol>
    <div class="connform"><input class="txt mono" id="ntDiscord" type="password" placeholder="https://discord.com/api/webhooks/…" autocomplete="off" spellcheck="false">
      <button class="btn primary" data-nt="discord-save">Comprobar y guardar</button>${d.url ? `<button class="btn ghost" data-nt="discord-cancel">Cancelar</button>` : ""}</div>`}
    ${ntMsg("discord")}</div>`;
  const email = `<div class="connblock"><div class="connhead"><span class="dot ${m.ready ? "green" : ""}"></span><b>Correo</b>
      <span class="muted small">opcional · solo lo importante: problemas e informes semanales y mensuales</span></div>
    ${!editE ? `<div class="setrow"><div>Envía desde <b>${esc(m.user)}</b> a <b>${esc(m.to)}</b> (${esc(m.host)}:${esc(m.port)})${a.errors.email ? ` · <span class="neg">último error: ${esc(a.errors.email)}</span>` : ""}</div>
      <div class="btnrow"><button class="btn small" data-nt="email-edit">Cambiar</button><button class="btn small ghost danger" data-nt="email-remove">Quitar</button></div></div>` : `
    <ol class="steps small"><li>Usa una cuenta de correo con SMTP. En <b>Gmail</b>: servidor <span class="mono">smtp.gmail.com</span>, puerto 587 y una
      <b>contraseña de aplicación</b> (Cuenta de Google → Seguridad → Verificación en dos pasos → Contraseñas de aplicaciones), no tu contraseña normal.</li>
      <li>Se envía un correo de prueba antes de guardar. La contraseña se guarda solo en este ordenador (.env).</li></ol>
    <div class="connform grid2">
      <input class="txt mono" id="ntHost" placeholder="smtp.gmail.com" value="${esc(m.host || "")}" spellcheck="false">
      <input class="txt mono" id="ntPort" placeholder="587" value="${esc(m.port || "587")}" inputmode="numeric">
      <input class="txt" id="ntUser" placeholder="tu cuenta (tu@gmail.com)" value="${esc(m.user || "")}" autocomplete="off" spellcheck="false">
      <input class="txt" id="ntPass" type="password" placeholder="${m.password ? "contraseña guardada (déjalo vacío para mantenerla)" : "contraseña de aplicación"}" autocomplete="new-password">
      <input class="txt" id="ntTo" placeholder="enviar a (vacío = a ti mismo)" value="${esc(m.to || "")}" autocomplete="off" spellcheck="false">
      <div class="btnrow"><button class="btn primary" data-nt="email-save">Probar y guardar</button>${m.ready ? `<button class="btn ghost" data-nt="email-cancel">Cancelar</button>` : ""}</div>
    </div>`}
    ${ntMsg("email")}</div>`;
  const reports = `<div class="connblock"><div class="connhead"><span class="dot ${rs.weekly || rs.monthly ? "green" : ""}"></span><b>Informes</b>
      <span class="muted small">resultado de cada bot, operaciones y ganadoras · por Telegram (y Discord/correo si están conectados)</span></div>
    <div class="setrow"><div><b>Informe semanal</b><div class="muted small">Al cierre de la última sesión de la semana.</div></div>
      <span class="tog ${rs.weekly ? "on" : ""}" data-rep="weekly"><span class="sw"></span></span></div>
    <div class="setrow"><div><b>Informe mensual</b><div class="muted small">Al cierre de la última sesión del mes.</div></div>
      <span class="tog ${rs.monthly ? "on" : ""}" data-rep="monthly"><span class="sw"></span></span></div>
    <div class="setrow"><div><b>Esta semana hasta ahora</b><div class="muted small">${esc(rep.name)} · ${rep.n} operaciones · <span class="${cls(rep.total)}">${money(rep.total)}</span></div></div>
      <div class="btnrow"><button class="btn small" data-nt="rep-week">Enviar el semanal ahora</button><button class="btn small" data-nt="rep-month">Enviar el mensual ahora</button></div></div>
    ${ntMsg("rep")}</div>`;
  $("#notifyCard").innerHTML = `<div class="cardhead"><h2>Más avisos e informes</h2><span class="muted small">además de Telegram</span></div>${discord}${email}${reports}`;
}
$("#notifyCard").addEventListener("click", async (e) => {
  const tog = e.target.closest("[data-rep]");
  if (tog) {
    try { await post("/api/v2/reports/settings", { [tog.dataset.rep]: !tog.classList.contains("on") }); } catch (err) { toast(err.message); }
    return renderNotifyCard();
  }
  const el = e.target.closest("[data-nt]");
  if (!el) return;
  const act = el.dataset.nt, key = act.split("-")[0];
  const say = (ok, text) => { S.ntMsg[key] = { ok, text }; };
  if (act.endsWith("-edit")) { S.ntEdit[key] = true; S.ntMsg[key] = null; return renderNotifyCard(); }
  if (act.endsWith("-cancel")) { S.ntEdit[key] = false; S.ntMsg[key] = null; return renderNotifyCard(); }
  if (act.endsWith("-remove") && !confirm(key === "discord" ? "¿Quitar Discord?" : "¿Quitar el correo? Se borran también la contraseña y el servidor guardados.")) return;
  const keep = ["#ntDiscord", "#ntHost", "#ntPort", "#ntUser", "#ntTo"].map((s) => [s, $(s) ? $(s).value : null]);
  el.disabled = true;
  el.textContent = "Comprobando…";
  try {
    if (act === "discord-save") { await post("/api/v2/alerts/discord", { url: $("#ntDiscord").value }); S.ntEdit.discord = false; say(true, "Conectado: mira el canal de Discord, te ha llegado un mensaje de prueba."); }
    else if (act === "discord-remove") { await post("/api/v2/alerts/discord", { url: "" }); say(true, "Discord quitado."); }
    else if (act === "email-save") {
      await post("/api/v2/alerts/email", { host: $("#ntHost").value, port: $("#ntPort").value, user: $("#ntUser").value, password: $("#ntPass").value, to: $("#ntTo").value });
      S.ntEdit.email = false; say(true, "Correo conectado: te ha llegado un correo de prueba.");
    } else if (act === "email-remove") { await post("/api/v2/alerts/email", { remove: true }); say(true, "Correo quitado."); }
    else if (act === "rep-week" || act === "rep-month") { await post("/api/v2/reports/send", { kind: act === "rep-week" ? "week" : "month" }); say(true, "Informe enviado."); }
  } catch (err) {
    say(false, err.message);
    await renderNotifyCard();
    keep.forEach(([s, v]) => { if ($(s) && v != null) $(s).value = v; });
    return;
  }
  renderNotifyCard();
});

// ------------------------------------------------------------------ ACCESO DESDE EL MÓVIL (Ajustes)
async function renderRemoteCard() {
  let r;
  try { r = await api("/api/v2/remote"); } catch (e) { return; }
  const url = (ip) => `http://${ip}:${r.port}`;
  let body;
  if (!r.local) {
    body = `<div class="setrow"><div>Estás conectado desde otro dispositivo. El acceso solo se puede cambiar en el ordenador donde corre el programa.</div></div>`;
  } else {
    const ips = r.ips || [];
    body = `<div class="setrow"><div><b>Abrir el panel desde el móvil (misma Wi-Fi)</b><div class="muted small">Apagado: el panel solo se abre en este ordenador. Encendido: otros dispositivos de tu red pueden entrar <b>con un código de acceso</b>. Este ordenador nunca lo necesita.</div></div>
      <span class="tog ${r.enabled ? "on" : ""}" data-remote="toggle"><span class="sw"></span></span></div>
    ${r.enabled && !r.listening ? `<div class="connmsg neg">Falta un paso: cierra el programa y vuelve a abrirlo para que el panel escuche en la red. La primera vez Windows puede preguntar si permites el acceso de Python a la red: acepta solo «redes privadas».</div>` : ""}
    ${r.enabled && r.token ? `<div class="setrow"><div><b>Cómo entrar</b><div class="muted small">En el móvil, abre ${ips.length ? ips.map((ip) => `<span class="mono">${esc(url(ip))}</span>`).join(" o ") : "la IP de este ordenador con el puerto " + r.port}
        y escribe el código. Luego, en el menú del navegador, «Añadir a pantalla de inicio» para tenerlo como una app.</div></div></div>
      <div class="setrow"><div><b>Código de acceso</b><div class="muted small">Trátalo como una contraseña. Si cambias el código, los dispositivos conectados tendrán que volver a entrar.</div></div>
        <div class="btnrow"><span class="mono codebox" id="rmCode">${esc(r.token)}</span><button class="btn small" data-remote="copy">Copiar</button><button class="btn small" data-remote="rotate">Cambiar código</button></div></div>` : ""}
    <div class="muted small">Fuera de casa: usa una VPN como <b>Tailscale</b> (gratis) en el ordenador y en el móvil. <b>No abras el puerto en el router</b>: el panel va sin cifrar (http) y controla tus bots.</div>`;
  }
  $("#remoteCard").innerHTML = `<div class="cardhead"><h2>Acceso desde el móvil</h2><span class="muted small">el panel en otros dispositivos de tu red</span></div>${body}`;
}
$("#remoteCard").addEventListener("click", async (e) => {
  const el = e.target.closest("[data-remote]");
  if (!el) return;
  const act = el.dataset.remote;
  try {
    if (act === "toggle") {
      const on = !el.classList.contains("on");
      if (on && !confirm("¿Permitir abrir el panel desde otros dispositivos de tu red (con código de acceso)?")) return;
      await post("/api/v2/remote", { enabled: on });
    } else if (act === "rotate") {
      if (!confirm("¿Cambiar el código? Los dispositivos conectados tendrán que volver a entrar.")) return;
      await post("/api/v2/remote", { rotate: true });
    } else if (act === "copy") {
      await navigator.clipboard.writeText($("#rmCode").textContent);
      return toast("Código copiado");
    }
  } catch (err) { return toast(err.message); }
  renderRemoteCard();
});

async function renderProduct() {
  await Promise.all([renderNotifyCard(), renderRemoteCard()]);
}
