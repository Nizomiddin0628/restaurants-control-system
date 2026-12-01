/**
 * Sana va vaqt — brauzer tiliga bog'liq emas. `toLocaleString('uz-UZ')` ba'zi brauzerlarda buziladi
 * («M11 30, Mon» yoki «2026-11-30»), shuning uchun hamma joyda shu funksiyalar ishlatiladi.
 */
const p2 = (n: number) => String(n).padStart(2, '0')
const d = (v: string | number | Date) => (v instanceof Date ? v : new Date(v))
/** 14:30 */
export const hm = (v?: string | number | Date | null) => { if (!v) return ''; const x = d(v); return `${p2(x.getHours())}:${p2(x.getMinutes())}` }
/** 30.11.2026 */
export const dmy = (v?: string | number | Date | null) => { if (!v) return '—'; const x = d(v); return `${p2(x.getDate())}.${p2(x.getMonth() + 1)}.${x.getFullYear()}` }
/** 30.11 14:30 */
export const dmHm = (v?: string | number | Date | null) => { if (!v) return ''; const x = d(v); return `${p2(x.getDate())}.${p2(x.getMonth() + 1)} ${hm(x)}` }
/** 30.11.2026 14:30 */
export const dmyHm = (v?: string | number | Date | null) => (v ? `${dmy(v)} ${hm(v)}` : '')
export const MONTHS = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust', 'sentyabr', 'oktyabr', 'noyabr', 'dekabr']
export const WD = ['Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh', 'Ya']
/** «dekabr 2026» */
export const monthYear = (v: Date) => `${MONTHS[v.getMonth()]} ${v.getFullYear()}`
/** «1-dek» */
export const dayMon = (v: Date) => `${v.getDate()}-${MONTHS[v.getMonth()].slice(0, 3)}`
/** «Du» — dushanbadan boshlab */
export const wdShort = (v: Date) => WD[(v.getDay() + 6) % 7]
/** 12 345,5 — son (bo'shliq bilan) */
export const num = (v: number) => v.toLocaleString('ru-RU').replace(/\u00a0|\u202f/g, ' ')
