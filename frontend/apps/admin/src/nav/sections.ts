/**
 * Menyu tuzilmasi: asosiy bo'limlar → ichki modullar.
 * Modullar menyusi backenddan (me.nav, rol va yoqilgan modullar bo'yicha) keladi; bu yerda faqat qaysi bo'limga tegishliligi.
 * Yangi modul qo'shilsa — `routes` ga yo'lini yozing (yozilmasa «Boshqa» bo'limiga tushadi).
 */
import { computed, ref } from 'vue'
import { api } from '@restopos/api'
import { useRoute } from 'vue-router'
import { useAuth } from '@/stores/auth'
import { useUi } from '@/stores/ui'

export type NavItem = { route: string; label: { uz?: string; ru?: string; en?: string }; icon: string; order: number; perm?: string }
export type Section = { code: string; title: string; icon: string; emoji: string; color: string; desc: string; routes: string[] }
export type SectionView = Section & { items: (NavItem & { desc: string })[] }

export const SECTIONS: Section[] = [
  { code: 'sales', title: 'Savdo va xizmat', icon: 'receipt', emoji: '💳', color: '#F97316', desc: 'Kassa, kiosk, yetkazib berish, oshxona ekrani, zal va bron',
    routes: ['/pos', '/kiosk', '/delivery', '/courier', '/kds', '/tables', '/reservations'] },
  { code: 'menu', title: 'Menyu', icon: 'book', emoji: '🍽️', color: '#EC4899', desc: 'Taomlar, narxlar, stop-list, eng ko\'p sotilganlar',
    routes: ['/catalog'] },
  // v64: sherik so'rovi — kompaniya qadriyatlari alohida bo'lim (menyuda «Menyu»dan keyin)
  { code: 'values', title: 'Kompaniya qadriyatlari', icon: 'flag', emoji: '🧭', color: '#D946EF', desc: 'Missiya, vizyon, qadriyatlar va ichki qoidalar: korporativ kodeks, mehnat tartibi',
    routes: ['/values'] },
  { code: 'clients', title: 'Mijozlar va marketing', icon: 'star', emoji: '❤️', color: '#F43F5E', desc: 'Mijozlar va bonus, mehmonlar fikri, Telegram bot, sayt',
    routes: ['/crm', '/guest', '/telegram', '/site'] },
  { code: 'stock', title: 'Ombor va xarid', icon: 'box', emoji: '📦', color: '#3B82F6', desc: 'Qoldiq va tannarx, zagotovka, zakup, bozorlik, bayram prognozi',
    routes: ['/inventory', '/production', '/procurement', '/market', '/forecast'] },
  { code: 'assets', title: 'Investitsiya va aktivlar', icon: 'archive', emoji: '🏗️', color: '#F59E0B', desc: "Filial investitsiyasi, jihozlar va QR yorliqlar, dalolatnomalar, ta'mir, yo'qotishlar",
    routes: ['/assets'] },
  { code: 'team', title: 'Xodimlar', icon: 'users', emoji: '👥', color: '#10B981', desc: 'Smena boshqaruvi, xodimlar va kirish, davomat, ishga olish, KPI, tuzilma',
    routes: ['/shift', '/hr', '/users', '/recruiting', '/kpi', '/org', '/positions'] },
  { code: 'training', title: "O'qitish", icon: 'cap', emoji: '🎓', color: '#14B8A6', desc: 'Kurslar, video darslar, testlar, topshiriqlar',
    routes: ['/training'] },
  { code: 'kb', title: 'Standartlar bazasi', icon: 'doc', emoji: '📚', color: '#0EA5E9', desc: "Ish standartlari: bo'limlar, mavzular, qadamma-qadam qoidalar",
    routes: ['/kb'] },
  // v66: sherik so'rovi — Marketing bazasi ham Standartlar bazasi kabi menyuda alohida (ichki ro'yxatda emas), bosilganda darhol ochiladi
  { code: 'mkt', title: 'Marketing bazasi', icon: 'megaphone', emoji: '📣', color: '#F43F5E', desc: "Aksiyalar, reklama kampaniyalari, keyslar, kontent-reja, brend",
    routes: ['/marketing'] },
  { code: 'work', title: 'Vazifa va loyihalar', icon: 'check', emoji: '✅', color: '#8B5CF6', desc: 'Chek-listlar, vazifalar, audit va katta loyihalar',
    routes: ['/checklists', '/tasks', '/checks', '/projects'] },
  { code: 'finance', title: 'Buxgalteriya va moliya', icon: 'chart', emoji: '📊', color: '#06B6D4', desc: "Kassa kitobi, oylik va avans, soliq hisoboti, foyda-zarar, yo'qotishlar",
    routes: ['/accounting', '/reports', '/losses'] },
  { code: 'settings', title: 'Sozlamalar', icon: 'sliders', emoji: '⚙️', color: '#64748B', desc: 'Filiallar, modullar, integratsiyalar, restoran sozlamalari, yordam',
    routes: ['/branches', '/modules', '/module-settings', '/integrations', '/settings', '/support'] },
  { code: 'security', title: 'Xavfsizlik va audit', icon: 'shield', emoji: '🛡️', color: '#6366F1', desc: "Kirish tarixi, yangi qurilmalar, kim nimani o'zgartirgani",
    routes: ['/security', '/audit'] },
  // AI Kotib — asosiy menyuning eng oxirida (rahbar/menejer; bitta sahifa — to'g'ridan-to'g'ri ochiladi)
  { code: 'ai', title: 'AI Kotib', icon: 'spark', emoji: '🤖', color: '#A855F7', desc: "Hisobot, savol-javob, Telegram'da ovozli buyruq",
    routes: ['/ai'] },
]

