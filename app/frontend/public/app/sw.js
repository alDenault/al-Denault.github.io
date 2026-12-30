// MenoEase service worker: makes the phone app installable and opens the last-loaded screens when offline.
// Network first, so a new build is always picked up. API calls (/api) are never cached: health data stays on the server.
const CACHE = 'menoease-v1'
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()))
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url)
  if (e.request.method !== 'GET' || url.pathname.startsWith('/api') || url.origin !== location.origin) return
  e.respondWith(
    fetch(e.request)
      .then((res) => { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); return res })
      .catch(() => caches.match(e.request).then((r) => r || caches.match('/app/')))
  )
})
