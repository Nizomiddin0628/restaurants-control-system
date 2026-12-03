"""Yo'qotishlar nazorati (v63): «pul qayerga ketyapti» — bitta sahifada.

Manbalar (hammasi mavjud yozuvlardan, qo'lda hech narsa kiritilmaydi):
  • kassa nazorati (pos.OrderEvent) — qo'lda chegirma, oshxonadan keyin o'chirilgan taom, bekor qilingan chek, pul qaytarish;
  • kassa smenasi — topshirishda naqd kamomadi;
  • ombor — inventarizatsiya kamomadi va chiqindi (yaroqsiz) harakatlari;
  • bozorlik — bozorchi qaytarishi kerak bo'lgan pul bilan qaytargani farqi;
  • aktivlar — yo'qolgan/singan jihoz;
  • o'zgarishlar tarixi — kim taom narxini o'zgartirgani.

Yo'qotish summasi: chegirma va qaytarilgan pul — to'liq summa; bekor qilingan va o'chirilgan taom — tannarx
(oshxonada tayyorlangan mahsulot; savdo narxi alohida ko'rsatiladi); kamomadlar — o'z qiymati.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

KINDS = [
    # kod, nomi, belgi, qaysi sahifada tafsiloti
    ("discount", "Qo'lda chegirmalar", "🏷", "/losses?tab=feed&kind=discount"),
    ("refund", "Qaytarilgan cheklar", "↩️", "/losses?tab=feed&kind=refund"),
    ("void", "Oshxonadan keyin o'chirilgan taomlar", "🗑", "/losses?tab=feed&kind=void"),
    ("cancel", "Bekor qilingan buyurtmalar", "🚫", "/losses?tab=feed&kind=cancel"),
    ("cash", "Kassa kamomadi", "💵", "/losses?tab=feed&kind=cash"),
    ("stock", "Ombor kamomadi (inventarizatsiya)", "📦", "/inventory"),
    ("waste", "Chiqindi va yaroqsiz mahsulot", "♻️", "/inventory"),
    ("market", "Bozorlik kamomadi", "🛒", "/market"),
    ("assets", "Jihoz va inventar yo'qotishi", "🪑", "/assets?tab=report"),
]
KIND_LABEL = {k: lbl for k, lbl, _, _ in KINDS}
NOTE = {
    "discount": "to'liq summa", "refund": "to'liq summa", "void": "tannarx bo'yicha", "cancel": "tannarx bo'yicha",
    "cash": "topshirishda yetmagan naqd", "stock": "xarid narxida", "waste": "xarid narxida", "market": "qaytmagan pul", "assets": "balans qiymatida",
}


def _name(u) -> str:
    return (u.full_name or u.phone) if u else "—"


def _dec(v) -> int:
    return int(Decimal(v or 0).quantize(Decimal("1")))


def _events(start: date, end: date, branch_id=None):
    from modules.pos.models import OrderEvent
    qs = OrderEvent.objects.filter(at__date__gte=start, at__date__lte=end).select_related("order", "user", "branch")
    return qs.filter(branch_id=branch_id) if branch_id else qs


def _revenue(start: date, end: date, branch_id=None) -> int:
    from .reports import _orders
    return int(_orders(start, end, branch_id).aggregate(s=Sum("total"))["s"] or 0)


def _cash_shifts(start: date, end: date, branch_id=None):
    from modules.pos.models import CashShift
    qs = CashShift.objects.filter(closed_at__date__gte=start, closed_at__date__lte=end, cash_end__isnull=False).select_related("opened_by", "closed_by", "branch")
    return qs.filter(branch_id=branch_id) if branch_id else qs


def _movements(start: date, end: date, branch_id=None, kinds=("adjust", "waste")):
    from django.db.models import Q

    from modules.inventory.models import StockMovement
    qs = StockMovement.objects.filter(at__date__gte=start, at__date__lte=end, kind__in=kinds).select_related("ingredient", "actor")
    return qs.filter(Q(branch_id=branch_id) | Q(branch__isnull=True)) if branch_id else qs


def _move_value(m) -> int:
    price = m.unit_price or (m.ingredient.price if m.ingredient_id else 0) or 0
    return _dec(abs(Decimal(m.qty)) * Decimal(price))


def collect(start: date, end: date, branch_id=None, *, tenant=None) -> dict:
    """Hamma yo'qotish yozuvlari bir ro'yxatda: {kind, at, amount, loss, user, branch, title, text}."""
    rows: list[dict] = []
    on = set(getattr(tenant, "enabled_modules", None) or [])
    # 1) kassa nazorati
    for e in _events(start, end, branch_id):
        o = e.order
        if e.kind == "discount" and o.status != "paid":
            continue                      # bekor bo'lgan chekdagi chegirma — pul yo'qolmagan
        loss = e.cost if e.kind in ("void", "cancel") else e.amount
        title = {"discount": f"Chegirma −{e.amount:,}".replace(",", " ") + " so'm",
                 "refund": "Pul qaytarildi", "void": "Taom o'chirildi", "cancel": "Chek bekor qilindi"}[e.kind]
        rows.append({"kind": e.kind, "at": e.at, "amount": e.amount, "loss": loss, "user_id": str(e.user_id) if e.user_id else None,
                     "user": _name(e.user), "branch": e.branch.name if e.branch_id else "", "order": o.number, "order_id": o.pk,
                     "title": f"{title} · chek #{o.number}", "text": e.note or o.cancel_reason or ""})
    # 2) kassa smenasi kamomadi
    if "pos" in on or tenant is None:
        for s in _cash_shifts(start, end, branch_id):
            diff = s.totals()["cash_diff"]
            if diff is not None and diff < 0:
                u = s.closed_by or s.opened_by
                rows.append({"kind": "cash", "at": s.closed_at, "amount": -diff, "loss": -diff, "user_id": str(u.pk) if u else None, "user": _name(u),
                             "branch": s.branch.name if s.branch_id else "", "title": "Kassada naqd yetmadi",
                             "text": f"Smena {timezone.localtime(s.opened_at):%d.%m %H:%M} · kutilgan va sanalgan naqd farqi" + (f" · sabab: {s.diff_reason}" if s.diff_reason else "")})
    # 3) ombor: inventarizatsiya kamomadi va chiqindi
    if "inventory" in on or tenant is None:
        for m in _movements(start, end, branch_id):
            if m.kind == "adjust" and m.qty >= 0:
                continue
            v = _move_value(m)
            if v <= 0:
                continue
            nm = (m.ingredient.name or {}).get("uz", "") if m.ingredient_id else ""
            qty = abs(Decimal(m.qty)).normalize()
            unit = m.ingredient.unit if m.ingredient_id else ""
            rows.append({"kind": "stock" if m.kind == "adjust" else "waste", "at": m.at, "amount": v, "loss": v,
                         "user_id": str(m.actor_id) if m.actor_id else None, "user": _name(m.actor), "branch": "",
                         "title": f"{nm}: −{qty:f} {unit}".strip(), "text": m.note or m.ref or ("Inventarizatsiya" if m.kind == "adjust" else "Yaroqsiz")})
    # 4) bozorlik kamomadi
    if "procurement" in on or tenant is None:
        try:
            from modules.procurement.models import Trip, TripStatus
            from modules.procurement.services import trip_totals
            qs = Trip.objects.filter(status=TripStatus.CLOSED, closed_at__date__gte=start, closed_at__date__lte=end).select_related("buyer", "branch")
            if branch_id:
                qs = qs.filter(branch_id=branch_id)
            for t in qs.prefetch_related("items", "expenses"):
                d = trip_totals(t)["diff"] or 0
                if d < 0:
                    rows.append({"kind": "market", "at": t.closed_at, "amount": -d, "loss": -d, "user_id": str(t.buyer_id), "user": _name(t.buyer),
                                 "branch": t.branch.name if t.branch_id else "", "title": f"Bozorlik #{t.number}: pul to'liq qaytmadi",
                                 "text": f"Avans {t.advance:,} so'm".replace(",", " ")})
        except Exception:
            pass
    # 5) aktivlar
    if "assets" in on or tenant is None:
        try:
            from modules.assets.models import Loss, LossStatus
            qs = Loss.objects.filter(date__gte=start, date__lte=end).exclude(status=LossStatus.COMPENSATED).select_related("responsible", "branch")
            if branch_id:
                qs = qs.filter(branch_id=branch_id)
            for x in qs:
                at = timezone.make_aware(datetime.combine(x.date, time(12, 0)))
                rows.append({"kind": "assets", "at": at, "amount": x.amount, "loss": x.amount, "user_id": str(x.responsible_id) if x.responsible_id else None,
                             "user": _name(x.responsible), "branch": x.branch.name if x.branch_id else "", "title": f"{x.name} · {x.qty} dona",
                             "text": x.get_reason_display()})
        except Exception:
            pass
    rows.sort(key=lambda r: r["at"], reverse=True)
    return rows


def price_changes(start: date, end: date, limit: int = 60) -> list[dict]:
    """Kim taom narxini o'zgartirdi (o'zgarishlar tarixidan)."""
    from core.models import AuditLog
    out = []
    for a in AuditLog.objects.filter(model="Product", action="update", at__date__gte=start, at__date__lte=end, before__isnull=False).select_related("actor")[:500]:
        b, n = a.before or {}, a.after or {}
        if "price" not in b or "price" not in n or b.get("price") == n.get("price"):
            continue
        name = n.get("name") or b.get("name") or ""
        if isinstance(name, dict):
            name = name.get("uz") or next((v for v in name.values() if v), "")
        try:
            old, new = int(b["price"] or 0), int(n["price"] or 0)
        except (TypeError, ValueError):
            continue
        out.append({"kind": "price", "at": a.at, "amount": abs(new - old), "loss": 0, "user_id": str(a.actor_id) if a.actor_id else None,
                    "user": _name(a.actor), "branch": "", "title": f"{name}: narx {old:,} → {new:,}".replace(",", " "),
                    "text": "narx oshirildi" if new > old else "narx tushirildi", "up": new > old})
        if len(out) >= limit:
            break
    return out


def menu_risks(limit: int = 8) -> list[dict]:
    """Tannarx muammolari: tex-kartasi yo'q taom (tannarx noma'lum) va food cost 45% dan yuqori taomlar."""
    from modules.catalog.models import Product
    out = []
    for p in Product.objects.filter(deleted_at__isnull=True, is_active=True).order_by("sort_order", "id"):
        nm = (p.name or {}).get("uz") or str(p)
        if not p.cost:
            out.append({"product_id": p.pk, "name": nm, "kind": "no_cost", "text": "Tex-karta yo'q — tannarx noma'lum", "price": p.price, "cost": 0, "fc": None})
        elif p.price and 100 * p.cost / p.price >= 45:
            out.append({"product_id": p.pk, "name": nm, "kind": "high_fc", "text": f"Food cost {100 * p.cost / p.price:.0f}% — narx yoki tex-kartani ko'ring",
                        "price": p.price, "cost": p.cost, "fc": round(100 * p.cost / p.price, 1)})
    out.sort(key=lambda x: (x["kind"] != "high_fc", -(x["fc"] or 0)))
    return out[:limit]


def people(rows: list[dict], start: date, end: date, branch_id=None) -> list[dict]:
    """Xodimlar kesimi: kim qancha chegirma berdi, chek bekor qildi, taom o'chirdi; savdosiga nisbatan."""
    from modules.pos.models import Order, OrderStatus
    by: dict[str, dict] = {}
    for r in rows:
        if r["kind"] in ("stock", "waste", "assets"):
            continue                      # sanagan / hisobdan chiqargan odam — aybdor emas; ular «Turlar»da ko'rinadi
        uid = r["user_id"] or "—"
        p = by.setdefault(uid, {"user_id": r["user_id"], "name": r["user"], "discount": 0, "discount_n": 0, "refund": 0, "refund_n": 0,
                                "void": 0, "void_n": 0, "cancel_n": 0, "cash": 0, "stock": 0, "market": 0, "loss": 0, "sales": 0, "orders": 0})
        k = r["kind"]
        if k in ("discount", "refund", "void"):
            p[k] += r["amount"]
            p[f"{k}_n"] += 1
        elif k == "cancel":
            p["cancel_n"] += 1
        elif k in ("cash", "market"):
            p[k] += r["amount"]
        elif k in ("stock", "waste"):
            p["stock"] += r["amount"]
        p["loss"] += r["loss"]
    qs = Order.objects.filter(status=OrderStatus.PAID, paid_at__date__gte=start, paid_at__date__lte=end)
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    for row in qs.values("cashier_id").annotate(s=Sum("total"), n=Count("id")):
        uid = str(row["cashier_id"]) if row["cashier_id"] else "—"
        if uid in by:
            by[uid]["sales"], by[uid]["orders"] = int(row["s"] or 0), row["n"]
    out = [p for p in by.values() if p["user_id"]]
    tot_sales = sum(p["sales"] for p in out)
    tot_risky = sum(p["discount"] + p["refund"] + p["void"] for p in out)
    for p in out:
        risky = p["discount"] + p["refund"] + p["void"]
        p["ratio"] = round(100 * risky / p["sales"], 2) if p["sales"] else None
        # odatdagidan ancha ko'p: savdosiga nisbatan qolgan kassirlar o'rtachasidan 2 baravar va kamida 5 ta holat
        o_sales, o_risky = tot_sales - p["sales"], tot_risky - risky
        avg = o_risky / o_sales if o_sales else 0
        n = p["discount_n"] + p["refund_n"] + p["void_n"]
        p["avg_ratio"] = round(100 * avg, 2) if o_sales else None
        p["flag"] = bool(p["sales"] and avg and risky / p["sales"] >= 2 * avg and n >= 5) or p["cash"] >= 50000
    out.sort(key=lambda p: (-p["flag"], -p["loss"]))
    return out


