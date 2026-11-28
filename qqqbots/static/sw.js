// Paper Desk — service worker: permite instalar el panel como una app (móvil u ordenador).
// No guarda datos de los bots: todo va siempre a la red. Sin conexión con el programa, enseña un aviso.
const OFFLINE = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Paper Desk</title><body style="font-family:system-ui;background:#0b0d12;color:#e6e9f2;display:grid;place-items:center;min-height:100vh;margin:0;text-align:center">
<div><h2>Sin conexión con Paper Desk</h2><p style="color:#8a93a8">El programa no responde. Comprueba que está en marcha en el ordenador<br>
y que estás en la misma red (o en tu VPN).</p><button onclick="location.reload()" style="padding:10px 18px;border-radius:8px;border:0;background:#38bdf8;font-weight:700">Reintentar</button></div>`;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return;  // el resto (API, archivos) lo hace el navegador como siempre
  e.respondWith(fetch(e.request).catch(() => new Response(OFFLINE, { headers: { "Content-Type": "text/html; charset=utf-8" } })));
});
