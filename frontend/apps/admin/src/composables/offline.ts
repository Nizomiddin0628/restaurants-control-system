/**
 * v66: internet uzilganda kassa ishlashda davom etadi.
 *
 *  • Kassa menyusi, smena va bugungi raqamlar har safar shu qurilmada saqlanadi (`cached`) — internet yo'q bo'lsa, oxirgisi ko'rinadi.
 *  • Internetsiz urilgan chek navbatga yoziladi (localStorage) va internet qaytishi bilan serverga yuboriladi (`flush`).
 *    Har chekda yagona belgi (client_id) bor — bir chek ikki marta kelsa ham server bitta yozadi.
 *  • Ilova fayllari (sahifa, skriptlar) service worker'da saqlanadi — internet yo'qligida ham panel ochiladi (`public/sw.js`).
 */
import { reactive } from 'vue'
import { ApiError, api, auth } from '@restopos/api'

export type OffItem = { product_id: number | null; name: string; qty: number; price: number }
export type OffOrder = {
  client_id: string; created_at: string; items: OffItem[]; payment_method: string; type: string
  branch_id: number | null; shift_id: number | null; table_no: string; customer_phone: string; note: string
  discount: number; discount_reason: string; source: string; local_no: string; total: number; cashier_id: string | null; cashier: string
}
type Failed = OffOrder & { error: string }

const KQ = 'restopos.offline.queue', KC = 'restopos.offline.cache', KN = 'restopos.offline.no', KF = 'restopos.offline.failed'
const read = <T>(k: string, d: T): T => { try { const v = localStorage.getItem(k); return v ? (JSON.parse(v) as T) : d } catch { return d } }
const write = (k: string, v: unknown) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* xotira to'la */ } }

/** Internetsiz qabul qilinadigan to'lovlar (Click/Payme/Uzum — internet kerak) */
export const OFFLINE_METHODS = ['cash', 'card', 'transfer', 'aggregator']

export const net = reactive({
  online: typeof navigator === 'undefined' ? true : navigator.onLine,
  queue: read<OffOrder[]>(KQ, []),
  failed: read<Failed[]>(KF, []),
  syncing: false,
  lastSync: null as string | null,
})

/** Tarmoq xatosimi (server javob bermadi) yoki oddiy xato (masalan, «stop-list»)? */
export function isNetErr(e: any): boolean {
  if (e instanceof TypeError) return true                                   // fetch: «Failed to fetch»
  if (e instanceof ApiError) return e.status === 0 || e.status === 502 || e.status === 503 || e.status === 504
  return false
}
export const goOffline = () => { net.online = false }
export const uid = () => (typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`)

/** Oflayn chek raqami: kun bo'yicha O-1, O-2… (server raqami internet qaytganda beriladi) */
export function nextLocalNo(): string {
  const d = new Date(), day = `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`
  const cur = read<{ d: string; n: number }>(KN, { d: '', n: 0 })
  const next = cur.d === day ? { d: day, n: cur.n + 1 } : { d: day, n: 1 }
  write(KN, next)
  return `O-${next.n}`
}

export function enqueue(o: OffOrder) { net.queue = [...net.queue, o]; write(KQ, net.queue) }
export function dropFailed() { net.failed = []; write(KF, []) }

/** Navbatdagi cheklarni yuborish. Qaytaradi: nechta yozildi. */
export async function flush(): Promise<number> {
  if (net.syncing || !net.queue.length || !auth.token) return 0
  net.syncing = true
  try {
    const batch = net.queue.slice(0, 50)
    const r = await api.post<{ results: { client_id: string; ok: boolean; retry?: boolean; error?: string }[]; synced: number }>('/pos/offline/sync', { orders: batch })
    const gone = new Set<string>(), bad: Failed[] = []
    for (const x of r.results) {
      if (x.ok) gone.add(x.client_id)
      else if (!x.retry) { gone.add(x.client_id); const o = batch.find(b => b.client_id === x.client_id); if (o) bad.push({ ...o, error: x.error || 'Yuborilmadi' }) }
    }
    net.queue = net.queue.filter(o => !gone.has(o.client_id)); write(KQ, net.queue)
    if (bad.length) { net.failed = [...net.failed, ...bad].slice(-50); write(KF, net.failed) }
    net.online = true
    net.lastSync = new Date().toISOString()
    return r.synced
  } catch (e) {
    if (isNetErr(e)) net.online = false
    return 0
  } finally { net.syncing = false }
}

/** So'rov natijasini qurilmada saqlab qo'yadi; internet yo'q bo'lsa — oxirgi saqlanganini qaytaradi. */
export async function cached<T>(key: string, fn: () => Promise<T>): Promise<T> {
  try {
    const v = await fn()
    const c = read<Record<string, unknown>>(KC, {}); c[key] = v; write(KC, c)
    net.online = true
    return v
  } catch (e) {
    if (isNetErr(e)) {
      net.online = false
      const c = read<Record<string, unknown>>(KC, {})
      if (key in c) return c[key] as T
    }
    throw e
  }
}

async function ping() {
  try { const r = await fetch('/healthz/', { cache: 'no-store' }); net.online = r.ok } catch { net.online = false }
}

let started = false
/** Panel ochilganda bir marta: internet qaytishini kuzatadi va navbatni yuboradi (qaysi sahifada bo'lsa ham). */
export function startSync() {
  if (started || typeof window === 'undefined') return
  started = true
  addEventListener('online', () => { net.online = true; flush() })
  addEventListener('offline', () => { net.online = false })
  setInterval(() => { if (net.queue.length) flush(); else if (!net.online) ping() }, 15000)
  if (net.queue.length) flush()
}

/** Ilova fayllarini service worker keshiga qo'shish (ochilgan sahifalar internetsiz ham ochilsin) */
export function warmCache() {
  try {
    if (!('serviceWorker' in navigator) || !navigator.serviceWorker.controller) return
    const urls = [...new Set(performance.getEntriesByType('resource').map(e => e.name).filter(u => u.startsWith(location.origin + '/static/admin/')))]
    navigator.serviceWorker.controller.postMessage({ type: 'warm', urls })
  } catch { /* eski brauzer */ }
}
