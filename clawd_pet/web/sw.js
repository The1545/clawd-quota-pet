const CACHE = 'clawd-shell-v28';
const IMMUTABLE_ASSETS = [
  '/valley.svg',
  '/icon.svg',
  '/apple-touch-icon.png',
  '/icon-192.png',
  '/icon-512.png',
  '/assets/idle.gif',
  '/assets/idle-doze.gif',
  '/assets/idle-doze-enter.gif',
  '/assets/idle-doze-exit.gif',
  '/assets/idle-yawn.gif',
  '/assets/idle-yawn-enter.gif',
  '/assets/idle-yawn-exit.gif',
  '/assets/collapse.gif',
  '/assets/lying-sleep.gif',
  '/assets/sleep-sequence.gif',
  '/assets/wake.gif',
  '/assets/night-owl.gif',
  '/assets/night-owl-enter.gif',
  '/assets/night-owl-exit.gif',
  '/assets/idle-coffee.gif',
  '/assets/idle-coffee-enter.gif',
  '/assets/idle-coffee-exit.gif',
  '/assets/idle-book.gif',
  '/assets/idle-book-enter.gif',
  '/assets/idle-book-exit.gif',
  '/assets/idle-look.gif',
  '/assets/idle-look-enter.gif',
  '/assets/idle-look-exit.gif',
  '/assets/idle-heart.gif',
  '/assets/idle-heart-enter.gif',
  '/assets/idle-heart-exit.gif',
  '/assets/idle-juggle.gif',
  '/assets/idle-juggle-enter.gif',
  '/assets/idle-juggle-exit.gif',
  '/assets/idle-swag.gif',
  '/assets/idle-swag-enter.gif',
  '/assets/idle-swag-exit.gif',
  '/assets/hello.gif',
  '/assets/hello-enter.gif',
  '/assets/hello-exit.gif',
  '/assets/limit-5h.gif',
  '/assets/limit-5h-enter.gif',
  '/assets/limit-5h-exit.gif',
  '/assets/limit-7d.gif',
  '/assets/limit-7d-enter.gif',
  '/assets/limit-7d-exit.gif',
  '/assets/celebrate.gif',
  '/assets/celebrate-enter.gif',
  '/assets/celebrate-exit.gif',
  '/assets/ask.gif',
  '/assets/ask-enter.gif',
  '/assets/ask-exit.gif',
  '/assets/permission.gif',
  '/assets/permission-enter.gif',
  '/assets/permission-exit.gif',
  '/assets/thinking.gif',
  '/assets/thinking-enter.gif',
  '/assets/thinking-exit.gif',
  '/assets/offline.gif',
  '/assets/offline-enter.gif',
  '/assets/offline-exit.gif',
  '/assets/claude.svg',
  '/assets/codex-icon.png',
  '/assets/antigravity.svg',
];
const SHELL = ['/', '/style.css?v=28', '/app.js?v=28', '/manifest.webmanifest', ...IMMUTABLE_ASSETS];

async function cacheInBatches(cache, urls, batchSize = 6) {
  for (let i = 0; i < urls.length; i += batchSize) {
    const chunk = urls.slice(i, i + batchSize);
    await Promise.all(chunk.map((url) => cache.add(url).catch(() => undefined)));
  }
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cacheInBatches(cache, SHELL, 6))
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('clawd-shell-') && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith('/api/')) {
    return;
  }

  // Only images/icons are cache-first; HTML, CSS and JS MUST stay network-first so they never version-skew.
  if (IMMUTABLE_ASSETS.includes(url.pathname) || url.pathname.startsWith('/assets/')) {
    event.respondWith(
      caches.match(event.request).then((cached) => {
        if (cached) return cached;
        return fetch(event.request).then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(event.request, copy)).catch(() => undefined);
          }
          return response;
        });
      })
    );
    return;
  }

  // App shell (HTML / CSS / JS / manifest): network-first, always fall back to cached shell offline.
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 6000);
  event.respondWith(
    fetch(event.request, { signal: controller.signal })
      .finally(() => clearTimeout(timeout))
      .then((response) => {
        if (response.status >= 500) throw new Error();
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(event.request, copy)).catch(() => undefined);
        }
        return response;
      })
      .catch(async () => {
        const direct = await caches.match(event.request, { ignoreSearch: true });
        if (direct) return direct;
        if (event.request.mode === 'navigate') {
          return (await caches.match('/')) || new Response('', { status: 504 });
        }
        return new Response('', { status: 504 });
      })
  );
});
