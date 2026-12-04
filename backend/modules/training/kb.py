"""
Bilimlar bazasi — kompaniya standartlari bo'limlarga va mavzularga bo'lingan holda.

    Bo'lim (KbSpace)  →  Mavzu (Standard.category)  →  Standart (Standard)
    «Jamoa (HR)»      →  «O'qitish va attestatsiya» →  «Stajirovka va attestatsiya»

Har restoran bo'limlarni o'zi yaratadi. Tez boshlash uchun — tayyor bo'limlar (PRESETS) va ularning
namunaviy standartlari (SAMPLES): qoralama bo'lib qo'shiladi, rahbar o'ziga moslab tahrirlagach e'lon qiladi.
"""
from __future__ import annotations

from .culture import MARKETING_SAMPLES, ROLE_SAMPLES, VALUES_SAMPLES
from .models import KbSpace, Standard

# kod, nomi, belgi, tavsif, mavzular
PRESETS: list[dict] = [
    {"code": "team", "name": "Jamoa (HR)", "icon": "👥", "description": "Ishga qabul, stajirovka, attestatsiya, intizom",
     "topics": ["Ishga qabul", "O'qitish va attestatsiya", "Intizom"]},
    {"code": "kitchen", "name": "Oshxona va ishlab chiqarish", "icon": "🍳", "description": "Tayyorlash, saqlash, uskunalar",
     "topics": ["Saqlash", "Tayyorlash", "Uskunalar"]},
    {"code": "service", "name": "Xizmat va mijozlar", "icon": "🤝", "description": "Mehmonni kutib olish, shikoyatlar, allergenlar",
     "topics": ["Kutib olish", "Allergenlar", "Shikoyatlar"]},
    {"code": "safety", "name": "Xavfsizlik va gigiyena", "icon": "🛡️", "description": "Gigiyena, tozalik, yong'in va mehnat xavfsizligi",
     "topics": ["Gigiyena", "Tozalik", "Xavfsizlik"]},
    {"code": "cash", "name": "Kassa va moliya", "icon": "💳", "description": "Kassa ochish-yopish, qaytarish, inkassatsiya",
     "topics": ["Kassa", "Chegirma va qaytarish"]},
    {"code": "delivery", "name": "Yetkazib berish", "icon": "🛵", "description": "Qadoqlash va kuryerlar ishi",
     "topics": ["Qadoqlash", "Kuryerlar"]},
    {"code": "marketing", "name": "Marketing va menyu", "icon": "📣", "description": "Yangi taom, aksiyalar, suratlar",
     "topics": ["Menyu", "Aksiyalar"]},
    {"code": "audit", "name": "Reyting va audit", "icon": "⭐", "description": "Kunlik tekshiruv, sanitariya nazorati",
     "topics": ["Tekshiruvlar"]},
    {"code": "management", "name": "Boshqaruv standartlari", "icon": "🧭", "description": "Smenani ochish-yopish, menejer ishi",
     "topics": ["Smena"]},
    # v64 (sherik videosi, Dodo «Yevroosiyoda boshqaruv standartlari» kabi): har lavozimning o'z papkasi —
    # nima qiladi va ishni qanday to'g'ri bajaradi
    {"code": "roles", "name": "Lavozim standartlari", "icon": "🗂️", "description": "Har lavozimning o'z papkasi: vazifalari va ishni to'g'ri bajarish tartibi",
     "topics": ["Filial direktori", "Smena menejeri", "Kassir", "Ofitsiant", "Oshpaz", "Kuryer"]},
]
for _p in PRESETS:
    _p["kind"] = "standards"

