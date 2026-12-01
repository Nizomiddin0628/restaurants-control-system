/** Investitsiya va aktivlar — umumiy yorliqlar va formatlash. Summalar — so'm (butun son). */
import { money } from '@restopos/ui'

/** 105 000 000 → «105 mln», 2 929 660 000 → «2,93 mlrd», 450 000 → «450 000» */
export function short(v?: number | null): string {
  const x = Math.round(v ?? 0), a = Math.abs(x)
  if (a >= 1e9) return `${(x / 1e9).toFixed(2).replace('.', ',').replace(/,?0+$/, '')} mlrd`
  if (a >= 1e7) return `${Math.round(x / 1e6)} mln`
  if (a >= 1e6) return `${(x / 1e6).toFixed(1).replace('.', ',').replace(',0', '')} mln`
  return money(x)
}
export const som = (v?: number | null) => `${money(Math.round(v ?? 0))} so'm`

type Tone = 'ok' | 'warn' | 'danger' | 'info' | 'neutral' | 'accent'
export const STATUS: Record<string, { label: string; tone: Tone }> = {
  in_use: { label: 'Ishlatilmoqda', tone: 'ok' },
  repair: { label: "Ta'mirda", tone: 'warn' },
  stored: { label: 'Omborda', tone: 'info' },
  lost: { label: "Yo'qolgan", tone: 'danger' },
  written_off: { label: 'Hisobdan chiqarilgan', tone: 'neutral' },
}
export const COND: Record<string, { label: string; tone: Tone }> = {
  new: { label: 'Yangi', tone: 'ok' }, good: { label: 'Yaxshi', tone: 'ok' }, worn: { label: 'Eskirgan', tone: 'warn' }, broken: { label: 'Singan', tone: 'danger' },
}
export const KIND: Record<string, { label: string; short: string; icon: string; desc: string }> = {
  handover: { label: 'Direktorga topshirish', short: 'Topshirish', icon: '🤝',
    desc: "Yangi ochilgan yoki direktori yo'q filial: brend egasi barcha aktivlarni direktorga sanab topshiradi. Imzodan keyin direktor ularga mas'ul." },
  takeover: { label: 'Direktor almashganda qayta qabul', short: 'Qayta qabul', icon: '🔄',
    desc: "Eski direktor topshiradi, yangisi sanab qabul qiladi. Topilmagan va singan aktivlar eski direktor nomiga «Yo'qotishlar»ga yoziladi." },
  inventory: { label: 'Rejali inventarizatsiya', short: 'Inventarizatsiya', icon: '📋',
    desc: "Direktor o'zgarmaydi — joriy direktor bilan barcha aktivlar sanaladi, kamomad va shikast aniqlanadi." },
}
export const CSTATUS: Record<string, { label: string; tone: Tone }> = {
  counting: { label: 'Sanalmoqda', tone: 'accent' }, review: { label: 'Imzo kutilmoqda', tone: 'warn' },
  signed: { label: 'Imzolangan', tone: 'ok' }, cancelled: { label: 'Bekor qilingan', tone: 'neutral' },
}
export const LSTATUS: Record<string, { label: string; tone: Tone }> = {
  open: { label: 'Ochiq', tone: 'danger' }, compensated: { label: 'Qoplandi', tone: 'ok' }, written_off: { label: 'Hisobdan chiqarildi', tone: 'neutral' },
}
export const DOCS: Record<string, string> = { receipt: '🧾', invoice: '📄', warranty: '🛡️', contract: '📑', act: '📋', other: '📎' }

/** Bugungi sana YYYY-MM-DD (mahalliy vaqt) */
export const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }

/** Fayl yuklab olish (Excel) — token bilan */
export async function download(path: string, name: string) {
  const { auth } = await import('@restopos/api')
  const r = await fetch(`/api/v1${path}`, { headers: auth.token ? { Authorization: `Bearer ${auth.token}` } : {} })
  if (!r.ok) throw new Error("Faylni yuklab bo'lmadi")
  const u = URL.createObjectURL(await r.blob()), a = document.createElement('a')
  a.href = u; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(u), 2000)
}

/** QR matnidan inventar raqami: «…/admin/assets/a/OSH-0001» yoki to'g'ridan-to'g'ri «OSH-0001» */
export function invFromScan(text: string): string {
  const s = text.trim(), m = s.match(/\/assets\/a\/([^/?#\s]+)/i)
  return decodeURIComponent(m ? m[1] : s).toUpperCase()
}
