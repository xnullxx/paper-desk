"use strict";
// Paper Desk — actualizar y cerrar el programa (Ajustes → Programa), acceso seguro desde fuera (Ajustes → Móvil) y bróker
// (Ajustes → Conexiones).

// ------------------------------------------------------------------ ACTUALIZAR Y CERRAR
S.upd = { msg: null, busy: false };
async function renderUpdate() {
  const box = $("#updCard");
  let u;
  try { u = await api("/api/v2/update"); } catch (e) { return; }
  const f = u.found, st = u.state;
  const past = st && st.state === "vuelta" ? `<div class="connmsg neg">La versión ${esc(st.to)} se deshizo (${esc(st.why || "")}): estás otra vez en la ${esc(u.current)}.</div>`
    : st && st.state === "ok" && st.to === u.current ? `<div class="muted small">Actualizado de la ${esc(st.from)} a la ${esc(st.to)} el ${dayLabel(st.at.slice(0, 10))}.</div>`
    : st && ["puesta", "prueba"].includes(st.state) ? `<div class="connmsg">La versión ${esc(st.to)} está a prueba: si se cae al arrancar, vuelve sola a la ${esc(st.from)}.</div>` : "";
  paint(box, `<div class="cardhead"><h2>Versión y cierre</h2><span class="muted small">Paper Desk ${esc(u.current)}</span></div>
    <div class="setrow" data-s="update"><div><b>Actualizar</b><div class="muted small">Busca una versión nueva en GitHub solo cuando lo pulsas. Antes de cambiar nada guarda tus datos y la versión actual; si la nueva no funciona en este ordenador, vuelve atrás sola.</div>
      ${u.blocked ? `<div class="small">${esc(u.blocked)}</div>` : ""}${past}
      ${f && !f.newer ? `<div class="connmsg pos">Ya tienes la última versión (${esc(f.latest)}).</div>` : ""}
      ${f && f.newer ? `<div class="updnew"><b>Hay una versión nueva: ${esc(f.latest)}</b> <span class="muted small">${esc(f.published)}</span><pre class="logbox updnotes" data-noi18n>${esc(f.notes || "")}</pre></div>` : ""}
      ${S.upd.msg ? `<div class="connmsg ${S.upd.msg.ok ? "pos" : "neg"}">${esc(S.upd.msg.text)}</div>` : ""}</div>
      <div class="btnrow">${f && f.newer && !u.blocked ? `<button class="btn small primary" data-upd="apply" data-v="${esc(f.latest)}" ${S.upd.busy ? "disabled" : ""}>${S.upd.busy ? "Actualizando…" : "Actualizar ahora"}</button>` : ""}<button class="btn small" data-upd="check" ${S.upd.busy ? "disabled" : ""}>Buscar actualizaciones</button></div></div>
    ${u.rollback ? `<div class="setrow"><div><b>Volver a la versión anterior</b><div class="muted small">Pone otra vez la ${esc(u.rollback.version)}. Tus datos, claves y bots no cambian.</div></div><button class="btn small" data-upd="rollback">Volver a la ${esc(u.rollback.version)}</button></div>` : ""}
    <div class="setrow" data-s="quit"><div><b>Cerrar Paper Desk</b><div class="muted small">Para el programa del todo, también el supervisor. Con el programa cerrado los bots no operan ni se vigilan los stops.</div></div><button class="btn small danger ghost" data-upd="quit">Cerrar el programa</button></div>`);
}
async function waitBack(text) {  // espera a que el programa vuelva y recarga
  S.upd.msg = { ok: true, text };
  await renderUpdate();
  for (let i = 0; i < 90; i++) {
    await new Promise((ok) => setTimeout(ok, 2000));
    try { await api("/api/v2/version"); if (i > 2) return location.reload(); } catch (e) { i = Math.max(i, 3); }
  }
}
$("#updCard").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-upd]");
  if (!b) return;
  const act = b.dataset.upd;
  S.upd.msg = null;
  try {
    if (act === "check") { b.disabled = true; await post("/api/v2/update/check", {}); }
    else if (act === "apply") {
      if (!confirm(`¿Instalar la versión ${b.dataset.v}?\n\nSe descarga de GitHub, se hace una copia de seguridad y el programa se reinicia. Tarda uno o dos minutos.`)) return;
      S.upd.busy = true;
      await renderUpdate();
      const r = await post("/api/v2/update/apply", { version: b.dataset.v });
      S.upd.busy = false;
      if (r.restarting) return waitBack("Instalada. Reiniciando…");
      S.upd.msg = { ok: true, text: "Instalada. Cierra el programa y vuelve a abrirlo para usarla." };
    } else if (act === "rollback") {
      if (!confirm("¿Volver a la versión anterior? El programa se reinicia.")) return;
      const r = await post("/api/v2/update/rollback", {});
      if (r.restarting) return waitBack("Hecho. Reiniciando…");
      S.upd.msg = { ok: true, text: "Hecho. Cierra el programa y vuelve a abrirlo." };
    } else if (act === "quit") {
      if (!confirm("¿Cerrar Paper Desk del todo? Los bots dejan de operar hasta que lo vuelvas a abrir.")) return;
      try { await post("/api/v2/shutdown", {}); }
      catch (err) {
        if (!/operaciones abiertas|open trades/i.test(err.message) || !confirm(`${err.message}\n\n¿Cerrar el programa de todas formas?`)) throw err;
        await post("/api/v2/shutdown", { force: true });
      }
      document.body.innerHTML = `<main class="sumempty" style="padding:15vh 24px"><b>${esc(i18nTr("Paper Desk se ha cerrado."))}</b><div class="muted">${esc(i18nTr("Ya puedes cerrar esta ventana. Para volver a abrirlo, usa el acceso del escritorio."))}</div></main>`;
      return;
    }
  } catch (err) { S.upd.busy = false; S.upd.msg = { ok: false, text: err.message }; }
  renderUpdate();
});

