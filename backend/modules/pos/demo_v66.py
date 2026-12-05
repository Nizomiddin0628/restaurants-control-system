"""v66 demo (faqat demo restoranlarda): kiosklar, kiosk va agregator buyurtmalari tarixi, rasmli standart.

  • `fill(tenant)` — bir marta (demo_fill «kiosk» qadami): komissiya foizlari, 2 ta kiosk, oxirgi 30 kun cheklarining
    bir qismi kiosk / Uzum Tezkor / Yandex Eats manbasiga o'tkaziladi, Standartlar bazasiga rasmli namuna qo'shiladi.
  • `live(...)` — jonli demo (har 5 daqiqada): ish vaqtida kioskdan yangi buyurtma tushadi va bir necha daqiqadan keyin
    kassada to'lanadi — kassadagi «To'lov kutmoqda» qatori va Kiosk sahifasi bo'sh turmaydi.
Foydalanuvchi o'zgartirgan narsaga tegilmaydi: kiosk yoki komissiya allaqachon bo'lsa — qo'shilmaydi.
"""
from __future__ import annotations

import random
from datetime import timedelta

from django.utils import timezone

KIOSKS = ("Kirishdagi kiosk", "Zal kiosk")


def _settings(tenant) -> bool:
    from public.models import Tenant
    st = dict(tenant.settings or {})
    mods = dict(st.get("modules") or {})
    pos = dict(mods.get("pos") or {})
    if pos.get("agg_uzum_fee") or pos.get("agg_yandex_fee"):
        return False
    pos.update({"agg_uzum_fee": 20, "agg_yandex_fee": 25})
    mods["pos"] = pos
    st["modules"] = mods
    Tenant.objects.filter(pk=tenant.pk).update(settings=st)
    tenant.settings = st
    return True


