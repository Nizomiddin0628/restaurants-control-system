"""v67: ishlab chiqarish — yarim tayyor mahsulotlar (zagotovka), kunlik reja, partiyalar va chiqim nazorati.

Oqim:
  1. Rahbar yarim tayyorni yaratadi (Ingredient.is_semi) va uning tex-kartasini yozadi (PrepRecipe): bir partiyaga qancha
     xomashyo ketadi va qancha chiqadi. Narxi (so'm/kg) shundan hisoblanadi → taom tex-kartalarida ishlatiladi.
  2. Har kuni reja: yarim tayyor ishlatiladigan taomlarning shu hafta kunidagi o'rtacha savdosi (oxirgi 4 hafta) × bayram
     koeffitsienti → kerakli miqdor; yangi (muddati o'tmagan) qoldiq va tayyorlanayotgani ayiriladi → «tayyorlash kerak».
  3. Partiya: rejada → oshpaz «Boshladim» → «Tayyor, X kg chiqdi». Shunda xomashyo kamayadi, yarim tayyor ko'payadi,
     chiqim % (haqiqiy / kutilgan) yoziladi. Norma (masalan 95%) dan kam chiqsa — «Chiqim nazorati»da ko'rinadi.
  4. Yaroqlilik: qoldiq eng yangi partiyalardan deb hisoblanadi (FIFO) — eski partiya muddati o'tgan bo'lsa, o'sha qismi
     «muddati o'tgan» bo'ladi va hisobdan chiqariladi (chiqindi).
Savdoda yarim tayyor oddiy xomashyo kabi kamayadi (taom tex-kartasi orqali).
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from core.events import emit

from .models import (
    BatchStatus,
    Ingredient,
    MovementKind,
    PrepLine,
    PrepRecipe,
    ProductionBatch,
    RecipeLine,
    StockMovement,
)

D0 = Decimal("0")
HISTORY_DAYS = 28


def _setting(tenant, key, default):
    try:
        return (tenant.settings.get("modules", {}).get("inventory", {}) or {}).get(key, default)
    except Exception:
        return default


def _q(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.001"))


def round_up(qty: float, unit: str) -> float:
    """Reja miqdori: dona — butun, kg/l — 0,5 ga yuqoriga."""
    if qty <= 0:
        return 0.0
    if unit == "dona":
        return float(math.ceil(qty - 1e-9))
    return math.ceil(qty * 2 - 1e-9) / 2


# ------------------------------------------------------------------ tannarx
def recompute_prep(prep: PrepRecipe, tenant=None, _seen: set | None = None) -> Decimal:
    """Yarim tayyor narxi = tex-karta bo'yicha partiya tannarxi / chiqim. Narx o'zgarsa — taomlar tannarxi ham."""
    from .services import recompute_for_ingredient
    prep.cost = prep.compute_cost()
    prep.save(update_fields=["cost", "updated_at"])
    semi = prep.semi
    if semi.price != prep.cost:
        semi.price = prep.cost
        semi.save(update_fields=["price", "updated_at"])
        recompute_for_ingredient(semi, tenant, _seen=_seen)
    return prep.cost


def recompute_preps_for(ingredient: Ingredient, tenant=None, _seen: set | None = None) -> int:
    seen = _seen if _seen is not None else set()
    n = 0
    for prep in PrepRecipe.objects.filter(lines__ingredient=ingredient).distinct().select_related("semi"):
        if prep.pk in seen:
            continue
        seen.add(prep.pk)
        recompute_prep(prep, tenant, _seen=seen)
        n += 1
    return n


# ------------------------------------------------------------------ yaroqlilik (FIFO)
def freshness(semi: Ingredient, now: datetime | None = None) -> dict:
    """Qoldiq eng yangi partiyalardan iborat deb hisoblanadi. Qaytaradi: yangi, muddati o'tgan va eng yaqin muddat."""
    now = now or timezone.now()
    stock = max(D0, semi.stock)
    left, fresh, expired, soon = stock, D0, D0, None
    for b in ProductionBatch.objects.filter(semi=semi, status=BatchStatus.DONE, produced_qty__gt=0).order_by("-done_at", "-id")[:60]:
        if left <= 0:
            break
        part = min(left, b.produced_qty)
        left -= part
        if b.expires_at and b.expires_at <= now:
            expired += part
        else:
            fresh += part
            if b.expires_at and (soon is None or b.expires_at < soon):
                soon = b.expires_at
    fresh += left          # partiyasiz qoldiq (boshlang'ich yoki qo'lda kiritilgan) — yangi deb olinadi
    return {"stock": float(stock), "fresh": float(fresh), "expired": float(expired), "expires_at": soon.isoformat() if soon else None}


