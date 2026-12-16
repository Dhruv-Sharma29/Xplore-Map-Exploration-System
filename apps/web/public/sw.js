// App-shell cache so the PWA opens offline. Map tiles use HTTP range requests and are left
// to the browser cache. ponytail: cache-first shell, network-first everything else.
const CACHE = 'xplore-v2'
const SHELL = ['/', '/index.html', '/content.json', '/manifest.webmanifest', '/icon.svg', '/samples/index.json']

self.addEventListener('install', (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL))))
self.addEventListener('activate', (e) =>
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))),
)
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url)
  if (e.request.method !== 'GET' || url.origin !== location.origin || e.request.headers.has('range')) return
  e.respondWith(
    fetch(e.request)
      .then((r) => {
        const copy = r.clone()
        caches.open(CACHE).then((c) => c.put(e.request, copy))
        return r
      })
      .catch(() => caches.match(e.request).then((r) => r || caches.match('/index.html'))),
  )
})
