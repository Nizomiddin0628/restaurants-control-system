"""
Demo: «Navro'z milliy taomlar» — har filialda stollarga QR, 45 kunlik mehmon fikrlari (ko'pi yaxshi, bir qismi shikoyat:
eskilari hal qilingan, oxirgi kunlardagilari javob kutmoqda). Haqiqiy restoranlarga tegmaydi — public/demo_fill.py chaqiradi.
"""
from __future__ import annotations

import random
from datetime import datetime, time, timedelta

from django.utils import timezone

from core.models import Branch, User

from .models import Feedback, PointKind, QrPoint, Source, Status

GOOD = ["Osh juda mazali, rahmat!", "Ofitsiant juda xushmuomala, tez xizmat qildi.", "Hammasi yoqdi, yana kelamiz.", "Somsa issiq va yangi ekan.",
        "Oilamiz bilan keldik, bolalar uchun ham qulay.", "Zal toza, musiqa yoqimli.", "Lag'mon zo'r, porsiya katta.", "Choy darhol keldi, rahmat.",
        "Narxlar o'rtacha, sifat yaxshi.", "Tug'ilgan kunni nishonladik, xodimlarga rahmat!", "", "", "", ""]
MID = ["Taom mazali, lekin 30 daqiqa kutdik.", "Yaxshi, faqat zal biroz shovqin.", "Shashlik biroz sho'r ekan.", "Hisobni uzoq kutdik.", "Non sovuq keldi.", ""]
BAD = ["Buyurtmani 50 daqiqa kutdik, hech kim xabar bermadi.", "Stol iflos edi, artib berishlarini ikki marta so'radik.",
       "Ofitsiant qo'pol gapirdi.", "Sho'rva sovuq keldi, almashtirib berishmadi.", "Hisobda buyurtma qilmagan taom yozilgan.",
       "Hojatxona toza emas.", "Osh yog'li va sovuq edi."]
FIXES = ["Mehmonga qo'ng'iroq qilindi, uzr so'raldi. Keyingi tashrifga desert sovg'a.", "Smena menejeri ofitsiant bilan gaplashdi, standart qayta tushuntirildi.",
         "Oshxonada chiqarish vaqti tekshirildi, band soatga qo'shimcha oshpaz qo'yildi.", "Hisob tuzatildi, ortiqcha summa qaytarildi.",
         "Tozalik chek-listiga soatbay tekshiruv qo'shildi."]
NAMES = ["Aziz", "Dilnoza", "Sardor", "Madina", "Jahongir", "Nigora", "Bekzod", "Shahlo", "Otabek", "Kamola"]


def _points(b: Branch) -> list[QrPoint]:
    labels: list[tuple[str, str, int | None]] = []
    try:
        from modules.tables.models import Table
        labels = [(f"Stol {t.number}", PointKind.TABLE, t.pk) for t in Table.objects.filter(is_active=True, branch=b).order_by("id")[:14]]
    except Exception:
        labels = []
    if not labels:
        labels = [(f"Stol {i}", PointKind.TABLE, None) for i in range(1, 11)]
    labels += [("Kassa", PointKind.CASHIER, None), ("Yetkazib berish paketi", PointKind.DELIVERY, None)]
    return [QrPoint.objects.create(branch=b, label=lbl, kind=kind, table_id=tid) for lbl, kind, tid in labels]