# ------------------------------------------------------------------ kunlik ehtiyoj va reja
def _usage_map() -> dict[int, list[tuple[int, Decimal]]]:
    """semi_id → [(product_id, bir porsiyaga bazaviy birlikda)]"""
    out: dict[int, list] = defaultdict(list)
    for ln in RecipeLine.objects.filter(ingredient__is_semi=True).select_related("recipe", "ingredient"):
        per = ln.base_qty * (1 + ln.waste_percent / 100) / (ln.recipe.yield_qty or 1)
        out[ln.ingredient_id].append((ln.recipe.product_id, per))
    return out


def _holiday_factor(d: date) -> float:
    try:
        from modules.forecast.models import Holiday
        from modules.forecast.services import _holiday_factor as hf
        return hf(d, list(Holiday.objects.filter(is_active=True, date__lte=d, date__gte=d - timedelta(days=40))))[0]
    except Exception:
        return 1.0


def product_rates(d: date, product_ids: list[int], branch_id=None) -> dict[int, float]:
    """Shu hafta kunidagi o'rtacha sotuv (oxirgi 4 hafta); hafta kuni bo'yicha ma'lumot bo'lmasa — kunlik o'rtacha."""
    from modules.pos.models import OrderItem
    if not product_ids:
        return {}
    since = d - timedelta(days=HISTORY_DAYS)
    qs = OrderItem.objects.filter(order__status="paid", order__paid_at__date__gte=since, order__paid_at__date__lt=d, product_id__in=product_ids)
    if branch_id:
        qs = qs.filter(order__branch_id=branch_id)
    total = {r["product_id"]: float(r["q"] or 0) for r in qs.values("product_id").annotate(q=Sum("qty"))}
    wd = d.isoweekday() % 7 + 1          # Django week_day: 1 — yakshanba
    same = {r["product_id"]: float(r["q"] or 0) for r in qs.filter(order__paid_at__week_day=wd).values("product_id").annotate(q=Sum("qty"))}
    out = {}
    for pid in product_ids:
        s = same.get(pid, 0.0) / (HISTORY_DAYS // 7)
        out[pid] = s if s > 0 else total.get(pid, 0.0) / HISTORY_DAYS
    return out


def _used_today(d: date) -> dict[int, float]:
    """Bugun savdoda (taom tex-kartasi orqali) ishlatilgan yarim tayyor miqdori."""
    rows = StockMovement.objects.filter(kind=MovementKind.SALE, ingredient__is_semi=True, at__date=d).values("ingredient_id").annotate(q=Sum("qty"))
    return {r["ingredient_id"]: -float(r["q"] or 0) for r in rows}


def plan(d: date | None = None, tenant=None, branch_id=None) -> dict:
    """Kunlik zagotovka rejasi: har yarim tayyor uchun kerak / ishlatildi / bor / tayyorlanmoqda / tayyorlash kerak.

    Bugun uchun: kerak × (1 + zaxira %) − bugun allaqachon ishlatilgani − yangi qoldiq − tayyorlanayotgani.
    Ertangi kun uchun: ertaga ham yaroqli bo'ladigan qoldiqdan bugunning qolgan ehtiyoji ayiriladi.
    """
    from modules.catalog.models import Product
    today = timezone.localdate()
    d = d or today
    safety = float(_setting(tenant, "prep_safety_percent", 10) or 0) / 100
    usage = _usage_map()
    pids = sorted({pid for rows in usage.values() for pid, _ in rows})
    rates = product_rates(d, pids, branch_id)
    factor = _holiday_factor(d)
    names = {p.pk: p.name.get("uz") or str(p) for p in Product.objects.filter(pk__in=pids)}
    work = defaultdict(float)
    for r in ProductionBatch.objects.filter(date=d, status__in=[BatchStatus.PLANNED, BatchStatus.COOKING]).values("semi_id").annotate(q=Sum("planned_qty")):
        work[r["semi_id"]] = float(r["q"] or 0)
    done_day = defaultdict(float)
    for r in ProductionBatch.objects.filter(date=d, status=BatchStatus.DONE).values("semi_id").annotate(q=Sum("produced_qty")):
        done_day[r["semi_id"]] = float(r["q"] or 0)
    is_today, future = d == today, d > today
    used = _used_today(today) if d >= today else {}
    if future:
        today_rates, today_factor = product_rates(today, pids, branch_id), _holiday_factor(today)
        work_today = defaultdict(float)          # bugun tayyorlanayotgani ertaga ham bo'ladi
        for r in ProductionBatch.objects.filter(date=today, status__in=[BatchStatus.PLANNED, BatchStatus.COOKING]).values("semi_id").annotate(q=Sum("planned_qty")):
            work_today[r["semi_id"]] = float(r["q"] or 0)
        at = timezone.make_aware(datetime.combine(d, datetime.min.time())) + timedelta(hours=10)
    rows = []
    for semi in Ingredient.objects.filter(is_semi=True, deleted_at__isnull=True, is_active=True).select_related("prep").order_by("name__uz"):
        prep = getattr(semi, "prep", None)
        need = sum(rates.get(pid, 0.0) * float(per) for pid, per in usage.get(semi.pk, [])) * factor
        fr = freshness(semi)
        used_now = used.get(semi.pk, 0.0) if is_today else 0.0
        if future:
            need_today = sum(today_rates.get(pid, 0.0) * float(per) for pid, per in usage.get(semi.pk, [])) * today_factor
            left_today = max(0.0, need_today - used.get(semi.pk, 0.0))
            have = max(0.0, freshness(semi, at)["fresh"] + work_today[semi.pk] * 0.95 - left_today)
        else:
            have = fr["fresh"]
        target = need * (1 + safety)
        covered = used_now + have + work[semi.pk]
        # ehtiyoj qoplangan bo'lsa — zaxira uchun mayda qoldiq so'ralmaydi; kam bo'lsa — zaxirasi bilan
        to_make = round_up(target - covered, semi.unit) if d >= today and covered < need - 1e-6 else 0.0
        out_qty = float(prep.output_qty) if prep else 0.0
        dishes = sorted({names.get(pid, "") for pid, _ in usage.get(semi.pk, [])} - {""})
        rows.append({
            "semi_id": semi.pk, "name": semi.name, "unit": semi.unit, "station": prep.station if prep else "",
            "need": round(need, 2), "target": round(target, 2), "used": round(used_now, 2), "have": round(have, 2),
            "fresh": round(fr["fresh"], 2), "expired": round(fr["expired"], 2), "expires_at": fr["expires_at"],
            "in_work": round(work[semi.pk], 2), "done": round(done_day[semi.pk], 2),
            "to_make": to_make, "batches": round(to_make / out_qty, 1) if out_qty else None, "batch_size": out_qty,
            "status": "expired" if fr["expired"] > 0 and not future else ("make" if to_make > 0 else "ok"),
            "has_card": bool(prep and prep.lines.exists()), "dishes": dishes[:6], "dishes_n": len(dishes),
            "cost": float(semi.price), "prep_minutes": prep.prep_minutes if prep else 0,
        })
    order = {"expired": 0, "make": 1, "ok": 2}
    rows.sort(key=lambda r: (order[r["status"]], -r["to_make"]))
    return {"date": d.isoformat(), "today": is_today, "factor": round(factor, 2), "safety_percent": round(safety * 100), "rows": rows}


def prep_status(tenant=None) -> dict | None:
    """Smena topshirishdagi «Zagotovka keyingi smenaga yetarli» bandi uchun haqiqiy holat."""
    if not Ingredient.objects.filter(is_semi=True, deleted_at__isnull=True, is_active=True).exists():
        return None
    p = plan(timezone.localdate(), tenant)
    short = [r for r in p["rows"] if r["status"] != "ok"]
    return {"ok": not short, "total": len(p["rows"]),
            "short": [{"name": r["name"].get("uz", ""), "to_make": r["to_make"], "unit": r["unit"], "expired": r["expired"]} for r in short[:8]]}


# ------------------------------------------------------------------ partiyalar
def line_need(ln: PrepLine, k: Decimal) -> Decimal:
    """Partiyaga ketadigan xomashyo (bazaviy birlikda). Dona — butun (tuxum yarimta bo'lmaydi)."""
    q = ln.base_qty * k
    return Decimal(math.ceil(q - Decimal("0.001"))) if ln.ingredient.unit == "dona" else _q(q)


def create_batch(semi: Ingredient, qty, *, d: date | None = None, branch=None, actor=None, note: str = "") -> ProductionBatch:
    return ProductionBatch.objects.create(semi=semi, planned_qty=_q(qty), date=d or timezone.localdate(), branch=branch,
                                          created_by=actor if getattr(actor, "pk", None) else None, note=(note or "")[:200])


def start_batch(b: ProductionBatch, user=None, at: datetime | None = None) -> ProductionBatch:
    b.status, b.started_at = BatchStatus.COOKING, at or timezone.now()
    if getattr(user, "pk", None):
        b.cook = user
    b.save()
    return b


@transaction.atomic
def finish_batch(b: ProductionBatch, produced, *, user=None, note: str = "", tenant=None, at: datetime | None = None) -> ProductionBatch:
    """Xomashyo tex-karta bo'yicha (rejadagi miqdorga) kamayadi, yarim tayyor haqiqatda chiqqancha ko'payadi."""
    at = at or timezone.now()
    semi = Ingredient.objects.select_for_update().get(pk=b.semi_id)
    prep = PrepRecipe.objects.filter(semi=semi).prefetch_related("lines__ingredient").first()
    produced = _q(produced)
    ref = f"Partiya #{b.number}"
    cost = D0
    low = []
    if prep and prep.output_qty:
        k = b.planned_qty / prep.output_qty
        for ln in prep.lines.all():
            ing = Ingredient.objects.select_for_update().get(pk=ln.ingredient_id)
            qty = line_need(ln, k)
            if qty <= 0:
                continue
            ing.stock -= qty
            ing.save(update_fields=["stock", "updated_at"])
            StockMovement.objects.create(ingredient=ing, branch=b.branch, kind=MovementKind.PRODUCE, qty=-qty, unit_price=ing.price,
                                         ref=ref, note=f"→ {semi}", actor=user if getattr(user, "pk", None) else None, at=at)
            cost += (qty * ing.price).quantize(Decimal("0.01"))
            if ing.is_low:
                low.append(ing)
    if produced > 0:
        semi.stock += produced
        semi.save(update_fields=["stock", "updated_at"])
        StockMovement.objects.create(ingredient=semi, branch=b.branch, kind=MovementKind.PRODUCE, qty=produced,
                                     unit_price=(cost / produced).quantize(Decimal("0.01")) if cost else semi.price, ref=ref,
                                     note=(note or "")[:200], actor=user if getattr(user, "pk", None) else None, at=at)
    b.status, b.produced_qty, b.cost, b.done_at = BatchStatus.DONE, produced, cost, at
    b.started_at = b.started_at or at
    if getattr(user, "pk", None) and not b.cook_id:
        b.cook = user
    b.expires_at = at + timedelta(hours=prep.shelf_hours if prep else 24)
    if note:
        b.note = note[:200]
    b.save()
    for ing in {i.pk: i for i in low}.values():
        emit("inventory.low_stock", {"ingredient_id": ing.pk, "product_name": str(ing), "qty": f"{ing.stock} {ing.unit}",
                                     "min": str(ing.min_stock)}, tenant=tenant)
    y = b.yield_percent
    if prep and y is not None and y < float(prep.yield_norm):
        emit("inventory.low_yield", {"batch_id": b.pk, "number": b.number, "semi": str(semi), "yield": y, "norm": float(prep.yield_norm),
                                     "cook": b.cook.full_name if b.cook_id else "", "note": b.note, "branch_id": b.branch_id}, tenant=tenant)
    return b


def cancel_batch(b: ProductionBatch, reason: str = "") -> ProductionBatch:
    b.status = BatchStatus.CANCELLED
    if reason:
        b.note = reason[:200]
    b.save()
    return b


@transaction.atomic
def write_off(semi: Ingredient, qty, *, reason: str = "", user=None, tenant=None) -> StockMovement | None:
    from .services import adjust_stock
    qty = min(_q(qty), max(D0, semi.stock))
    if qty <= 0:
        return None
    why = (reason or "").strip() or "muddati o'tdi"
    return adjust_stock(semi, semi.stock - qty, kind=MovementKind.WASTE, note=f"Hisobdan chiqarildi: {why}"[:200],
                        actor=user if getattr(user, "pk", None) else None, tenant=tenant)


# ------------------------------------------------------------------ chiqim nazorati (hisobot)
def report(days: int = 30, end: date | None = None) -> dict:
    end = end or timezone.localdate()
    start = end - timedelta(days=days - 1)
    qs = ProductionBatch.objects.filter(status=BatchStatus.DONE, date__gte=start, date__lte=end).select_related("semi", "semi__prep", "cook")
    rows = list(qs)
    by_semi, by_cook = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: defaultdict(float))
    low, total_cost, total_loss, ysum, yn = [], 0.0, 0.0, 0.0, 0
    for b in rows:
        prep = getattr(b.semi, "prep", None)
        unit_cost = float(prep.cost) if prep else float(b.semi.price)
        y = b.yield_percent
        short = max(0.0, float(b.planned_qty) - float(b.produced_qty or 0))
        loss = short * unit_cost
        total_cost += float(b.cost)
        total_loss += loss
        if y is not None:
            ysum += y
            yn += 1
        s = by_semi[b.semi_id]
        s["batches"] += 1
        s["planned"] += float(b.planned_qty)
        s["produced"] += float(b.produced_qty or 0)
        s["cost"] += float(b.cost)
        s["loss"] += loss
        ck = by_cook[b.cook.full_name if b.cook_id else "—"]
        ck["batches"] += 1
        ck["planned"] += float(b.planned_qty)
        ck["produced"] += float(b.produced_qty or 0)
        ck["loss"] += loss
        norm = float(prep.yield_norm) if prep else 95.0
        if y is not None and y < norm:
            low.append({"id": b.pk, "number": b.number, "date": b.date.isoformat(), "semi": b.semi.name, "unit": b.semi.unit,
                        "planned": float(b.planned_qty), "produced": float(b.produced_qty or 0), "yield": y, "norm": norm,
                        "loss": round(loss), "cook": b.cook.full_name if b.cook_id else "", "note": b.note})
    semis = {i.pk: i for i in Ingredient.objects.filter(pk__in=list(by_semi))}
    sem_rows = [{"semi_id": k, "name": semis[k].name if k in semis else {}, "unit": semis[k].unit if k in semis else "",
                 "batches": int(v["batches"]), "planned": round(v["planned"], 2), "produced": round(v["produced"], 2),
                 "yield": round(v["produced"] / v["planned"] * 100, 1) if v["planned"] else None, "cost": round(v["cost"]), "loss": round(v["loss"])}
                for k, v in by_semi.items()]
    sem_rows.sort(key=lambda r: -r["cost"])
    cook_rows = [{"cook": k, "batches": int(v["batches"]), "yield": round(v["produced"] / v["planned"] * 100, 1) if v["planned"] else None,
                  "loss": round(v["loss"])} for k, v in by_cook.items()]
    cook_rows.sort(key=lambda r: (r["yield"] or 0))
    wo = StockMovement.objects.filter(kind=MovementKind.WASTE, ingredient__is_semi=True, at__date__gte=start, at__date__lte=end).select_related("ingredient")
    writeoffs = [{"at": m.at.isoformat(), "name": m.ingredient.name, "unit": m.ingredient.unit, "qty": float(-m.qty),
                  "value": round(float(-m.qty * m.unit_price)), "note": m.note} for m in wo[:40]]
    wo_value = sum(w["value"] for w in writeoffs)
    low.sort(key=lambda r: r["yield"])
    return {"start": start.isoformat(), "end": end.isoformat(), "days": days, "batches": len(rows), "cost": round(total_cost),
            "avg_yield": round(ysum / yn, 1) if yn else None, "loss": round(total_loss), "low": low[:30], "low_n": len(low),
            "by_semi": sem_rows, "by_cook": cook_rows, "writeoffs": writeoffs, "writeoff_value": wo_value}


