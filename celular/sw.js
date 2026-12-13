// Service worker do app do vendedor: guarda a "casca" para abrir sem sinal (os dados o próprio app guarda no
// aparelho). Rede primeiro; sem rede, a cópia local.
const CACHE = 'celular-v1';
const CASCA = ['/celular/', '/celular/manifest.webmanifest', '/celular/icone-192.png', '/celular/icone-512.png',
               '/static/tema.css', '/static/plano-cliente.js', '/static/joga-mark.svg'];

self.addEventListener('install', ev => {
  ev.waitUntil(caches.open(CACHE).then(c => c.addAll(CASCA)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', ev => {
  ev.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', ev => {
  const url = new URL(ev.request.url);
  if (ev.request.method !== 'GET' || url.origin !== location.origin || !(url.pathname.startsWith('/celular') || CASCA.includes(url.pathname))) return;
  ev.respondWith(fetch(ev.request).then(r => {
    if (r.ok) { const cp = r.clone(); caches.open(CACHE).then(c => c.put(ev.request, cp)); }
    return r;
  }).catch(() => caches.match(ev.request).then(r => r || caches.match('/celular/'))));
});
