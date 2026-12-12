"""
Demo (v70): «Qoldiq» va «Ertangi ro'yxat» bo'sh turmasin.
  • taomlarning odatdagi kunlik miqdori (DishNorm) — eng ko'p sotiladigan taomlarga, savdodan olingan raqam yaxlitlanib;
  • oxirgi 7 kechki qoldiq hisobi (oshpaz yozgandek) — tarixda farqlar bilan, bugungisi omborni ham tenglaydi.
Faqat demo restoranlarda chaqiriladi: public.demo_fill → «leftovers» (bir marta), public.demo_refresh → o'tgan kunlar,
public.live → jonli demoda har kuni 22:40 dan keyin o'sha kunning kechki hisobi (ombordagi qoldiq bilan bir xil).
"""
from __future__ import annotations

import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from .models import DishNorm, LeftoverCount, LeftoverLine

NOTES = ["Kechki qoldiq — oshxona", "Smena yopilishida sanaldi", "Kechki hisob, sovutgich va ombor", ""]


def _who():
    """Hisobni yozgan xodim: oshpaz, bo'lmasa menejer, bo'lmasa egasi."""
    from core.models import Membership, User
    for code in ("chef", "cook", "manager", "branch_manager", "owner"):
        m = Membership.objects.filter(is_active=True, role__code=code, user__is_active=True).select_related("user").order_by("created_at").first()
        if m:
            return m.user
    return User.objects.filter(is_active=True).order_by("created_at").first()


def _branch():
    from core.models import Branch
    return Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()


def _counted(rnd: random.Random) -> list:
    """Hisobga kiradigan xomashyo: tex-kartada ishlatiladigan, yarim tayyor ham (zagotovka)."""
    from modules.inventory.models import Ingredient, RecipeLine
    used = set(RecipeLine.objects.values_list("ingredient_id", flat=True))
    ings = list(Ingredient.objects.filter(deleted_at__isnull=True, pk__in=used).order_by("id"))
    return ings or list(Ingredient.objects.filter(deleted_at__isnull=True).order_by("id"))


def _qty(x: Decimal, unit: str) -> Decimal:
    x = max(Decimal("0"), x)
    if unit == "dona":
        return x.quantize(Decimal("1"))
    return x.quantize(Decimal("0.1"))


def _need(tenant=None) -> dict[int, Decimal]:
    """Ertangi kun uchun kerakli miqdor (xomashyo va yarim tayyor) — kechki qoldiq shunga nisbatan «real» ko'rinsin."""
    from . import planning
    r = planning.tomorrow(tenant)
    out = {ln["ingredient_id"]: Decimal(str(ln["need"])) for ln in r["lines"]}
    out.update({s["ingredient_id"]: Decimal(str(s["need"])) for s in r["semis"]})
    return out


def _leftover(rnd: random.Random, ing, need: dict) -> Decimal:
    """Kechki qoldiq: ertangi ehtiyojning bir qismi (ba'zisi tugagan, ba'zisi yetarli). Ehtiyojda yo'q bo'lsa — omborda borisi."""
    n = need.get(ing.pk)
    if n is None or n <= 0:
        return _qty(Decimal(str(max(float(ing.stock), 0))), ing.unit)
    k = rnd.choice([0, 0.15, 0.3, 0.45, 0.6, 0.8, 1.1, 1.4])
    return _qty(n * Decimal(str(k * rnd.uniform(0.9, 1.1))), ing.unit)


def _evening(d) -> datetime:
    return timezone.make_aware(datetime.combine(d, time(22, 40)))


def norms(rnd: random.Random) -> int:
    """Eng ko'p sotiladigan 10 taomga «odatdagi miqdor» — savdodan, 5 ga yaxlitlanib (osh odatda 120 porsiya kabi)."""
    from . import planning
    if DishNorm.objects.exists():
        return 0
    rows = [r for r in planning.dishes(timezone.localdate() + timedelta(days=1)) if r["usual"] > 0]
    rows.sort(key=lambda r: -r["usual"])
    who = _who()
    n = 0
    for r in rows[:10]:
        p = max(5, int(round(r["usual"] * rnd.uniform(1.0, 1.1) / 5.0)) * 5, int(r["usual"]))
        DishNorm.objects.update_or_create(product_id=r["product_id"], defaults={"portions": Decimal(p), "updated_by": who})
        n += 1
    return n


