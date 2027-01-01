// Nur die App-Oberfläche wird zwischengespeichert, nie Antworten von /api (also nie Fotos).
const CACHE = "printchat-4";
const SHELL = ["/", "/static/app.css", "/static/app.js", "/static/editor.js", "/static/push.js", "/static/fonts/bricolage.woff2",
  "/static/fonts/caveat.woff2", "/static/fonts/pacifico.woff2", "/static/fonts/playfair.woff2"];
self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request)));
});

self.addEventListener("push", (e) => {
  let m = {};
  try { m = e.data.json(); } catch { /* leere Nachricht */ }
  // iOS entzieht die Erlaubnis, wenn eine Nachricht nichts anzeigt. Also immer etwas zeigen.
  e.waitUntil(self.registration.showNotification(m.title || "PrintChat", {
    body: m.body || "Es gibt etwas Neues.", tag: m.tag || undefined, renotify: Boolean(m.tag), lang: "de",
    icon: "/static/icon-192.png", badge: "/static/badge-96.png", data: { page: m.page || "status" },
  }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const page = e.notification.data.page;
  e.waitUntil((async () => {
    const [open] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (!open) return self.clients.openWindow("/#" + page);
    open.postMessage({ page });
    return open.focus();
  })());
});