// ------------------------------------------------------------------ DESDE FUERA DE CASA (Tailscale)
S.secMsg = null;
async function renderSecure() {
  const box = $("#secureCard");
  let s;
  try { s = await api("/api/v2/secure"); } catch (e) { return; }
  box.hidden = !s.local;
  if (!s.local) return;
  const step = (done, html) => `<li class="${done ? "done" : ""}">${html}</li>`;
  paint(box, `<div class="cardhead"><h2>Desde fuera de casa</h2><span class="muted small">cifrado, sin abrir nada en el router</span></div>
    <div class="setrow" data-s="secure"><div><b>Acceso seguro con Tailscale</b><div class="muted small">Tailscale es una red privada gratuita entre tus aparatos. El panel queda en una dirección https que solo ven ellos y además pide el código. Nada se abre a internet.</div></div>
      ${s.installed && s.running ? tog(s.on, `data-sx="toggle"`, "Acceso seguro con Tailscale") : ""}</div>
    ${s.on ? `<div class="setrow"><div><b>Tu dirección</b><div><span class="mono codebox" data-noi18n>${esc(s.url)}</span></div><div class="muted small">Ábrela en el móvil con Tailscale encendido y escribe el código. Luego, «Añadir a pantalla de inicio».</div></div><div class="btnrow"><button class="btn small" data-sx="copy" data-v="${esc(s.url)}">Copiar</button><button class="btn small" data-sx="send">Enviármela al móvil</button></div></div>
      <div class="setrow"><div><b>Código de acceso</b><div class="muted small">Trátalo como una contraseña.</div></div><div class="btnrow"><span class="mono codebox" data-noi18n>${esc(s.token || "")}</span><button class="btn small" data-sx="copy" data-v="${esc(s.token || "")}">Copiar</button></div></div>`
      : `<ol class="steps small">${step(s.installed, `Instala <b>Tailscale</b> en este ordenador y en el móvil (<span class="mono">tailscale.com/download</span>) y entra con la misma cuenta en los dos.${s.installed && !s.running ? " <b>Está instalado, pero sin iniciar sesión.</b>" : ""}`)}${step(s.running, "Vuelve aquí y enciende el interruptor. La primera vez Tailscale puede pedir que aceptes activar HTTPS en tu cuenta.")}</ol>
      ${s.installed && s.running ? "" : `<button class="btn small" data-sx="again">Volver a mirar</button>`}`}
    ${S.secMsg ? `<div class="connmsg ${S.secMsg.ok ? "pos" : "neg"}">${esc(S.secMsg.text)}</div>` : ""}`);
}
$("#secureCard").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-sx]");
  if (!b) return;
  S.secMsg = null;
  try {
    if (b.dataset.sx === "toggle") { const on = !b.classList.contains("on"); b.disabled = true; await post("/api/v2/secure", { on }); }
    else if (b.dataset.sx === "copy") { await navigator.clipboard.writeText(b.dataset.v); return toast("Copiado"); }
    else if (b.dataset.sx === "send") { await post("/api/v2/secure/send", {}); S.secMsg = { ok: true, text: "Enviada (solo la dirección, no el código)." }; }
  } catch (err) { S.secMsg = { ok: false, text: err.message }; }
  renderSecure();
});