# Marketing bazasi (Dodo'dagi «Маркетинг и Меню» kabi): aksiyalar, kampaniyalar, keyslar, ijtimoiy tarmoqlar …
MARKETING_PRESETS: list[dict] = [
    {"code": "m_promo", "name": "Aksiyalar", "icon": "🎁", "description": "Joriy aksiyalar, mexanikasi va shartlari, o'tgan aksiyalar",
     "topics": ["Joriy aksiyalar", "Mexanika va shartlar", "Arxiv"]},
    {"code": "m_campaigns", "name": "Reklama kampaniyalari", "icon": "📣", "description": "Kampaniya rejasi, maketlar va natijalar",
     "topics": ["Reja", "Maketlar", "Natijalar"]},
    {"code": "m_cases", "name": "Keyslar", "icon": "💡", "description": "Nima ishladi, nima ishlamadi — filiallar tajribasi",
     "topics": ["Muvaffaqiyatli", "Saboqlar"]},
    {"code": "m_social", "name": "Ijtimoiy tarmoqlar", "icon": "📱", "description": "Kontent-reja, Instagram, Telegram kanal",
     "topics": ["Kontent-reja", "Instagram", "Telegram"]},
    {"code": "m_trade", "name": "Trade-marketing", "icon": "🪧", "description": "Zal va kassadagi reklama materiallari, TV menyu, qadoq",
     "topics": ["Zal materiallari", "Menyu-board va TV", "Qadoq"]},
    {"code": "m_brand", "name": "Brend", "icon": "🎨", "description": "Logotip, ranglar, suratlar va mehmon bilan gaplashish ohangi",
     "topics": ["Logotip va ranglar", "Ovoz ohangi", "Suratlar"]},
    {"code": "m_events", "name": "Tadbirlar", "icon": "🎉", "description": "Bayramlar, bolalar tadbirlari, korporativ buyurtmalar",
     "topics": ["Bayramlar", "Bolalar", "Korporativlar"]},
]
# Kompaniya qadriyatlari → ichki qoidalar («hujjatlar arxitekturasi»: falsafa → kodeks → mehnat tartibi → rag'bat va javobgarlik)
VALUES_PRESETS: list[dict] = [
    {"code": "v_philosophy", "name": "Kompaniya falsafasi", "icon": "🧭", "description": "Missiya, vizyon, qadriyatlar va madaniyat — nima uchun ishlaymiz",
     "topics": ["Missiya va vizyon", "Qadriyatlar", "Madaniyat"]},
    {"code": "v_code", "name": "Korporativ kodeks", "icon": "⚖️", "description": "Xulq-atvor tamoyillari va odob qoidalari",
     "topics": ["Xulq-atvor", "Hamkasblar bilan", "Maxfiylik", "Manfaatlar to'qnashuvi"]},
    {"code": "v_labor", "name": "Ichki mehnat tartibi", "icon": "🕘", "description": "Ish vaqti, kelish-ketish, tashqi ko'rinish, telefon, tanaffus",
     "topics": ["Ish vaqti", "Kelish va ketish", "Tashqi ko'rinish", "Telefon", "Tanaffus va dam olish"]},
    {"code": "v_reward", "name": "Rag'batlantirish va javobgarlik", "icon": "🏆", "description": "Bonuslar, mukofotlar va intizomiy choralar",
     "topics": ["Bonuslar", "Mukofotlar", "Intizomiy choralar"]},
    {"code": "v_structure", "name": "Tuzilma va vakolatlar", "icon": "🏛️", "description": "Kim kimga bo'ysunadi, kim qanday qaror qabul qiladi",
     "topics": ["Bo'ysunish", "Vakolatlar"]},
]
for _p in MARKETING_PRESETS:
    _p["kind"] = "marketing"
for _p in VALUES_PRESETS:
    _p["kind"] = "values"
ALL_PRESETS = [*PRESETS, *MARKETING_PRESETS, *VALUES_PRESETS]
PRESET_BY_CODE = {p["code"]: p for p in ALL_PRESETS}


def presets_for(kind: str) -> list[dict]:
    return [p for p in ALL_PRESETS if p["kind"] == kind]

# Mavjud (v54 gacha yozilgan) standartlar bo'limi: eski «bo'lim» nomi → tayyor bo'lim kodi
LEGACY_CATEGORY = {"Gigiyena": "safety", "Xavfsizlik": "safety", "Oshxona": "kitchen", "Xizmat": "service", "Kassa": "cash",
                   "Yetkazib berish": "delivery"}
OTHER_SPACE = {"name": "Umumiy standartlar", "icon": "📘", "description": "Boshqa bo'limlarga kirmagan qoidalar"}