def kpis(d: date | None = None) -> dict:
    d = d or timezone.localdate()
    qs = ProductionBatch.objects.filter(date=d)
    done = qs.filter(status=BatchStatus.DONE)
    ys = [b.yield_percent for b in done if b.yield_percent is not None]
    return {"planned": qs.filter(status=BatchStatus.PLANNED).count(), "cooking": qs.filter(status=BatchStatus.COOKING).count(),
            "done": done.count(), "avg_yield": round(sum(ys) / len(ys), 1) if ys else None,
            "semis": Ingredient.objects.filter(is_semi=True, deleted_at__isnull=True, is_active=True).count()}


def used_in(semi: Ingredient) -> list[dict]:
    rows = RecipeLine.objects.filter(ingredient=semi).select_related("recipe__product")
    return [{"product_id": ln.recipe.product_id, "name": ln.recipe.product.name, "qty": float(ln.qty), "unit": semi.sub_unit} for ln in rows]


def save_card(semi: Ingredient, *, output_qty, lines: list[dict], shelf_hours: int = 24, prep_minutes: int = 30, yield_norm=95,
              station: str = "", note: str = "", tenant=None) -> PrepRecipe:
    prep, _ = PrepRecipe.objects.get_or_create(semi=semi)
    prep.output_qty = _q(output_qty) if float(output_qty or 0) > 0 else Decimal("1")
    prep.shelf_hours, prep.prep_minutes = max(1, int(shelf_hours or 24)), max(1, int(prep_minutes or 30))
    prep.yield_norm = Decimal(str(min(100, max(50, float(yield_norm or 95)))))
    prep.station, prep.note = (station or "")[:60], note or ""
    prep.save()
    prep.lines.all().delete()
    for i, ln in enumerate(lines):
        ing_id = int(ln["ingredient_id"])
        if ing_id == semi.pk:
            continue                              # o'zidan o'zi tayyorlanmaydi
        q = Decimal(str(ln.get("qty") or 0))
        if q > 0:
            PrepLine.objects.create(prep=prep, ingredient_id=ing_id, qty=q, sort_order=i)
    recompute_prep(prep, tenant)
    return prep


