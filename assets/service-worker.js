// Network-first for pages (fresh data; the cached copy is only an offline fallback),
// stale-while-revalidate for static assets. Everything else (callbacks, API, media, tiles)
// goes straight to the network.
const CACHE_NAME = 'rtf-cache-v2';
const STATIC_PATHS = ['/assets/', '/_dash-component-suites/'];

// Dash also loads every assets/*.js as a page script; only run inside a worker.
if (typeof ServiceWorkerGlobalScope !== 'undefined' && self instanceof ServiceWorkerGlobalScope) {
  self.addEventListener('install', () => self.skipWaiting());

  self.addEventListener('activate', event => {
    event.waitUntil(
      caches.keys()
        .then(names => Promise.all(names.filter(name => name !== CACHE_NAME).map(name => caches.delete(name))))
        .then(() => self.clients.claim())
    );
  });

  self.addEventListener('fetch', event => {
    const request = event.request;
    if (request.method !== 'GET') return;
    const url = new URL(request.url);
    if (url.origin !== self.location.origin) return;

    if (request.mode === 'navigate') {
      event.respondWith(
        fetch(request)
          .then(response => {
            if (response.ok) {
              const copy = response.clone();
              caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
            }
            return response;
          })
          .catch(() => caches.match(request))
      );
      return;
    }

    if (!STATIC_PATHS.some(path => url.pathname.includes(path))) return;

    event.respondWith(
      caches.open(CACHE_NAME).then(cache =>
        cache.match(request).then(cached => {
          const network = fetch(request)
            .then(response => {
              if (response.ok) cache.put(request, response.clone());
              return response;
            })
            .catch(() => cached);
          return cached || network;
        })
      )
    );
  });
}
