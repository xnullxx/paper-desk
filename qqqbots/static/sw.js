// Paper Desk — ya no usa service worker: en algunos navegadores no podía salir a la red y enseñaba "Sin conexión" con el
// programa en marcha. Este archivo solo quita el que se hubiera instalado antes. La app se puede instalar igual
// (manifest.webmanifest): los navegadores ya no piden un service worker para eso.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil((async () => {
  await self.registration.unregister();
  for (const c of await self.clients.matchAll({ type: "window" })) c.navigate(c.url).catch(() => { /* ya se recargará */ });
})()));
