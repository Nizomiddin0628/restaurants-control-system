"""v67 demo (faqat demo restoranlarda): yarim tayyor mahsulotlar, ularning tex-kartalari, 3 haftalik partiyalar tarixi.

  • `fill(tenant)` — bir marta (demo_fill «production» qadami): qiyma, xamir, to'g'ralgan sabzi, marinadlangan go'sht;
    taom tex-kartalarida mos xomashyo qatorlari yarim tayyorga almashtiriladi — faqat qator namunadagidek turgan bo'lsa
    (foydalanuvchi o'zgartirgan tex-kartaga tegilmaydi). Oxirgi 21 kun partiyalari va bugungi holat (biri tayyorlanmoqda,
    biri rejada, birida muddati o'tgan qoldiq) yoziladi.
  • `live(...)` — jonli demo (har 5 daqiqada, 07:00–21:00): reja bo'yicha partiya ochiladi, oshpaz boshlaydi va tayyor deydi,
    muddati o'tgan qoldiq bir necha soatdan keyin hisobdan chiqariladi.
"""
from __future__ import annotations

import math
import random
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

# (nom, birlik, partiyadan chiqadi, saqlash soat, tayyorlash daqiqa, norma %, sex, tartib, [(xomashyo, g/ml/dona)])
SEMIS = [
    ("Qiyma (manti, somsa)", "kg", 6, 24, 40, 95, "Go'sht sexi",
     "Go'sht va dumbani yirik to'rli maydalagichdan o'tkazing, piyozni mayda to'g'rang, ziravor va tuz bilan aralashtiring. "
     "Idishga sana va soat yozilgan yorliq yopishtiring, sovutgichda +2…+4 °C da saqlang.",
     [("Qo'y go'shti", 2500), ("Dumba", 600), ("Piyoz", 3000), ("Ziravorlar", 50), ("Tuz", 40)]),
    ("Xamir (lag'mon, manti, somsa)", "kg", 7.5, 24, 30, 97, "Xamir sexi",
     "Unni elang, tuxum, tuz va iliq suv bilan qattiq xamir qoring. 20 daqiqa dam bersin, plyonkaga o'rab sovutgichga qo'ying.",
     [("Un", 5000), ("Tuxum", 10), ("Tuz", 50)]),
    ("To'g'ralgan sabzi (osh)", "kg", 9, 12, 45, 92, "Sabzavot sexi",
     "Sabzini yuvib, tozalang va oshga somoncha qilib to'g'rang. Yopiq idishda, sovuq joyda saqlang.",
     [("Sariq sabzi", 10000)]),
    ("Marinadlangan go'sht (kabob)", "kg", 5, 48, 25, 96, "Go'sht sexi",
     "Go'shtni 30–40 g bo'laklarga to'g'rang, piyoz sharbati, ziravor va tuz bilan aralashtiring. Kamida 4 soat sovutgichda tursin.",
     [("Qo'y go'shti", 5000), ("Piyoz", 1500), ("Ziravorlar", 50), ("Tuz", 50)]),
]
Q, X, S, M = (s[0] for s in SEMIS)

# taom → (almashtiriladigan qatorlar [(xomashyo, miqdor)], o'rniga [(yarim tayyor, g)])
LINKS = {
    "Manti (5 dona)": ([("Un", 120), ("Qo'y go'shti", 90), ("Dumba", 20), ("Piyoz", 100), ("Ziravorlar", 2)], [(X, 180), (Q, 210)]),
    "Tandir somsa": ([("Un", 70), ("Qo'y go'shti", 30), ("Dumba", 10), ("Piyoz", 40)], [(X, 105), (Q, 80)]),
    "Qovoqli somsa": ([("Un", 70)], [(X, 105)]),
    "Qovurma lag'mon": ([("Un", 150), ("Tuxum", 1)], [(X, 225)]),
    "Suyuq lag'mon": ([("Un", 130)], [(X, 195)]),
    "Chuchvara sho'rva": ([("Un", 80)], [(X, 120)]),
    "To'y oshi": ([("Sariq sabzi", 120)], [(S, 110)]),
    "Choyxona oshi": ([("Sariq sabzi", 150)], [(S, 135)]),
    "Samarqand oshi": ([("Sariq sabzi", 120)], [(S, 110)]),
    "Qazili osh": ([("Sariq sabzi", 120)], [(S, 110)]),
    "Qo'y go'shti kabob": ([("Qo'y go'shti", 75), ("Ziravorlar", 1)], [(M, 80)]),
}

LOW_NOTES = ["Go'shtda suyak va pay ko'p chiqdi", "Sabzi sifatsiz keldi — ko'p tozalandi", "Xamir yopishib qoldi, bir qismi tashlandi",
             "Tarozi tekshirildi, qoldiq idishda qolgan", "Yangi oshpaz — o'rgatildi", "Piyoz sharbati ko'p oqib ketdi"]


