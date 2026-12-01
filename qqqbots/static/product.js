"use strict";
// Paper Desk — informes, avisos por Discord/correo, acceso desde el móvil, tema claro/oscuro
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

// ------------------------------------------------------------------ AVISOS POR DISCORD / CORREO E INFORMES (Ajustes)
S.ntEdit = { discord: false, email: false, push: false };
S.ntMsg = {};
const ntMsg = (k) => (S.ntMsg[k] ? `<div class="connmsg ${S.ntMsg[k].ok ? "pos" : "neg"}">${esc(S.ntMsg[k].text)}</div>` : "");
async function renderNotifyCard() {
  let a, rep, nl;
  try { [a, rep, nl] = await Promise.all([api("/api/v2/alerts"), api("/api/v2/reports?kind=week"), api("/api/v2/notify-lang")]); } catch (e) { return; }
  const d = a.discord, m = a.email, rs = rep.settings;
  const editD = !d.url || S.ntEdit.discord, editE = !m.ready || S.ntEdit.email;
  const discord = `<div class="connblock" data-s="discord"><div class="connhead"><span class="dot ${d.url ? "green" : ""}"></span><b>Discord</b>
      <span class="muted small">opcional · los mismos avisos que Telegram, en un canal tuyo</span></div>
    ${!editD ? `<div class="setrow"><div>Conectado · webhook <span class="mono">${esc(d.url)}</span>${a.errors.discord ? ` · <span class="neg">último error: ${esc(a.errors.discord)}</span>` : ""}</div>
      <div class="btnrow"><button class="btn small" data-nt="discord-edit">Cambiar</button><button class="btn small ghost danger" data-nt="discord-remove">Quitar</button></div></div>` : `
    <ol class="steps small"><li>En Discord, en tu servidor: <b>ajustes del canal → Integraciones → Webhooks → Nuevo webhook</b>.</li>
      <li>Pulsa <b>Copiar URL del webhook</b> y pégala aquí. Se enviará un mensaje de prueba.</li></ol>
    <div class="connform"><input class="txt mono" id="ntDiscord" type="password" placeholder="https://discord.com/api/webhooks/…" autocomplete="off" spellcheck="false">
      <button class="btn primary" data-nt="discord-save">Comprobar y guardar</button>${d.url ? `<button class="btn ghost" data-nt="discord-cancel">Cancelar</button>` : ""}</div>`}
    ${ntMsg("discord")}</div>`;
  const pu = a.push, editP = !pu.topic || S.ntEdit.push;
  const push = `<div class="connblock" data-s="push"><div class="connhead"><span class="dot ${pu.topic ? "green" : ""}"></span><b>Avisos push en el móvil</b>
      <span class="muted small">opcional · los mismos avisos que Telegram, con la app gratuita ntfy (Android y iPhone, sin cuenta)</span></div>
    ${!editP ? `<div class="setrow"><div>Conectado · canal <span class="mono" data-noi18n>${esc(pu.topic)}</span> en <span class="mono">${esc(pu.server)}</span>${a.errors.push ? ` · <span class="neg">último error: ${esc(a.errors.push)}</span>` : ""}</div>
      <div class="btnrow"><button class="btn small" data-nt="push-edit">Cambiar</button><button class="btn small ghost danger" data-nt="push-remove">Quitar</button></div></div>` : `
    <ol class="steps small"><li>Instala <b>ntfy</b> en el móvil (Play Store o App Store).</li>
      <li>Pulsa <b>Crear canal</b>: sale un nombre largo que no se puede adivinar. En ntfy pulsa <b>+</b> y escribe ese mismo nombre.</li>
      <li>Pulsa <b>Enviar prueba y guardar</b>. El nombre del canal es como una contraseña: quien lo sepa puede leer los avisos, así que no lo compartas. Los avisos pasan por el servidor de ntfy (puedes poner otro tuyo).</li></ol>
    <div class="connform"><input class="txt mono" id="ntTopic" aria-label="Canal de ntfy" placeholder="paperdesk-…" value="${esc(pu.topic || "")}" autocomplete="off" spellcheck="false"><button class="btn" data-nt="push-new">Crear canal</button></div>
    <div class="connform" style="margin-top:8px"><input class="txt mono" id="ntServer" aria-label="Servidor de ntfy" value="${esc(pu.server)}" spellcheck="false">
      <button class="btn primary" data-nt="push-save">Enviar prueba y guardar</button>${pu.topic ? `<button class="btn ghost" data-nt="push-cancel">Cancelar</button>` : ""}</div>`}
    ${ntMsg("push")}</div>`;
  const email = `<div class="connblock" data-s="email"><div class="connhead"><span class="dot ${m.ready ? "green" : ""}"></span><b>Correo</b>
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
  const reports = `<div class="connblock" data-s="reports"><div class="connhead"><span class="dot ${rs.weekly || rs.monthly ? "green" : ""}"></span><b>Informes</b>
      <span class="muted small">resultado de cada bot, operaciones y ganadoras · por Telegram (y Discord, push o correo si están conectados)</span></div>
    <div class="setrow" data-s="notifylang"><div><b>Idioma de los avisos</b><div class="muted small">El de Telegram, Discord, correo, push e informes.</div></div>
      <div class="seg" role="group" aria-label="Idioma de los avisos" data-noi18n>${[["es", "Español"], ["en", "English"]].map(([k, l]) => `<button class="${nl.lang === k ? "on" : ""}" data-nlang="${k}">${l}</button>`).join("")}</div></div>
    <div class="setrow"><div><b>Informe semanal</b><div class="muted small">Al cierre de la última sesión de la semana.</div></div>
      ${tog(rs.weekly, `data-rep="weekly"`, "Informe semanal")}</div>
    <div class="setrow"><div><b>Informe mensual</b><div class="muted small">Al cierre de la última sesión del mes.</div></div>
      ${tog(rs.monthly, `data-rep="monthly"`, "Informe mensual")}</div>
    <div class="setrow"><div><b>Esta semana hasta ahora</b><div class="muted small">${esc(rep.name)} · ${rep.n} operaciones · <span class="${cls(rep.total)}">${money(rep.total)}</span></div></div>
      <div class="btnrow"><button class="btn small" data-nt="rep-week">Enviar el semanal ahora</button><button class="btn small" data-nt="rep-month">Enviar el mensual ahora</button></div></div>
    ${ntMsg("rep")}</div>`;
  $("#notifyCard").innerHTML = `<div class="cardhead"><h2>Más avisos e informes</h2><span class="muted small">además de Telegram</span></div>${discord}${push}${email}${reports}`;
}
$("#notifyCard").addEventListener("click", async (e) => {
  const nlang = e.target.closest("[data-nlang]");
  if (nlang) {
    try { await post("/api/v2/notify-lang", { lang: nlang.dataset.nlang }); } catch (err) { toast(err.message, 8000, true); }
    return renderNotifyCard();
  }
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
  if (act.endsWith("-remove") && !confirm(key === "discord" ? "¿Quitar Discord?" : key === "push" ? "¿Quitar los avisos push?" : "¿Quitar el correo? Se borran también la contraseña y el servidor guardados.")) return;
  const keep = ["#ntDiscord", "#ntHost", "#ntPort", "#ntUser", "#ntTo", "#ntTopic", "#ntServer"].map((s) => [s, $(s) ? $(s).value : null]);
  if (act === "push-new") {
    try { $("#ntTopic").value = (await post("/api/v2/alerts/push/new", {})).topic; } catch (err) { toast(err.message, 8000, true); }
    return;
  }
  el.disabled = true;
  el.textContent = "Comprobando…";
  try {
    if (act === "push-save") { await post("/api/v2/alerts/push", { topic: $("#ntTopic").value, server: $("#ntServer").value }); S.ntEdit.push = false; say(true, "Conectado: te ha llegado un aviso de prueba al móvil."); }
    else if (act === "push-remove") { await post("/api/v2/alerts/push", { topic: "" }); say(true, "Avisos push quitados."); }
    else if (act === "discord-save") { await post("/api/v2/alerts/discord", { url: $("#ntDiscord").value }); S.ntEdit.discord = false; say(true, "Conectado: mira el canal de Discord, te ha llegado un mensaje de prueba."); }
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
  try { r = S.remote = await api("/api/v2/remote"); } catch (e) { return; }
  renderSetMenu();
  const url = (ip) => `http://${ip}:${r.port}`;
  let body;
  if (!r.local) {
    body = `<div class="setrow"><div>Estás conectado desde otro dispositivo. El acceso solo se puede cambiar en el ordenador donde corre el programa.</div></div>`;
  } else {
    const ips = r.ips || [];
    body = `<div class="setrow" data-s="remote"><div><b>Abrir el panel desde el móvil (misma Wi-Fi)</b><div class="muted small">Apagado: el panel solo se abre en este ordenador. Encendido: otros dispositivos de tu red pueden entrar <b>con un código de acceso</b>. Este ordenador nunca lo necesita.</div></div>
      ${tog(r.enabled, `data-remote="toggle"`, "Abrir el panel desde el móvil (misma Wi-Fi)")}</div>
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
