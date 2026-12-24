// Keeps the crash form usable offline. It never touches the API or any other page.
const CACHE = "record-v1";
const FILES = ["record.html", "record.js", "style.css", "icon.svg", "vendor/overpass/overpass-latin-wght-normal.woff2"].map((f) => new URL(f, self.location).href);
self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((names) => Promise.all(names.filter((n) => n !== CACHE).map((n) => caches.delete(n)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const url = e.request.url.split(/[?#]/)[0];
  if (e.request.method !== "GET" || !FILES.includes(url)) return;
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copy = r.clone(); e.waitUntil(caches.open(CACHE).then((c) => c.put(url, copy))); }
    return r;
  }).catch(() => caches.match(url)));
});
