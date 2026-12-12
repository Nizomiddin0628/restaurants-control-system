"""
Demo restoranni «haqiqiy ishlayotgan» holatga to'ldirish — bo'sh qolgan bo'limlar uchun (idempotent, qayta ishlasa ham takrorlamaydi).
    python manage.py demo_fill            (namuna — ko'rsatish restorani)
    python manage.py demo_fill --slug lazzat
Har qadam bir marta bajariladi: tenant.settings["demo_fill"][<qadam>] = True. Haqiqiy restoranlarga tegmaydi
(faqat DEMO_SLUGS yoki settings["demo"] = True). deploy/install.sh har yangilanishda chaqiradi.

Qadamlar:
  standards — standartlar qadamma-qadam matn bilan (10 ta), versiyalar, kim tanishgani (bir qismi hali tanishmagan)
  shift     — smena boshqaruvi: har filialga smena tarkibi (smena menejeri, kassirlar, oshpazlar…), jadval, davomat, topshirish dalolatlari
  delivery  — yetkazib berish: kuryerlar, 30 kunlik tarix, hozirgi faol buyurtmalar (jonli demo yangilab turadi)
  logins    — xodimlarning kirish tarixi («Xavfsizlik» sahifasi uchun)
  guest     — mehmonlar fikri: stollarga QR, 45 kunlik baho va fikrlar, hal qilingan va ochiq shikoyatlar
  assets    — investitsiya va aktivlar: 3 filial, ~40 xil aktiv, ochilish xarajatlari, topshirish/qayta qabul dalolatnomalari
  checklists — 7 ta tayyor chek-list shabloni va oxirgi 7 kunlik bajarilish (refresh_demo har safar yangilab turadi)
  audits    — standartlar bo'yicha auditlar: tayyor shablon, har filialda oldingi va oxirgi audit, bittasi jarayonda
  kb        — standartlar bazasi: 10 ta bo'lim, standartlar bo'lim va mavzularga joylangan, har bo'limda namuna (2 tasi qoralama)
  values    — v64: kompaniya qadriyatlari (missiya, vizyon, qadriyatlar), ichki qoidalar, marketing bazasi, lavozim standartlari
  alerts    — v64: rahbar hisobotlari Telegram'da (soxta chatlar — hech narsa yuborilmaydi)
  fix65     — v65: qadriyatlar matni restoran nomi bilan, eski demo xodimlar o'z filialiga, filiallarga alohida manzil
  audit     — so'nggi 7 kunlik o'zgarishlar tarixi (narx, xodim, kassa, ombor, bron …) — tushunarli tavsiflar bilan
  support   — platforma yordamiga murojaatlar (yopilgan, jarayonda, javob kutilmoqda) va yozishmalar
  tasks     — rahbar kuzatadigan vazifalar («Mening vazifalarim») va eski bajarilganlar arxivi
  site      — restoran saytiga «Biz haqimizda» bo'limi (tarix, zal, ish vaqti)
  leftovers — v70: bozorlik — taomlarning odatdagi kunlik miqdori va oxirgi 7 kechki qoldiq hisobi («Ertangi ro'yxat» to'la chiqadi)
  accounting — v71: buxgalteriya — shu oyning avans kuni xodimlarning yarmiga avans («Oylik va avans» bo'sh turmaydi)
"""
from __future__ import annotations

import random
from datetime import timedelta

from django.utils import timezone

