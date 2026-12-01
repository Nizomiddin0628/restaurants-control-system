/** Chek-listlar: holat nomlari va ranglari, sana ko'rinishi (brauzer tiliga bog'liq emas). */
export type ClStatus = 'done' | 'late_done' | 'overdue' | 'progress' | 'todo'

export const STATUS: Record<ClStatus, { label: string; tone: 'ok' | 'warn' | 'danger' | 'info' | 'neutral' }> = {
  done: { label: 'Bajarildi', tone: 'ok' },
  late_done: { label: 'Kechikib bajarildi', tone: 'warn' },
  overdue: { label: 'Kechikdi', tone: 'danger' },
  progress: { label: 'Bajarilmoqda', tone: 'info' },
  todo: { label: 'Kutilmoqda', tone: 'neutral' },
}

const MONTHS = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust', 'sentyabr', 'oktyabr', 'noyabr', 'dekabr']
const WEEK = ['yakshanba', 'dushanba', 'seshanba', 'chorshanba', 'payshanba', 'juma', 'shanba']
export const WD_SHORT = ['Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh', 'Ya']

/** «1-dekabr, seshanba» — uz-UZ formati ba'zi brauzerlarda buziladi, shuning uchun qo'lda */
export function dayLong(iso: string): string {
  const d = new Date(iso + (iso.length === 10 ? 'T12:00:00' : ''))
  return `${d.getDate()}-${MONTHS[d.getMonth()]}, ${WEEK[d.getDay()]}`
}
/** «Du 30» — grafik ostidagi qisqa yozuv */
export function dayShort(iso: string): string {
  const d = new Date(iso + 'T12:00:00')
  return `${WD_SHORT[(d.getDay() + 6) % 7]} ${d.getDate()}`
}
export const pctTone = (p: number | null | undefined) => (p == null ? '' : p >= 90 ? 'ok' : p >= 70 ? 'mid' : 'low')
