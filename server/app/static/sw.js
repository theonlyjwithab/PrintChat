// Nur die App-Oberfläche wird zwischengespeichert, nie Antworten von /api (also nie Fotos).
const CACHE = "printchat-2";
const SHELL = ["/", "/static/app.css", "/static/app.js", "/static/editor.js", "/static/fonts/bricolage.woff2",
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
