/**
 * Bir xil «baza» ko'rinishi uch joyda ishlatiladi (v64):
 *   standards — Standartlar bazasi (/kb): ish standartlari, qadamma-qadam;
 *   marketing — Marketing bazasi (/marketing): aksiyalar, kampaniyalar, keyslar, kontent-reja;
 *   values    — Ichki qoidalar (/values → «Ichki qoidalar» tabi): korporativ kodeks, mehnat tartibi, rag'bat va javobgarlik.
 * Farqi faqat so'zlarda va «Bo'limsiz» holatida: marketing va ichki qoidalarda har hujjat bo'limga tegishli.
 */
export type KbKind = 'standards' | 'marketing' | 'values'

export type KindWords = {
  title: string; icon: string
  one: string; One: string; many: string     // birlik / bosh harf bilan / ko'plik
  intro: string; emptyText: string; staffEmpty: string; presetIntro: string; stepsHint: string
  ph: string                                   // nomi maydonidagi misol
  topicPh: string; stepPh: string; headPh: string
  orphan: boolean                              // «Bo'limsiz» hujjatlar bo'lishi mumkinmi
}

export const KINDS: Record<KbKind, KindWords> = {
  standards: {
    title: 'Standartlar bazasi', icon: '📚', one: 'standart', One: 'Standart', many: 'standartlar',
    intro: 'Ish standartlari',
    emptyText: "Ish standartlarini bo'limlarga bo'lib yozing: jamoa, oshxona, xizmat, xavfsizlik… Tayyor bo'limlardan boshlash eng tez yo'l — namunaviy standartlarni o'zingizga moslab olasiz.",
    staffEmpty: "Rahbar standart qo'shsa, shu yerda chiqadi va Telegram'ga xabar keladi.",
    presetIntro: "Restoranlarda eng ko'p kerak bo'ladigan bo'limlar. Keraklisini tanlang — nomi, mavzulari va standartlarini keyin o'zingizga moslab o'zgartirasiz.",
    stepsHint: "Har qadam — bitta aniq harakat. Uzun standartni sarlavhalar bilan qismlarga bo'ling. Ko'p qatorli matnni qo'ysangiz, o'zi qadamlarga bo'linadi.",
    ph: "Masalan: Qo'l yuvish qoidasi", orphan: true,
    topicPh: 'Gigiyena, Intizom, Smena…', stepPh: "Masalan: Ishni boshlashdan oldin qo'lni 20 soniya sovun bilan yuving", headPh: 'Sarlavha, masalan: Smena boshida',
  },
  marketing: {
    title: 'Marketing bazasi', icon: '📣', one: 'material', One: 'Material', many: 'materiallar',
    intro: 'Aksiyalar, kampaniyalar, keyslar va kontent',
    emptyText: "Marketing materiallarini bo'limlarga bo'lib saqlang: aksiyalar, reklama kampaniyalari, keyslar, ijtimoiy tarmoqlar, brend. Xodimlar aksiya shartini shu yerdan o'qiydi va «Tanishdim» bosadi.",
    staffEmpty: "Marketolog yoki rahbar material qo'shsa, shu yerda chiqadi.",
    presetIntro: "Marketing bazasining odatdagi bo'limlari (Dodo IS'dagi «Marketing va menyu» kabi). Keraklisini tanlang — keyin o'zingizga moslaysiz.",
    stepsHint: "Har qator — alohida band. Sarlavha uchun qator boshiga «# » qo'ying: Shart, Kim nima qiladi, Natija…",
    ph: 'Masalan: Yangi yil seti — shartlar', orphan: false,
    topicPh: 'Joriy aksiyalar, Reja, Instagram…', stepPh: 'Masalan: 31-dekabrgacha har oilaviy setga tort sovg\'a', headPh: 'Sarlavha, masalan: Shart',
  },
  values: {
    title: 'Ichki qoidalar', icon: '⚖️', one: 'hujjat', One: 'Hujjat', many: 'hujjatlar',
    intro: 'Kompaniyaning ichki qonun-qoidalari',
    emptyText: "Korporativ kodeks, ichki mehnat tartibi, rag'batlantirish va javobgarlik — har kompaniyaning ichki qonunlari. Tayyor bo'limlardan boshlang va o'zingizga moslang.",
    staffEmpty: "Rahbar ichki qoidalarni qo'shsa, shu yerda chiqadi — o'qib, «Tanishdim» bosasiz.",
    presetIntro: "Kompaniya hujjatlarining tavsiya etilgan tartibi: falsafa → korporativ kodeks → ichki mehnat tartibi → rag'bat va javobgarlik → tuzilma va vakolatlar.",
    stepsHint: "Har qator — alohida band. Bo'limlarga ajratish uchun qator boshiga «# » qo'ying.",
    ph: 'Masalan: Ichki mehnat tartibi', orphan: false,
    topicPh: 'Ish vaqti, Xulq-atvor, Bonuslar…', stepPh: 'Masalan: Smenadan 15 daqiqa oldin keling va «Keldim» belgisini qo\'ying', headPh: 'Sarlavha, masalan: Xodimning majburiyatlari',
  },
}
