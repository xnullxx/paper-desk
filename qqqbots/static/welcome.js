"use strict";
// Paper Desk — demo, aviso legal y hora local.

// ------------------------------------------------------------------ DEMO
async function openDemo(btn) {
  const w = window.open("about:blank", "_blank");  // se abre ya: después de esperar, el navegador lo bloquearía
  if (w) w.document.write(`<p style="font:16px sans-serif;padding:40px">${esc(i18nTr("Preparando la demo… (la primera vez tarda unos segundos)"))}</p>`);
  if (btn) btn.disabled = true;
  let url = null, err = null;
  try { url = (await post("/api/v2/demo", {})).url; } catch (e) { err = e.message; }
  for (let i = 0; !url && !err && i < 45; i++) {
    await new Promise((ok) => setTimeout(ok, 1000));
    try { url = (await api("/api/v2/demo")).url; } catch (e) { /* aún arrancando */ }
  }
  if (btn) btn.disabled = false;
  if (!url) { if (w) w.close(); return toast("No se pudo abrir la demo. " + (err || "Pruébalo con qqq.cmd demo."), 10000, true); }
  if (w) w.location = url; else toast(`La demo está en ${url}`, 15000);
}
document.addEventListener("click", (e) => { const b = e.target.closest("[data-demo]"); if (b) { e.preventDefault(); closePops(); openDemo(b); } });

// ------------------------------------------------------------------ AVISO LEGAL
const LEGAL = {
  es: ["Antes de empezar", `<p><b>Paper Desk es un programa gratuito para probar estrategias con dinero simulado.</b> Léelo: es corto.</p>
    <h3>No es asesoramiento</h3><p>Nada de lo que enseña (bots, simulaciones, avisos, porcentajes) es una recomendación de comprar o vender. Las decisiones son tuyas. Quien lo hace no es asesor financiero ni gestiona dinero de nadie.</p>
    <h3>Dinero simulado</h3><p>Solo opera en cuentas de prueba («paper»). Los resultados en paper y en simulación no aseguran nada con dinero de verdad: allí hay retrasos, horquillas, órdenes que no entran y comisiones distintas. Los ETFs apalancados e inversos pueden perder casi todo su valor en poco tiempo.</p>
    <h3>Puede fallar</h3><p>Se ofrece tal cual, sin garantía (licencia MIT). Puede tener errores, y también fallan internet, el ordenador o el bróker. No dejes de mirarlo porque tenga stops.</p>
    <h3>Tus datos</h3><p>Tus claves, operaciones y ajustes se guardan solo en este ordenador; el programa no tiene servidores ni recoge datos de uso. Se conecta únicamente a lo que tú actives: tu bróker (órdenes y precios), y si los conectas, Telegram, Discord, tu correo, los avisos push, Tailscale, Yahoo Finance y FRED; y a GitHub cuando pulsas «Buscar actualizaciones». Las claves nunca salen hacia otro sitio que su propio servicio.</p>
    <h3>Tu responsabilidad</h3><p>Comprueba que puedes usarlo según las normas de tu país y las condiciones de tu bróker.</p>`, "He leído y acepto", "Cerrar"],
  en: ["Before you start", `<p><b>Paper Desk is a free program to test strategies with simulated money.</b> Please read this: it's short.</p>
    <h3>Not advice</h3><p>Nothing it shows (bots, simulations, alerts, percentages) is a recommendation to buy or sell. Decisions are yours. Its authors are not financial advisors and manage nobody's money.</p>
    <h3>Simulated money</h3><p>It only trades in test ("paper") accounts. Paper and simulated results guarantee nothing with real money: there you get delays, spreads, orders that don't fill and different fees. Leveraged and inverse ETFs can lose nearly all their value in a short time.</p>
    <h3>It can fail</h3><p>It is provided as is, without warranty (MIT license). It may have bugs, and the internet, the computer or the broker can fail too. Having stops is no reason to stop watching.</p>
    <h3>Your data</h3><p>Your keys, trades and settings are stored only on this computer; the program has no servers and collects no usage data. It only connects to what you turn on: your broker (orders and prices) and, if you connect them, Telegram, Discord, your email, push alerts, Tailscale, Yahoo Finance and FRED; and to GitHub when you press "Check for updates". Keys never go anywhere but their own service.</p>
    <h3>Your responsibility</h3><p>Check that you may use it under your country's rules and your broker's terms.</p>`, "I have read and accept", "Close"],
};
function showLegal(must) {
  const d = $("#legalDlg"), [t, body, ok, close] = LEGAL[I18N_LANG === "en" ? "en" : "es"];
  d.innerHTML = `<div class="cardhead"><h2 id="legalT">${t}</h2></div><div class="legal">${body}</div><div class="btnrow legalbtns"><button class="btn primary" data-legal="${must ? "accept" : "close"}">${must ? ok : close}</button></div>`;
  d.dataset.must = must ? "1" : "";
  if (!d.open) d.showModal();
}
$("#legalDlg").addEventListener("cancel", (e) => { if ($("#legalDlg").dataset.must) e.preventDefault(); });
$("#legalDlg").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-legal]");
  if (!b) return;
  if (b.dataset.legal === "accept") {
    b.disabled = true;
    try { await post("/api/v2/legal", { accept: true }); S.ov.legal = true; }
    catch (err) { b.disabled = false; return toast("No se pudo guardar: " + err.message, 8000, true); }
  }
  $("#legalDlg").close();
});
$("#btnLegal").addEventListener("click", () => { closePops(); showLegal(false); });
// lo llama renderHeader con cada lectura del programa
function renderWelcome() {
  const demo = !!S.ov.demo;
  document.body.classList.toggle("demo", demo);
  $("#demoBar").hidden = !demo;
  $("#btnDemo").hidden = demo;
  if (S.ov.legal === false && !$("#legalDlg").open) showLegal(true);
}

// ------------------------------------------------------------------ HORA LOCAL (Ajustes → Apariencia)
// La bolsa va con la hora de Nueva York. Con «mi hora», lo que se ENSEÑA cambia; lo que se configura sigue en Nueva York.
const TZ_LOCAL = localStorage.getItem("pd_tztest") || Intl.DateTimeFormat().resolvedOptions().timeZone;
const tzLocalOn = () => localStorage.getItem("pd_tz") === "local";
function zoneMin(tz, date) {  // minutos que va por delante de UTC
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", second: "numeric" }).formatToParts(date).map((x) => [x.type, +x.value]));
  return Math.round((Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - date.getTime()) / 60000);
}
const tzDiff = (date) => (tzLocalOn() ? zoneMin(TZ_LOCAL, date) - zoneMin("America/New_York", date) : 0);
const mmhh = (m) => { m = ((m % 1440) + 1440) % 1440; return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`; };
// una hora de Nueva York ("10:30") como se enseña hoy
function showTime(hhmm) { return tzLocalOn() && /^\d{1,2}:\d\d$/.test(hhmm) ? mmhh(toMin(hhmm) + tzDiff(new Date())) : hhmm; }
// la hora de un instante (ISO con su zona)
function showHm(iso) {
  const ny = hm(iso);
  if (!tzLocalOn() || ny === "—") return ny;
  const d = new Date(iso);
  return isNaN(d) ? ny : mmhh(toMin(ny) + tzDiff(d));
}
const tzName = () => (tzLocalOn() ? "tu hora" : "hora de Nueva York");
// los gráficos trabajan con la hora de Nueva York escrita como UTC: solo cambia lo que se lee
function chartHm(sec) { const d = new Date(sec * 1000); return mmhh(d.getUTCHours() * 60 + d.getUTCMinutes() + tzDiff(d)); }
