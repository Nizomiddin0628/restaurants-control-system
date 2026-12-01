"""
Demo: «Navro'z milliy taomlar» 3 filiali — ochilish investitsiyasi, aktivlar, dalolatnomalar tarixi.
    Chilonzor (2024): Rustam Karimovga topshirilgan → 2026-oktabrda direktor almashgan, Malika Yusupova qayta qabul qilgan
                      (kamomad va shikast chiqqan — yo'qotishlarda)
    Yunusobod (2025): Kamron Saidovga topshirilgan, bugun rejali inventarizatsiya ketmoqda (yarmi sanalgan)
    Sergeli (2026-sentabr): yangi ochilgan, Umar Bekzodovga topshirilgan
Haqiqiy restoranlarga tegmaydi — public/demo_fill.py faqat demo restoranlarda chaqiradi.
"""
from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta

from django.db.models import F
from django.utils import timezone

from core.models import Branch, User

from . import services as svc
from .models import Asset, BranchInfo, Count, CountKind, Expense, Loss, LossStatus

# (toifa kodi, nomi, soni, narxi so'm, joyi)
ITEMS = [
    ("OSH", "Parokonvektomat 10 GN", 1, 105_000_000, "Oshxona"),
    ("OSH", "Osh qozoni 100 litr (gazli)", 2, 6_500_000, "Oshxona"),
    ("OSH", "Gaz plita 6 konforkali", 1, 28_000_000, "Oshxona"),
    ("OSH", "Fritur 2 vannali", 1, 14_500_000, "Oshxona"),
    ("OSH", "Tandir", 1, 9_000_000, "Oshxona"),
    ("OSH", "Xolodilnik 2 eshikli", 2, 30_000_000, "Oshxona"),
    ("OSH", "Muzlatgich sandiq", 2, 12_000_000, "Ombor"),
    ("OSH", "Sovutgichli ish stoli", 1, 22_000_000, "Oshxona"),
    ("OSH", "Go'sht maydalagich", 1, 11_000_000, "Oshxona"),
    ("OSH", "Xamir qorgich", 1, 16_000_000, "Oshxona"),
    ("OSH", "Vytyajka (zont)", 1, 18_000_000, "Oshxona"),
    ("OSH", "Zanglamas ish stoli", 4, 3_200_000, "Oshxona"),
    ("OSH", "Elektron tarozi", 2, 1_800_000, "Oshxona"),
    ("MEB", "Stol (4 kishilik)", 12, 1_700_000, "Zal"),
    ("MEB", "Stul (yog'och)", 48, 450_000, "Zal"),
    ("MEB", "Divan (2 o'rinli)", 8, 5_000_000, "Zal"),
    ("MEB", "Bar stoyka", 1, 24_000_000, "Bar"),
    ("MEB", "Bolalar stuli", 4, 600_000, "Zal"),
    ("MEB", "Xodimlar shkafi", 2, 3_500_000, "Xodimlar xonasi"),
    ("INT", "Konditsioner (inverter)", 4, 9_500_000, "Zal"),
    ("INT", "Qandil va yoritgichlar", 10, 1_200_000, "Zal"),
    ("INT", "Pardalar to'plami", 1, 12_000_000, "Zal"),
    ("INT", "Peshlavha (yoritilgan)", 1, 30_000_000, "Kirish"),
    ("INT", "Dekor panno", 1, 8_000_000, "Zal"),
    ("IT", "POS kassa (sensorli)", 2, 9_000_000, "Kassa"),
    ("IT", "Chek printeri", 3, 2_200_000, "Kassa"),
    ("IT", "Oshxona ekrani (planshet)", 2, 4_500_000, "Oshxona"),
    ("IT", "Videokuzatuv to'plami (8 kamera)", 1, 14_000_000, "Butun bino"),
    ("IT", "Wi-Fi router", 2, 1_500_000, "Zal"),
    ("IT", "Menyu TV-ekrani 55\"", 2, 6_000_000, "Kassa"),
    ("IDI", "Likopcha (chinni)", 120, 45_000, "Oshxona"),
    ("IDI", "Piyola", 150, 18_000, "Zal"),
    ("IDI", "Choynak", 40, 65_000, "Zal"),
    ("IDI", "Lagan (osh uchun)", 30, 120_000, "Oshxona"),
    ("IDI", "Oshpaz pichoqlari to'plami", 3, 1_800_000, "Oshxona"),
    ("SAN", "Idish yuvish mashinasi", 1, 45_000_000, "Yuvish xonasi"),
    ("SAN", "Qo'l yuvish lavabosi", 3, 2_400_000, "Oshxona"),
    ("SAN", "Antiseptik dispenseri", 6, 250_000, "Butun bino"),
    ("BOS", "O't o'chirgich", 6, 350_000, "Butun bino"),
    ("BOS", "Generator 15 kVt", 1, 38_000_000, "Hovli"),
    ("BOS", "Seyf", 1, 7_500_000, "Ofis"),
]
SUPPLIERS = {"OSH": "Texno Oshxona Servis", "MEB": "Mebel Lux", "INT": "Dekor Plus", "IT": "Smart POS", "IDI": "Chinni Uy", "SAN": "Klin Pro", "BOS": "Xavfsizlik Markazi"}
# filial: (ochilgan sana, maydon, o'rin, ko'paytma, direktor(lar))
PLAN = [
    ("Chilonzor", date(2024, 4, 1), 320, 96, 1.0, ["Rustam Karimov", "Malika Yusupova"]),
    ("Yunusobod", date(2025, 6, 14), 240, 78, 0.8, ["Kamron Saidov"]),
    ("Sergeli", date(2026, 9, 16), 280, 86, 0.9, ["Umar Bekzodov"]),
]
EXPENSES = [("works", "Ta'mirlash va pardozlash ishlari", 180_000_000), ("design", "Interyer dizayni va loyiha", 25_000_000),
            ("permits", "Ruxsatnomalar, SES va yong'in xulosasi", 8_000_000), ("marketing", "Ochilish marosimi va reklama", 30_000_000),
            ("rent", "Ijara depoziti (3 oy)", 45_000_000)]