def _cooks():
    from core.models import User
    cooks = list(User.objects.filter(is_active=True, memberships__role__code="cook").distinct()[:6])
    return cooks or list(User.objects.filter(is_active=True, memberships__role__code__in=["manager", "shift_manager"]).distinct()[:3])


def _yield(rnd: random.Random, norm: float = 95) -> tuple[float, str]:
    """Odatda normadan biroz yuqori; har ~14-partiyada normadan ancha kam (sababi bilan) — «Chiqim nazorati» bo'sh turmasin."""
    n = float(norm) / 100
    if rnd.random() < 0.07:
        return rnd.uniform(n - 0.11, n - 0.04), rnd.choice(LOW_NOTES)
    return max(n + 0.002, min(1.01, rnd.gauss(n + 0.022, 0.011))), ""


def _ing(name: str):
    from .models import Ingredient
    return Ingredient.objects.filter(name__uz=name, deleted_at__isnull=True).first()


def _semis(tenant) -> dict:
    from .models import Ingredient
    from .production import save_card
    out = {}
    for name, unit, out_qty, shelf, mins, norm, station, note, lines in SEMIS:
        ings = [(_ing(n), q) for n, q in lines]
        if any(i is None for i, _ in ings):
            continue                                       # bu restoranda kerakli xomashyo yo'q
        semi = Ingredient.objects.create(name={"uz": name, "ru": name, "en": name}, unit=unit, category="Yarim tayyor", is_semi=True)
        save_card(semi, output_qty=out_qty, lines=[{"ingredient_id": i.pk, "qty": q} for i, q in ings], shelf_hours=shelf, prep_minutes=mins,
                  yield_norm=norm, station=station, note=note, tenant=tenant)
        out[name] = semi
    return out


def _link(semis: dict, tenant) -> int:
    """Taom tex-kartasida qatorlar namunadagidek bo'lsagina almashtiriladi."""
    from modules.catalog.models import Product

    from .models import Recipe, RecipeLine
    from .services import recompute_recipe
    n = 0
    for pname, (old, new) in LINKS.items():
        if any(s not in semis for s, _ in new):
            continue
        p = Product.objects.filter(name__uz=pname, deleted_at__isnull=True).first()
        r = Recipe.objects.filter(product=p).first() if p else None
        if not r:
            continue
        lines = list(r.lines.select_related("ingredient"))
        found = []
        for iname, qty in old:
            ln = next((x for x in lines if x.ingredient.name.get("uz") == iname and x.qty == Decimal(qty)), None)
            if ln is None:
                break
            found.append(ln)
        if len(found) != len(old):
            continue                                       # tex-karta o'zgartirilgan — tegmaymiz
        pos = min(x.sort_order for x in found)
        RecipeLine.objects.filter(pk__in=[x.pk for x in found]).delete()
        for i, (sname, g) in enumerate(new):
            RecipeLine.objects.create(recipe=r, ingredient=semis[sname], qty=Decimal(g), waste_percent=Decimal(0), sort_order=pos + i)
        recompute_recipe(r, tenant)
        n += 1
    return n


def _per_portion() -> dict[int, list[tuple[int, float]]]:
    from .models import RecipeLine
    out = defaultdict(list)
    for ln in RecipeLine.objects.filter(ingredient__is_semi=True).select_related("recipe", "ingredient"):
        out[ln.ingredient_id].append((ln.recipe.product_id, float(ln.base_qty) / float(ln.recipe.yield_qty or 1)))
    return out


