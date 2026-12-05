/**
 * Standart matni ↔ qadamlar. Matn bazada oddiy matn bo'lib saqlanadi (har qator — bitta qadam),
 * shuning uchun eski standartlar ham to'g'ri ko'rinadi: bitta qator bo'lsa — oddiy matn, ko'p qator — raqamli qadamlar.
 * «# » bilan boshlangan qator — sarlavha (uzun standartni qismlarga bo'lish uchun); qadam raqami har sarlavhadan keyin 1 dan.
 * v66: «![Sarlavha | izoh](havola)» qatori — rasm. Ketma-ket rasmlar katakchada yonma-yon turadi (Dodo bazasi kabi).
 *      Qadam ichida «[matn](https://…)» yoki oddiy https://… — bosiladigan havola.
 */
export type Img = { src: string; title: string; cap: string }
export type Block = { h: boolean; text: string; n: number; img?: Img }
export type Row = { h: boolean; text: string; img?: Img }

const IMG = /^!\[([^\]]*)\]\((\S+?)\)$/
export function parseImg(l: string): Img | null {
  const m = l.trim().match(IMG)
  if (!m) return null
  const [title, ...cap] = m[1].split('|')
  return { src: m[2], title: title.trim(), cap: cap.join('|').trim() }
}
const clean = (x: string) => x.replace(/[[\]\n\r]/g, ' ').replace(/\s+/g, ' ').trim()
export const imgLine = (i: Img) => `![${clean(i.title).replace(/\|/g, '/')}${clean(i.cap) ? ' | ' + clean(i.cap) : ''}](${i.src.replace(/[\s()]/g, '')})`

/** Matndagi havolalar: [matn](https://…) va oddiy https://… */
export type Seg = { t: string; href?: string }
export function linkify(text: string): Seg[] {
  const out: Seg[] = []
  const re = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"»])/g
  let last = 0, m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    if (m.index > last) out.push({ t: text.slice(last, m.index) })
    out.push(m[1] ? { t: m[1], href: m[2] } : { t: m[3].replace(/^https?:\/\/(www\.)?/, '').slice(0, 48), href: m[3] })
    last = re.lastIndex
  }
  if (last < text.length) out.push({ t: text.slice(last) })
  return out
}

const strip = (l: string) => l.replace(/^\s*(\d+\s*[.)]|[-•*–—])\s*/, '').trim()

export function toBlocks(body?: string | null): Block[] {
  const out: Block[] = []
  let n = 0
  for (const raw of (body ?? '').split(/\r?\n/)) {
    const l = raw.trim()
    if (!l) continue
    const im = parseImg(l)
    if (im) { out.push({ h: false, text: im.title, n: 0, img: im }); continue }
    if (l.startsWith('#')) { const t = l.replace(/^#+\s*/, '').trim(); if (t) { out.push({ h: true, text: t, n: 0 }); n = 0 } continue }
    const t = strip(l)
    if (t) out.push({ h: false, text: t, n: ++n })
  }
  return out
}
export function toSteps(body?: string | null): string[] { return toBlocks(body).filter(b => !b.h && !b.img).map(b => b.text) }
export const fromSteps = (steps: string[]) => steps.map(s => s.trim()).filter(Boolean).join('\n')

/** Muharrir qatorlari (sarlavha yoki qadam) ↔ matn */
export const toRows = (body?: string | null): Row[] => toBlocks(body).map(b => (b.img ? { h: false, text: '', img: { ...b.img } } : { h: b.h, text: b.text }))
export const fromRows = (rows: Row[]) => rows
  .map(r => (r.img ? imgLine(r.img) : (r.h ? '# ' : '') + r.text.trim().replace(/^#+\s*/, '')))
  .filter(l => l && l !== '# ').join('\n')

/** Mavzu rangi — nomidan doimiy (sariq ishlatilmaydi) */
const PALETTE = ['--series-1', '--series-2', '--series-3', '--series-4', '--accent-2']
export function catColor(cat?: string | null): string {
  if (!cat) return 'var(--muted)'
  let h = 0
  for (const ch of cat.toLowerCase()) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return `var(${PALETTE[h % PALETTE.length]})`
}
