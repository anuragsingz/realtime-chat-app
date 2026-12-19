const CACHE_NAME = "pulsechat-shell-v1";
const APP_SHELL = ["/", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL)).catch(() => {})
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
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  // Never cache API calls, WebSockets, or cross-origin requests
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api") || url.pathname.startsWith("/ws")) {
    return;
  }
  event.respondWith(
    fetch(request).catch(() => caches.match(request).then((res) => res || caches.match("/")))
  );
});
