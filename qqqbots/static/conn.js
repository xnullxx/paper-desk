"use strict";
// Conexiones (Ajustes): cada persona conecta su cuenta paper de Alpaca y su bot de Telegram desde el panel.
// Las claves van al servidor local (127.0.0.1), que las comprueba y las guarda en el .env de este ordenador;
// nunca vuelven al navegador (solo los 4 últimos caracteres).

S.connEdit = { alpaca: false, telegram: false, fred: false };
S.connMsg = {};

// aviso arriba en todas las pestañas mientras falte algo (lo llama renderHeader)
function renderSetupBar() {
  const su = S.ov && S.ov.setup, bar = $("#setupBar");
  const skip = su && su.alpaca.configured && localStorage.getItem("pd_skip_tg") === "1";  // Telegram es opcional: se puede ocultar
  if (!su || S.ov.demo || S.view === "ajustes" || skip) { bar.hidden = true; return; }
  let html = "";
  if (!su.alpaca.configured) html = `<b>Falta conectar tu cuenta de Alpaca</b>: sin ella los bots no pueden operar.`;
  else if (!su.telegram.ready) html = `Telegram sin conectar (opcional): no te llegarán avisos al móvil.`;
  bar.hidden = !html;
  bar.classList.toggle("warn", !su.alpaca.configured);
  if (html) bar.innerHTML = `<span>${html}</span><span class="btnrow">${su.alpaca.configured ? "" : `<button class="btn small" data-demo>Probar la demo</button>`}<button class="btn small primary" data-goset>Conectar</button>${su.alpaca.configured ? `<button class="btn small ghost" data-skiptg>No mostrar más</button>` : ""}</span>`;
}
$("#setupBar").addEventListener("click", (e) => {
  if (e.target.closest("[data-goset]")) goSec("conexiones", S.ov.setup.alpaca.configured ? "telegram" : "alpaca");
  if (e.target.closest("[data-skiptg]")) { localStorage.setItem("pd_skip_tg", "1"); renderSetupBar(); }
});

function connMsg(k) {
  const m = S.connMsg[k];
  return m ? `<div class="connmsg ${m.ok ? "pos" : "neg"}">${esc(m.text)}</div>` : "";
}