def history(rnd: random.Random, days: int = 6, tenant=None) -> int:
    """Kechagi kungacha bo'lgan kechki hisoblar — faqat yozuv (ombor qoldig'i o'zgarmaydi, tarix ko'rinsin)."""
    today = timezone.localdate()
    ings, br, who = _counted(rnd), _branch(), _who()
    need = _need(tenant)
    made = 0
    for k in range(days, 0, -1):
        d = today - timedelta(days=k)
        if LeftoverCount.objects.filter(date=d).exists():
            continue
        c = LeftoverCount.objects.create(date=d, branch=br, note=rnd.choice(NOTES), created_by=who)
        lines = []
        for ing in ings:
            if rnd.random() < 0.15:     # hamma narsa har kuni sanalmaydi
                continue
            real = _leftover(rnd, ing, need)
            sys_q = _qty(real * Decimal(str(rnd.choice([1, 1, 1, rnd.uniform(1.0, 1.1), rnd.uniform(0.95, 1.0)]))), ing.unit)
            lines.append(LeftoverLine(count=c, ingredient=ing, qty=real, system_qty=sys_q))
        LeftoverLine.objects.bulk_create(lines)
        LeftoverCount.objects.filter(pk=c.pk).update(created_at=_evening(d), updated_at=_evening(d))
        made += 1
    return made


def today_count(rnd: random.Random, tenant=None, *, exact: bool = False) -> int:
    return count_day(timezone.localdate(), rnd, tenant, exact=exact)


def count_day(day, rnd: random.Random, tenant=None, *, exact: bool = False) -> int:
    """Bugungi hisob (agar yo'q bo'lsa): ombor qoldig'i shu raqamga tenglanadi — «Ertangi ro'yxat» shundan hisoblaydi.
    Birinchi to'ldirishda qoldiq ertangi ehtiyojning bir qismi (olish kerak bo'lganlar ro'yxati bo'sh chiqmasin).
    exact=True — har kungi yangilashda: tizimdagi qoldiqni o'zgartirmasdan yozadi.
    Demo: «kam qoldi» xabarlari yuborilmaydi (qoldiq to'g'ridan-to'g'ri yoziladi, harakat tarixi bilan)."""
    from modules.inventory.models import Ingredient, MovementKind, StockMovement
    if LeftoverCount.objects.filter(date=day).exists():
        return 0
    need = {} if exact else _need(tenant)
    br, who = _branch(), _who()
    rows = []
    for ing in _counted(rnd):
        st = Decimal(str(ing.stock))
        if st < 0:
            continue
        rows.append((ing, st, st if exact else _leftover(rnd, ing, need)))
    if not rows:
        return 0
    c = LeftoverCount.objects.create(date=day, branch=br, note="Kechki qoldiq — oshxona", created_by=who)
    if day < timezone.localdate() or timezone.localtime() >= _evening(day):
        LeftoverCount.objects.filter(pk=c.pk).update(created_at=_evening(day), updated_at=_evening(day))
    for ing, st, q in rows:
        LeftoverLine.objects.create(count=c, ingredient=ing, qty=q, system_qty=st)
        if q != st:
            Ingredient.objects.filter(pk=ing.pk).update(stock=q)
            StockMovement.objects.create(ingredient=ing, branch=br, kind=MovementKind.ADJUST, qty=q - st,
                                         unit_price=ing.price, note=f"Qoldiq hisobi #{c.number}", actor=who)
    return len(rows)


def fill(tenant=None, seed: int = 70) -> dict:
    rnd = random.Random(seed)
    return {"norms": norms(rnd), "history": history(rnd, tenant=tenant), "today": today_count(rnd, tenant)}