# Demo standartlar (public/demo_fill.py STANDARDS) qaysi bo'lim va mavzuga tushadi: nomi → (bo'lim kodi, mavzu)
PLACE = {
    "Qo'l yuvish qoidasi": ("safety", "Gigiyena"),
    "Forma va tashqi ko'rinish": ("safety", "Gigiyena"),
    "Ish joyini tozalash jadvali": ("safety", "Tozalik"),
    "Yong'in xavfsizligi": ("safety", "Xavfsizlik"),
    "Muzlatgich haroratini nazorat qilish": ("kitchen", "Saqlash"),
    "Mahsulotni saqlash — FIFO": ("kitchen", "Saqlash"),
    "Mehmonni kutib olish va kuzatish": ("service", "Kutib olish"),
    "Allergenlar haqida mehmonga aytish": ("service", "Allergenlar"),
    "Kassa yopish tartibi": ("cash", "Kassa"),
    "Yetkazib berish buyurtmasini qadoqlash": ("delivery", "Qadoqlash"),
}

# Qo'shimcha namunalar: (bo'lim kodi, mavzu, nomi, qadamlar, hamma uchunmi, rollar). «# » bilan boshlangan qator — sarlavha.
EXTRA: list[tuple] = [
    ("team", "Ishga qabul", "Yangi xodimning birinchi kuni", [
        "Xodimni ismi bilan kutib oling, jamoaga tanishtiring, forma va shkaf bering.",
        "Restoranni aylantirib ko'rsating: oshxona, zal, ombor, xodimlar xonasi, evakuatsiya yo'li.",
        "Ish jadvali, tushlik va dam olish tartibini tushuntiring.",
        "Panelga kirishni birga sozlang: telefon raqami va Telegram bot.",
        "Birinchi haftaga murabbiy biriktiring va «O'qitish»dagi kurslarini ko'rsating.",
    ], False, ["manager"]),
    ("team", "O'qitish va attestatsiya", "Stajirovka va attestatsiya", [
        "# Stajirovka",
        "Stajirovka 5 ish kuni davom etadi: har kuni murabbiy bilan bitta yo'nalish o'rganiladi.",
        "Stajyor o'z lavozimiga biriktirilgan kurslarni tugatadi va testdan o'tadi.",
        "# Attestatsiya",
        "Oxirgi kuni amaliy sinov bo'ladi: menejer nazorat varaqasi bo'yicha baholaydi.",
        "Sinovdan o'tsa — lavozimga tasdiqlanadi. O'tmasa — 3 kun qo'shimcha stajirovka va qayta sinov.",
    ], False, ["manager"]),
    ("team", "Intizom", "Ishga kelish va smenani almashtirish", [
        "Smenadan 15 daqiqa oldin keling, formani kiying va «Keldim» belgisini qo'ying.",
        "Kech qolsangiz yoki kela olmasangiz — kamida 3 soat oldin menejerga xabar bering.",
        "Smenani almashtirish faqat menejer roziligi bilan. O'zaro kelishuv yetarli emas.",
        "Smena tugagach ish joyini topshiring va «Ketdim» belgisini qo'ying.",
    ], True, []),
    ("service", "Shikoyatlar", "Mehmon shikoyati bilan ishlash", [
        "Mehmonni oxirigacha tinglang. Gapini bo'lmang, bahslashmang.",
        "Uzr so'rang va muammoni o'z so'zingiz bilan takrorlang — to'g'ri tushunganingizni bilsin.",
        "Darhol yechim taklif qiling: taomni almashtirish yoki qayta tayyorlash.",
        "O'zingiz hal qila olmasangiz — menejerni chaqiring.",
        "Hodisani menejerga yetkazing: takrorlanmasligi uchun sababi yozib qo'yiladi.",
    ], False, ["waiter", "cashier", "manager"]),
    ("delivery", "Kuryerlar", "Kuryer buyurtmani topshirishi", [
        "Yo'lga chiqishdan oldin manzil va telefon raqamini tekshiring.",
        "Termosumkani yoping, taomni tik holatda olib boring.",
        "Mijoz bilan salomlashing, buyurtmani chek bo'yicha birga tekshirib topshiring.",
        "To'lovni qabul qiling va buyurtma topshirilganini kassaga xabar qiling.",
    ], False, ["courier", "manager"]),
    ("marketing", "Menyu", "Yangi taomni menyuga kiritish", [
        "Tex-kartani to'ldiring: mahsulotlar grammi, chiqish og'irligi, tayyorlash tartibi.",
        "Tannarxni tekshiring va narxni belgilang.",
        "Taomni yorug' joyda suratga oling: bitta taom, toza fon.",
        "Oshpaz va ofitsiantlarga tatib ko'rsating, tarkibi va allergenlarini aytib bering.",
        "Menyuda e'lon qiling va birinchi hafta sotuvini kuzating.",
    ], False, ["manager", "cook"]),
    ("marketing", "Aksiyalar", "Aksiya o'tkazish tartibi", [
        "Aksiya shartini bir jumlada yozing: nima, kimga, qachongacha.",
        "Kassir va ofitsiantlarga smena boshida tushuntiring.",
        "Promo-kod yoki chegirmani tizimda oldindan sozlab, sinab ko'ring.",
        "Aksiya tugagach natijani solishtiring: savdo, o'rtacha chek, yangi mijozlar.",
    ], False, ["manager", "cashier", "waiter"]),
    ("audit", "Tekshiruvlar", "Smena menejerining kunlik tekshiruvi", [
        "# Ochilishda",
        "Zal tozaligi, xodimlar formasi, muzlatgich harorati va stop-listni tekshiring.",
        "# Kun davomida",
        "Taom chiqish vaqti, mehmon kutish vaqti va kassadagi navbatni kuzating.",
        "# Yopilishda",
        "Kassa topshirilgani, oshxona tozaligi, gaz va elektr o'chirilganini tekshiring.",
        "Kamchilikni suratga olib «Vazifalar»ga yozing va mas'ul belgilang.",
    ], False, ["manager"]),
    ("audit", "Tekshiruvlar", "Sanitariya tekshiruviga tayyor turish", [
        "Sanitariya daftarchalari va hujjatlar bir joyda turadi, muddati o'tmagan.",
        "Harorat va tozalash jurnallari har kuni to'ldiriladi.",
        "Har mahsulotda yorliq bor, muddati o'tgani yo'q.",
        "Tekshiruvchi kelsa — menejerni chaqiring. Hujjatlarni menejer ko'rsatadi.",
    ], False, ["manager", "cook"]),
    ("management", "Smena", "Smenani ochish", [
        "Ochilishdan 45 daqiqa oldin keling, yorug'lik va ventilyatsiyani yoqing.",
        "Xodimlar tarkibini tekshiring. Kelmaganlar o'rniga almashtirish toping.",
        "Stop-list va kun taomini yangilang, kassani oching.",
        "10 daqiqalik yig'ilish o'tkazing: kunning rejasi, aksiyalar, kechagi xatolar.",
    ], False, ["manager"]),
    ("management", "Smena", "Smenani yopish", [
        "Oxirgi mehmon ketgach eshikni yoping, ochiq buyurtma qolmaganini tekshiring.",
        "Kassani yoping va pulni seyfga qo'ying.",
        "Oshxonada gaz va plita o'chirilgan, muzlatgichlar yopiq, mahsulotlar yopilganini tekshiring.",
        "Kunlik natijani ko'ring va ertangi smenaga eslatma qoldiring.",
    ], False, ["manager"]),
]


