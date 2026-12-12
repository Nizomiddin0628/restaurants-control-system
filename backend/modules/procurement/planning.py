"""
Qoldiq hisobi va ertangi xarid ro'yxati (v70).

Kun tartibi:
  1. Xodim ortib qolgan mahsulotlarni sanab yozadi (qoldiq hisobi) — ombordagi qoldiq shu raqamlarga tenglanadi.
  2. Ertangi ro'yxat: har taom uchun odatdagi miqdor (masalan, osh — 120 porsiya). Miqdor taom me'yoridan olinadi,
     me'yor yozilmagan bo'lsa — oxirgi 4 haftadagi shu hafta kuni sotuvidan.
  3. Tex-karta bo'yicha har mahsulotdan qancha kerakligi hisoblanadi (yarim tayyorlar — o'z xomashyosiga yoyiladi),
     undan qoldiq ayiriladi va «olish kerak» chiqadi. Shu ro'yxat bir tugma bilan bozorlikka aylanadi.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import DishNorm, LeftoverCount, LeftoverLine


def _setting(tenant, key, default):
    try:
        return (tenant.settings.get("modules", {}).get("procurement", {}) or {}).get(key, default)
    except Exception:
        return default


def round_buy(qty: float, unit: str) -> float:
    """Bozorda olinadigan miqdor: dona — butun songa, kg / l — 1 dan kam bo'lsa 0,1 ga, ko'p bo'lsa 0,5 ga yuqoriga."""
    if qty <= 1e-9:
        return 0.0
    if unit == "dona":
        return float(math.ceil(qty - 1e-9))
    if qty < 1:
        return math.ceil(qty * 10 - 1e-9) / 10
    return math.ceil(qty * 2 - 1e-9) / 2


def _name(n) -> str:
    if isinstance(n, dict):
        return n.get("uz") or n.get("ru") or n.get("en") or ""
    return str(n or "")


# ------------------------------------------------------------------ qoldiq hisobi
def last_counts() -> dict[int, dict]:
    """ingredient_id → oxirgi sanalgan qoldiq: {qty, date, number}."""
    out: dict[int, dict] = {}
    for ln in LeftoverLine.objects.select_related("count").order_by("-count__date", "-count__number", "-id")[:3000]:
        if ln.ingredient_id not in out:
            out[ln.ingredient_id] = {"qty": float(ln.qty), "date": ln.count.date.isoformat(), "number": ln.count.number}
    return out


def sheet() -> list[dict]:
    """Qoldiq yozish varag'i: barcha faol mahsulotlar (yarim tayyorlar ham), toifa bo'yicha."""
    from modules.inventory.models import Ingredient
    last = last_counts()
    rows = []
    for i in Ingredient.objects.filter(deleted_at__isnull=True, is_active=True).order_by("category", "name__uz"):
        lc = last.get(i.pk)
        rows.append({"id": i.pk, "name": str(i), "unit": i.unit, "category": i.category or ("Yarim tayyor" if i.is_semi else "Boshqa"),
                     "is_semi": i.is_semi, "stock": float(i.stock), "last": lc})
    return rows


@transaction.atomic
def save_count(lines: list[dict], *, day: date | None = None, branch=None, note: str = "", actor=None, tenant=None) -> LeftoverCount:
    """[{ingredient_id, qty}] → qoldiq hisobi. Bo'sh qoldirilgan mahsulot o'zgarmaydi; 0 yozilgani — «tugagan»."""
    from modules.inventory import services as inv
    from modules.inventory.models import Ingredient
    clean: dict[int, Decimal] = {}
    for ln in lines:
        q = ln.get("qty")
        if ln.get("ingredient_id") is None or q is None or q == "":
            continue
        q = Decimal(str(q))
        if q < 0:
            raise ValueError("Qoldiq manfiy bo'lmaydi.")
        clean[int(ln["ingredient_id"])] = q
    if not clean:
        raise ValueError("Kamida bitta mahsulot qoldig'ini yozing.")
    ings = {i.pk: i for i in Ingredient.objects.select_for_update().filter(pk__in=clean.keys(), deleted_at__isnull=True)}
    if len(ings) != len(clean):
        raise ValueError("Ro'yxatda yo'q mahsulot bor — sahifani yangilang.")
    c = LeftoverCount.objects.create(date=day or timezone.localdate(), branch=branch, note=note[:200], created_by=actor)
    for iid, q in clean.items():
        ing = ings[iid]
        LeftoverLine.objects.create(count=c, ingredient=ing, qty=q, system_qty=ing.stock)
        if q != ing.stock:
            inv.adjust_stock(ing, q, note=f"Qoldiq hisobi #{c.number}", branch=branch, actor=actor, tenant=tenant)
    return c


def count_out(c: LeftoverCount, full: bool = False) -> dict:
    lines = list(c.lines.select_related("ingredient"))
    out = {"id": c.pk, "number": c.number, "date": c.date.isoformat(), "branch": c.branch.name if c.branch_id else None,
           "note": c.note, "by": (c.created_by.full_name or c.created_by.phone) if c.created_by_id else None,
           "items": len(lines), "changed": sum(1 for ln in lines if ln.qty != ln.system_qty)}
    if full:
        out["lines"] = [{"ingredient_id": ln.ingredient_id, "name": str(ln.ingredient), "unit": ln.ingredient.unit,
                         "qty": float(ln.qty), "system_qty": float(ln.system_qty), "diff": float(ln.qty - ln.system_qty)} for ln in lines]
    return out


