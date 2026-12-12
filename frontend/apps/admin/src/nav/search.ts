/**
 * Menyudagi aqlli qidiruv (v64): foydalanuvchi yozayotganda qaysi bo'lim, sahifa, tab yoki sozlamani
 * qidirayotganini taxmin qiladi va eng ehtimolini birinchi «Taxminan shuni qidiryapsiz» qilib ko'rsatadi.
 *
 *  • Indeks: menyudagi sahifalar (rol va yoqilgan modullar bo'yicha) + har sahifaning ichki tablari va sozlamalari (DEEP).
 *    DEEP yozuvi faqat ota-sahifasi menyuda bo'lsa ko'rinadi — ruxsat yo'q joy taklif qilinmaydi.
 *  • Har yozuvga sinonimlar: o'zbekcha, ruscha, inglizcha va ko'p uchraydigan so'zlar (KEYS).
 *  • Moslashtirish: katta-kichik harf, apostrof turlari (o' oʻ o` o‘), kirill yozuvi (касса → kassa, омбор → ombor),
 *    so'z boshi, so'z ichi va bitta-ikkita harf xatosi (oylk → oylik, ombr → ombor).
 */
import type { SectionView } from './sections'

export type HitKind = 'page' | 'tab' | 'setting'
export type Entry = { route: string; title: string; path: string[]; icon: string; kind: HitKind; keys: string; parent?: string; color?: string }
export type Hit = Entry & { score: number; why: string }