/** Har modul kartasi uchun bir qatorli tushuntirish (bo'lim sahifasida) */
export const DESC: Record<string, string> = {
  '/pos': "Buyurtma olish, to'lov, smena ochish-yopish — internet uzilsa ham ishlaydi",
  '/kiosk': "Mehmon o'zi buyurtma beradigan kiosk, Windows kassa dasturi, Uzum va Yandex",
  '/kds': 'Oshpazlar uchun buyurtmalar ekrani',
  '/tables': 'Zal xaritasi, stollar holati, ofitsiantlar',
  '/reservations': 'Stol bron qilish va navbat',
  '/delivery': 'Telefon buyurtmasi, kuryerlar navbati, yetkazish vaqti va tarix',
  '/courier': "Kuryer: qo'limdagi buyurtmalar, manzil, «Yetkazdim»",
  '/catalog': 'Taomlar, narxlar, qo\'shimchalar, stop-list',
  '/crm': 'Mijozlar bazasi, keshbek, promo-kodlar',
  '/guest': 'Stoldagi QR kod orqali baho va fikr, shikoyatlarni hal qilish',
  '/telegram': 'Bot, Mini App, xabar tarqatish',
  '/site': 'Restoran sayti, logotip va ranglar',
  '/inventory': 'Qoldiq, kirim, tex-karta, tannarx, xarid rejasi',
  '/production': 'Zagotovka rejasi, partiyalar, chiqim nazorati',
  '/procurement': "Ta'minotchilar, bozorlar ro'yxati, narx, buyurtma, qarz",
  '/market': 'Bozorchi avansi, xarid, taksi/hammol, kamomad',
  '/forecast': 'Bayramlar, ob-havo va savdo prognozi',
  '/assets': "Investitsiya, aktivlar va QR yorliqlar, direktorga topshirish dalolatnomasi, ta'mir",
  '/shift': "Bugun kim ishda va qayerda, hafta jadvali, smena topshirish, davomat",
  '/hr': 'Xodimlar ro\'yxati, smena, davomat, oylik',
  '/recruiting': 'Vakansiyalar, nomzodlar, suhbatlar',
  '/kpi': 'Baholash, KPI va reyting',
  '/training': 'Kurslar, testlar, sertifikatlar, topshiriqlar',
  '/kb': "Ish standartlari — bo'limlar va mavzular bo'yicha, kim tanishgani bilan",
  '/values': "Missiya, vizyon, qadriyatlar; korporativ kodeks, ichki mehnat tartibi, rag'bat va javobgarlik",
  '/marketing': "Aksiyalar, reklama kampaniyalari, keyslar, kontent-reja, brend — bo'limlar va mavzular bo'yicha",
  '/org': "Bo'limlar va kim kimga bo'ysunadi",
  '/positions': 'Lavozim vazifalari va talablari',
  '/checklists': 'Ochilish, yopilish, tozalik — har kuni galochka va foto bilan',
  '/tasks': 'Kundalik vazifalar, muammolar, nazorat',
  '/checks': "Standartlar bo'yicha tekshiruv, foto-hisobot, filiallar reytingi",
  '/projects': "Filial ochish, yangi menyu, ta'mir — katta ishlar",
  '/accounting': "Kunlik kassa kitobi, oylik va avans to'lovlari, soliq uchun Excel",
  '/reports': 'Savdo, foyda-zarar, pul oqimi, balans va qarzlar, filiallar foydasi',
  '/losses': "Chegirma, qaytarilgan va bekor qilingan cheklar, o'chirilgan taom, kassa va ombor kamomadi — kim, qancha",
  '/ai': "Ertalabki hisobot va ovozli buyruqlar — Telegram'da rahbar kotibi",
  '/branches': "Filiallar, manzil, ish vaqti",
  '/users': "Kim kiradi va qaysi bo'limlarni ko'radi: lavozim, filial, AI Kotib",
  '/modules': "Modullarni yoqish va o'chirish",
  '/module-settings': "Har bo'limning ish qoidalari: soliq foizi, zaxira, kechikish, ogohlantirishlar",
  '/settings': 'Restoran va profil sozlamalari',
  '/support': 'Texnik yordam va platforma bilan aloqa',
  '/audit': "Kim, qachon, nimani o'zgartirgani",
  '/security': 'Kim, qachon, qaysi qurilmadan kirdi; shubhali kirishlar',
  '/integrations': "To'lov, Telegram, SMS, AI va boshqa ulangan xizmatlar holati",
}