# ------------------------------------------------------------------ standartlar
# (nomi, bo'lim, qadamlar, hamma uchunmi, rollar, versiya)
STANDARDS = [
    ("Qo'l yuvish qoidasi", "Gigiyena", [
        "Qo'lni har safar yuving: ishni boshlashdan oldin, xom go'sht yoki tuxumdan keyin, hojatxonadan keyin, telefon yoki pul ushlagandan keyin.",
        "Qo'lni iliq suv bilan ho'llang, sovunni kaftga oling.",
        "Kaft, barmoq orasi, tirnoq osti va bilakni kamida 20 soniya ishqalang.",
        "Yaxshilab chaying, bir martalik qog'oz sochiq bilan quriting.",
        "Jo'mrakni qo'l bilan emas, o'sha sochiq bilan yoping. Sochiqni chelakka tashlang.",
    ], True, [], 2),
    ("Forma va tashqi ko'rinish", "Gigiyena", [
        "Smenaga toza, dazmollangan formada keling. Fartuk har kuni yangi.",
        "Oshxonada bosh kiyim (qalpoq yoki ro'mol) majburiy — soch to'liq yopiq.",
        "Poyabzal yopiq, sirpanmaydigan taglikli.",
        "Uzuk, soat, bilaguzuk taqmang. Tirnoq qisqa, lak va soxta tirnoq mumkin emas.",
        "Kuchli atir sepmang — mehmon taomning hidini sezishi kerak.",
    ], True, [], 1),
    ("Muzlatgich haroratini nazorat qilish", "Oshxona", [
        "Har 4 soatda (09:00, 13:00, 17:00, 21:00) haroratni tekshiring.",
        "Sovutgich: 0…+4 °C. Muzlatgich: −18 °C va undan past.",
        "Ko'rsatkichni jurnalga yozing: vaqt, harorat, imzo.",
        "Harorat me'yordan chiqsa — eshikni tekshiring, darhol oshpaz-shefga ayting.",
        "2 soatdan ortiq me'yordan tashqarida turgan mahsulotni ishlatmang — shef qaror qiladi.",
    ], False, ["cook", "manager"], 1),
    ("Mahsulotni saqlash — FIFO", "Oshxona", [
        "Kirim qilingan har bir mahsulotga sana va ochilgan vaqtini yozilgan yorliq yopishtiring.",
        "Yangi kelganini orqaga, eskisini oldinga qo'ying — avval kelgan avval ishlatiladi.",
        "Xom go'sht pastki tokchada, tayyor taom va sabzavot yuqorida turadi.",
        "Muddati o'tgan yoki yorlig'siz mahsulotni ishlatmang — «Hisobdan chiqarish» ga yozing.",
    ], False, ["cook", "manager"], 1),
    ("Mehmonni kutib olish va kuzatish", "Xizmat", [
        "Mehmon kirgach 30 soniya ichida salomlashing: «Assalomu alaykum, xush kelibsiz!»",
        "Bron bor-yo'qligini so'rang, stolga kuzatib boring, menyuni bering.",
        "5 daqiqa ichida buyurtma oling, kunning taomini va xitlarni tavsiya qiling.",
        "Taom kechiksa — mehmonga oldindan ayting, choy taklif qiling.",
        "Hisobni so'rasalar 3 daqiqada olib keling, xayrlashib eshikkacha kuzatib qo'ying.",
    ], False, ["waiter", "manager"], 1),
    ("Allergenlar haqida mehmonga aytish", "Xizmat", [
        "Buyurtma olayotganda har doim so'rang: «Biror mahsulotga allergiyangiz bormi?»",
        "Yong'oq, kunjut, sut, tuxum, bug'doy unli taomlarni menyudagi belgi bo'yicha aytib bering.",
        "Allergiya bo'lsa — chekka «ALLERGIYA» deb yozing, oshpazga og'zaki ham ayting.",
        "Bilmasangiz taxmin qilmang — oshpazdan so'rab, keyin javob bering.",
    ], False, ["waiter", "cashier", "manager"], 1),
    ("Kassa yopish tartibi", "Kassa", [
        "Smena oxirida barcha ochiq buyurtmalarni yoping yoki keyingi smenaga topshiring.",
        "Naqd pulni ikki marta sanang, tizimdagi «Kassada bo'lishi kerak» summa bilan solishtiring.",
        "Farq bo'lsa sababini yozing va darhol menejerga ayting — yashirmang.",
        "Terminal (karta) hisobotini chiqarib, chek bilan birga topshiring.",
        "«Kassani topshirish» tugmasini bosing, pulni seyfga qo'ying.",
    ], False, ["cashier", "manager"], 1),
    ("Ish joyini tozalash jadvali", "Gigiyena", [
        "Har buyurtmadan keyin: ish stoli va pichoqni tozalang.",
        "Har 2 soatda: pol, lavabo, ushlagichlarni dezinfeksiya qiling.",
        "Smena oxirida: plita, qozon, muzlatgich tutqichlari, axlat chelagi.",
        "Tozalagach «oldin/keyin» rasmini «Vazifalar» ga yuboring.",
    ], True, [], 1),
    ("Yong'in xavfsizligi", "Xavfsizlik", [
        "O't o'chirgich joyini va undan foydalanishni biling (shplintni tortib, olovning tagiga yo'naltiring).",
        "Yog' yonsa — suv sepmang! Qopqoq yoki yong'in matosi bilan yoping, gazni o'chiring.",
        "Gaz hidi kelsa — chiroqni yoqmang, kranni yoping, xonani shamollating, menejerga ayting.",
        "Evakuatsiya yo'li va chiqish eshiklari doim bo'sh turishi kerak.",
    ], True, [], 1),
    ("Yetkazib berish buyurtmasini qadoqlash", "Yetkazib berish", [
        "Issiq va sovuq taomni alohida paketga soling.",
        "Qopqoqni yopib, ustidan yorliq yopishtiring: buyurtma raqami, vaqt.",
        "Chek, salfetka va bir martalik qoshiqlarni qo'shing.",
        "Kuryerga topshirayotganda buyurtma tarkibini chek bo'yicha birga tekshiring.",
    ], False, ["cashier", "courier", "manager"], 1),
]


def _standards(rnd: random.Random) -> int:
    from core.models import User
    from modules.training import services
    from modules.training.models import Standard, StandardAck
    manager = User.objects.filter(memberships__role__code="manager", memberships__is_active=True).first()
    chef = User.objects.filter(memberships__role__code="cook", memberships__is_active=True).first()
    first_of = lambda code: User.objects.filter(memberships__role__code=code, memberships__is_active=True).order_by("full_name").first()  # noqa: E731
    waiter, cashier = first_of("waiter"), first_of("cashier")
    # ko'rsatish uchun: birinchi ofitsiant va kassirda «kutayotgan» standartlar bo'lsin (xodim ko'rinishi bo'sh qolmasin)
    keep_pending = {"Qo'l yuvish qoidasi": {waiter, cashier}, "Allergenlar haqida mehmonga aytish": {waiter}, "Kassa yopish tartibi": {cashier},
                    "Ish joyini tozalash jadvali": {waiter}}
    now = timezone.now()
    old = {s.title: s for s in Standard.objects.all()}
    if "Qo'les yuvish qoidasi" in old:           # eski demo nomidagi xato
        s = old.pop("Qo'les yuvish qoidasi")
        s.title = "Qo'l yuvish qoidasi"
        s.save(update_fields=["title"])
        old[s.title] = s
    n = 0
    for i, (title, cat, steps, everyone, roles, ver) in enumerate(STANDARDS):
        s = old.get(title) or Standard(title=title)
        s.body, s.everyone, s.roles, s.sort_order, s.is_active = "\n".join(steps), everyone, roles, i, True
        if not s.space_id:                      # bilimlar bazasiga joylangan bo'lsa — mavzusi o'zgarmaydi
            s.category = cat
        s.responsible = chef if cat == "Oshxona" and chef else manager
        s.version = max(s.version or 1, ver)
        s.save()
        n += 1
        aud = services.audience_users(s)
        if not aud:
            continue
        StandardAck.objects.filter(standard=s).delete()      # demo — har safar bir xil manzara
        # kim tanishgan: 55–90 % (oxirgi qo'shilganlar — kamroq); v2 bo'lsa bir qismi faqat v1 bilan tanishgan («Yangilandi»)
        share = 0.6 if s.version > 1 else 0.9 - 0.04 * i
        for u in aud:
            if u in keep_pending.get(title, set()):
                if s.version > 1:
                    a, _ = StandardAck.objects.get_or_create(standard=s, user=u, version=s.version - 1)
                    StandardAck.objects.filter(pk=a.pk).update(acked_at=now - timedelta(days=rnd.randint(25, 40)))
                continue
            if rnd.random() < share:
                at = now - timedelta(days=rnd.randint(0, 20), hours=rnd.randint(0, 10))
                a, _ = StandardAck.objects.get_or_create(standard=s, user=u, version=s.version)
                StandardAck.objects.filter(pk=a.pk).update(acked_at=at)
            elif s.version > 1 and rnd.random() < 0.7:
                a, _ = StandardAck.objects.get_or_create(standard=s, user=u, version=s.version - 1)
                StandardAck.objects.filter(pk=a.pk).update(acked_at=now - timedelta(days=rnd.randint(25, 40)))
        Standard.objects.filter(pk=s.pk).update(updated_at=now - timedelta(days=rnd.randint(1, 18)))
    return n