def batch_out(b: ProductionBatch) -> dict:
    prep = getattr(b.semi, "prep", None)
    return {"id": b.pk, "number": b.number, "semi_id": b.semi_id, "name": b.semi.name, "unit": b.semi.unit, "date": b.date.isoformat(),
            "status": b.status, "planned_qty": float(b.planned_qty), "produced_qty": float(b.produced_qty) if b.produced_qty is not None else None,
            "yield": b.yield_percent, "norm": float(prep.yield_norm) if prep else 95.0, "cost": round(float(b.cost)),
            "cook": b.cook.full_name if b.cook_id else "", "branch": b.branch.name if b.branch_id else "",
            "started_at": b.started_at.isoformat() if b.started_at else None, "done_at": b.done_at.isoformat() if b.done_at else None,
            "expires_at": b.expires_at.isoformat() if b.expires_at else None, "note": b.note, "station": prep.station if prep else "",
            "prep_minutes": prep.prep_minutes if prep else 0,
            "inputs": [{"name": ln.ingredient.name, "unit": ln.ingredient.unit, "qty": float(line_need(ln, b.planned_qty / prep.output_qty))}
                       for ln in prep.lines.select_related("ingredient")] if prep and prep.output_qty else []}


def batches_for(d: date) -> list[dict]:
    cond = Q(date=d) | Q(status=BatchStatus.COOKING) if d == timezone.localdate() else Q(date=d)     # kechadan qolgan «tayyorlanmoqda» ham bugun ko'rinadi
    qs = ProductionBatch.objects.filter(cond).exclude(status=BatchStatus.CANCELLED) \
        .select_related("semi", "semi__prep", "cook", "branch").order_by("status", "id")
    return [batch_out(b) for b in qs]
