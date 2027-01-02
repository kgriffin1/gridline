// Network first so odds are fresh. If the network fails, or takes over four seconds, the last good copy is used; the app's own code is saved up front so there always is one.
const V = 'gridline-100', APP = ['./', 'engine.js', 'kdst.js', 'trade.js', 'portfolio.js', 'worker.js', 'app.js'];
self.addEventListener('install', e => { self.skipWaiting(); e.waitUntil(caches.open(V).then(c => c.addAll(APP.map(u => new Request(u, { cache: 'reload' }))))); });
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x !== V).map(x => caches.delete(x)))).then(() => clients.claim())));
self.addEventListener('fetch', e => {
  const q = e.request; if (q.method !== 'GET' || new URL(q.url).origin !== location.origin) return;
  const net = fetch(q).then(r => { if (r.ok) { const c = r.clone(); caches.open(V).then(x => x.put(q, c)); } return r; }), saved = () => caches.match(q, { ignoreSearch: q.mode === 'navigate' }); net.catch(() => { });
  e.respondWith(Promise.race([net, new Promise((_, no) => setTimeout(no, 4000))]).catch(async () => (await saved()) || net));
});