const TAIL: NavItem[] = [
  { route: '/branches', label: { uz: 'Filiallar', ru: 'Филиалы', en: 'Branches' }, icon: 'store', order: 80, perm: 'core.branches.manage' },
  { route: '/users', label: { uz: 'Xodimlar va kirish', ru: 'Сотрудники и доступ', en: 'Staff & access' }, icon: 'users', order: 85, perm: 'core.users.manage' },
  { route: '/modules', label: { uz: 'Modullar', ru: 'Модули', en: 'Modules' }, icon: 'sliders', order: 95, perm: 'core.modules.manage' },
  { route: '/module-settings', label: { uz: 'Modul sozlamalari', ru: 'Настройки модулей', en: 'Module settings' }, icon: 'wrench', order: 95.2, perm: 'core.settings.view' },
  { route: '/integrations', label: { uz: 'Integratsiyalar', ru: 'Интеграции', en: 'Integrations' }, icon: 'globe', order: 95.5, perm: 'core.settings.view' },
  { route: '/settings', label: { uz: 'Sozlamalar', ru: 'Настройки', en: 'Settings' }, icon: 'bars', order: 96, perm: 'core.settings.view' },
  { route: '/support', label: { uz: 'Yordam', ru: 'Поддержка', en: 'Support' }, icon: 'headset', order: 97, perm: 'core.settings.view' },
  { route: '/security', label: { uz: 'Kirish va xavfsizlik', ru: 'Входы и безопасность', en: 'Sign-ins & security' }, icon: 'shield', order: 97.5, perm: 'core.users.manage' },
  { route: '/audit', label: { uz: "O'zgarishlar tarixi", ru: 'Журнал изменений', en: 'Audit log' }, icon: 'clock', order: 98, perm: 'core.settings.view' },
]
export const HOME: NavItem = { route: '/', label: { uz: 'Boshqaruv paneli', ru: 'Панель', en: 'Dashboard' }, icon: 'home', order: 0 }