async function renderConn() {
  let c;
  try { c = await api("/api/v2/setup"); } catch (e) { return; }
  const a = c.alpaca, t = c.telegram;
  const editA = !a.configured || S.connEdit.alpaca, editT = !t.token || S.connEdit.telegram;

  const alpaca = `<div class="connblock" data-s="alpaca">
    <div class="connhead"><span class="dot ${a.configured ? "green" : "red"}"></span><b>Alpaca</b>
      <span class="muted small">la cuenta donde operan los bots · solo cuenta paper (dinero simulado)</span></div>
    ${a.configured && !editA ? `<div class="setrow"><div>Conectada · clave <span class="mono">${esc(a.key)}</span></div>
      <div class="btnrow"><button class="btn small" data-conn="alpaca-test">Probar</button><button class="btn small" data-conn="alpaca-edit">Cambiar claves</button></div></div>` : `
    <ol class="steps small">
      <li>Entra en <b>alpaca.markets</b> (la cuenta es gratis) y elige <b>Paper Trading</b> arriba a la izquierda.</li>
      <li>En <b>API Keys</b> pulsa <b>Generate New Keys</b>. La clave empieza por <b>PK</b>; el secreto solo se ve una vez.</li>
      <li>Pégalas aquí. Se comprueban y se guardan en este ordenador (archivo <span class="mono">.env</span>); no se vuelven a mostrar.</li>
    </ol>
    <div class="connform">
      <input class="txt mono" id="cAlpKey" placeholder="Clave (API Key) · PK…" autocomplete="off" spellcheck="false">
      <input class="txt mono" id="cAlpSecret" type="password" placeholder="Secreto (Secret Key)" autocomplete="new-password" spellcheck="false">
      <button class="btn primary" data-conn="alpaca-save">Comprobar y guardar</button>
      ${a.configured ? `<button class="btn ghost" data-conn="alpaca-cancel">Cancelar</button>` : ""}
    </div>`}
    ${connMsg("alpaca")}</div>`;

  let tg;
  if (editT) {
    tg = `<ol class="steps small">
      <li>En Telegram abre <b>@BotFather</b>, escribe <b>/newbot</b> y elige un nombre para tu bot.</li>
      <li>BotFather te da un <b>token</b> (como <span class="mono">123456789:AAH…</span>). Pégalo aquí.</li>
    </ol>
    <div class="connform">
      <input class="txt mono" id="cTgToken" type="password" placeholder="Token del bot" autocomplete="new-password" spellcheck="false">
      <button class="btn primary" data-conn="tg-save">Comprobar y guardar</button>
      ${t.token ? `<button class="btn ghost" data-conn="tg-cancel">Cancelar</button>` : ""}
    </div>`;
  } else if (!t.chat) {
    const link = t.bot ? `<a href="https://t.me/${encodeURIComponent(t.bot)}" target="_blank" rel="noopener">@${esc(t.bot)}</a>` : "tu bot";
    tg = `<div class="setrow"><div>Bot guardado. Falta un paso: abre ${link} en Telegram, pulsa <b>Iniciar</b> (o escríbele «hola») y luego pulsa <b>Buscar mi chat</b>.</div>
      <div class="btnrow"><button class="btn primary" data-conn="tg-chat">Buscar mi chat</button><button class="btn small ghost" data-conn="tg-edit">Cambiar bot</button></div></div>`;
  } else {
    tg = `<div class="setrow"><div>Conectado${t.bot ? ` · <b>@${esc(t.bot)}</b>` : ""} · avisos y comandos (/estado, /pausa…) solo en tu chat</div>
      <div class="btnrow"><button class="btn small" data-conn="tg-test">Mensaje de prueba</button><button class="btn small" data-conn="tg-edit">Cambiar bot</button><button class="btn small ghost danger" data-conn="tg-remove">Quitar</button></div></div>`;
  }
  const telegram = `<div class="connblock" data-s="telegram">
    <div class="connhead"><span class="dot ${t.ready ? "green" : t.token ? "yellow" : ""}"></span><b>Telegram</b>
      <span class="muted small">opcional · avisos de cada operación y control desde el móvil</span></div>
    ${tg}${connMsg("telegram")}</div>`;

  let ev = null;
  try { ev = await api("/api/v2/events"); } catch (e) { /* sin calendario todavía */ }
  const f = c.fred || {}, editF = S.connEdit.fred;
  const nEarn = ev ? Object.values(ev.earnings).filter((n) => n).length : 0;
  const upd = (k) => (ev && ev.updated[k] ? ev.updated[k].slice(0, 10) : "nunca");
  const fred = `<div class="connblock" data-s="fred">
    <div class="connhead"><span class="dot ${f.key ? "green" : ""}"></span><b>Calendario de eventos</b>
      <span class="muted small">opcional · para no operar los días de resultados, IPC o empleo</span></div>
    <div class="setrow"><div class="small">Resultados de empresas: <b>${nEarn}</b> acciones (Yahoo Finance, actualizado ${upd("earnings")}) ·
      IPC: <b>${ev ? ev.cpi : 0}</b> fechas · empleo: <b>${ev ? ev.nfp : 0}</b> fechas ${f.key ? `(FRED, actualizado ${upd("macro")})` : "(necesita la clave de FRED)"}</div>
      <div class="btnrow"><button class="btn small" data-conn="fred-refresh">Actualizar ahora</button>
      ${f.key && !editF ? `<button class="btn small" data-conn="fred-edit">Cambiar clave</button><button class="btn small ghost danger" data-conn="fred-remove">Quitar</button>` : ""}</div></div>
    ${!f.key || editF ? `<ol class="steps small">
      <li>Crea una cuenta gratis en <b>fred.stlouisfed.org</b> (Reserva Federal de St. Louis).</li>
      <li>En <b>My Account → API Keys</b> pide una clave (32 letras y números) y pégala aquí.</li>
    </ol>
    <div class="connform">
      <input class="txt mono" id="cFredKey" type="password" placeholder="Clave de FRED" autocomplete="new-password" spellcheck="false">
      <button class="btn primary" data-conn="fred-save">Comprobar y guardar</button>
      ${f.key ? `<button class="btn ghost" data-conn="fred-cancel">Cancelar</button>` : ""}
    </div>` : `<div class="muted small">Clave <span class="mono">${esc(f.key)}</span> · se actualiza solo cada semana.</div>`}
    ${connMsg("fred")}</div>`;

  $("#conn").innerHTML = `<div class="cardhead"><h2>Conexiones</h2><span class="muted small">tus propias claves: cada persona conecta su cuenta</span></div>${alpaca}${telegram}${fred}`;
}