# ------------------------------------------------------------------ o'zgarishlar tarixi
def _audit(rnd: random.Random) -> int:
    from core.models import AuditLog, User
    users = {code: User.objects.filter(memberships__role__code=code, memberships__is_active=True).first()
             for code in ("owner", "manager", "cashier", "cook", "accountant", "marketer")}
    owner = users["owner"] or User.objects.first()
    who = lambda code: users.get(code) or owner   # noqa: E731
    try:
        from modules.catalog.models import Product
        prods = list(Product.objects.all()[:12])
    except Exception:
        prods = []
    events = []
    for p in prods[:5]:
        old_p = int(p.price * rnd.choice([0.9, 0.92, 0.95]) // 1000 * 1000)
        events.append(("manager", "update", "Product", p.pk, {"name": p.name, "price": old_p}, {"name": p.name, "price": int(p.price)}))
    if len(prods) > 6:
        events.append(("manager", "update", "Product", prods[6].pk, {"name": prods[6].name, "in_stop_list": False}, {"name": prods[6].name, "in_stop_list": True}))
        events.append(("manager", "update", "Product", prods[6].pk, {"name": prods[6].name, "in_stop_list": True}, {"name": prods[6].name, "in_stop_list": False}))
    events += [
        ("owner", "publish", "MenuSnapshot", "", None, {"name": "Menyu e'lon qilindi"}),
        ("manager", "create", "Employee", "", None, {"full_name": "Sardor Aliyev", "position": "Marketolog"}),
        ("manager", "update", "Employee", "", {"full_name": "Jasur Toshmatov", "salary_rate": 140000}, {"full_name": "Jasur Toshmatov", "salary_rate": 150000}),
        ("owner", "hire", "Application", "", None, {"full_name": "Feruza Ismoilova", "position": "Kassir"}),
        ("cashier", "shift_open", "CashShift", "", None, {"number": "S-1184", "cash_start": 300000}),
        ("cashier", "shift_close", "CashShift", "", None, {"number": "S-1183", "total": 4386000}),
        ("accountant", "create", "Expense", "", None, {"name": "Ijara — noyabr", "amount": 30000000}),
        ("accountant", "create", "Expense", "", None, {"name": "Kommunal (gaz, svet)", "amount": 6983516}),
        ("manager", "create", "Reservation", "", None, {"name": "Akmal Rasulov — 4 kishi, 12:00"}),
        ("manager", "create", "Reservation", "", None, {"name": "Dilnoza Karimova — tug'ilgan kun, 14:30"}),
        ("cook", "receive", "PurchaseOrder", "", None, {"number": "106", "name": "Ichimliklar distribyutori"}),
        ("manager", "update", "Ingredient", "", {"name": "Mayonez", "min_stock": 1}, {"name": "Mayonez", "min_stock": 2}),
        ("manager", "create", "Task", "", None, {"title": "Sovutgich servisi"}),
        ("manager", "update", "Task", "", {"title": "Wi-Fi tarmog'ini yangilash", "status": "todo"}, {"title": "Wi-Fi tarmog'ini yangilash", "status": "progress"}),
        ("manager", "new_version", "Standard", "", None, {"title": "Qo'l yuvish qoidasi"}),
        ("marketer", "create", "Broadcast", "", None, {"name": "Juma kuni osh — 10% chegirma"}),
        ("marketer", "create", "Promo", "", None, {"name": "OSH10"}),
        ("owner", "update", "Branch", "", {"name": "Sergeli filiali", "phone": "+998712000000"}, {"name": "Sergeli filiali", "phone": "+998712000003"}),
        ("owner", "modules", "Tenant", "", None, {"name": "Bozorlik va xarajat yoqildi"}),
        ("manager", "close", "MarketTrip", "", None, {"number": "5", "name": "Chorsu bozori"}),
    ]
    now = timezone.now()
    n = 0
    for k, (code, action, model, oid, before, after) in enumerate(events):
        a = AuditLog.objects.create(actor=who(code), action=action, model=model, object_id=str(oid or ""), before=before, after=after)
        at = now - timedelta(days=rnd.randint(0, 6), hours=rnd.randint(0, 11), minutes=rnd.randint(0, 59))
        loc = timezone.localtime(at)
        if loc.hour < 9:          # ish vaqti (mahalliy) — tunda o'zgarish bo'lmaydi
            at = loc.replace(hour=9 + rnd.randint(0, 10))
        at = min(at, now - timedelta(minutes=5 + k))    # kelajakdagi vaqt chiqmasin
        AuditLog.objects.filter(pk=a.pk).update(at=at)
        n += 1
    return n


# ------------------------------------------------------------------ platforma yordami
def _support(tenant, rnd: random.Random) -> int:
    from django_tenants.utils import schema_context
    with schema_context("public"):
        from public.models import Ticket, TicketMessage
        if Ticket.objects.filter(tenant=tenant).exists():
            return 0
        now = timezone.now()
        items = [
            ("question", "normal", "closed", "Chekka restoran logotipini qanday qo'yaman?", "Kassa chekining tepasida logotip chiqishini xohlaymiz.",
             [(False, "Bahodir Qodirov", "Chekka logotip qo'yish mumkinmi?"), (True, "RestoPOS yordam", "Ha: Sozlamalar → Sayt va brend → Logo yuklash. Chekda avtomatik chiqadi. Kerak bo'lsa qo'ng'iroq qilamiz."),
              (False, "Bahodir Qodirov", "Chiqdi, rahmat!")], 6),
            ("feature", "normal", "progress", "Telegram botda tug'ilgan kun tabrigi rasmi bilan", "Tabrik xabariga restoran rasmi ham qo'shilsa yaxshi bo'lardi.",
             [(False, "Malika Yusupova", "Tabrik matniga rasm qo'shish imkoni kerak."), (True, "RestoPOS yordam", "Taklif qabul qilindi, keyingi yangilanishda qo'shamiz. Taxminiy muddat — 2 hafta.")], 3),
            ("bug", "high", "waiting", "Sergeli filialida chek printeri ba'zan chiqarmayapti", "Kechqurun 2–3 marta chek chiqmadi, qayta bosganda chiqdi.",
             [(False, "Kamron Saidov", "Printer modeli: Xprinter XP-58. Kabel bilan ulangan."), (True, "RestoPOS yordam", "Printer drayverini yangilab ko'ring va USB kabelni boshqa portga ulang. Natijani yozing — kutamiz.")], 1),
        ]
        n = 0
        for kind, pr, st, subj, body, msgs, days in items:
            t = Ticket.objects.create(tenant=tenant, kind=kind, priority=pr, status=st, subject=subj, body=body,
                                      author_name=msgs[0][1], branch_name="Sergeli filiali" if kind == "bug" else "")
            created = now - timedelta(days=days, hours=rnd.randint(1, 6))
            Ticket.objects.filter(pk=t.pk).update(created_at=created, closed_at=created + timedelta(hours=5) if st == "closed" else None)
            for j, (staff, author, text) in enumerate(msgs):
                m = TicketMessage.objects.create(ticket=t, from_staff=staff, author_name=author, body=text)
                TicketMessage.objects.filter(pk=m.pk).update(created_at=created + timedelta(hours=1 + 2 * j))
            n += 1
        return n


# ------------------------------------------------------------------ vazifalar: rahbarning «Mening vazifalarim» va «Arxiv»
def _tasks(rnd: random.Random) -> int:
    from core.models import User
    from modules.tasks.models import ColumnKind, Task
    owner = User.objects.filter(memberships__role__code="owner", memberships__is_active=True).order_by("created_at").first()
    live = Task.objects.filter(deleted_at__isnull=True)
    n = 0
    if owner:     # rahbar nazoratidagi 3 ta ochiq vazifa (kuzatuvchi sifatida — bajaruvchi o'zgarmaydi)
        for t in live.filter(is_archived=False).exclude(column__kind__in=[ColumnKind.DONE, ColumnKind.CANCELLED]).order_by("-priority", "number")[:3]:
            t.watchers.add(owner)
            n += 1
    done = list(live.filter(column__kind=ColumnKind.DONE, is_archived=False).order_by("done_at", "number"))
    now = timezone.now()
    for t in done[: max(0, len(done) - 3)]:      # eng eskilari arxivga, oxirgi 3 tasi doskada qoladi
        Task.objects.filter(pk=t.pk).update(is_archived=True, done_at=t.done_at or now - timedelta(days=rnd.randint(9, 25)))
        n += 1
    return n


# ------------------------------------------------------------------ sayt: «Biz haqimizda»
def _site() -> int:
    from modules.cms.models import SiteSection
    if SiteSection.objects.filter(type="text").exists():
        return 0
    after = SiteSection.objects.filter(type="branches").values_list("sort_order", flat=True).first()
    pos = (after if after is not None else 3) + 1
    SiteSection.objects.filter(sort_order__gte=pos).update(sort_order=models_F("sort_order") + 1)
    SiteSection.objects.create(type="text", sort_order=pos, is_enabled=True,
                               title={"uz": "Biz haqimizda", "ru": "О нас"},
                               props={"body": "«Navro'z» — 2014-yildan beri Toshkentda milliy taomlar oshxonasi. Osh har kuni ertalab 06:00 da "
                                              "qozonga solinadi: devzira guruch, yangi qo'y go'shti, sariq sabzi.\n"
                                              "Uchta filial, 120 o'rinli zal, oilaviy xonalar va bolalar burchagi. To'y va ma'rakalar uchun buyurtma qabul qilamiz.\n"
                                              "Ish vaqti: har kuni 08:00 – 23:00."})
    return 1


def models_F(name):
    from django.db.models import F
    return F(name)


# ------------------------------------------------------------------ bilimlar bazasi
KB_DRAFTS = ("Sanitariya tekshiruviga tayyor turish", "Aksiya o'tkazish tartibi")     # «Qoralama» holati ham ko'rinsin


def _kb() -> int:
    """Standartlarni bo'lim va mavzularga joylaydi, har tayyor bo'limga namuna qo'shadi. O'z tasodifiy ketma-ketligi bilan
    (boshqa qadamlar natijasi o'zgarmasin)."""
    from core.models import User
    from modules.training import kb, services
    from modules.training.models import KbSpace, Standard, StandardAck
    rnd = random.Random(55)
    manager = User.objects.filter(memberships__role__code="manager", memberships__is_active=True).first()
    now = timezone.now()
    before = set(Standard.objects.values_list("pk", flat=True))
    spaces = {}
    for i, p in enumerate(kb.PRESETS):
        sp, _ = kb.add_preset(p["code"], with_samples=True, responsible=manager, draft=False)
        KbSpace.objects.filter(pk=sp.pk).update(sort_order=i)
        spaces[p["code"]] = sp
    for title, (code, topic) in kb.PLACE.items():
        Standard.objects.filter(title=title).update(space=spaces[code], category=topic)
    other = None
    for s in Standard.objects.filter(space__isnull=True, is_active=True):       # ro'yxatda yo'q eski standartlar
        code = kb.LEGACY_CATEGORY.get(s.category)
        if code is None and other is None:
            other = KbSpace.objects.filter(name=kb.OTHER_SPACE["name"]).first() or KbSpace.objects.create(**kb.OTHER_SPACE, sort_order=99)
        Standard.objects.filter(pk=s.pk).update(space=spaces[code] if code else other)
    Standard.objects.filter(title__in=KB_DRAFTS).update(is_draft=True)
    staff = services.staff_index()
    for k, s in enumerate(Standard.objects.exclude(pk__in=before).order_by("pk")):
        if not s.is_draft:
            for u, roles, pos in staff:
                if services.matches(s, u, roles, pos) and rnd.random() < 0.75:
                    a, _ = StandardAck.objects.get_or_create(standard=s, user=u, version=s.version)
                    StandardAck.objects.filter(pk=a.pk).update(acked_at=now - timedelta(days=rnd.randint(0, 12), hours=rnd.randint(0, 9)))
        Standard.objects.filter(pk=s.pk).update(updated_at=now - timedelta(days=k * 2 + rnd.randint(0, 2), hours=rnd.randint(1, 9)))
    return KbSpace.objects.filter(is_active=True, kind=KbSpace.STANDARDS).count()


# ------------------------------------------------------------------ v64: kompaniya qadriyatlari, marketing bazasi, lavozim standartlari
NAVRUZ_CULTURE = {          # v64 dagi demo matni (v65 da restoran nomiga bog'liq umumiy matnga almashtiriladi)
    "slogan": "Milliy ta'm — samimiy xizmat",
    "mission": "Har bir mehmonga o'zbek milliy taomlarini uydagidek mazali, toza va tez taqdim etish.",
    "vision": "Toshkentdagi eng sevimli oilaviy milliy taomlar restorani bo'lish va 2028 yilgacha 5 ta filialga yetish.",
}


def demo_culture(name: str) -> dict:
    """Namuna restoran qadriyatlari — restoran nomi bilan, oshxona turiga bog'lanmagan (nomi o'zgarsa ham mos)."""
    name = (name or "").strip() or "Restoranimiz"
    return {"slogan": "Mazali taom, tez xizmat, samimiy jamoa",
            "mission": "Har bir mehmonga mazali, toza va xavfsiz taomni tez va samimiy xizmat bilan taqdim etish.",
            "vision": f"{name} — shahrimizdagi eng ishonchli va eng sevimli restoranlar tarmog'iga aylanishi, 2028 yilgacha 5 ta filialga yetish."}


DEMO_ADDR = ["Toshkent sh., Chilonzor tumani, 9-kvartal, 14-uy (namuna)", "Toshkent sh., Yunusobod tumani, 4-kvartal, 2-uy (namuna)",
             "Toshkent sh., Sergeli tumani, Yangi Sergeli ko'chasi, 7-uy (namuna)", "Toshkent sh., Mirzo Ulug'bek tumani, Buyuk Ipak yo'li, 21 (namuna)"]


def _fix65(tenant) -> int:
    """v65 tuzatishlari (serverdagi holatga qarab, foydalanuvchi o'zgartirganiga tegmaydi):
    • qadriyatlar demo matni o'zgartirilmagan bo'lsa — restoran nomi bilan umumiy matnga;
    • filial cheklovi yo'q eski demo xodimlar (filial direktori, kassir, ofitsiant, kuryer…) — o'z filialiga bog'lanadi;
    • filiallar manzili «(namuna)» bo'lsa va hammasida bir xil — har filialga alohida manzil va telefon."""
    from core.models import Branch, Membership
    n = 0
    try:
        from modules.training.models import CompanyCulture
        c = CompanyCulture.objects.first()
        if c and c.slogan == NAVRUZ_CULTURE["slogan"] and c.mission == NAVRUZ_CULTURE["mission"]:
            for k, v in demo_culture(tenant.name).items():
                setattr(c, k, v)
            c.save(update_fields=["slogan", "mission", "vision", "updated_at"])
            n += 1
    except Exception:  # training jadvali yo'q
        pass
    try:
        from modules.hr.models import Employee
        emp = dict(Employee.objects.filter(is_active=True, branch__isnull=False).values_list("user_id", "branch_id"))
        for m in Membership.objects.filter(is_active=True, role__level__lt=80).select_related("role").prefetch_related("branches"):
            if m.role.code == "owner" or m.branches.exists() or m.user_id not in emp:
                continue
            m.branches.set([emp[m.user_id]])
            n += 1
    except Exception:
        pass
    brs = list(Branch.objects.filter(deleted_at__isnull=True).order_by("id"))
    if len(brs) > 1 and len({b.address for b in brs}) == 1 and "(namuna)" in (brs[0].address or ""):
        for i, b in enumerate(brs):
            Branch.objects.filter(pk=b.pk).update(address=DEMO_ADDR[i % len(DEMO_ADDR)], phone=f"+99871200000{i + 1}")
            n += 1
    return n


def _values() -> int:
    """Kompaniya qadriyatlari (missiya, vizyon, 6 qadriyat), ichki qoidalar (5 bo'lim), marketing bazasi (7 bo'lim) va
    «Lavozim standartlari» — hammasi e'lon qilingan, xodimlarning bir qismi tanishgan. Serverda mavjudlarini qayta yaratmaydi."""
    from core.models import User
    from modules.training import kb, services
    from modules.training.culture import DEMO_MARKETING, TEMPLATE
    from modules.training.models import CompanyCulture, KbSpace, Standard, StandardAck
    rnd = random.Random(64)
    manager = User.objects.filter(memberships__role__code="manager", memberships__is_active=True).first()
    owner = User.objects.filter(memberships__role__code="owner", memberships__is_active=True).first() or manager
    now = timezone.now()
    before = set(Standard.objects.values_list("pk", flat=True))
    # lavozim standartlari — standartlar bazasining oxiriga
    if not KbSpace.objects.filter(kind=KbSpace.STANDARDS, name=kb.PRESET_BY_CODE["roles"]["name"]).exists():
        last = KbSpace.objects.filter(kind=KbSpace.STANDARDS).count()
        sp, _ = kb.add_preset("roles", with_samples=True, responsible=manager, draft=False)
        KbSpace.objects.filter(pk=sp.pk).update(sort_order=last)
    else:
        kb.add_preset("roles", with_samples=True, responsible=manager, draft=False)
    spaces = {}
    for group in (kb.MARKETING_PRESETS, kb.VALUES_PRESETS):
        for i, p in enumerate(group):
            sp, _ = kb.add_preset(p["code"], with_samples=True, responsible=owner, draft=False)
            KbSpace.objects.filter(pk=sp.pk).update(sort_order=i)
            spaces[p["code"]] = sp
    have = set(Standard.objects.filter(is_active=True).values_list("title", flat=True))
    for code, topic, title, steps, everyone, roles in DEMO_MARKETING:
        if title not in have:
            Standard.objects.create(title=title, space=spaces[code], category=topic, body="\n".join(steps), everyone=everyone, roles=roles,
                                    responsible=owner, sort_order=Standard.objects.count())
    c = CompanyCulture.objects.first()
    if c is None or not (c.mission or c.values):
        c = c or CompanyCulture()
        from django.db import connection
        for k, v in {**TEMPLATE, **demo_culture(getattr(connection.tenant, "name", ""))}.items():
            setattr(c, k, v)
        c.updated_by = owner
        c.save()
        CompanyCulture.objects.filter(pk=c.pk).update(updated_at=now - timedelta(days=9))
    staff = services.staff_index()
    new = list(Standard.objects.exclude(pk__in=before).order_by("pk"))
    for k, s in enumerate(new):
        for u, roles, pos in staff:
            if services.matches(s, u, roles, pos) and rnd.random() < 0.7:
                a, _ = StandardAck.objects.get_or_create(standard=s, user=u, version=s.version)
                StandardAck.objects.filter(pk=a.pk).update(acked_at=now - timedelta(days=rnd.randint(0, 8), hours=rnd.randint(0, 9)))
        Standard.objects.filter(pk=s.pk).update(updated_at=now - timedelta(days=9 + k % 20, hours=rnd.randint(1, 9)))
    return len(new)


def _alerts(tenant) -> int:
    """Rahbar hisobotlari (v64): namuna rahbarlar guruhi va egasining chati — panelda ro'yxat bo'sh turmasin.
    Chat id'lari soxta (alerts.DEMO_CHAT dan kichik) — Telegram'ga hech narsa yuborilmaydi."""
    if "telegram" not in (tenant.enabled_modules or []):
        return 0
    from core.models import Branch, User
    from modules.telegram.alerts import DEMO_CHAT
    from modules.telegram.models import AlertSub
    owner = User.objects.filter(memberships__role__code="owner", memberships__is_active=True).first()
    chil = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
    now = timezone.now()
    rows = [(DEMO_CHAT - 1, "Rahbarlar guruhi", k, []) for k in ("cancel", "complaint", "revenue", "daily", "birthday")]
    rows += [(DEMO_CHAT - 2, owner.full_name if owner else "Egasi", k, []) for k in ("metrics", "stop", "stock")]
    rows += [(DEMO_CHAT - 3, "Chilonzor — kuryerlar", "couriers", [chil.pk] if chil else [])]
    n = 0
    for i, (chat, title, kind, ids) in enumerate(rows):
        _, made = AlertSub.objects.get_or_create(chat_id=chat, kind=kind, defaults={
            "chat_title": title, "branch_ids": ids, "user": owner, "last_sent_at": now - timedelta(hours=1 + i * 3)})
        n += made
    return n


# ------------------------------------------------------------------ auditlar (standartlar bo'yicha tekshiruv)
AUDIT_NOTES = ["Termometr ishlamayapti, harorat ko'rinmaydi", "Yorliqsiz idish topildi", "Tozalash jadvali 2 kundan beri to'ldirilmagan",
               "Bitta o't o'chirgichning muddati o'tgan", "Xodim bosh kiyimsiz ishlayapti", "Stol ostida chang", "Sozlama standartdan farq qiladi"]


def _audits() -> int:
    """Har filialda 2 ta yakunlangan audit (oldingi va oxirgi — solishtirish ko'rinsin) va bitta jarayondagi audit."""
    from core.models import Branch, User
    from modules.tasks import audit as svc
    from modules.tasks.models import Audit
    if Audit.objects.exists():
        return Audit.objects.count()
    rnd = random.Random(56)
    form = svc.add_default_form()
    auditor = (User.objects.filter(memberships__role__code="manager", memberships__is_active=True).first()
               or User.objects.filter(memberships__role__code="owner").first())
    today = timezone.localdate()
    branches = list(Branch.objects.all()[:3])
    for bi, b in enumerate(branches):
        for days, fail_p in ((34 + bi * 2, 0.34 - bi * 0.06), (3 + bi * 2, 0.2 - bi * 0.06)):
            a = svc.start(form, b, auditor, today - timedelta(days=days))
            for r in a.results.all():
                r.result = "fail" if rnd.random() < fail_p else "ok"
                if r.result == "fail":
                    r.comment = rnd.choice(AUDIT_NOTES)
                r.save(update_fields=["result", "comment"])
            a.summary = "Umumiy holat yaxshi. Topilgan kamchiliklar bo'yicha vazifalar ochildi, keyingi auditda qayta tekshiriladi."
            a.save(update_fields=["summary"])
            svc.finish(a)
    if branches:
        a = svc.start(form, branches[0], auditor, today)
        for r in list(a.results.all())[:5]:
            r.result = "ok"
            r.save(update_fields=["result"])
    return Audit.objects.count()


# ------------------------------------------------------------------ chek-listlar (kundalik nazorat)
CL_NOTES = ["Termometr ishlamayapti, harorat yozilmadi", "Sovun tugagan, ombordan olib kelindi", "Gaz krani zich yopilmayapti",
            "Taom og'irligi 30 g kam chiqdi", "Lavabo tiqilib qolgan, santexnik chaqirildi", "Maydalar yetmadi"]


def simulate_checklists(now=None, days: int = 7, seed: int = 57) -> int:
    """Demo restoran: oxirgi kunlardagi hali boshlanmagan chek-listlarni «ishlayotgan restoran»dek to'ldiradi.
    Bugungilari — hozirgi vaqtga qarab: muddati o'tganlarining ko'pi bajarilgan, yaqinlashganlari jarayonda.
    Har yangilanishda (refresh_demo) chaqiriladi; boshlangan chek-listlarga tegmaydi."""
    from modules.tasks import checklists as cl
    from modules.tasks.models import ChecklistPhoto, ChecklistRun, ChecklistRunItem, ChecklistTemplate
    if not ChecklistTemplate.objects.filter(is_active=True).exists():
        return 0
    now = now or timezone.now()
    today = timezone.localdate(now)
    rnd = random.Random(seed + today.toordinal())
    from core.models import User
    staff = {}
    for u in User.objects.filter(is_active=True, memberships__is_active=True).distinct():
        for code in cl.user_roles(u):
            staff.setdefault(code, []).append(u)
    try:
        from modules.catalog.models import Product
        dish = [p.image_url for p in Product.objects.exclude(image_url="")[:12]]
    except Exception:  # katalog bo'lmasa
        dish = []
    n = 0
    for k in range(days, -1, -1):
        day = today - timedelta(days=k)
        cl.ensure_day(day)
        for r in ChecklistRun.objects.filter(date=day, started_at__isnull=True).select_related("template", "branch"):
            if day == today and r.due_at > now + timedelta(hours=2):
                continue                                         # hali vaqti bor — boshlanmagan
            quality = 0.9 - 0.08 * ((r.branch_id or 0) % 3)       # filiallar har xil intizomda
            ontime = rnd.random() < quality
            partial = day == today and r.due_at > now or rnd.random() > quality + 0.06
            who = (staff.get((r.template.roles or ["manager"])[0]) or staff.get("manager") or [None]) if r.template_id else [None]
            doer = rnd.choice(who)
            items = [i for i in r.items.filter(is_heading=False)]
            stop = rnd.randint(1, max(1, len(items) - 1)) if partial else len(items)
            end = r.due_at - timedelta(minutes=rnd.randint(5, 80)) if ontime else r.due_at + timedelta(minutes=rnd.randint(10, 70))
            end = min(end, now - timedelta(minutes=3))
            start = end - timedelta(minutes=rnd.randint(15, 45))
            for j, i in enumerate(items[:stop]):
                i.at = start + (end - start) * (j + 1) / max(1, stop)
                i.by = doer
                if rnd.random() < 0.07:
                    i.state, i.comment = "problem", rnd.choice(CL_NOTES)
                else:
                    i.state = "done"
                    if i.photo_required and r.kind == "quality" and dish:
                        ChecklistPhoto.objects.create(item=i, url=rnd.choice(dish), uploaded_by=doer)
                i.save()
            ChecklistRunItem.objects.filter(run=r, is_heading=False).exclude(pk__in=[i.pk for i in items[:stop]]).update(state="")
            cl.recount(r, by=doer)
            ChecklistRun.objects.filter(pk=r.pk).update(started_at=start, completed_at=end if r.completed_at else None,
                                                        alerted_at=now if r.due_at < now else None)
            ChecklistPhoto.objects.filter(item__run=r).update(created_at=end)
            n += 1
    return n


def _checklists() -> int:
    """Tayyor 7 ta shablon (mas'ul — filial menejeri) va oxirgi 7 kunlik bajarilish tarixi."""
    from core.models import User
    from modules.tasks import checklists as cl
    from modules.tasks.models import ChecklistTemplate
    manager = User.objects.filter(memberships__role__code="manager", memberships__is_active=True).first()
    for p in cl.PRESETS:
        cl.add_preset(p["code"], responsible=manager)
    simulate_checklists()
    return ChecklistTemplate.objects.filter(is_active=True).count()


# ------------------------------------------------------------------ investitsiya va aktivlar
def _assets(tenant) -> int:
    """Modulni yoqadi va 3 filialning investitsiyasi, aktivlari, dalolatnomalar tarixini to'ldiradi."""
    from public.services import set_modules
    if "assets" not in (tenant.enabled_modules or []):
        set_modules(tenant, [*tenant.enabled_modules, "assets"])
    from django.db import transaction

    from modules.assets.demo import seed_demo_assets
    with transaction.atomic():          # yarim to'ldirilgan holat qolmasin
        return seed_demo_assets(tenant)


# ------------------------------------------------------------------ mehmonlar fikri
def _guest(tenant) -> int:
    """Modulni yoqadi; har filialda QR nuqtalar va 45 kunlik fikrlar (shikoyatlar bilan)."""
    from public.services import set_modules
    if "guest" not in (tenant.enabled_modules or []):
        set_modules(tenant, [*tenant.enabled_modules, "guest"])
    from django.db import transaction

    from modules.guest.demo import seed_demo_guest
    with transaction.atomic():
        return seed_demo_guest(tenant)


# ------------------------------------------------------------------ kirish tarixi (Xavfsizlik sahifasi)
def _logins() -> int:
    """Demo xodimlarning 3 haftalik kirish tarixi: odatiy qurilma, bittasi yangi telefondan, bittasi uzoq kirmagan."""
    from datetime import timedelta

    from django.utils import timezone

    from core.models import LoginEvent, User
    rnd = random.Random(60)
    now = timezone.now()
    devs = ["Chrome · Windows", "Safari · iPhone", "Chrome · Android", "Chrome · Mac", "Yandex · Android"]
    users = list(User.objects.filter(is_active=True, memberships__is_active=True).exclude(memberships__role__code="platform_support").distinct().order_by("created_at")[:14])
    made = 0
    for i, u in enumerate(users):
        if LoginEvent.objects.filter(user=u).count() > 3:
            continue
        dev, ip = devs[i % len(devs)], f"84.54.{70 + i}.{rnd.randint(2, 250)}"
        stale = i == len(users) - 1 and len(users) > 4            # oxirgisi — 40 kundan beri kirmagan
        for ago in ([41, 44, 52] if stale else sorted(rnd.sample(range(0, 21), k=rnd.randint(3, 8)), reverse=True)):
            at = now - timedelta(days=ago, hours=rnd.randint(1, 9), minutes=rnd.randint(0, 59))
            e = LoginEvent.objects.create(user=u, method=rnd.choice(["telegram", "telegram", "telegram", "password"]), ip=ip, device=dev)
            LoginEvent.objects.filter(pk=e.pk).update(at=at)
            made += 1
        if i == 2:                                                # bittasi kecha notanish telefondan parol bilan kirgan
            e = LoginEvent.objects.create(user=u, method="password", ip="213.230.96.17", device="Chrome · Android")
            LoginEvent.objects.filter(pk=e.pk).update(at=now - timedelta(hours=20))
            made += 1
    return made


# ------------------------------------------------------------------ yetkazib berish
def _delivery(tenant) -> int:
    """Modulni yoqadi; kuryerlar, 30 kunlik yetkazish tarixi va hozirgi faol buyurtmalar."""
    from public.services import set_modules
    if "delivery" not in (tenant.enabled_modules or []):
        set_modules(tenant, [*tenant.enabled_modules, "delivery"])
    from django.db import transaction

    from modules.delivery.demo import seed_demo_delivery
    with transaction.atomic():
        return seed_demo_delivery(tenant)


# ------------------------------------------------------------------ smena boshqaruvi
def _shift(tenant) -> int:
    """Modulni yoqadi; har filialga to'liq smena tarkibi, ertalabki/kechki jadval, 30 kunlik davomat, tanaffuslar,
    smena topshirish dalolatlari. Bugungi davomat yangi jadval bo'yicha qayta yoziladi (faqat demo restoranda)."""
    from public.services import set_modules
    if "shift" not in (tenant.enabled_modules or []):
        set_modules(tenant, [*tenant.enabled_modules, "shift"])
    from datetime import timedelta

    from django.db import transaction
    from django.utils import timezone

    from modules.shift import demo
    from public.live import _people
    now = timezone.localtime()
    with transaction.atomic():
        n = demo.extra_staff()
        n += demo.history(tenant)
        _people(now.date(), now, random.Random(61))
        demo.live_now(tenant, now - timedelta(days=14), now)
    return n


# ------------------------------------------------------------------ yo'qotishlar nazorati
def _losses(tenant) -> int:
    """Kassalar filial kassirlariga taqsimlanadi; 45 kunlik chegirma, o'chirilgan taom, qaytarish, bekor qilish,
    inventarizatsiya kamomadi, chiqindi va narx o'zgarishlari (faqat demo restoranda)."""
    if "pos" not in (tenant.enabled_modules or []):
        return 0
    from django.db import transaction

    from modules.pos import demo_control
    with transaction.atomic():
        return demo_control.backfill(tenant)


# ------------------------------------------------------------------ v66: kiosk, agregatorlar, rasmli standart
def _kiosk(tenant) -> int:
    if "pos" not in (tenant.enabled_modules or []):
        return 0
    from django.db import transaction

    from modules.pos import demo_v66
    with transaction.atomic():
        return demo_v66.fill(tenant)


# ------------------------------------------------------------------ v67: ishlab chiqarish (yarim tayyor, partiyalar)
def _production(tenant) -> int:
    if "inventory" not in (tenant.enabled_modules or []):
        return 0
    from django.db import transaction

    from modules.inventory import demo_v67
    with transaction.atomic():
        return demo_v67.fill(tenant)


def _leftovers(tenant) -> int:
    """v70: bozorlik — taomlarning odatdagi kunlik miqdori, oxirgi 7 kechki qoldiq hisobi (bugungisi ham)."""
    mods = set(tenant.enabled_modules or [])
    if "inventory" not in mods or "procurement" not in mods:
        return 0
    from django.db import transaction

    from modules.procurement import demo_leftovers
    with transaction.atomic():
        r = demo_leftovers.fill(tenant)
    return r["norms"] + r["history"] + (1 if r["today"] else 0)


def _accounting(tenant) -> int:
    """v71: buxgalteriya — shu oyning avanslari (oylik qoralamasidan ayriladi)."""
    if "hr" not in set(tenant.enabled_modules or []):
        return 0
    from django.db import transaction

    from modules.finance import demo_accounting
    with transaction.atomic():
        return demo_accounting.advances()


STEPS = ("standards", "audit", "support", "tasks", "site", "kb", "audits", "checklists", "assets", "guest", "logins", "delivery", "shift", "losses",
         "values", "alerts", "fix65", "kiosk", "production", "leftovers", "accounting")


def fill(tenant, *, seed: int = 11, steps: tuple = STEPS) -> dict:
    """Sxema allaqachon tanlangan bo'lishi shart. Har qadam bir marta (settings["demo_fill"])."""
    from public.models import Tenant
    rnd = random.Random(seed)
    done = dict((tenant.settings or {}).get("demo_fill") or {})
    out = {}
    for step in steps:
        if done.get(step):
            out[step] = "bor"
            continue
        if step == "standards":
            out[step] = _standards(rnd)
        elif step == "audit":
            out[step] = _audit(rnd)
        elif step == "support":
            out[step] = _support(tenant, rnd)
        elif step == "tasks":
            out[step] = _tasks(rnd)
        elif step == "site":
            out[step] = _site()
        elif step == "kb":
            out[step] = _kb()
        elif step == "audits":
            out[step] = _audits()
        elif step == "checklists":
            out[step] = _checklists()
        elif step == "assets":
            out[step] = _assets(tenant)
        elif step == "guest":
            out[step] = _guest(tenant)
        elif step == "logins":
            out[step] = _logins()
        elif step == "delivery":
            out[step] = _delivery(tenant)
        elif step == "shift":
            out[step] = _shift(tenant)
        elif step == "losses":
            out[step] = _losses(tenant)
        elif step == "values":
            out[step] = _values()
        elif step == "alerts":
            out[step] = _alerts(tenant)
        elif step == "fix65":
            out[step] = _fix65(tenant)
        elif step == "kiosk":
            out[step] = _kiosk(tenant)
        elif step == "production":
            out[step] = _production(tenant)
        elif step == "leftovers":
            out[step] = _leftovers(tenant)
        elif step == "accounting":
            out[step] = _accounting(tenant)
        done[step] = True
        # har qadamdan keyin darhol belgilanadi — keyingi qadamda xato bo'lsa ham bajarilgani takrorlanmaydi
        settings = dict(tenant.settings or {})
        settings["demo_fill"] = dict(done)
        Tenant.objects.filter(pk=tenant.pk).update(settings=settings)
        tenant.settings = settings
    return out
