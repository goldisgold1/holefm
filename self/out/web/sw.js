// Makes TranscendenceOS installable and keeps the app shell available on a
// flaky connection. Data always comes from the server: /api and /media are
// never cached, so nothing private is stored by the service worker.
const SHELL = 'transcendence-shell-v1'

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(SHELL).then((cache) => cache.addAll(['./', './manifest.webmanifest', './icon.svg', './icon-192.png'])).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((key) => key !== SHELL).map((key) => caches.delete(key))))
    .then(() => self.clients.claim()))
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== self.location.origin) return
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/media/')) return
  if (url.pathname.startsWith('/assets/')) {
    // Hashed build files never change: serve from cache, fill on first use.
    event.respondWith(caches.match(request).then((hit) => hit ?? fetch(request).then((response) => {
      if (response.ok) { const copy = response.clone(); void caches.open(SHELL).then((cache) => cache.put(request, copy)) }
      return response
    })))
    return
  }
  if (request.mode === 'navigate') {
    // Always try the network first so a deploy is picked up immediately.
    event.respondWith(fetch(request).then((response) => {
      const copy = response.clone()
      void caches.open(SHELL).then((cache) => cache.put('./', copy))
      return response
    }).catch(() => caches.match('./')))
  }
})