# ------------------------------------------------------------------ taomlar va ularning odatdagi miqdori
def _recipes():
    from modules.inventory.models import Recipe
    return (Recipe.objects.filter(product__deleted_at__isnull=True, product__is_active=True)
            .select_related("product").prefetch_related("lines__ingredient"))


def dishes(d: date, branch_id=None) -> list[dict]:
    """Ertangi kun uchun taomlar: me'yor (yozilgan bo'lsa) va sotuvdan taklif."""
    from modules.inventory.production import _holiday_factor, product_rates
    recipes = list(_recipes())
    pids = [r.product_id for r in recipes]
    rates = product_rates(d, pids, branch_id)
    factor = _holiday_factor(d)
    norms = {n.product_id: n for n in DishNorm.objects.filter(product_id__in=pids)}
    rows = []
    for r in recipes:
        usual = round(rates.get(r.product_id, 0.0) * factor)
        n = norms.get(r.product_id)
        rows.append({"product_id": r.product_id, "name": _name(r.product.name), "usual": usual,
                     "norm": float(n.portions) if n else None, "portions": float(n.portions) if n else float(usual),
                     "ingredients": len(r.lines.all())})
    rows.sort(key=lambda x: (-x["portions"], x["name"]))
    return rows


@transaction.atomic
def save_norms(portions: dict[int, float], actor=None) -> int:
    from modules.catalog.models import Product
    n = 0
    for pid in Product.objects.filter(pk__in=portions.keys()).values_list("pk", flat=True):
        p = Decimal(str(max(0.0, float(portions[pid])))).quantize(Decimal("0.01"))
        DishNorm.objects.update_or_create(product_id=pid, defaults={"portions": p, "updated_by": actor})
        n += 1
    return n


# ------------------------------------------------------------------ ertangi xarid ro'yxati
def tomorrow(tenant=None, *, d: date | None = None, branch_id=None, portions: dict[int, float] | None = None) -> dict:
    """Taomlar miqdori → mahsulot ehtiyoji → qoldiq ayiriladi → olish kerak."""
    from modules.inventory.models import Ingredient, PrepRecipe

    d = d or (timezone.localdate() + timedelta(days=1))
    safety = max(0.0, float(_setting(tenant, "tomorrow_safety_percent", 5) or 0)) / 100
    dish_rows = dishes(d, branch_id)
    if portions:
        for row in dish_rows:
            if row["product_id"] in portions:
                row["portions"] = max(0.0, float(portions[row["product_id"]]))
    by_pid = {row["product_id"]: row for row in dish_rows}

    need: dict[int, float] = defaultdict(float)
    uses: dict[int, set] = defaultdict(set)
    for r in _recipes():
        row = by_pid.get(r.product_id)
        if not row or row["portions"] <= 0:
            continue
        k = row["portions"] / float(r.yield_qty or 1)
        for ln in r.lines.all():
            need[ln.ingredient_id] += float(ln.base_qty * (1 + ln.waste_percent / 100)) * k
            uses[ln.ingredient_id].add(row["name"])

    # yarim tayyor (zirvak, qiyma, xamir…) sotib olinmaydi: qoldig'i ayiriladi, qolgani xomashyosiga yoyiladi
    preps = {p.semi_id: p for p in PrepRecipe.objects.select_related("semi").prefetch_related("lines__ingredient")}
    semi_rows = []
    for _ in range(4):                       # ichma-ich yarim tayyor bo'lishi mumkin
        todo = [sid for sid, n in need.items() if sid in preps and n > 0]
        if not todo:
            break
        for sid in todo:
            prep = preps[sid]
            n = need.pop(sid)
            have = max(0.0, float(prep.semi.stock))
            make = max(0.0, n - have)
            semi_rows.append({"ingredient_id": sid, "name": str(prep.semi), "unit": prep.semi.unit, "need": round(n, 3),
                              "have": round(have, 3), "make": round(make, 3), "dishes": sorted(uses.get(sid, set()))})
            k = make / float(prep.output_qty or 1)
            for ln in prep.lines.all():
                need[ln.ingredient_id] += float(ln.base_qty) * k
                uses[ln.ingredient_id] |= uses.get(sid, set())

    last = last_counts()
    lines, total = [], 0
    for ing in Ingredient.objects.filter(pk__in=[i for i, n in need.items() if n > 0], deleted_at__isnull=True):
        n = need[ing.pk]
        have = max(0.0, float(ing.stock))
        buy = round_buy(n * (1 + safety) - have, ing.unit)
        cost = int(Decimal(str(buy)) * ing.price)
        total += cost
        lc = last.get(ing.pk)
        lines.append({"ingredient_id": ing.pk, "name": str(ing), "unit": ing.unit, "category": ing.category or "Boshqa",
                      "need": round(n, 3), "have": round(have, 3), "counted": lc, "buy": buy, "price": float(ing.price),
                      "cost": cost, "dishes": sorted(uses.get(ing.pk, set()))[:6]})
    lines.sort(key=lambda x: (x["buy"] <= 0, x["category"], x["name"]))
    lc = LeftoverCount.objects.select_related("created_by").first()
    return {
        "date": d.isoformat(), "safety_percent": round(safety * 100),
        "dishes": dish_rows, "planned_dishes": sum(1 for r in dish_rows if r["portions"] > 0),
        "lines": lines, "semis": semi_rows,
        "to_buy": sum(1 for ln in lines if ln["buy"] > 0), "total_cost": total,
        "last_count": count_out(lc) if lc else None,
        "counted_today": bool(lc and lc.date >= timezone.localdate()),
        "plan": [{"ingredient_id": ln["ingredient_id"], "name": ln["name"], "unit": ln["unit"], "qty": ln["buy"]} for ln in lines if ln["buy"] > 0],
    }
