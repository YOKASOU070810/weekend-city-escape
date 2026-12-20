// Only reuse immutable, content-hashed artwork and fonts from this build's
// asset directory. HTML, application code, map data and forecasts stay live.
const assets = new URL('assets/', self.registration.scope).href
self.addEventListener('fetch', (event) => {
  const { request } = event
  if (request.method !== 'GET' || !request.url.startsWith(assets)) return
  if (!/^[\w.-]+-[\w-]{8}\.(png|webp|woff2)$/.test(request.url.slice(assets.length))) return
  if (request.cache !== 'default') return
  event.respondWith(fetch(request, { cache: 'force-cache' }))
})