def _history(semis: dict, rnd: random.Random, days: int = 21) -> int:
    """Oxirgi 21 kun: har kuni sotuvga yetadigan partiyalar (yozuv; qoldiq o'zgarmaydi) va bir necha hisobdan chiqarish."""
    from modules.pos.models import OrderItem

    from .models import BatchStatus, MovementKind, ProductionBatch, StockMovement
    per = _per_portion()
    cooks = _cooks()
    today = timezone.localdate()
    tz = timezone.get_current_timezone()
    sold = defaultdict(float)
    for r in (OrderItem.objects.filter(order__status="paid", order__paid_at__date__gte=today - timedelta(days=days), order__paid_at__date__lt=today)
              .values("order__paid_at__date", "product_id").annotate(q=Sum("qty"))):
        sold[(r["order__paid_at__date"], r["product_id"])] += float(r["q"] or 0)
    n, moves = 0, []
    for k in range(days, 0, -1):
        d = today - timedelta(days=k)
        for semi in semis.values():
            prep = semi.prep
            need = sum(sold[(d, pid)] * q for pid, q in per.get(semi.pk, [])) * 1.05
            if need <= 0:
                continue
            out = float(prep.output_qty)
            left, i = need, 0
            while left > 0.05 and i < 6:
                plan_q = Decimal(str(min(out, max(out / 2, math.ceil(left * 2) / 2))))
                y, note = _yield(rnd, prep.yield_norm)
                produced = (plan_q * Decimal(str(y))).quantize(Decimal("0.001"))
                st = datetime.combine(d, datetime.min.time(), tz) + timedelta(hours=7, minutes=30 + i * (prep.prep_minutes + 20) + rnd.randint(0, 15))
                done = st + timedelta(minutes=round(prep.prep_minutes * rnd.uniform(0.9, 1.3)))
                k_ = plan_q / prep.output_qty
                cost = sum((ln.base_qty * k_ * ln.ingredient.price).quantize(Decimal("0.01")) for ln in prep.lines.select_related("ingredient"))
                b = ProductionBatch.objects.create(semi=semi, date=d, status=BatchStatus.DONE, planned_qty=plan_q, produced_qty=produced, cost=cost,
                                                   cook=rnd.choice(cooks) if cooks else None, started_at=st, done_at=done,
                                                   expires_at=done + timedelta(hours=prep.shelf_hours), note=note)
                ProductionBatch.objects.filter(pk=b.pk).update(created_at=st - timedelta(minutes=30))
                ref = f"Partiya #{b.number}"
                for ln in prep.lines.select_related("ingredient"):
                    moves.append(StockMovement(ingredient=ln.ingredient, kind=MovementKind.PRODUCE, qty=-(ln.base_qty * k_).quantize(Decimal("0.001")),
                                               unit_price=ln.ingredient.price, ref=ref, note=f"→ {semi}", at=done))
                moves.append(StockMovement(ingredient=semi, kind=MovementKind.PRODUCE, qty=produced, unit_price=semi.price, ref=ref, note=note, at=done))
                left -= float(plan_q)
                i += 1
                n += 1
    # hisobdan chiqarilgan (muddati o'tgan) yarim tayyor — «Chiqim nazorati» va «Yo'qotishlar»da ko'rinadi
    for k, name, qty, why in [(17, S, "1.8", "muddati o'tdi (12 soat)"), (11, Q, "0.9", "hidi o'zgardi — sovutgich o'chib qolgan"),
                              (6, X, "1.5", "muddati o'tdi"), (3, S, "1.2", "muddati o'tdi (12 soat)")]:
        if name in semis:
            at = datetime.combine(today - timedelta(days=k), datetime.min.time(), tz) + timedelta(hours=9, minutes=rnd.randint(0, 40))
            moves.append(StockMovement(ingredient=semis[name], kind=MovementKind.WASTE, qty=-Decimal(qty), unit_price=semis[name].price,
                                       note=f"Hisobdan chiqarildi: {why}", at=at))
    StockMovement.objects.bulk_create(moves, batch_size=2000)
    return n


def _today(semis: dict, rnd: random.Random) -> None:
    """Bugungi holat: ertalabki partiyalar tayyor, biri tayyorlanmoqda, biri rejada, xamirda kechagi (muddati o'tgan) qoldiq."""
    from .models import BatchStatus, ProductionBatch
    now = timezone.localtime()
    today = now.date()
    cooks = _cooks()
    tz = timezone.get_current_timezone()
    morning = datetime.combine(today, datetime.min.time(), tz) + timedelta(hours=7, minutes=20)
    for name, semi in semis.items():
        prep = semi.prep
        out = prep.output_qty
        stock = Decimal(0)
        if name == X:          # kechagi partiya: bugun ertalab muddati o'tgan — 2 kg qolgan, yangisi hali qilinmagan
            st = morning - timedelta(days=1, minutes=10)
            ProductionBatch.objects.create(semi=semi, date=today - timedelta(days=1), status=BatchStatus.DONE, planned_qty=out, produced_qty=out,
                                           cost=prep.batch_cost(), cook=rnd.choice(cooks) if cooks else None, started_at=st,
                                           done_at=st + timedelta(minutes=prep.prep_minutes), expires_at=st + timedelta(minutes=prep.prep_minutes, hours=prep.shelf_hours))
            stock += Decimal("2")
        elif now >= morning + timedelta(minutes=prep.prep_minutes) and name != M:
            y, note = _yield(rnd, prep.yield_norm)
            produced = (out * Decimal(str(y))).quantize(Decimal("0.001"))
            done = morning + timedelta(minutes=prep.prep_minutes + rnd.randint(0, 10))
            ProductionBatch.objects.create(semi=semi, date=today, status=BatchStatus.DONE, planned_qty=out, produced_qty=produced, cost=prep.batch_cost(),
                                           cook=rnd.choice(cooks) if cooks else None, started_at=morning, done_at=done,
                                           expires_at=done + timedelta(hours=prep.shelf_hours), note=note)
            stock += (produced * Decimal("0.55")).quantize(Decimal("0.001"))        # yarmidan ko'pi savdoga ketgan
        elif name == M:        # kabob go'shti kechqurun marinadlangan (48 soat saqlanadi)
            done = morning - timedelta(hours=12)
            ProductionBatch.objects.create(semi=semi, date=today - timedelta(days=1), status=BatchStatus.DONE, planned_qty=out, produced_qty=out,
                                           cost=prep.batch_cost(), cook=rnd.choice(cooks) if cooks else None, started_at=done - timedelta(minutes=prep.prep_minutes),
                                           done_at=done, expires_at=done + timedelta(hours=prep.shelf_hours))
            stock += (out * Decimal("0.35")).quantize(Decimal("0.001"))
        semi.stock = stock
        semi.save(update_fields=["stock", "updated_at"])
    if 7 <= now.hour < 21:
        if M in semis:         # hozir tayyorlanmoqda
            ProductionBatch.objects.create(semi=semis[M], date=today, status=BatchStatus.COOKING, planned_qty=semis[M].prep.output_qty,
                                           cook=rnd.choice(cooks) if cooks else None, started_at=now - timedelta(minutes=8))
        if S in semis:         # rejada, oshpaz hali boshlamagan
            ProductionBatch.objects.create(semi=semis[S], date=today, status=BatchStatus.PLANNED, planned_qty=semis[S].prep.output_qty)