def seed_demo_guest(tenant) -> int:
    if Feedback.objects.exists():
        return Feedback.objects.count()
    rnd = random.Random(59)
    now = timezone.localtime()
    branches = list(Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")[:3])
    boss = User.objects.filter(memberships__role__code="owner").first()
    made = 0
    for bi, b in enumerate(branches):
        pts = _points(b)
        weights = [[62, 26, 7, 3, 2], [67, 24, 5, 3, 1], [52, 27, 11, 6, 4]][bi % 3]      # 5,4,3,2,1 yulduz — uchinchi filial sustroq
        for ago in range(44, -1, -1):
            day = (now - timedelta(days=ago)).date()
            for _ in range(rnd.randint(2, 7)):
                at = timezone.make_aware(datetime.combine(day, time(rnd.randint(11, 22), rnd.randint(0, 59))))
                if at >= now:
                    at = now - timedelta(minutes=rnd.randint(5, 180))
                rating = rnd.choices([5, 4, 3, 2, 1], weights=weights)[0]
                comment = rnd.choice(GOOD if rating >= 4 else MID if rating == 3 else BAD)
                asp = {c: max(1, min(5, rating + rnd.choice([-1, 0, 0, 0, 1]))) for c in ("food", "service", "clean", "speed")} if rnd.random() < .7 else {}
                p = rnd.choice(pts)
                contact = rating <= 3 and rnd.random() < .6
                f = Feedback(branch=b, point=p, place=p.label, rating=rating, aspects=asp, comment=comment, source=Source.QR,
                             name=rnd.choice(NAMES) if contact else "", phone=f"+99890{rnd.randint(1000000, 9999999)}" if contact else "",
                             status=Status.DONE)
                if rating <= 3:
                    if ago > 2:
                        f.status, f.resolution, f.resolved_by = Status.DONE, rnd.choice(FIXES), boss
                        f.resolved_at = min(now, at + timedelta(hours=rnd.randint(1, 20)))
                    else:
                        f.status = rnd.choice([Status.NEW, Status.NEW, Status.WORK])
                f.save()
                Feedback.objects.filter(pk=f.pk).update(created_at=at)
                made += 1
    return made


def live_fill(tenant, since, now) -> int:
    """Jonli demo: har kuni har filialga 2–7 ta yangi fikr (bugun — hozirgi soatgacha bo'lgan qismi); 2 kundan eski ochiq shikoyatlar hal qilinadi."""
    local = timezone.localtime(now)
    today = local.date()
    boss = User.objects.filter(memberships__role__code="owner").first()
    made = 0
    for bi, b in enumerate(Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")[:3]):
        pts = list(QrPoint.objects.filter(branch=b, is_active=True))
        if not pts:
            continue
        weights = [[62, 26, 7, 3, 2], [67, 24, 5, 3, 1], [52, 27, 11, 6, 4]][bi % 3]
        day = max(since, today - timedelta(days=45))
        while day <= today:
            rnd = random.Random(f"{tenant.schema_name}:fb:{b.pk}:{day}")
            target = rnd.randint(2, 7)
            if day == today:
                target = int(target * max(0.0, min(1.0, (local.hour + local.minute / 60 - 11) / 12)))
            have = Feedback.objects.filter(branch=b, created_at__date=day).count()
            for _ in range(max(0, target - have)):
                at = timezone.make_aware(datetime.combine(day, time(rnd.randint(11, 22), rnd.randint(0, 59))))
                if at >= now:
                    at = now - timedelta(minutes=rnd.randint(3, 50))
                rating = rnd.choices([5, 4, 3, 2, 1], weights=weights)[0]
                p = rnd.choice(pts)
                contact = rating <= 3 and rnd.random() < .6
                f = Feedback.objects.create(
                    branch=b, point=p, place=p.label, rating=rating, source=Source.QR, comment=rnd.choice(GOOD if rating >= 4 else MID if rating == 3 else BAD),
                    aspects={c: max(1, min(5, rating + rnd.choice([-1, 0, 0, 0, 1]))) for c in ("food", "service", "clean", "speed")} if rnd.random() < .7 else {},
                    name=rnd.choice(NAMES) if contact else "", phone=f"+99890{rnd.randint(1000000, 9999999)}" if contact else "",
                    status=Status.NEW if rating <= 3 else Status.DONE)
                Feedback.objects.filter(pk=f.pk).update(created_at=at)
                made += 1
            day += timedelta(days=1)
    rnd = random.Random(f"{tenant.schema_name}:fbfix:{today}")
    for f in Feedback.objects.filter(rating__lte=3, created_at__lt=now - timedelta(days=2)).exclude(status=Status.DONE):
        f.status, f.resolution, f.resolved_by = Status.DONE, rnd.choice(FIXES), boss
        f.resolved_at = min(now, f.created_at + timedelta(hours=rnd.randint(2, 30)))
        f.save(update_fields=["status", "resolution", "resolved_by", "resolved_at", "updated_at"])
    return made