def _user(name: str) -> User | None:
    return User.objects.filter(full_name=name, is_active=True).first()


def _sign_all(c: Count, at) -> None:
    """Demo: ikkala tomon imzosi (tarixiy sana bilan)."""
    s = svc.signers(c)
    if s["from"]:
        svc.sign(c, s["from"], "from", s["from"].full_name or s["from"].phone)
    svc.sign(c, s["to"], "to", s["to"].full_name or s["to"].phone)
    Count.objects.filter(pk=c.pk).update(from_signed_at=at if s["from"] else None, to_signed_at=at, created_at=at)
    c.refresh_from_db()
    Count.objects.filter(pk=c.pk).update(sign_hash=svc.fingerprint(c))      # iz — tarixiy vaqt bilan


def seed_demo_assets(tenant=None) -> int:
    if Asset.objects.exists():
        return Asset.objects.count()
    rnd = random.Random(58)
    cats = {c.code: c for c in svc.ensure_categories()}
    owner = User.objects.filter(memberships__role__code="owner", memberships__is_active=True).order_by("created_at").first()
    tz = timezone.get_current_timezone()
    for bname, opened, area, seats, mult, directors in PLAN:
        b = Branch.objects.filter(name__icontains=bname, deleted_at__isnull=True).first()
        if b is None:
            continue
        BranchInfo.objects.update_or_create(branch=b, defaults={"opened_on": opened, "area_m2": area, "seats": seats, "status": "active"})
        bought = opened - timedelta(days=21)
        for code, name, qty, cost, loc in ITEMS:
            q = max(1, round(qty * mult)) if qty > 1 else 1
            c = cats[code]
            Asset.objects.create(branch=b, category=c, name=name, inv_no=svc.next_inv_no(c), qty=q, unit_cost=cost,
                                 purchase_date=bought + timedelta(days=rnd.randint(0, 14)), supplier=SUPPLIERS[code], location=loc,
                                 warranty_until=(bought + timedelta(days=730)) if code in ("OSH", "IT", "SAN") and cost > 2_000_000 else None,
                                 serial_no=f"SN{rnd.randint(100000, 999999)}" if cost > 5_000_000 else "", created_by=owner, condition="new" if opened.year == 2026 else "good")
        for kind, title, amount in EXPENSES:
            Expense.objects.create(branch=b, kind=kind, title=title, amount=round(amount * mult, -5), date=opened - timedelta(days=rnd.randint(25, 60)), created_by=owner)
        # birinchi direktorga topshirish (filial ochilgan kuni)
        first = _user(directors[0])
        if first is None or owner is None:
            continue
        c = svc.start_count(b, CountKind.HANDOVER, owner, to_user=first, day=opened, note="Filial ochilishida barcha aktivlar topshirildi")
        c.items.update(found_qty=F("expected_qty"))
        svc.recount(c)
        Count.objects.filter(pk=c.pk).update(status="review")
        c.refresh_from_db()
        _sign_all(c, timezone.make_aware(datetime.combine(opened, time(18, 0)), tz))
    today = timezone.localdate()
    # Chilonzor: ta'mirlar tarixi va direktor almashuvi (kamomad bilan)
    ch = Branch.objects.filter(name__icontains="Chilonzor").first()
    if ch:
        fridge = Asset.objects.filter(branch=ch, name__startswith="Xolodilnik").first()
        if fridge:
            r = svc.open_repair(fridge, "Kompressor shovqin qilyapti, harorat +8 °C gacha ko'tariladi", owner, "Sovutish Servis", day=date(2026, 8, 4))
            svc.close_repair(r, 2_400_000, "Kompressor rele almashtirildi", day=date(2026, 8, 6))
        new_dir, old_dir = _user("Malika Yusupova"), _user("Rustam Karimov")
        if new_dir and old_dir:
            day = date(2026, 10, 20)
            c = svc.start_count(ch, CountKind.TAKEOVER, owner, to_user=new_dir, from_user=old_dir, day=day, note="Direktor almashuvi: R. Karimov → M. Yusupova")
            for i in c.items.all():
                i.found_qty = i.expected_qty
                if i.name == "Piyola":
                    i.found_qty, i.note = i.expected_qty - 6, "6 tasi topilmadi"
                elif i.name == "Choynak":
                    i.found_qty, i.note = i.expected_qty - 2, "2 tasi topilmadi"
                elif i.name.startswith("Stul"):
                    i.broken_qty, i.note = 1, "1 ta stul oyog'i singan"
                i.checked_by = new_dir
                i.save()
            svc.recount(c)
            Count.objects.filter(pk=c.pk).update(status="review")
            c.refresh_from_db()
            _sign_all(c, timezone.make_aware(datetime(2026, 10, 20, 17, 30), tz))
            Loss.objects.filter(count=c, name="Choynak").update(status=LossStatus.COMPENSATED, note="R. Karimov o'rnini qopladi")
        ac = Asset.objects.filter(branch=ch, name__startswith="Konditsioner").first()
        if ac:
            svc.open_repair(ac, "Sovutmayapti, freon kam", new_dir or owner, "Klimat Servis", day=today - timedelta(days=3))
    yu = Branch.objects.filter(name__icontains="Yunusobod").first()
    if yu:
        fr = Asset.objects.filter(branch=yu, name__startswith="Fritur").first()
        if fr:
            svc.open_repair(fr, "Termostat ishlamayapti, yog' qizimayapti", _user("Kamron Saidov") or owner, "Texno Oshxona Servis", day=today - timedelta(days=6))
        pr = Asset.objects.filter(branch=yu, name__startswith="Chek printeri").first()
        if pr:
            r = svc.open_repair(pr, "Qog'oz tortmayapti", owner, "Smart POS", day=date(2026, 3, 11))
            svc.close_repair(r, 350_000, "Rolik almashtirildi", day=date(2026, 3, 12))
        d = _user("Kamron Saidov")
        if d and owner:
            c = svc.start_count(yu, CountKind.INVENTORY, owner, to_user=d, day=today, note="Yillik rejali inventarizatsiya")
            for k, i in enumerate(c.items.all()):
                if k % 2 == 0:
                    i.found_qty, i.checked_by, i.checked_at = i.expected_qty, d, timezone.now()
                    i.save()
            svc.recount(c)
    se = Branch.objects.filter(name__icontains="Sergeli").first()
    if se:
        sp = Asset.objects.filter(branch=se, name__startswith="Wi-Fi").first()
        if sp:
            r = svc.open_repair(sp, "Signal zalning oxirigacha yetmayapti", owner, "Smart POS", day=date(2026, 10, 2))
            svc.close_repair(r, 0, "Kafolat bo'yicha almashtirildi", day=date(2026, 10, 3))
    return Asset.objects.count()
