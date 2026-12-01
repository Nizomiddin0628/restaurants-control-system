/**
 * Standart matni ↔ qadamlar. Matn bazada oddiy matn bo'lib saqlanadi (har qator — bitta qadam),
 * shuning uchun eski standartlar ham to'g'ri ko'rinadi: bitta qator bo'lsa — oddiy matn, ko'p qator — raqamli qadamlar.
 * «# » bilan boshlangan qator — sarlavha (uzun standartni qismlarga bo'lish uchun); qadam raqami har sarlavhadan keyin 1 dan.
 */
export type Block = { h: boolean; text: string; n: number }
export type Row = { h: boolean; text: string }

const strip = (l: string) => l.replace(/^\s*(\d+\s*[.)]|[-•*–—])\s*/, '').trim()

export function toBlocks(body?: string | null): Block[] {
  const out: Block[] = []
  let n = 0
  for (const raw of (body ?? '').split(/\r?\n/)) {
    const l = raw.trim()
    if (!l) continue
    if (l.startsWith('#')) { const t = l.replace(/^#+\s*/, '').trim(); if (t) { out.push({ h: true, text: t, n: 0 }); n = 0 } continue }
    const t = strip(l)
    if (t) out.push({ h: false, text: t, n: ++n })
  }
  return out
}
export function toSteps(body?: string | null): string[] { return toBlocks(body).filter(b => !b.h).map(b => b.text) }
export const fromSteps = (steps: string[]) => steps.map(s => s.trim()).filter(Boolean).join('\n')

/** Muharrir qatorlari (sarlavha yoki qadam) ↔ matn */
export const toRows = (body?: string | null): Row[] => toBlocks(body).map(b => ({ h: b.h, text: b.text }))
export const fromRows = (rows: Row[]) => rows.map(r => ({ h: r.h, text: r.text.trim().replace(/^#+\s*/, '') })).filter(r => r.text).map(r => (r.h ? '# ' : '') + r.text).join('\n')

/** Mavzu rangi — nomidan doimiy (sariq ishlatilmaydi) */
const PALETTE = ['--series-1', '--series-2', '--series-3', '--series-4', '--accent-2']
export function catColor(cat?: string | null): string {
  if (!cat) return 'var(--muted)'
  let h = 0
  for (const ch of cat.toLowerCase()) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return `var(${PALETTE[h % PALETTE.length]})`
}