def _kiosks() -> int:
    from core.models import Branch, Device
    if Device.objects.filter(kind="kiosk").exists():
        return 0
    n = 0
    for b, name in zip(Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")[:2], KIOSKS, strict=False):
        Device.objects.create(branch=b, kind="kiosk", name=name, last_seen_at=timezone.now())
        n += 1
    return n


def _relabel(rnd: random.Random) -> int:
    """Oxirgi 30 kun: yetkazib berishning bir qismi — agregatorlar, zal/olib ketishning bir qismi — kiosk (kiosk bor filiallarda)."""
    from core.models import Device
    from modules.pos.models import Order
    since = timezone.now() - timedelta(days=30)
    n = 0
    dl = list(Order.objects.filter(status="paid", type="delivery", source__in=["pos", "call", "site", "telegram"], paid_at__gte=since,
                                   delivery__isnull=True).values_list("pk", flat=True))
    uz = [pk for pk in dl if rnd.random() < 0.45]
    for pk in uz:
        src = "uzum" if rnd.random() < 0.6 else "yandex"
        n += Order.objects.filter(pk=pk).update(source=src, payment_method="aggregator")
    kb = set(Device.objects.filter(kind="kiosk").values_list("branch_id", flat=True))
    if kb:
        ks = list(Order.objects.filter(status="paid", source="pos", type__in=["dine_in", "takeaway"], branch_id__in=kb, paid_at__gte=since,
                                       payment_method__in=["cash", "card"]).values_list("pk", flat=True))
        pick = [pk for pk in ks if rnd.random() < 0.12]
        n += Order.objects.filter(pk__in=pick).update(source="kiosk", table_no="")
    return n


def _std_images() -> int:
    """Standartlar bazasiga Dodo uslubidagi namuna: rasmlar katakchada, sarlavha va izoh bilan (taom rasmlari menyudan)."""
    from modules.catalog.models import Product
    from modules.training.models import KbSpace, Standard
    title = "Taomni tortish va berish namunasi"
    if Standard.objects.filter(title=title).exists():
        return 0
    prods = [p for p in Product.objects.filter(deleted_at__isnull=True, is_active=True).order_by("sort_order", "id") if p.image_src][:6]
    if len(prods) < 3:
        return 0
    sp = (KbSpace.objects.filter(kind=KbSpace.STANDARDS, name__icontains="oshxona").first()
          or KbSpace.objects.filter(kind=KbSpace.STANDARDS).order_by("sort_order", "id").first())
    caps = ["Porsiya: likopcha chetidan 1 sm bo'sh, go'sht ustida ko'rinib tursin",
            "Rang: sabzi va go'sht bir tekis, yog' oqib turmasin",
            "Bezak: ko'kat faqat bir chetida, likopcha chetida dog' yo'q",
            "Harorat: issiq beriladi — likopcha oldindan isitilgan",
            "Tartib: asosiy qism o'rtada, qo'shimchasi yonida",
            "Tekshiruv: rasmdagidek bo'lmasa — oshpazga qaytaring"]
    nm = lambda p: (p.name.get("uz") if isinstance(p.name, dict) else str(p.name)) or "Taom"  # noqa: E731
    img = lambda p, c: f"![{nm(p).replace('|', '/')} | {c}]({p.image_src})"  # noqa: E731
    body = "\n".join([
        "# Smenadan oldin",
        "Likopcha va kosalarni issiq suvda isiting, quruq artib oling",
        "Tortish uchun tarozini nolga to'g'rilang — porsiya og'irligi tex-kartada",
        "# To'g'ri tortilgan taom (namuna)",
        *[img(p, caps[i]) for i, p in enumerate(prods[:3])],
        "# Mehmonga berish",
        "Taomni chap tomondan qo'ying, nomini aytib bering: «Marhamat, to'y oshi»",
        "Mehmon so'rasa tarkibini va allergenlarni ayting — ro'yxat menyu kartasida",
        *[img(p, caps[3 + i]) for i, p in enumerate(prods[3:6])],
        "Shubha bo'lsa — smena menejeridan so'rang. Batafsil: https://www.youtube.com/results?search_query=plating+basics",
    ])
    Standard.objects.create(title=title, space=sp, category="Berish standarti", body=body, everyone=True, is_draft=False)
    return 1


def fill(tenant, seed: int = 66) -> int:
    rnd = random.Random(seed)
    n = int(_settings(tenant)) + _kiosks() + _relabel(rnd)
    try:
        n += _std_images()
    except Exception:                 # o'qitish moduli yo'q yoki bo'lim yo'q — kiosk qismi baribir saqlanadi
        pass
    return n


def live(t, start, now, rnd) -> int:
    """Ish vaqtida (10–22): to'lanmagan eski kiosk buyurtmalari to'lanadi, ba'zan yangisi tushadi."""
    from core.models import Device
    from modules.catalog.models import Product
    from modules.pos.models import CashShift, Order, OrderItem, OrderStatus
    if "pos" not in (t.enabled_modules or []):
        return 0
    n = 0
    for o in Order.objects.filter(source="kiosk", status=OrderStatus.OPEN, created_at__lt=now - timedelta(minutes=6)):
        paid = min(now, o.created_at + timedelta(minutes=rnd.randint(2, 6)))
        o.status, o.payment_method, o.paid_at = OrderStatus.PAID, rnd.choice(["card", "card", "cash"]), paid
        o.cashier = o.shift.opened_by if o.shift_id else None
        o.save()
        n += 1
    if not (10 <= now.hour < 22):
        return n
    Device.objects.filter(kind="kiosk", is_active=True).update(last_seen_at=now)      # demo kiosklar «ishlayapti»
    if rnd.random() > 0.45:
        return n
    dev = list(Device.objects.filter(kind="kiosk", is_active=True))
    prods = list(Product.objects.filter(deleted_at__isnull=True, is_active=True, in_stop_list=False)[:40])
    if not dev or not prods:
        return n
    d = rnd.choice(dev)
    shift = CashShift.objects.filter(closed_at__isnull=True, branch_id=d.branch_id).first()
    o = Order.objects.create(branch_id=d.branch_id, shift=shift, type=rnd.choice(["dine_in", "takeaway"]), source="kiosk", note=f"Kiosk: {d.name}")
    for p in rnd.sample(prods, k=min(len(prods), rnd.choice([1, 2, 2, 3]))):
        OrderItem.objects.create(order=o, product=p, name=p.name.get("uz") or str(p), qty=rnd.choice([1, 1, 2]), price=p.price, cost=p.cost)
    o.recalc()
    o.save()
    Device.objects.filter(pk=d.pk).update(last_seen_at=now)
    return n + 1
