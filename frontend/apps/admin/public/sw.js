/* RestoPOS panel — service worker (v66).
 * Maqsad: internet uzilsa ham kassa sahifasi ochilsin. Faqat panel fayllari saqlanadi (sahifa va skriptlar);
 * ma'lumotlar (/api/) bu yerda saqlanmaydi — kassa ularni o'zi saqlaydi va navbatga yozadi.
 *  • /admin/... sahifalari: avval internetdan, bo'lmasa — saqlangan nusxa;
 *  • /static/admin/... (nomida xesh bor, o'zgarmaydi): avval saqlangan, bo'lmasa — internetdan olib saqlaydi;
 *  • shriftlar: saqlangan nusxa darhol, orqada yangilanadi.
 * Serverda /admin-sw.js manzilidan beriladi (Django: website/views.py → admin_sw).
 */
const CACHE = 'restopos-admin-v1'
const SHELL = '/admin/'
const MAX = 600

self.addEventListener('install', (e) => {
  self.skipWaiting()
  e.waitUntil(caches.open(CACHE).then(async (c) => {
    try {
      const res = await fetch(SHELL, { cache: 'no-store' })
      if (!res.ok) return
      const html = await res.clone().text()
      await c.put(SHELL, res)
      const urls = [...html.matchAll(/(?:src|href)="(\/static\/admin\/[^"]+)"/g)].map((m) => m[1])
      await Promise.all(urls.map((u) => fetch(u).then((r) => r.ok && c.put(u, r)).catch(() => null)))
    } catch (err) { /* internet yo'q — keyingi safar */ }
  }))
})

self.addEventListener('activate', (e) => { e.waitUntil(self.clients.claim()) })

async function trim(c) {
  const keys = await c.keys()
  if (keys.length > MAX) await Promise.all(keys.slice(0, keys.length - MAX).map((k) => c.delete(k)))
}

self.addEventListener('message', (e) => {
  const d = e.data || {}
  if (d.type !== 'warm' || !Array.isArray(d.urls)) return
  e.waitUntil(caches.open(CACHE).then((c) => Promise.all(d.urls.slice(0, 300).map((u) =>
    c.match(u).then((m) => m || fetch(u).then((r) => r.ok && c.put(u, r)).catch(() => null)))).then(() => trim(c))))
})

self.addEventListener('fetch', (e) => {
  const r = e.request
  if (r.method !== 'GET') return
  const u = new URL(r.url)
  if (u.origin === self.location.origin) {
    if (r.mode === 'navigate' && (u.pathname === '/admin' || u.pathname.startsWith('/admin/'))) {
      e.respondWith(fetch(r).then((res) => {
        if (res.ok && (res.headers.get('content-type') || '').includes('text/html')) { const cp = res.clone(); caches.open(CACHE).then((c) => c.put(SHELL, cp)) }
        return res
      }).catch(() => caches.open(CACHE).then((c) => c.match(SHELL)).then((m) => m || new Response(
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><body style="font-family:system-ui;display:grid;place-items:center;min-height:100vh;margin:0"><div style="text-align:center"><h2>Internet yo\'q</h2><p>Kassani birinchi marta ochish uchun internet kerak. Internet qaytgach sahifani yangilang.</p></div>',
        { headers: { 'Content-Type': 'text/html; charset=utf-8' } }))))
      return
    }
    if (u.pathname.startsWith('/static/admin/')) {
      e.respondWith(caches.open(CACHE).then((c) => c.match(r).then((m) => m || fetch(r).then((res) => { if (res.ok) c.put(r, res.clone()); return res }))))
    }
    return
  }
  if (u.hostname === 'fonts.googleapis.com' || u.hostname === 'fonts.gstatic.com') {
    e.respondWith(caches.open(CACHE).then((c) => c.match(r).then((m) => {
      const live = fetch(r).then((res) => { c.put(r, res.clone()); return res }).catch(() => m)
      return m || live
    })))
  }
})
