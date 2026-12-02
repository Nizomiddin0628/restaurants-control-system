"""
Demo: yetkazib berish — har filialda 4 kuryer, o'tgan kunlardagi «yetkazib berish» cheklari uchun tarix, hozirgi faol buyurtmalar.
`live_now` jonli demoda har 5 daqiqada chaqiriladi: buyurtmalar tayyorlanadi → kuryerga beriladi → yetkaziladi, o'rniga yangilari tushadi.
Haqiqiy restoranlarga tegmaydi — faqat public/demo_fill.py va public/live.py (demo restoranlar) chaqiradi.
"""
from __future__ import annotations

import random
from datetime import timedelta

from django.utils import timezone

from core.models import Branch, User
from modules.pos.models import Order, OrderItem, OrderStatus

from . import services as svc
from .models import ACTIVE, Courier, CourierState, Delivery, Status

COURIERS = [("Sherzod Ortiqov", "moto"), ("Jahongir Tursunov", "car"), ("Azamat Yo'ldoshev", "moto"), ("Ulug'bek Nazarov", "bike"),
            ("Farrux Sodiqov", "car"), ("Diyor Hamidov", "moto"), ("Sanjar Qosimov", "moto"), ("Otabek Rustamov", "car"),
            ("Bekzod Aliyev", "moto"), ("Islom Karimov", "bike"), ("Javohir Ergashev", "car"), ("Asilbek Murodov", "moto")]
ADDR = [("Chilonzor 7-kvartal, 12-uy, 34-xonadon", "3-podyezd, 2-qavat"), ("Qatortol ko'chasi, 28-uy", "darvoza oldida qo'ng'iroq qiling"),
        ("Yunusobod 4-mavze, 15-uy, 8-xonadon", "kod 148"), ("Amir Temur shoh ko'chasi, 107B", "biznes markaz, 5-qavat, qabulxona"),
        ("Sergeli 6-mavze, 3-uy, 61-xonadon", ""), ("Bunyodkor shoh ko'chasi, 42-uy", "do'kon yonidagi kirish"), ("Mirobod ko'chasi, 9-uy, 12-xonadon", "2-podyezd"),
        ("Yunusobod 11-mavze, 27-uy", "bolalar maydonchasi tomoni"), ("Chilonzor 19-kvartal, 5-uy, 20-xonadon", ""), ("Lutfiy ko'chasi, 14-uy", "ofis, 1-qavat"),
        ("Sergeli 2-mavze, 18-uy, 3-xonadon", "kod 25"), ("Shota Rustaveli ko'chasi, 53-uy", "sartaroshxona ustida"), ("Nukus ko'chasi, 31-uy, 7-xonadon", ""),
        ("Yunusobod 17-mavze, 2-uy, 45-xonadon", "4-podyezd, lift ishlamaydi"), ("Qo'yliq 5-mavze, 9-uy", ""), ("Chilonzor 3-kvartal, 41-uy, 16-xonadon", "")]
GUESTS = ["Aziz", "Dilnoza", "Sardor", "Madina", "Jahongir", "Nigora", "Bekzod", "Shahlo", "Otabek", "Kamola", "Rustam", "Zarina"]