// ------------------------------------------------------------------ BRÓKER
S.brk = { edit: null, msg: null };
async function renderBroker() {
  let b;
  try { b = await api("/api/v2/broker"); } catch (e) { return; }
  const sel = S.brk.edit || b.broker;
  const help = { alpaca: "Las órdenes van a tu cuenta paper de Alpaca. Es lo normal y lo más probado.",
    local: "Cuenta simulada de $10,000 dentro de este ordenador: compra al precio de venta y vende al precio de compra de Alpaca, sin enviar nada. Sirve para probar sin tocar tu cuenta paper. Siempre entra todo: es un poco optimista.",
    tradier: "La cuenta de pruebas (sandbox) de Tradier, nunca la de verdad. Solo acciones enteras y sin cripto, así que con poco dinero muchos bots no podrán comprar; sus órdenes se rellenan con precios de hace 15 minutos. Está hecho siguiendo su documentación, pero no se ha podido probar con una cuenta de Tradier de verdad: empieza con un solo bot." };
  paint($("#brokerCard"), `<div class="cardhead"><h2>Dónde se envían las órdenes</h2><span class="muted small">los precios vienen siempre de Alpaca</span></div>
    <div class="setrow" data-s="broker"><div><b>Bróker</b><div class="muted small">${help[sel]}</div></div><div class="seg" role="group" aria-label="Bróker">${Object.entries(b.names).map(([k, l]) => `<button class="${sel === k ? "on" : ""}" aria-pressed="${sel === k}" data-brk="${k}">${esc(l)}</button>`).join("")}</div></div>
    ${sel === "tradier" ? `<div class="connform"><input class="txt mono" id="brkTok" type="password" aria-label="Token de pruebas de Tradier" placeholder="${b.tradier.token ? `token guardado ${esc(b.tradier.token)}` : "token de pruebas (sandbox)"}" autocomplete="off" spellcheck="false"><input class="txt mono" id="brkAcc" aria-label="Cuenta de pruebas de Tradier" placeholder="${b.tradier.account ? `cuenta guardada ${esc(b.tradier.account)}` : "cuenta de pruebas (VA…)"}" autocomplete="off" spellcheck="false"></div>` : ""}
    ${sel !== b.broker || (sel === "tradier") ? `<div class="btnrow"><button class="btn small primary" data-brk-save="${sel}">${sel === b.broker ? "Comprobar y guardar" : "Cambiar a este bróker"}</button>${sel !== b.broker ? `<button class="btn small ghost" data-brk-cancel>Cancelar</button>` : ""}</div>` : ""}
    ${S.brk.msg ? `<div class="connmsg ${S.brk.msg.ok ? "pos" : "neg"}">${esc(S.brk.msg.text)}</div>` : ""}`);
}
$("#brokerCard").addEventListener("click", async (e) => {
  const t = e.target.closest("[data-brk]"), sv = e.target.closest("[data-brk-save]");
  if (t) { S.brk = { edit: t.dataset.brk, msg: null }; return renderBroker(); }
  if (e.target.closest("[data-brk-cancel]")) { S.brk = { edit: null, msg: null }; return renderBroker(); }
  if (!sv) return;
  const k = sv.dataset.brkSave;
  if (!confirm("¿Cambiar adónde van las órdenes de todos los bots? Cada bot sigue con su historial; el programa vuelve a conectar en unos segundos.")) return;
  sv.disabled = true;
  try {
    const r = await post("/api/v2/broker", { broker: k, ...(k === "tradier" ? { token: $("#brkTok").value, account: $("#brkAcc").value } : {}) });
    S.brk = { edit: null, msg: { ok: true, text: r.balance ? `Guardado. Saldo de la cuenta de pruebas: ${usd(r.balance.equity)}.` : "Guardado." } };
  } catch (err) { S.brk.msg = { ok: false, text: err.message }; sv.disabled = false; }
  renderBroker();
});