def report(start: date, end: date, branch_id=None, *, tenant=None) -> dict:
    rows = collect(start, end, branch_id, tenant=tenant)
    revenue = _revenue(start, end, branch_id)
    days = (end - start).days + 1
    totals = defaultdict(lambda: {"loss": 0, "amount": 0, "count": 0})
    for r in rows:
        t = totals[r["kind"]]
        t["loss"] += r["loss"]
        t["amount"] += r["amount"]
        t["count"] += 1
    total = sum(t["loss"] for t in totals.values())
    pct = lambda x: round(100 * x / revenue, 2) if revenue else 0.0  # noqa: E731
    kinds = []
    for k, lbl, icon, route in KINDS:
        t = totals.get(k) or {"loss": 0, "amount": 0, "count": 0}
        kinds.append({"key": k, "label": lbl, "icon": icon, "route": route, "loss": t["loss"], "amount": t["amount"], "count": t["count"],
                      "percent": pct(t["loss"]), "note": NOTE[k]})
    # kunlik chiziq (qaysi turdan qancha)
    daily = {start + timedelta(days=i): defaultdict(int) for i in range(days)}
    for r in rows:
        d = timezone.localtime(r["at"]).date() if timezone.is_aware(r["at"]) else r["at"].date()
        if d in daily:
            daily[d][r["kind"]] += r["loss"]
    series = [{"date": d, "total": sum(v.values()), **{k: v.get(k, 0) for k, *_ in KINDS}} for d, v in daily.items()]
    ppl = people(rows, start, end, branch_id)
    prices = price_changes(start, end)
    risks = menu_risks()
    # Diqqat: rahbar birinchi ko'rishi kerak bo'lganlar
    attention = []
    for p in [x for x in ppl if x["flag"]][:4]:
        bits = []
        if p["discount_n"]:
            bits.append(f"{p['discount_n']} ta chegirma")
        if p["refund_n"]:
            bits.append(f"{p['refund_n']} ta qaytarish")
        if p["void_n"]:
            bits.append(f"{p['void_n']} ta o'chirish")
        if p["cash"]:
            bits.append("kassa kamomadi " + f"{p['cash']:,}".replace(",", " "))
        cmp = f" — savdosining {p['ratio']}% (boshqalarda o'rtacha {p['avg_ratio']}%)" if p["ratio"] is not None and p["avg_ratio"] is not None else ""
        attention.append({"tone": "danger", "title": f"{p['name']}: odatdagidan ko'p", "text": " · ".join(bits) + cmp,
                          "route": "/losses?tab=people"})
    refunds = totals.get("refund", {}).get("count", 0)
    if refunds:
        attention.append({"tone": "warn", "title": f"{refunds} ta to'langan chek bekor qilindi", "text": "har birida pul qaytarilgan — sababini tekshiring",
                          "route": "/losses?tab=feed&kind=refund"})
    cash_n = totals.get("cash", {}).get("count", 0)
    if cash_n:
        attention.append({"tone": "warn", "title": f"{cash_n} ta smenada kassada naqd yetmagan", "text": "jami " + f"{totals['cash']['loss']:,}".replace(",", " ") + " so'm",
                          "route": "/losses?tab=feed&kind=cash"})
    nc = [r for r in risks if r["kind"] == "no_cost"]
    hf = [r for r in risks if r["kind"] == "high_fc"]
    if hf:
        attention.append({"tone": "warn", "title": f"{len(hf)} ta taomda food cost 45% dan yuqori", "text": ", ".join(r["name"] for r in hf[:3]), "route": "/inventory"})
    if nc:
        attention.append({"tone": "info", "title": f"{len(nc)} ta taomda tex-karta yo'q", "text": "tannarx noma'lum — foyda noto'g'ri hisoblanadi", "route": "/inventory"})
    feed = sorted(rows + prices, key=lambda r: r["at"], reverse=True)[:200]
    return {
        "period": {"start": start, "end": end, "days": days},
        "revenue": revenue, "total": total, "percent": pct(total),
        "per_day": total // days if days else 0, "per_month": int(total * 30 / days) if days else 0,
        "kinds": kinds, "series": series, "people": ppl, "attention": attention, "risks": risks,
        "prices": len(prices), "feed": feed,
        "counts": {k: totals.get(k, {}).get("count", 0) for k, *_ in KINDS} | {"price": len(prices)},
    }


def today_summary(branch_id=None) -> dict:
    """Bo'lim paneli va menyu nishonchasi uchun: bugungi shubhali harakatlar soni va yo'qotish."""
    d = timezone.localdate()
    from modules.pos.models import OrderEvent
    qs = OrderEvent.objects.filter(at__date=d, kind__in=["refund", "void", "discount"])
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    n = qs.exclude(kind="discount", order__status="cancelled").count()
    return {"events": n, "refunds": qs.filter(kind="refund").count()}
