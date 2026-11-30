/**
 * Standart matni ↔ qadamlar. Matn bazada oddiy matn bo'lib saqlanadi (har qator — bitta qadam),
 * shuning uchun eski standartlar ham to'g'ri ko'rinadi: bitta qator bo'lsa — oddiy matn, ko'p qator — raqamli qadamlar.
 */
export function toSteps(body?: string | null): string[] {
  return (body ?? '').split(/\r?\n/).map(l => l.replace(/^\s*(\d+\s*[.)]|[-•*–—])\s*/, '').trim()).filter(Boolean)
}
export const fromSteps = (steps: string[]) => steps.map(s => s.trim()).filter(Boolean).join('\n')

/** Bo'lim rangi — nomidan doimiy (sariq ishlatilmaydi) */
const PALETTE = ['--series-1', '--series-2', '--series-3', '--series-4', '--accent-2']
export function catColor(cat?: string | null): string {
  if (!cat) return 'var(--muted)'
  let h = 0
  for (const ch of cat.toLowerCase()) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return `var(${PALETTE[h % PALETTE.length]})`
}