def fill(tenant, seed: int = 67) -> int:
    from .models import Ingredient
    if Ingredient.objects.filter(is_semi=True).exists():
        return 0                                           # yarim tayyorlar allaqachon bor — tegmaymiz
    rnd = random.Random(seed)
    semis = _semis(tenant)
    if not semis:
        return 0
    linked = _link(semis, tenant)
    for s in semis.values():
        s.refresh_from_db()
    n = _history(semis, rnd)
    _today(semis, rnd)
    return len(semis) + linked + n


# ------------------------------------------------------------------ jonli demo
def live(t, start, now, rnd) -> int:
    """Hozirgi vaqt uchun (o'tgan kunlar to'ldirilmaydi): partiyani yopish → boshlash → yangisini rejalash → muddati o'tganini chiqarish."""
    from . import production as prod
    from .models import BatchStatus, Ingredient, ProductionBatch
    if "inventory" not in (t.enabled_modules or []) or not Ingredient.objects.filter(is_semi=True, deleted_at__isnull=True).exists():
        return 0
    now = timezone.localtime(now)
    if not 7 <= now.hour < 21:
        return 0
    cooks = _cooks()
    n = 0
    for b in ProductionBatch.objects.filter(status=BatchStatus.COOKING).select_related("semi", "semi__prep", "cook"):
        prep = getattr(b.semi, "prep", None)
        mins = prep.prep_minutes if prep else 30
        if b.started_at and b.started_at + timedelta(minutes=mins * (1 + (b.pk % 5) / 10)) <= now:
            y, note = _yield(rnd, prep.yield_norm if prep else 95)
            prod.finish_batch(b, (b.planned_qty * Decimal(str(y))).quantize(Decimal("0.001")), user=b.cook, note=note, tenant=t, at=now)
            n += 1
    for b in ProductionBatch.objects.filter(status=BatchStatus.PLANNED, date__lte=now.date()).select_related("semi"):
        if b.created_at + timedelta(minutes=10) <= now and rnd.random() < 0.7:
            prod.start_batch(b, rnd.choice(cooks) if cooks else None, at=now)
            n += 1
    p = prod.plan(now.date(), t)
    for r in p["rows"]:
        if r["status"] == "ok" or not r["has_card"] or r["in_work"] > 0:
            continue
        semi = Ingredient.objects.get(pk=r["semi_id"])
        if r["to_make"] > 0 and now.hour < 20:
            qty = prod.round_up(max(r["to_make"], (r["batch_size"] or 0) / 2), semi.unit)
            prod.create_batch(semi, qty, d=now.date())
            n += 1
        if r["expired"] > 0 and 8 <= now.hour < 10:
            # ertalabki tekshiruv: tungacha muddati o'tgani hisobdan chiqariladi (kun davomida o'tgani — ertasi ertalab)
            fr = prod.freshness(semi, timezone.make_aware(datetime.combine(now.date(), datetime.min.time())) + timedelta(hours=6))
            if fr["expired"] > 0:
                prod.write_off(semi, min(fr["expired"], r["expired"]), reason="muddati o'tdi", user=rnd.choice(cooks) if cooks else None, tenant=t)
                n += 1
    return n
