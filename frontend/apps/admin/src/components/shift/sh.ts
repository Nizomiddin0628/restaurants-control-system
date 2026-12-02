/** Smena boshqaruvi — umumiy yorliqlar va vaqt yordamchilari. */
type Tone = 'ok' | 'warn' | 'danger' | 'info' | 'neutral' | 'accent'
export const STATUS: Record<string, { label: string; tone: Tone }> = {
  work: { label: 'Ishda', tone: 'ok' }, break: { label: 'Tanaffusda', tone: 'info' }, late: { label: 'Kechikmoqda', tone: 'danger' },
  soon: { label: 'Kelishi kutilmoqda', tone: 'accent' }, later: { label: 'Keyinroq keladi', tone: 'neutral' },
  absent: { label: 'Kelmadi', tone: 'danger' }, left: { label: 'Ketdi', tone: 'neutral' },
}
export const KIND: Record<string, { label: string; icon: string }> = {
  lead: { label: 'Boshqaruv', icon: '🧭' }, cash: { label: 'Kassa', icon: '💳' }, kitchen: { label: 'Oshxona', icon: '👨‍🍳' }, hall: { label: 'Zal', icon: '🍽️' },
  delivery: { label: 'Yetkazish va call', icon: '🛵' }, clean: { label: 'Tozalik', icon: '🧽' }, other: { label: 'Boshqa', icon: '📌' },
}
export const KIND_ORDER = ['lead', 'cash', 'kitchen', 'hall', 'delivery', 'clean', 'other']
export const WD = ['Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh', 'Ya']
export const WD_FULL = ['Dushanba', 'Seshanba', 'Chorshanba', 'Payshanba', 'Juma', 'Shanba', 'Yakshanba']

/** Smena turi rangi (sariq yo'q): vaqtga qarab — ertalabki, kunduzgi, kechki, to'liq */
export function tone(start?: string | null, end?: string | null): string {
  if (!start || !end) return ''
  const a = Number(start.slice(0, 2)), b = Number(end.slice(0, 2)) || 24
  if (b - a >= 11) return 'full'
  if (a <= 9) return 'morning'
  if (a >= 13) return 'evening'
  return 'day'
}
export const TONE_LABEL: Record<string, string> = { morning: 'Ertalabki', day: 'Kunduzgi', evening: 'Kechki', full: "To'liq" }

/** YYYY-MM-DD (mahalliy) */
export const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const parseDay = (s: string) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d) }
export const monday = (d: Date) => { const x = new Date(d); x.setHours(0, 0, 0, 0); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x }
export const addDays = (d: Date, n: number) => { const x = new Date(d); x.setDate(x.getDate() + n); return x }
/** 135 → «2 soat 15 daq» */
export function dur(min?: number | null): string {
  const m = Math.max(0, Math.round(min ?? 0)), h = Math.floor(m / 60), r = m % 60
  return h ? `${h} soat${r ? ` ${r} daq` : ''}` : `${r} daq`
}