const CONN_INPUTS = { alpaca: ["#cAlpKey", "#cAlpSecret"], telegram: ["#cTgToken"], fred: ["#cFredKey"] };

$("#conn").addEventListener("click", async (e) => {
  const el = e.target.closest("[data-conn]");
  if (!el) return;
  const act = el.dataset.conn, key = act.startsWith("tg") ? "telegram" : act.startsWith("fred") ? "fred" : "alpaca";
  const say = (ok, text) => { S.connMsg[key] = { ok, text }; };
  if (act.endsWith("-edit")) { S.connEdit[key] = true; S.connMsg[key] = null; return renderConn(); }
  if (act.endsWith("-cancel")) { S.connEdit[key] = false; S.connMsg[key] = null; return renderConn(); }
  if (act === "tg-remove" && !confirm("¿Quitar Telegram? Dejarán de llegar los avisos y los comandos.")) return;
  if (act === "fred-remove" && !confirm("¿Quitar la clave de FRED? Las fechas ya descargadas se quedan.")) return;
  const old = el.textContent;
  el.disabled = true;
  el.textContent = "Comprobando…";
  try {
    if (act === "alpaca-save") {
      const r = await post("/api/v2/setup/alpaca", { key: $("#cAlpKey").value, secret: $("#cAlpSecret").value });
      S.connEdit.alpaca = false;
      say(true, `Conectada a tu cuenta paper (saldo ${usd(r.account.equity)}). Los bots la usan desde ya.`);
    } else if (act === "alpaca-test") {
      const r = await post("/api/v2/setup/alpaca/test", {});
      say(true, `Funciona · saldo de la cuenta paper ${usd(r.account.equity)}.`);
    } else if (act === "tg-save") {
      const r = await post("/api/v2/setup/telegram", { token: $("#cTgToken").value });
      S.connEdit.telegram = false;
      say(true, `Bot @${r.bot} guardado. Ahora ábrelo en Telegram y pulsa Iniciar.`);
    } else if (act === "tg-chat") {
      const r = await post("/api/v2/setup/telegram/chat", {});
      say(true, `Conectado con el chat de ${r.name || "tu cuenta"}: te acaba de llegar un mensaje.`);
    } else if (act === "tg-test") {
      await post("/api/v2/setup/telegram/test", {});
      say(true, "Mensaje enviado: mira Telegram.");
    } else if (act === "tg-remove") {
      await post("/api/v2/setup/telegram/remove", {});
      say(true, "Telegram quitado.");
    } else if (act === "fred-save") {
      await post("/api/v2/setup/fred", { key: $("#cFredKey").value });
      S.connEdit.fred = false;
      el.textContent = "Descargando fechas…";
      const r = await post("/api/v2/events/refresh", {});
      const m = r.result.macro || {};
      say(!m.error, m.error ? `Clave guardada, pero FRED falló: ${m.error}` : `Clave guardada: ${m.cpi || 0} fechas del IPC y ${m.nfp || 0} del empleo.`);
    } else if (act === "fred-remove") {
      await post("/api/v2/setup/fred", { key: "" });
      say(true, "Clave de FRED quitada.");
    } else if (act === "fred-refresh") {
      el.textContent = "Actualizando…";
      const r = await post("/api/v2/events/refresh", {});
      const e = r.result.earnings || {}, ok = Object.values(e).filter((n) => n != null).length, m = r.result.macro;
      say(!(m && m.error), `Resultados de ${ok} de ${Object.keys(e).length} acciones` + (m ? (m.error ? ` · FRED falló: ${m.error}` : ` · ${m.cpi} fechas del IPC y ${m.nfp} del empleo`) : " · sin clave de FRED: IPC y empleo no se actualizan"));
    }
  } catch (err) {
    say(false, err.message);
    const vals = CONN_INPUTS[key].map((s) => ($(s) ? $(s).value : null));  // no perder lo pegado al mostrar el error
    await renderConn();
    CONN_INPUTS[key].forEach((s, i) => { if ($(s) && vals[i] != null) $(s).value = vals[i]; });
    return;
  }
  if (key === "fred") S.cat = null;  // el constructor vuelve a leer cuántas fechas hay
  await renderConn();
  refresh(false);
});
