"""Namuna restoran uchun «Yo'qotishlar nazorati» demo ma'lumoti (v63). Faqat demo restoranlarda chaqiriladi.

  • kassa smenalari va cheklar filialning o'z kassirlariga taqsimlanadi (oldin hammasi bitta odamda edi);
  • cheklarning ~3% ida qo'lda chegirma (sababi bilan), ~1,5% ida oshxonadan keyin o'chirilgan taom,
    ~0,3% ida pul qaytarish; bekor qilingan cheklar — kim bekor qilgani bilan;
  • bitta kassir (Feruza) odatdagidan ko'proq chegirma beradi — «Diqqat» blokida ko'rinadi;
  • haftalik inventarizatsiya kamomadi, kunlik chiqindi, taom narxi o'zgarishlari.
Har chek uchun qaror chek raqamidan (deterministik) — har 5 daqiqada qayta yurganda takrorlanmaydi.
"""
from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Exists, F, OuterRef
from django.utils import timezone

from .models import CashShift, EventKind, Order, OrderEvent, OrderItem, OrderStatus

REASONS = ["Doimiy mijoz", "Taom kech chiqdi", "Taom sovuq keldi — uzr", "Tug'ilgan kun", "Ko'p buyurtma (korporativ)", "Xodim ovqati",
           "Shikoyat bo'yicha", "Rahbar ruxsati bilan"]
VAGUE = ["Tanish", "Mijoz so'radi", "Kelishilgan", "—"]
CANCEL = ["Mijoz kutmadi", "Noto'g'ri kiritildi", "Mijoz fikrini o'zgartirdi", "Stol bo'shab qoldi"]
REFUND = ["Mijoz taomdan norozi", "Ikki marta urildi", "Noto'g'ri taom berildi", "Karta xato o'tdi"]
SUSPECT_PHONE = "+998901121008"   # Feruza Qodirova (Chilonzor kassiri) — demo'da «odatdagidan ko'p»
WASTE = [("Non qotib qoldi", "dona"), ("Sut mahsuloti muddati o'tdi", "kg"), ("Sabzavot chirib qoldi", "kg"), ("Go'sht noto'g'ri saqlandi", "kg")]


def _aware(d: date, h: int, m: int = 0) -> datetime:
    return timezone.make_aware(datetime.combine(d, time(h, m)))


def cashiers() -> dict[int, list]:
    """Filial → kassirlar (xodim kartasidagi filial bo'yicha)."""
    from modules.hr.models import Employee
    out: dict[int, list] = {}
    for e in (Employee.objects.filter(is_active=True, branch__isnull=False, user__memberships__role__code="cashier", user__is_active=True)
              .select_related("user").order_by("id").distinct()):
        out.setdefault(e.branch_id, []).append(e.user)
    return out


def cashier_for(branch_id, d: date, by: dict | None = None):
    lst = (by if by is not None else cashiers()).get(branch_id) or []
    if not lst:
        return None
    return lst[(d.toordinal() + (branch_id or 0)) % len(lst)]


def assign_cashiers(since: date) -> int:
    """Smena va cheklar — o'sha kuni navbatdagi filial kassiriga (chek o'z filiali bo'yicha)."""
    by = cashiers()
    n = 0
    for s in CashShift.objects.filter(opened_at__date__gte=since, branch__isnull=False):
        u = cashier_for(s.branch_id, timezone.localtime(s.opened_at).date(), by)
        if u is not None and s.opened_by_id != u.pk:
            CashShift.objects.filter(pk=s.pk).update(opened_by=u, closed_by=u if s.closed_at else None)
    d = since
    while d <= timezone.localdate():
        for b in by:
            u = cashier_for(b, d, by)
            n += Order.objects.filter(branch_id=b, created_at__date=d).exclude(cashier=u).update(cashier=u)
        d += timedelta(days=1)
    return n


def cash_diffs(since: date) -> int:
    """Yopilgan smenalarda naqd farqi: ko'pincha 0, ba'zan 5–10 ming kam; «shubhali» kassirda — kattaroq."""
    sid = getattr(_suspect(), "pk", None)
    n = 0
    for s in CashShift.objects.filter(opened_at__date__gte=since, closed_at__isnull=False):
        r = random.Random(f"cash:{s.pk}")
        short = r.choice([0, 0, 15000, 20000, 35000]) if s.opened_by_id == sid else r.choice([0, 0, 0, 0, 0, 5000, 10000])
        CashShift.objects.filter(pk=s.pk).update(cash_end=s.totals()["expected_cash"] - short,
                                                 diff_reason="" if not short else r.choice(["", "Qaytim xato berildi", "Sanashda adashgan"]))
        n += 1
    return n


