// Offline support: the app does all its work locally once loaded, so caching its own files is enough.
const CACHE = "bloodborne-analyzer-v3";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icon.svg", "css/style.css", "app/bosses.js", "app/chalice.js", "app/combine.js", "app/flags.js", "app/main.js", "app/mdview.js", "app/pickups.js", "app/reader.js", "app/render.js", "app/weapons.js", "app/world.js", "db_bb/chalice_dungeons.json", "db_bb/chalice_fixed.json", "db_bb/gem_effects.json", "db_bb/glyph_bosses.json", "db_bb/glyphs.json", "db_bb/lamps.json", "db_bb/names.json", "db_bb/pickups.json", "db_bb/weapons.json", "db_bb/world.json", "db_bb/world_en.json"];

self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(fetch(e.request).then((r) => { if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); } return r; }).catch(() => caches.match(e.request)));
});