def ensure_couriers() -> int:
    if Courier.objects.exists():
        return 0
    branches = list(Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")[:3])
    now, n = timezone.now(), 0
    for bi, b in enumerate(branches):
        for ci in range(4):
            name, tr = COURIERS[(bi * 4 + ci) % len(COURIERS)]
            Courier.objects.create(name=name, transport=tr, branch=b, phone=f"+9989{bi}77{ci}0{bi}{ci}{ci + 3}{bi + 1}"[:13],
                                   state=CourierState.QUEUE, state_at=now - timedelta(minutes=40 - ci * 9 - bi))
            n += 1
    # demo kuryer akkaunti: «kuryer» rolidagi birinchi xodim birinchi kuryerga bog'lanadi (o'z sahifasini ko'rsatish uchun)
    u = User.objects.filter(is_active=True, memberships__role__code="courier").exclude(courier__isnull=False).first()
    c = Courier.objects.order_by("id").first()
    if u and c:
        c.user, c.name, c.phone = u, u.full_name or c.name, u.phone
        c.save()
    return n


def _contact(o: Order, rnd) -> tuple[str, str]:
    return (o.customer_name or rnd.choice(GUESTS), o.customer_phone or f"+99890{rnd.randint(1000000, 9999999)}")


def backfill(tenant, since, rnd) -> int:
    """To'langan «yetkazib berish» cheklari uchun yetkazilgan yozuv (tarix va kunlik statistika bo'sh turmasin)."""
    now = timezone.now()
    by_branch: dict = {}
    for c in Courier.objects.filter(is_active=True):
        by_branch.setdefault(c.branch_id, []).append(c)
    n = 0
    qs = Order.objects.filter(type="delivery", status=OrderStatus.PAID, paid_at__gte=since, delivery__isnull=True).order_by("created_at")
    for o in qs[:3000]:
        created = min(o.created_at, o.paid_at)
        mins = max(16, min(72, int(rnd.gauss(27, 8))))
        delivered = min(now, created + timedelta(minutes=mins))
        cs = by_branch.get(o.branch_id) or [c for v in by_branch.values() for c in v]
        addr, lm = rnd.choice(ADDR)
        name, phone = _contact(o, rnd)
        d = Delivery.objects.create(order=o, branch_id=o.branch_id, status=Status.DONE, address=addr, landmark=lm, customer_name=name, customer_phone=phone,
                                    pay_method=o.payment_method if o.payment_method in ("cash", "card", "click", "payme") else "cash",
                                    source=o.source if o.source in ("telegram", "site", "pos") else "call", promised_at=created + timedelta(minutes=45),
                                    ready_at=created + timedelta(minutes=mins * 0.4), courier=rnd.choice(cs) if cs else None,
                                    picked_at=created + timedelta(minutes=mins * 0.5), delivered_at=delivered)
        Delivery.objects.filter(pk=d.pk).update(created_at=created)
        n += 1
    return n


def _new_order(tenant, b: Branch, now, rnd, products) -> Delivery | None:
    if not products:
        return None
    from modules.pos.models import CashShift
    ago = rnd.randint(1, 22)
    name, phone = rnd.choice(GUESTS), f"+99890{rnd.randint(1000000, 9999999)}"
    o = Order.objects.create(branch=b, shift=CashShift.objects.filter(branch=b, closed_at__isnull=True).first(), type="delivery", status=OrderStatus.OPEN,
                             customer_name=name, customer_phone=phone, source=rnd.choice(["call", "call", "telegram", "site"]))
    for p in rnd.sample(products, k=min(len(products), rnd.choice([1, 2, 2, 3]))):
        OrderItem.objects.create(order=o, product=p, name=p.name.get("uz") or str(p), qty=rnd.choice([1, 1, 2]), price=p.price, cost=p.cost)
    o.recalc()
    o.save()
    created = now - timedelta(minutes=ago)
    Order.objects.filter(pk=o.pk).update(created_at=created)
    if tenant.module_enabled("kds"):
        try:
            from modules.kds.models import Ticket
            from modules.kds.services import create_tickets
            create_tickets(o, tenant)
            Ticket.objects.filter(order=o).update(status="new" if ago < 4 else "cooking", started_at=None if ago < 4 else created + timedelta(minutes=2))
        except Exception:
            pass
    addr, lm = rnd.choice(ADDR)
    d = Delivery.objects.create(order=o, branch=b, address=addr, landmark=lm, customer_name=name, customer_phone=phone, source=o.source,
                                pay_method=rnd.choice(["cash", "cash", "card", "click"]), promised_at=created + timedelta(minutes=45))
    Delivery.objects.filter(pk=d.pk).update(created_at=created)
    return d


def live_now(tenant, now=None, rnd=None) -> dict:
    """Hozirgi holatni «tirik» qiladi: eski faol buyurtmalar bosqichma-bosqich oldinga siljiydi, o'rniga yangilari tushadi."""
    now = now or timezone.now()
    rnd = rnd or random.Random(f"{tenant.schema_name}:dlv:{now:%Y%m%d%H%M}")
    ensure_couriers()
    out = {"new": 0, "done": 0}
    local = timezone.localtime(now)
    work = 10 <= local.hour < 23
    # 1) kassadan/Telegram'dan tushgan, hali yetkazish yozuvi yo'q ochiq buyurtmalar
    for o in Order.objects.filter(type="delivery", status=OrderStatus.OPEN, delivery__isnull=True, created_at__gte=now - timedelta(minutes=25)):
        addr, lm = rnd.choice(ADDR)
        name, phone = _contact(o, rnd)
        d = Delivery.objects.create(order=o, branch_id=o.branch_id, address=addr, landmark=lm, customer_name=name, customer_phone=phone,
                                    source=o.source if o.source in ("telegram", "site", "pos") else "call", promised_at=o.created_at + timedelta(minutes=45))
        Delivery.objects.filter(pk=d.pk).update(created_at=o.created_at)
    # 2) yangi buyurtmalar (faqat ish vaqtida): har filialda 2–3 ta faol bo'lib tursin
    if work:
        for i, c in enumerate(Courier.objects.filter(is_active=True, state=CourierState.OFF).order_by("id")):      # ertalab: hamma navbatga
            Courier.objects.filter(pk=c.pk).update(state=CourierState.QUEUE, state_at=now - timedelta(minutes=30 - i))
        from modules.catalog.models import Product
        products = list(Product.objects.filter(deleted_at__isnull=True, is_active=True, in_stop_list=False, price__gt=0)[:60])
        for b in Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")[:3]:
            have = Delivery.objects.filter(branch=b, status__in=ACTIVE).count()
            for _ in range(max(0, rnd.randint(2, 3) - have)):
                if _new_order(tenant, b, now, rnd, products):
                    out["new"] += 1
    # 3) bosqichlar: tayyorlanmoqda → tayyor → yo'lda → yetkazildi
    for d in Delivery.objects.filter(status__in=ACTIVE).select_related("courier", "order").order_by("created_at"):
        age = (now - d.created_at).total_seconds() / 60
        if age > 55:                                              # demo to'xtab qolgan bo'lsa — «kechikkan»lar yig'ilib qolmasin
            d.status, d.delivered_at = Status.DONE, d.created_at + timedelta(minutes=rnd.randint(28, 44))
            d.ready_at, d.picked_at = d.ready_at or d.created_at + timedelta(minutes=12), d.picked_at or d.created_at + timedelta(minutes=18)
            d.courier = d.courier or Courier.objects.filter(branch_id=d.branch_id, is_active=True).order_by("?").first()
            d.save()
            if d.order.status == OrderStatus.OPEN:
                Order.objects.filter(pk=d.order_id).update(status=OrderStatus.PAID, paid_at=d.delivered_at, payment_method=d.pay_method)
            if d.courier:
                svc.release(d.courier, tenant, now)
            out["done"] += 1
            continue
        if d.status == Status.COOKING and (age >= rnd.randint(9, 14) or not work):
            d.status, d.ready_at = Status.READY, now - timedelta(minutes=rnd.randint(0, 2))
            d.save(update_fields=["status", "ready_at", "updated_at"])
        if d.status == Status.READY and (age >= rnd.randint(15, 21) or not work):
            c = (Courier.objects.filter(branch_id=d.branch_id, is_active=True, state=CourierState.QUEUE).order_by("state_at").first()
                 or Courier.objects.filter(branch_id=d.branch_id, is_active=True, state__in=[CourierState.BACK, CourierState.WAY]).order_by("back_at").first())
            if c:
                svc.assign(d, c, tenant)
                Delivery.objects.filter(pk=d.pk).update(picked_at=now - timedelta(minutes=rnd.randint(0, 3)))
                d.refresh_from_db()
        if d.status == Status.WAY and d.picked_at and ((now - d.picked_at).total_seconds() / 60 >= rnd.randint(11, 20) or not work):
            d.status, d.delivered_at = Status.DONE, now - timedelta(minutes=rnd.randint(0, 2))
            d.save(update_fields=["status", "delivered_at", "updated_at"])
            if d.order.status == OrderStatus.OPEN:
                Order.objects.filter(pk=d.order_id).update(status=OrderStatus.PAID, paid_at=d.delivered_at, payment_method=d.pay_method)
            if d.courier:
                svc.release(d.courier, tenant, now)
            out["done"] += 1
    svc.settle(now)
    if not work:
        Courier.objects.exclude(state=CourierState.OFF).update(state=CourierState.OFF, back_at=None)
        return out
    # 4) ish vaqti: ishda bo'lmagan kuryerlar navbatga; bittasi tanaffusda
    for i, c in enumerate(Courier.objects.filter(is_active=True, state=CourierState.OFF).order_by("id")):
        Courier.objects.filter(pk=c.pk).update(state=CourierState.QUEUE, state_at=now - timedelta(minutes=30 - i))
    if not Courier.objects.filter(state=CourierState.BREAK).exists():
        c = Courier.objects.filter(is_active=True, state=CourierState.QUEUE).order_by("-state_at").first()
        if c and rnd.random() < 0.5:
            Courier.objects.filter(pk=c.pk).update(state=CourierState.BREAK, state_at=now - timedelta(minutes=rnd.randint(3, 15)))
    elif rnd.random() < 0.3:
        Courier.objects.filter(state=CourierState.BREAK).update(state=CourierState.QUEUE, state_at=now)
    return out


def seed_demo_delivery(tenant) -> int:
    rnd = random.Random(60)
    ensure_couriers()
    n = backfill(tenant, timezone.now() - timedelta(days=30), rnd)
    live_now(tenant)
    live_now(tenant, rnd=random.Random(61))
    return n + Delivery.objects.filter(status__in=ACTIVE).count()
