const CACHE_NAME = "evaluacdr-shell-v6";
const SHELL_ASSETS = [
  "/",
  "/manifest.json",
  "/static/css/style.css?v=1.1.1",
  "/static/js/config.js?v=1.1.1",
  "/static/js/offline_store.js?v=1.1.1",
  "/static/js/api.js?v=1.1.1",
  "/static/js/modules_ui.js?v=1.1.1",
  "/static/js/app.js?v=1.1.1",
  "/static/assets/icons/logo-evaluacdr.svg"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(async (cache) => {
      await Promise.all(
        SHELL_ASSETS.map((asset) =>
          fetch(new Request(asset, { cache: "no-cache" }))
            .then((res) => (res.ok ? cache.put(asset, res) : null))
            .catch(() => null)
        )
      );
    })
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.pathname.startsWith("/api/") || event.request.method !== "GET") {
    return;
  }
  event.respondWith(
    fetch(new Request(event.request, { cache: "no-cache" }))
      .then((res) => {
        if (res.ok) {
          const clone = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(event.request, clone)).catch(() => {});
        }
        return res;
      })
      .catch(() => caches.match(event.request))
  );
});