export const matches = (route: string, path: string) => (route === '/' ? path === '/' : path === route || path.startsWith(route + '/'))

export function useNav() {
  const a = useAuth(), route = useRoute()
  const items = computed<NavItem[]>(() => [...((a.me?.nav ?? []) as NavItem[]), ...TAIL.filter(i => !i.perm || a.can(i.perm))])
  const sections = computed<SectionView[]>(() => {
    const used = new Set<string>()
    const out: SectionView[] = SECTIONS.map(s => {
      const its = items.value.filter(i => s.routes.includes(i.route)).sort((x, y) => s.routes.indexOf(x.route) - s.routes.indexOf(y.route))
      its.forEach(i => used.add(i.route))
      return { ...s, items: its.map(i => ({ ...i, desc: DESC[i.route] ?? '' })) }
    })
    const rest = items.value.filter(i => !used.has(i.route))
    if (rest.length) out.splice(out.length - 3, 0, { code: 'other', title: 'Boshqa', icon: 'bars', emoji: '🧩', color: '#475569', desc: 'Qo\'shimcha modullar', routes: rest.map(r => r.route), items: rest.map(i => ({ ...i, desc: DESC[i.route] ?? '' })) })
    return out.filter(s => s.items.length)
  })
  /** Joriy sahifa qaysi bo'limda: /s/<kod> yoki modul yo'li bo'yicha (ichki sahifalar ham, masalan /projects/5) */
  const current = computed<SectionView | null>(() => {
    const p = route.path
    if (p.startsWith('/s/')) return sections.value.find(s => s.code === p.slice(3)) ?? null
    return sections.value.find(s => s.items.some(i => matches(i.route, p))) ?? null
  })
  const currentItem = computed(() => current.value?.items.find(i => matches(i.route, route.path)) ?? null)
  /** Bo'limga kirish: bitta modul bo'lsa — to'g'ridan-to'g'ri o'sha sahifaga */
  const sectionLink = (s: SectionView) => (s.items.length === 1 ? s.items[0].route : `/s/${s.code}`)
  return { items, sections, current, currentItem, sectionLink }
}

/** Bo'lim ko'rsatkichlari (/dashboard/sections) — bir marta yuklanadi, 60 soniyada yangilanadi, sahifalar o'rtasida ulashiladi */
export type Kpi = { label: string; value: string | number; hint: string; tone: '' | 'ok' | 'warn' | 'bad'; route: string; icon: string }
const stats = ref<Record<string, Kpi[]> | null>(null)
let loadedAt = 0
let loadedFor = ''
let pending: Promise<void> | null = null
export function useSectionStats() {
  /** period: today | yesterday | week | month | year — plitkalardagi raqamlar shu davr bo'yicha */
  async function load(force = false, period = 'today'): Promise<void> {
    if (pending) await pending
    const ui = useUi(), b = ui.branch, key = `${b}|${period}`
    if (key !== loadedFor) force = true
    if (!force && stats.value && Date.now() - loadedAt < 60_000) return
    pending = api.get<Record<string, Kpi[]>>('/dashboard/sections', { ...(b ? { branch_id: b } : {}), period })
      .then((r) => { stats.value = r; loadedAt = Date.now(); loadedFor = key }).catch(() => { /* ko'rsatkichsiz ham ishlaydi */ }).finally(() => { pending = null })
    return pending
  }
  return { stats, load }
}