// ------------------------------------------------------------------ matnni bir xil ko'rinishga keltirish
const CYR: Record<string, string> = {
  а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'yo', ж: 'j', з: 'z', и: 'i', й: 'y', к: 'k', л: 'l', м: 'm', н: 'n', о: 'o',
  п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'x', ц: 's', ч: 'ch', ш: 'sh', щ: 'sh', ъ: '', ы: 'i', ь: '', э: 'e', ю: 'yu',
  я: 'ya', ў: 'o', қ: 'q', ғ: 'g', ҳ: 'h',
}
export function norm(s: string): string {
  return (s || '').toLowerCase()
    .replace(/[а-яёўқғҳ]/g, (c) => CYR[c] ?? c)
    .replace(/[ʻʼ'`‘’´]/g, '')            // o'zbekcha apostrof: o' = o (qidiruvda farq qilmasin)
    .replace(/[^a-z0-9]+/g, ' ').trim()
}
const words = (s: string) => norm(s).split(' ').filter(Boolean)

/** Damerau-Levenshtein (cheklangan): ikki so'z orasidagi harf xatolari soni, `max` dan oshsa — to'xtaydi */
function dist(a: string, b: string, max: number): number {
  if (Math.abs(a.length - b.length) > max) return max + 1
  const d: number[][] = Array.from({ length: a.length + 1 }, (_, i) => [i, ...Array(b.length).fill(0)])
  for (let j = 1; j <= b.length; j++) d[0][j] = j
  for (let i = 1; i <= a.length; i++) {
    let best = max + 1
    for (let j = 1; j <= b.length; j++) {
      const c = a[i - 1] === b[j - 1] ? 0 : 1
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1)
      best = Math.min(best, d[i][j])
    }
    if (best > max) return max + 1
  }
  return d[a.length][b.length]
}

/** Bitta qidiruv so'zi bitta yozuv so'ziga qanchalik mos: 1 — aynan, 0 — umuman */
function wordScore(q: string, w: string): number {
  if (q === w) return 1
  if (w.startsWith(q)) return q.length >= 2 ? 0.92 : 0.5
  if (q.length >= 3 && w.includes(q)) return 0.72
  if (q.length >= 4) {
    const max = q.length >= 7 ? 2 : 1
    if (dist(q, w, max) <= max) return 0.66
    if (w.length > q.length && dist(q, w.slice(0, q.length), max) <= max) return 0.6     // so'z boshi xato bilan: «ombr» → «ombordagi»
  }
  return 0
}

// ------------------------------------------------------------------ sinonimlar (sahifa yo'li → so'zlar)
const KEYS: Record<string, string> = {
  '/': 'bosh sahifa panel dashboard glavnaya главная панель статистика savdo bugun',
  '/pos': 'kassa pos chek tolov sotuv buyurtma olish smena ochish yopish z hisobot naqd karta oflayn internetsiz касса чек оплата продажа смена офлайн',
  '/kiosk': 'kiosk samoobsluzhivanie planshet sensor ekran exe dastur windows kassa dasturi yuklab olish printer chek printeri uzum tezkor yandex eats agregator киоск самообслуживание программа принтер',
  '/delivery': 'yetkazib berish dostavka kuryer call markaz telefon buyurtma operator доставка курьер колл центр заказ по телефону',
  '/courier': 'kuryer yetkazdim manzil курьер мои заказы',
  '/kds': 'oshxona ekrani oshpaz kds kitchen кухня экран повар',
  '/tables': 'stol zal xarita ofitsiant стол зал официант',
  '/reservations': 'bron navbat joy band qilish бронь резерв очередь',
  '/catalog': 'menyu taom narx stop list kategoriya qoshimcha модификатор блюдо цена меню стоп лист прайс',
  '/crm': 'mijoz bonus keshbek promo kod sodiqlik daraja клиент бонус кэшбэк промокод лояльность',
  '/marketing': 'marketing aksiya reklama kampaniya keys kontent instagram smm brend maket banner акция реклама кампания кейс контент бренд маркетинг',
  '/guest': 'mehmon fikr baho shikoyat qr otziv отзыв гость жалоба оценка',
  '/telegram': 'telegram bot mini app xabar tarqatish rassilka obunachi телеграм бот рассылка',
  '/site': 'sayt logotip rang brend domen сайт логотип цвет',
  '/inventory': 'ombor qoldiq mahsulot xomashyo tex karta retsept tannarx kirim inventarizatsiya chiqindi склад остаток техкарта себестоимость приход инвентаризация',
  '/production': 'ishlab chiqarish zagotovka yarim tayyor polufabrikat qiyma xamir partiya oshxona sex chiqim nazorati производство заготовка полуфабрикат фарш тесто партия выход',
  '/procurement': 'zakup xarid taminotchi postavshik narx qarz buyurtma закуп поставщик закупка долг',
  '/market': 'bozorlik bozorchi avans taksi hammol bozor qoldiq ortib qolgan ertangi royxat ertangi ro\'yxat рынок закупка на базаре',
  '/forecast': 'prognoz bayram ob havo reja прогноз праздник погода',
  '/assets': 'aktiv jihoz investitsiya inventar qr yorliq dalolatnoma tamir eskirish актив оборудование инвестиция акт ремонт',
  '/shift': 'smena jadval grafik kim ishda kechikdi tanaffus topshirish davomat смена график опоздание перерыв',
  '/hr': 'xodim xodimlar royxati yangi xodim qoshish kadr maosh davomat сотрудник кадры табель',
  '/users': 'foydalanuvchi kirish rol ruxsat huquq dostup parol пользователь доступ роль права',
  '/recruiting': 'ishga olish vakansiya nomzod rezyume suhbat вакансия кандидат найм',
  '/kpi': 'kpi baholash reyting bonus attestatsiya оценка рейтинг kpi',
  '/org': 'tuzilma struktura bolim boysunish org структура',
  '/positions': 'lavozim yoriqnoma vazifa majburiyat должность инструкция обязанности',
  '/training': 'oqitish kurs video dars test sertifikat обучение курс урок тест',
  '/kb': 'standart bilimlar bazasi qoida sop yoriqnoma стандарт база знаний регламент',
  '/values': 'kompaniya qadriyatlar missiya vizyon madaniyat ichki qoida kodeks mehnat tartibi intizom ценности миссия корпоративный кодекс правила внутренний распорядок',
  '/checklists': 'chek list ochilish yopilish tozalik galochka чек лист открытие закрытие уборка',
  '/tasks': 'vazifa topshiriq muammo kanban задача поручение',
  '/checks': 'audit tekshiruv reyting filial аудит проверка',
  '/projects': 'loyiha filial ochish tamir проект',
  '/accounting': 'buxgalteriya buxgalter kassa kitobi kirim chiqim avans oylik maosh soliq aylanma soligi excel бухгалтерия кассовая книга аванс зарплата налог',
  '/reports': 'hisobot otchet foyda zarar pnl savdo food cost moliya pul oqimi balans отчет прибыль выручка',
  '/losses': 'yoqotish chegirma bekor qaytarish kamomad ogrilik nazorat потери скидка отмена возврат недостача воровство',
  '/ai': 'ai kotib suniy intellekt ovoz hisobot ии ассистент',
  '/branches': 'filial manzil ish vaqti филиал адрес',
  '/modules': 'modul yoqish ochirish модуль',
  '/module-settings': 'modul sozlamalari qoida foiz soliq aylanma zaxira kechikish ogohlantirish food cost keshbek настройки модулей процент налог',
  '/integrations': 'integratsiya payme click sms eskiz telegram token api ulash интеграция подключение',
  '/settings': 'sozlama til tema pin parol profil настройки язык тема пароль',
  '/support': 'yordam murojaat texnik tikket поддержка помощь',
  '/security': 'xavfsizlik kirish tarixi qurilma shubhali безопасность входы устройство',
  '/audit': 'ozgarishlar tarixi kim nima ozgartirdi log журнал изменений',
}

// ------------------------------------------------------------------ sahifa ichidagi tablar va sozlamalar
const DEEP: { route: string; parent: string; title: string; kind: HitKind; keys: string }[] = [
  // savdo
  { route: '/pos', parent: '/pos', title: 'Smenani ochish va yopish (Z-hisobot)', kind: 'tab', keys: 'smena ochish yopish z otchet inkassatsiya naqd kassa smenasi закрыть смену' },
  { route: '/delivery?tab=new', parent: '/delivery', title: 'Telefon buyurtmasi (yangi)', kind: 'tab', keys: 'yangi buyurtma telefon operator call новый заказ' },
  { route: '/delivery?tab=couriers', parent: '/delivery', title: 'Kuryerlar navbati', kind: 'tab', keys: 'kuryerlar navbat курьеры' },
  { route: '/delivery?tab=history', parent: '/delivery', title: 'Yetkazishlar tarixi', kind: 'tab', keys: 'tarix kechikkan история' },
  // menyu va ombor
  { route: '/catalog', parent: '/catalog', title: 'Stop-list (taomni vaqtincha o\'chirish)', kind: 'tab', keys: 'stop list tugadi yoq стоп лист' },
  { route: '/catalog', parent: '/catalog', title: 'Excel\'dan menyu yuklash', kind: 'tab', keys: 'excel import yuklash импорт' },
  { route: '/inventory?tab=recipes', parent: '/inventory', title: 'Tex-kartalar (retseptlar)', kind: 'tab', keys: 'tex karta retsept gramm техкарта рецепт' },
  { route: '/inventory?tab=purchase', parent: '/inventory', title: 'Kirim (xarid qabul qilish)', kind: 'tab', keys: 'kirim prixod qabul приход' },
  { route: '/inventory?tab=movements', parent: '/inventory', title: 'Inventarizatsiya, chiqindi, ko\'chirish', kind: 'tab', keys: 'inventarizatsiya sanash chiqindi spisanie kochirish инвентаризация списание' },
  { route: '/inventory?tab=plan', parent: '/inventory', title: 'Xarid rejasi (nima tugayapti)', kind: 'tab', keys: 'xarid reja kam qoldi tugayapti план закупок' },
  { route: '/production?tab=semis', parent: '/production', title: 'Yarim tayyorlar va ularning tex-kartasi', kind: 'tab', keys: 'yarim tayyor polufabrikat qiyma xamir tex karta tannarx полуфабрикат техкарта' },
  { route: '/production?tab=control', parent: '/production', title: 'Chiqim nazorati (kam chiqqan partiyalar)', kind: 'tab', keys: 'chiqim vyxod norma kam chiqdi oshpaz hisobdan chiqarish выход норма списание' },
  { route: '/production?day=tomorrow', parent: '/production', title: 'Ertangi zagotovka rejasi', kind: 'tab', keys: 'ertaga reja zagotovka kechqurun завтра план заготовки' },
  { route: '/procurement?tab=suppliers', parent: '/procurement', title: "Ta'minotchilar", kind: 'tab', keys: 'taminotchi postavshik поставщики' },
  { route: '/procurement?tab=debts', parent: '/procurement', title: "Ta'minotchilarga qarz", kind: 'tab', keys: 'qarz dolg tolov долг' },
  { route: '/procurement?tab=prices', parent: '/procurement', title: 'Mahsulot narxlari', kind: 'tab', keys: 'narx tarixi цены' },
  // mijozlar
  { route: '/crm?tab=promos', parent: '/crm', title: 'Promo-kodlar', kind: 'tab', keys: 'promo kod chegirma kupon промокод' },
  { route: '/crm?tab=settings', parent: '/crm', title: 'Bonus va keshbek sozlamalari', kind: 'setting', keys: 'bonus foiz keshbek daraja kumush oltin настройки бонусов' },
  { route: '/guest?tab=complaints', parent: '/guest', title: 'Shikoyatlar', kind: 'tab', keys: 'shikoyat past baho жалобы' },
  { route: '/guest?tab=qr', parent: '/guest', title: 'Stol QR kodlari (chop etish)', kind: 'tab', keys: 'qr kod chop etish stol печать qr' },
  { route: '/telegram?tab=broadcast', parent: '/telegram', title: 'Xabar tarqatish', kind: 'tab', keys: 'rassilka xabar yuborish obunachilarga рассылка' },
  { route: '/telegram?tab=alerts', parent: '/telegram', title: 'Rahbar hisobotlari Telegram\'da (AIDA kabi)', kind: 'tab', keys: 'aida hisobot ogohlantirish bekor qilingan chek stop list tushum metrika kunlik hisobot kuryerlar tugilgan kun guruh отчеты уведомления' },
  { route: '/telegram?tab=setup', parent: '/telegram', title: 'Bot sozlamalari (token)', kind: 'setting', keys: 'bot token ulash botfather mini app настройка бота' },
  // xodimlar
  { route: '/hr', parent: '/hr', title: "Yangi xodim qo'shish", kind: 'tab', keys: 'yangi xodim qoshish ishga olish добавить сотрудника' },
  { route: '/hr?tab=payroll', parent: '/hr', title: 'Oylik hisoblash', kind: 'tab', keys: 'oylik maosh ish haqi avans hisoblash зарплата расчет' },
  { route: '/hr?tab=attendance', parent: '/hr', title: 'Davomat', kind: 'tab', keys: 'davomat keldi ketdi tabel табель посещаемость' },
  { route: '/hr?tab=schedule', parent: '/hr', title: 'Ish jadvali', kind: 'tab', keys: 'jadval grafik график' },
  { route: '/shift?tab=week', parent: '/shift', title: 'Smena jadvali (hafta)', kind: 'tab', keys: 'hafta jadvali grafik smena неделя график' },
  { route: '/shift?tab=handover', parent: '/shift', title: 'Smena topshirish dalolati', kind: 'tab', keys: 'topshirish qabul qilish dalolat передача смены' },
  { route: '/shift?tab=report', parent: '/shift', title: 'Davomat hisoboti (kechikishlar)', kind: 'tab', keys: 'kechikish kelmadi davomat опоздания' },
  { route: '/users', parent: '/users', title: 'Xodimga panelga kirish berish', kind: 'setting', keys: 'kirish berish rol ruxsat yangi foydalanuvchi доступ' },
  // o'qitish va qoidalar
  { route: '/training?tab=courses', parent: '/training', title: 'Kurslar', kind: 'tab', keys: 'kurs dars video курсы' },
  { route: '/training?tab=report', parent: '/training', title: "O'qitish hisoboti", kind: 'tab', keys: 'kim otdi hisobot отчет обучения' },
  { route: '/values?tab=rules', parent: '/values', title: 'Ichki qoidalar (kodeks, mehnat tartibi)', kind: 'tab', keys: 'korporativ kodeks ichki mehnat tartibi rag bat javobgarlik intizom jarima bonus корпоративный кодекс' },
  { route: '/values?tab=map', parent: '/values', title: 'Hujjatlar xaritasi (12 ta hujjat)', kind: 'tab', keys: 'hujjat arxitektura xarita документы' },
  // moliya
  { route: '/accounting', parent: '/accounting', title: 'Kassa kitobi', kind: 'tab', keys: 'kassa kitobi kunlik kirim chiqim кассовая книга' },
  { route: '/accounting?tab=payroll', parent: '/accounting', title: 'Oylik va avans', kind: 'tab', keys: 'oylik avans maosh berish зарплата аванс' },
  { route: '/accounting?tab=tax', parent: '/accounting', title: 'Soliq hisoboti (Excel)', kind: 'tab', keys: 'soliq aylanma soligi excel buxgalter налог отчет' },
  { route: '/market?tab=leftover', parent: '/market', title: 'Qoldiq yozish', kind: 'tab', keys: 'qoldiq ortib qolgan sanash inventarizatsiya остатки' },
  { route: '/market?tab=tomorrow', parent: '/market', title: "Ertangi xarid ro'yxati", kind: 'tab', keys: 'ertangi royxat xarid rejasi osh porsiya список закупки на завтра' },
  { route: '/reports?tab=pnl', parent: '/reports', title: 'Foyda va zarar (P&L)', kind: 'tab', keys: 'foyda zarar pnl sof foyda прибыль убыток' },
  { route: '/reports?tab=sales', parent: '/reports', title: 'Savdo hisoboti', kind: 'tab', keys: 'savdo tushum vyruchka выручка продажи' },
  { route: '/reports?tab=menu', parent: '/reports', title: 'Menyu tahlili (ABC)', kind: 'tab', keys: 'menyu tahlili abc eng kop sotilgan food cost' },
  { route: '/reports?tab=cash', parent: '/reports', title: 'Pul oqimi (Cash flow)', kind: 'tab', keys: 'pul oqimi cash flow kirim chiqim движение денег' },
  { route: '/reports?tab=balance', parent: '/reports', title: 'Balans va qarzlar', kind: 'tab', keys: 'balans qarz kim kimga qarzdor баланс долги' },
  { route: '/reports?tab=branches', parent: '/reports', title: 'Filiallar foydasi', kind: 'tab', keys: 'filial rentabellik foyda рентабельность филиалов' },
  { route: '/reports?tab=expenses', parent: '/reports', title: 'Xarajatlar (chiqimlar)', kind: 'tab', keys: 'xarajat chiqim ijara kommunal расходы' },
  { route: '/reports?tab=payments', parent: '/reports', title: "To'lovlar (Payme, Click)", kind: 'tab', keys: 'payme click tolov onlayn оплата' },
  { route: '/losses?tab=people', parent: '/losses', title: "Yo'qotishlar — xodimlar kesimida", kind: 'tab', keys: 'kim chegirma berdi xodim shubhali сотрудники' },
  { route: '/losses?tab=feed', parent: '/losses', title: 'Harakatlar tarixi (bekor, qaytarish)', kind: 'tab', keys: 'bekor qilingan chek qaytarish ochirilgan taom история' },
  { route: '/losses', parent: '/losses', title: 'Ogohlantirishlar (chegirma sababi, chegaralar)', kind: 'setting', keys: 'ogohlantirish chegirma sababi majburiy chegara telegram xabar уведомления' },
  // sozlamalar
  { route: '/integrations', parent: '/integrations', title: 'Payme va Click ulash', kind: 'setting', keys: 'payme click kalit merchant onlayn tolov' },
  { route: '/integrations', parent: '/integrations', title: 'SMS (Eskiz) ulash', kind: 'setting', keys: 'sms eskiz kod смс' },
  { route: '/settings', parent: '/settings', title: 'Til va tema (tungi/kunduzgi)', kind: 'setting', keys: 'til tema tungi kunduzgi dark light язык тема' },
  { route: '/settings', parent: '/settings', title: 'PIN kod va parol', kind: 'setting', keys: 'pin kod parol tasdiqlash пароль пин' },
  { route: '/settings', parent: '/settings', title: 'Restoran sozlamalari (soliq, valyuta)', kind: 'setting', keys: 'soliq qqs nds aylanma restoran nomi налог' },
  { route: '/branches', parent: '/branches', title: 'Filial qo\'shish, ish vaqti', kind: 'setting', keys: 'yangi filial ish vaqti manzil добавить филиал' },
  { route: '/module-settings?m=finance', parent: '/module-settings', title: "Aylanma solig'i foizi va maqsadli food cost", kind: 'setting', keys: 'soliq foiz aylanma food cost mehnat xarajati налог процент' },
  { route: '/module-settings?m=procurement', parent: '/module-settings', title: "Ertangi ro'yxat zaxirasi, bozorlik limiti", kind: 'setting', keys: 'ertangi royxat zaxira bozorlik limit narx ogohlantirish закупка запас' },
  { route: '/module-settings?m=pos', parent: '/module-settings', title: 'Kassa qoidalari (chegirma sababi, ogohlantirishlar)', kind: 'setting', keys: 'kassa chegirma sabab ogohlantirish smena chek matni касса скидка' },
  { route: '/module-settings?m=hr', parent: '/module-settings', title: 'Kechikishga ruxsat, oylik kuni', kind: 'setting', keys: 'kechikish daqiqa oylik kuni davomat опоздание зарплата' },
  { route: '/modules', parent: '/modules', title: 'Modulni yoqish yoki o\'chirish', kind: 'setting', keys: 'modul yoqish ochirish включить модуль' },
  { route: '/security?tab=logins', parent: '/security', title: 'Kirish tarixi', kind: 'tab', keys: 'kim kirdi qachon qurilma входы' },
  // hali yo'q imkoniyatlar — ochiq aytamiz va so'rov qoldirish joyiga olib boramiz
  { route: '/kiosk', parent: '/kiosk', title: "Chek printeri — Windows kassa dasturi orqali (oynasiz)", kind: 'setting', keys: 'printer chek printeri pechat termo принтер печать чека' },
  { route: '/kiosk', parent: '/kiosk', title: 'Windows kassa dasturini yuklab olish', kind: 'setting', keys: 'exe dastur windows yuklab olish ornatish программа скачать установить' },
  { route: '/kiosk', parent: '/kiosk', title: 'Uzum Tezkor va Yandex Eats komissiyasi', kind: 'setting', keys: 'uzum tezkor yandex eats agregator komissiya express24 wolt агрегатор комиссия' },
  { route: '/support', parent: '/support', title: "Fiskal chek (onlayn-kassa) — hali yo'q, so'rov qoldiring", kind: 'setting', keys: 'fiskal soliq ofd onlayn kassa kkm фискальный чек офд' },
  { route: '/pos', parent: '/pos', title: "Internet uzilsa — kassa ishlashda davom etadi", kind: 'setting', keys: 'oflayn internetsiz internet yoq uzildi офлайн без интернета' },
]

/** Menyu bo'limlaridan (ruxsat va modullar bo'yicha) qidiruv indeksi */
export function buildIndex(sections: SectionView[], homeTitle: string, homeRoute = '/'): Entry[] {
  const out: Entry[] = [{ route: homeRoute, title: homeTitle, path: [], icon: 'home', kind: 'page', keys: homeRoute === '/' ? KEYS['/'] : 'mening sahifam vazifalarim chek listlarim oqitish моя страница' }]
  const have = new Map<string, { sec: SectionView; title: string; icon: string }>()
  for (const s of sections) {
    for (const i of s.items) {
      const title = i.label.uz ?? i.label.ru ?? i.route
      have.set(i.route, { sec: s, title, icon: i.icon })
      out.push({ route: i.route, title, path: s.items.length > 1 ? [s.title] : [], icon: i.icon, kind: 'page', color: s.color,
        keys: [s.title, i.desc, KEYS[i.route] ?? '', i.label.ru ?? '', i.label.en ?? ''].join(' ') })
    }
  }
  for (const d of DEEP) {
    const p = have.get(d.parent)
    if (!p) continue
    out.push({ route: d.route, title: d.title, path: [p.sec.title, p.title].filter((x, k, a) => a.indexOf(x) === k), icon: p.icon, kind: d.kind,
      color: p.sec.color, keys: `${d.keys} ${p.title}`, parent: d.parent })
  }
  return out
}

type Prepared = Entry & { tw: string[]; kw: string[]; tn: string }
let cacheSrc: Entry[] | null = null
let cache: Prepared[] = []
function prepare(idx: Entry[]): Prepared[] {
  if (idx !== cacheSrc) { cacheSrc = idx; cache = idx.map(e => ({ ...e, tw: words(e.title), kw: [...new Set(words(e.keys))], tn: norm(e.title) })) }
  return cache
}

/** Qidiruv: eng mos yozuvlar (score kamayish tartibida). loose — hech narsa topilmasa «balki shuni nazarda tutgandirsiz» uchun */
export function search(idx: Entry[], query: string, limit = 12, loose = false): Hit[] {
  const qw = words(query)
  if (!qw.length) return []
  const qn = qw.join(' ')
  const hits: Hit[] = []
  for (const e of prepare(idx)) {
    let total = 0, matched = 0, why = ''
    for (const q of qw) {
      let best = 0, src = ''
      for (const w of e.tw) { const s = wordScore(q, w) * 1.25; if (s > best) { best = s; src = w } }
      if (best < 1.2) for (const w of e.kw) { const s = wordScore(q, w); if (s > best) { best = s; src = w } }
      if (best > 0) { matched++; total += best; if (!why && src && !e.tw.includes(src)) why = src }
    }
    const need = loose ? 1 : qw.length <= 2 ? qw.length : qw.length - 1
    if (matched < need) continue
    let score = total / qw.length
    if (e.tn.startsWith(qn)) score += 0.6
    else if (e.tn.includes(qn)) score += 0.35
    if (e.kind === 'page') score += 0.05
    hits.push({ ...e, score, why })
  }
  hits.sort((a, b) => b.score - a.score || a.title.length - b.title.length)
  const seen = new Set<string>(), out: Hit[] = []
  for (const h of hits) { const k = `${h.route}|${h.title}`; if (seen.has(k)) continue; seen.add(k); out.push(h); if (out.length >= limit) break }
  return out
}

/** Belgilash uchun: sarlavhadagi qidirilgan qismlar [matn, mosmi][] */
export function highlight(title: string, query: string): [string, boolean][] {
  const qw = words(query).filter(w => w.length >= 2)
  if (!qw.length) return [[title, false]]
  const parts: [string, boolean][] = []
  for (const token of title.split(/(\s+)/)) {
    const n = norm(token)
    parts.push([token, !!n && qw.some(q => n.startsWith(q) || (q.length >= 3 && n.includes(q)))])
  }
  return parts
}