def samples(code: str) -> list[dict]:
    """Bo'limning namunaviy standartlari: [{title, topic, body, everyone, roles}]."""
    from public.demo_fill import STANDARDS  # 10 ta asosiy qoida matni bitta joyda saqlanadi
    out = []
    for title, _cat, steps, everyone, roles, _ver in STANDARDS:
        place = PLACE.get(title)
        if place and place[0] == code:
            out.append({"title": title, "topic": place[1], "body": "\n".join(steps), "everyone": everyone, "roles": roles})
    for c, topic, title, steps, everyone, roles in [*EXTRA, *ROLE_SAMPLES, *MARKETING_SAMPLES, *VALUES_SAMPLES]:
        if c == code:
            out.append({"title": title, "topic": topic, "body": "\n".join(steps), "everyone": everyone, "roles": roles})
    return out


def clean_topics(topics) -> list[str]:
    seen, out = set(), []
    for t in topics or []:
        t = str(t).strip()[:60]
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def add_preset(code: str, with_samples: bool = True, responsible=None, draft: bool = True) -> tuple[KbSpace, int]:
    """Tayyor bo'limni qo'shadi (shu nomli bo'lim bo'lsa — o'shani ishlatadi). Qaytaradi: (bo'lim, qo'shilgan standartlar soni)."""
    p = PRESET_BY_CODE[code]
    sp = KbSpace.objects.filter(name=p["name"], kind=p["kind"]).first()
    if sp is None:
        sp = KbSpace.objects.create(name=p["name"], icon=p["icon"], description=p["description"], topics=list(p["topics"]),
                                    kind=p["kind"], sort_order=KbSpace.objects.filter(kind=p["kind"]).count())
    else:
        sp.is_active = True
        sp.topics = clean_topics([*(sp.topics or []), *p["topics"]])
        sp.icon = sp.icon or p["icon"]
        sp.description = sp.description or p["description"]
        sp.save()
    n = 0
    if with_samples:
        have = set(Standard.objects.filter(is_active=True).values_list("title", flat=True))
        for s in samples(code):
            if s["title"] in have:
                continue
            Standard.objects.create(title=s["title"], space=sp, category=s["topic"], body=s["body"], everyone=s["everyone"],
                                    roles=s["roles"], responsible=responsible, is_draft=draft, sort_order=Standard.objects.count())
            n += 1
    return sp, n