def _suspect():
    from core.models import User
    return User.objects.filter(phone=SUSPECT_PHONE).first()


def decorate(orders, suspect=None) -> int:
    """Berilgan cheklarga (hali nazorat yozuvi yo'q bo'lsa) chegirma / o'chirish / qaytarish / bekor qilish yozuvlari."""
    made = 0
    sid = suspect.pk if suspect else None
    for o in orders:
        r = random.Random(f"ctl:{o.number}")
        user = o.cashier
        if o.status == OrderStatus.CANCELLED:
            if o.paid_at:
                continue
            o.cancelled_by = o.cancelled_by or user
            o.cancel_reason = o.cancel_reason if o.cancel_reason and o.cancel_reason != "Mijoz bekor qildi" else r.choice(CANCEL)
            Order.objects.filter(pk=o.pk).update(cancelled_by=o.cancelled_by, cancel_reason=o.cancel_reason)
            OrderEvent.objects.create(order=o, branch_id=o.branch_id, kind=EventKind.CANCEL, amount=o.subtotal or o.total, cost=o.cost_total,
                                      note=o.cancel_reason, user=o.cancelled_by, at=o.cancelled_at or o.created_at)
            made += 1
            continue
        if o.status != OrderStatus.PAID or not o.paid_at:
            continue
        x = r.random()
        heavy = sid is not None and o.cashier_id == sid
        p_disc = 0.10 if heavy else 0.03
        if x < 0.003 * (3 if heavy else 1):                      # pul qaytarish
            reason = r.choice(REFUND)
            at = o.paid_at + timedelta(minutes=r.randint(4, 40))
            Order.objects.filter(pk=o.pk).update(status=OrderStatus.CANCELLED, cancelled_at=at, cancel_reason=reason, cancelled_by=user)
            _shift_cash(o, o.total)
            OrderEvent.objects.create(order=o, branch_id=o.branch_id, kind=EventKind.REFUND, amount=o.total, cost=o.cost_total, note=reason, user=user, at=at)
            made += 1
        elif x < 0.003 * 3 + p_disc and o.subtotal >= 40000:      # qo'lda chegirma
            pct = r.choice([5, 10, 10, 15, 20] if not heavy else [10, 15, 20, 25, 30])
            disc = max(1000, o.subtotal * pct // 100 // 1000 * 1000)
            reason = r.choice(VAGUE if heavy and r.random() < 0.7 else REASONS)
            reason = "" if reason == "—" else reason
            Order.objects.filter(pk=o.pk).update(discount=disc, total=max(0, o.subtotal - disc), discount_by=user, discount_reason=reason)
            _shift_cash(o, o.total - max(0, o.subtotal - disc))
            OrderEvent.objects.create(order=o, branch_id=o.branch_id, kind=EventKind.DISCOUNT, amount=disc, note=reason, user=user,
                                      at=o.paid_at - timedelta(seconds=r.randint(20, 120)))
            made += 1
        elif x < 0.003 * 3 + p_disc + (0.03 if heavy else 0.015) and o.type == "dine_in":   # oshxonadan keyin o'chirildi
            it = OrderItem.objects.filter(order=o).order_by("?").first()
            if it is None:
                continue
            OrderEvent.objects.create(order=o, branch_id=o.branch_id, kind=EventKind.VOID, amount=it.price, cost=it.cost, note=f"1 × {it.name}",
                                      user=o.cashier, at=o.paid_at - timedelta(minutes=r.randint(5, 30)))
            made += 1
    return made


def _shift_cash(o: Order, delta: int) -> None:
    """Naqd chek summasi kamaysa — yopilgan smenada sanalgan naqd ham shuncha kam (farq o'zgarmaydi)."""
    if delta and o.shift_id and o.payment_method == "cash":
        CashShift.objects.filter(pk=o.shift_id, cash_end__isnull=False).update(cash_end=F("cash_end") - delta)


def _orders_without_events(since: datetime, until: datetime):
    ev = OrderEvent.objects.filter(order=OuterRef("pk"))
    return (Order.objects.filter(created_at__gte=since, created_at__lt=until).exclude(Exists(ev))
            .exclude(status=OrderStatus.OPEN).select_related("cashier").order_by("id"))


def stock_history(d0: date, d1: date, seed: str = "ctl") -> int:
    """Haftalik inventarizatsiya kamomadi (dushanba) va kunlik 0–2 ta chiqindi. Joriy qoldiq o'zgarmaydi — faqat tarix."""
    from core.models import User
    from modules.inventory.models import Ingredient, MovementKind, StockMovement
    ings = list(Ingredient.objects.filter(deleted_at__isnull=True, is_active=True, price__gt=0).order_by("id"))
    if not ings:
        return 0
    boss = (User.objects.filter(memberships__role__code="manager", memberships__is_active=True).order_by("created_at").first()
            or User.objects.filter(memberships__role__code="owner").first())
    made = 0
    d = d0
    while d <= d1:
        if StockMovement.objects.filter(at__date=d, ref__startswith="Nazorat").exists():
            d += timedelta(days=1)
            continue
        r = random.Random(f"{seed}:{d}")
        if d.weekday() == 0:
            for i in r.sample(ings, k=min(3, len(ings))):
                q = Decimal(str(r.choice([0.2, 0.3, 0.5, 0.8, 1.0, 1.5]))) if i.unit in ("kg", "l") else Decimal(r.randint(2, 8))
                m = StockMovement.objects.create(ingredient=i, kind=MovementKind.ADJUST, qty=-q, unit_price=i.price, ref="Nazorat: inventarizatsiya",
                                                 note="Haftalik sanash — hisobdagidan kam", actor=boss)
                StockMovement.objects.filter(pk=m.pk).update(at=_aware(d, 22, r.randint(10, 50)))
                made += 1
        for _ in range(r.choice([0, 1, 1, 2])):
            i = r.choice(ings)
            note, _u = r.choice(WASTE)
            q = Decimal(str(r.choice([0.2, 0.3, 0.5]))) if i.unit in ("kg", "l") else Decimal(r.randint(1, 5))
            m = StockMovement.objects.create(ingredient=i, kind=MovementKind.WASTE, qty=-q, unit_price=i.price, ref="Nazorat: chiqindi", note=note, actor=boss)
            StockMovement.objects.filter(pk=m.pk).update(at=_aware(d, r.randint(9, 22), r.randint(0, 59)))
            made += 1
        d += timedelta(days=1)
    return made


def price_history(d0: date, d1: date) -> int:
    """3–5 ta taom narxi oshirilgani — o'zgarishlar tarixida (hozirgi narx = oxirgi «keyin»)."""
    from core.audit import snapshot
    from core.models import AuditLog, User
    from modules.catalog.models import Product
    if AuditLog.objects.filter(model="Product", action="update", request_id="demo-price").exists():
        return 0
    owner = User.objects.filter(memberships__role__code="owner").first()
    mgr = User.objects.filter(memberships__role__code="manager").order_by("created_at").first() or owner
    r = random.Random(63)
    ps = list(Product.objects.filter(deleted_at__isnull=True, is_active=True, price__gte=20000).order_by("id"))
    made = 0
    for p in r.sample(ps, k=min(5, len(ps))):
        after = snapshot(p)
        before = dict(after)
        before["price"] = p.price - r.choice([2000, 3000, 5000])
        a = AuditLog.objects.create(actor=r.choice([owner, mgr]), action="update", model="Product", object_id=str(p.pk), before=before, after=after, request_id="demo-price")
        days = (d1 - d0).days
        AuditLog.objects.filter(pk=a.pk).update(at=_aware(d0 + timedelta(days=r.randint(0, max(0, days))), r.randint(9, 20), r.randint(0, 59)))
        made += 1
    return made


def backfill(tenant, days: int = 45) -> int:
    now = timezone.now()
    d0 = timezone.localdate() - timedelta(days=days)
    n = assign_cashiers(d0)
    n += decorate(_orders_without_events(_aware(d0, 0), now), _suspect())
    n += cash_diffs(d0)
    n += stock_history(d0, timezone.localdate() - timedelta(days=1))
    n += price_history(d0, timezone.localdate())
    return n


def live_now(tenant, start: datetime, now: datetime) -> int:
    """Jonli demo: yangi cheklarga nazorat yozuvlari, bugungi kassir, kunlik chiqindi."""
    since = min(start, now - timedelta(hours=3)) - timedelta(hours=1)
    n = assign_cashiers(timezone.localtime(since).date())
    n += decorate(_orders_without_events(since, now), _suspect())
    yday = timezone.localdate() - timedelta(days=1)
    n += stock_history(max(timezone.localtime(since).date(), yday - timedelta(days=7)), yday)
    return n