def space_topics(sp: KbSpace, used: list[str] | None = None) -> list[str]:
    """Bo'lim mavzulari: saqlangan tartib + standartlarda uchragan, lekin ro'yxatda yo'q mavzular."""
    if used is None:
        used = list(Standard.objects.filter(space=sp, is_active=True).exclude(category="").values_list("category", flat=True))
    return clean_topics([*(sp.topics or []), *sorted(set(used))])


# ------------------------------------------------------------------ Word fayldan standart
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def parse_docx(data: bytes) -> dict:
    """Word (.docx) faylni standart matniga aylantiradi: birinchi qator — nomi, qalin yozilgan qisqa qatorlar — sarlavha («# »),
    qolganlari — qadamlar. Kutubxonasiz o'qiladi (docx — ichida XML bo'lgan zip)."""
    import io
    import zipfile
    from xml.etree import ElementTree

    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        info = z.getinfo("word/document.xml")
    except (zipfile.BadZipFile, KeyError):
        raise ValueError("Bu Word (.docx) fayl emas yoki buzilgan.") from None
    if info.file_size > 8 * 1024 * 1024:
        raise ValueError("Hujjat juda katta.")
    xml = z.read(info)
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:           # xavfli XML tuzilmalari qabul qilinmaydi
        raise ValueError("Bu faylni o'qib bo'lmadi.")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        raise ValueError("Bu faylni o'qib bo'lmadi.") from None

    def bold(r) -> bool:
        rpr = r.find(_W + "rPr")
        b = rpr.find(_W + "b") if rpr is not None else None
        return b is not None and b.get(_W + "val", "true") not in ("0", "false")

    lines: list[tuple[bool, str]] = []
    for p in root.iter(_W + "p"):
        runs = list(p.iter(_W + "r"))
        text = " ".join("".join(t.text or "" for r in runs for t in r.iter(_W + "t")).split())
        if not text:
            continue
        ppr = p.find(_W + "pPr")
        st = ppr.find(_W + "pStyle") if ppr is not None else None
        style = (st.get(_W + "val", "") if st is not None else "").lower()
        numbered = ppr is not None and ppr.find(_W + "numPr") is not None
        inked = [r for r in runs if any((t.text or "").strip() for t in r.iter(_W + "t"))]
        head = style.startswith(("heading", "title")) or (not numbered and len(text) <= 160 and bool(inked) and all(bold(r) for r in inked))
        lines.append((head, text))
        if len(lines) >= 300:
            break
    if not lines:
        raise ValueError("Faylda matn topilmadi.")
    title = lines[0][1][:160]
    body = "\n".join(("# " if h else "") + t for h, t in lines[1:])
    return {"title": title, "body": body, "lines": len(lines) - 1}
