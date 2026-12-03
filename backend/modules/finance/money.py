"""Pul oqimi, boshqaruv balansi, qarzlar va filiallar foydasi (v63).

Pul oqimi (Cash Flow) — davrda qancha pul kirdi va qayerga chiqdi:
  kirim  — to'langan cheklar, to'lov usuli bo'yicha;
  chiqim — xarajatlar (ombor kirimidan avtomatik yozilganlari bundan mustasno — ular quyidagi to'lovlarda bor),
           ta'minotchilarga to'lovlar, bozorchiga berilgan pul (qaytgani ayirilgan), to'langan oyliklar,
           investitsiya (yangi jihoz va filial ochilish xarajatlari).
Balans — bugungi holat: nimamiz bor (kassadagi naqd, ombor, jihozlar, bozorchidagi pul, to'lanmagan cheklar)
         va qancha qarzimiz bor (ta'minotchilar, xodimlar oyligi, mijozlar bonusi). Soddalashtirilgan, boshqaruv uchun.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from .models import Expense
from .reports import _orders

METHOD_LABEL = {"cash": "Naqd (kassa)", "card": "Karta (terminal)", "click": "Click", "payme": "Payme", "uzum": "Uzum", "transfer": "O'tkazma"}


def _on(tenant) -> set:
    return set(getattr(tenant, "enabled_modules", None) or []) if tenant is not None else {"pos", "procurement", "hr", "assets", "inventory", "crm"}


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


# ------------------------------------------------------------------ pul oqimi
def cashflow(start: date, end: date, branch_id=None, *, tenant=None) -> dict:
    on = _on(tenant)
    din, dout = defaultdict(int), defaultdict(int)
    inflow = []
    for r in _orders(start, end, branch_id).values("payment_method").annotate(s=Sum("total"), n=Count("id")).order_by("-s"):
        inflow.append({"key": r["payment_method"] or "cash", "label": METHOD_LABEL.get(r["payment_method"], r["payment_method"] or "Naqd"),
                       "amount": int(r["s"] or 0), "note": f"{r['n']} ta chek"})
    for o in _orders(start, end, branch_id).values("paid_at__date").annotate(s=Sum("total")):
        din[o["paid_at__date"]] += int(o["s"] or 0)

    out = []
    # xarajatlar (avtomatik «ombor kirimi» yozuvlari to'lovlarda hisoblanadi — ikki marta sanalmaydi)
    eq = Expense.objects.filter(date__gte=start, date__lte=end).exclude(source="purchase")
    if branch_id:
        eq = eq.filter(branch_id=branch_id)
    for r in eq.values("category__name").annotate(s=Sum("amount")).order_by("-s"):
        out.append({"key": "expense", "group": "Xarajatlar", "label": r["category__name"], "amount": int(r["s"] or 0), "note": ""})
    for r in eq.values("date").annotate(s=Sum("amount")):
        dout[r["date"]] += int(r["s"] or 0)
    # ta'minotchilarga to'lovlar (filialga bog'lanmagan — filial tanlanganda ko'rsatilmaydi)
    if "procurement" in on and not branch_id:
        from modules.procurement.models import Payment
        pq = Payment.objects.filter(date__gte=start, date__lte=end)
        s = int(pq.aggregate(s=Sum("amount"))["s"] or 0)
        if s:
            out.append({"key": "suppliers", "group": "Xomashyo", "label": "Ta'minotchilarga to'lovlar", "amount": s, "note": f"{pq.count()} ta to'lov"})
            for r in pq.values("date").annotate(s=Sum("amount")):
                dout[r["date"]] += int(r["s"] or 0)
    if "procurement" in on:
        from modules.procurement.models import Trip, TripStatus
        tq = Trip.objects.filter(date__gte=start, date__lte=end).exclude(status=TripStatus.CANCELLED)
        if branch_id:
            tq = tq.filter(branch_id=branch_id)
        s = 0
        for t in tq:
            v = max(0, t.advance - (t.returned if t.status == TripStatus.CLOSED else 0))
            s += v
            dout[t.date] += v
        if s:
            out.append({"key": "market", "group": "Xomashyo", "label": "Bozorlik (bozorchiga berilgan, qaytgani ayirilgan)", "amount": s, "note": f"{tq.count()} ta bozorlik"})
    # oylik
    if "hr" in on:
        from modules.hr.models import PayrollStatus, Payslip
        sq = Payslip.objects.filter(status=PayrollStatus.PAID, paid_at__date__gte=start, paid_at__date__lte=end)
        if branch_id:
            sq = sq.filter(employee__branch_id=branch_id)
        s = int(sq.aggregate(s=Sum("total"))["s"] or 0)
        if s:
            out.append({"key": "payroll", "group": "Xodimlar", "label": "To'langan oyliklar", "amount": s, "note": f"{sq.count()} ta xodim"})
            for r in sq.values("paid_at__date").annotate(s=Sum("total")):
                dout[r["paid_at__date"]] += int(r["s"] or 0)
    # investitsiya
    if "assets" in on:
        from modules.assets.models import Asset
        from modules.assets.models import Expense as OpenExpense
        aq = Asset.objects.filter(purchase_date__gte=start, purchase_date__lte=end)
        xq = OpenExpense.objects.filter(date__gte=start, date__lte=end)
        if branch_id:
            aq, xq = aq.filter(branch_id=branch_id), xq.filter(branch_id=branch_id)
        s = 0
        for a in aq:
            s += a.unit_cost * a.qty
            dout[a.purchase_date] += a.unit_cost * a.qty
        for x in xq:
            s += x.amount
            dout[x.date] += x.amount
        if s:
            out.append({"key": "capex", "group": "Investitsiya", "label": "Jihoz va filial xarajatlari", "amount": s, "note": f"{aq.count()} ta jihoz"})

    tin, tout = sum(x["amount"] for x in inflow), sum(x["amount"] for x in out)
    series, cum = [], 0
    for d in _days(start, end):
        cum += din[d] - dout[d]
        series.append({"date": d, "in": din[d], "out": dout[d], "net": din[d] - dout[d], "cum": cum})
    groups = defaultdict(int)
    for x in out:
        groups[x["group"]] += x["amount"]
    notes = []
    if branch_id:
        notes.append("Ta'minotchilarga to'lovlar filialga bog'lanmagan — filial tanlanganda ko'rsatilmaydi.")
    return {"period": {"start": start, "end": end}, "inflow": {"total": tin, "rows": inflow}, "outflow": {"total": tout, "rows": out},
            "groups": [{"label": k, "amount": v} for k, v in sorted(groups.items(), key=lambda kv: -kv[1])],
            "net": tin - tout, "series": series, "notes": notes}


# ------------------------------------------------------------------ balans va qarzlar
def _cash_in_kassa(branch_id=None) -> tuple[int, list[dict]]:
    from core.models import Branch
    from modules.pos.models import CashShift
    total, rows = 0, []
    bq = Branch.objects.filter(deleted_at__isnull=True)
    if branch_id:
        bq = bq.filter(pk=branch_id)
    for b in bq:
        s = CashShift.objects.filter(branch=b).order_by("-opened_at").first()
        if s is None:
            continue
        v = s.totals()["expected_cash"] if s.is_open else (s.left_amount or 0)
        total += v
        rows.append({"label": b.name, "amount": v, "note": "smena ochiq" if s.is_open else "keyingi smenaga qoldirilgan"})
    return total, rows


def debts(branch_id=None, *, tenant=None) -> dict:
    """Kim kimga qarzdor: biz — ta'minotchilarga, xodimlarga, mijozlarga (bonus); bizga — bozorchilar, to'lanmagan cheklar."""
    on = _on(tenant)
    we_owe, owed_to_us = [], []
    if "procurement" in on and not branch_id:
        from modules.inventory.models import Supplier
        from modules.procurement.services import debts as sdebts
        names = dict(Supplier.objects.values_list("id", "name"))
        for sid, d in sorted(sdebts().items(), key=lambda kv: -kv[1]["debt"]):
            if d["debt"] > 0:
                we_owe.append({"kind": "supplier", "who": names.get(sid, "—"), "amount": d["debt"], "overdue": d["overdue"],
                               "note": ("muddati o'tgan · " if d["overdue"] else "") + (f"eng eski yuk {d['oldest']}" if d["oldest"] else ""),
                               "route": "/procurement"})
    if "hr" in on:
        from modules.hr.models import PayrollStatus, Payslip
        cur = timezone.localdate().replace(day=1)
        sq = Payslip.objects.filter(status=PayrollStatus.APPROVED) | Payslip.objects.filter(status=PayrollStatus.DRAFT, period__lt=cur)
        if branch_id:
            sq = sq.filter(employee__branch_id=branch_id)
        for p in sq.select_related("employee__user").order_by("period"):
            if p.total > 0:
                we_owe.append({"kind": "salary", "who": p.employee.user.full_name or p.employee.user.phone, "amount": p.total, "overdue": p.period < cur,
                               "note": f"{p.period:%m.%Y} oyligi · " + ("tasdiqlangan, to'lanmagan" if p.status == PayrollStatus.APPROVED else "hisoblanmagan"),
                               "route": "/hr?tab=payroll"})
    if "crm" in on and not branch_id:
        from modules.crm.models import Customer
        s = int(Customer.objects.filter(balance__gt=0).aggregate(s=Sum("balance"))["s"] or 0)
        n = Customer.objects.filter(balance__gt=0).count()
        if s:
            we_owe.append({"kind": "bonus", "who": f"Mijozlar bonusi ({n} ta karta)", "amount": s, "overdue": False,
                           "note": "keyingi xaridlarda chegirma sifatida ishlatiladi", "route": "/crm"})
    if "procurement" in on:
        from modules.procurement.models import Trip, TripStatus
        from modules.procurement.services import trip_totals
        tq = Trip.objects.filter(status=TripStatus.ACTIVE).select_related("buyer")
        if branch_id:
            tq = tq.filter(branch_id=branch_id)
        for t in tq.prefetch_related("items", "expenses"):
            v = max(0, trip_totals(t)["balance"])
            if v:
                owed_to_us.append({"kind": "buyer", "who": t.buyer.full_name or t.buyer.phone, "amount": v, "overdue": t.date < timezone.localdate(),
                                   "note": f"Bozorlik #{t.number} · hisobot berilmagan", "route": "/market"})
    if "pos" in on:
        from modules.pos.models import Order, OrderStatus
        oq = Order.objects.filter(status=OrderStatus.OPEN)
        if branch_id:
            oq = oq.filter(branch_id=branch_id)
        a = oq.aggregate(s=Sum("total"), n=Count("id"))
        if a["s"]:
            owed_to_us.append({"kind": "checks", "who": f"Ochiq cheklar ({a['n']} ta)", "amount": int(a["s"]), "overdue": oq.filter(created_at__date__lt=timezone.localdate()).exists(),
                               "note": "zalda, yetkazishda yoki kassada hali to'lanmagan", "route": "/pos"})
    return {"we_owe": we_owe, "owed_to_us": owed_to_us,
            "we_owe_total": sum(x["amount"] for x in we_owe), "owed_to_us_total": sum(x["amount"] for x in owed_to_us)}


def balance(branch_id=None, *, tenant=None) -> dict:
    on = _on(tenant)
    assets, notes = [], []
    cash, cash_rows = _cash_in_kassa(branch_id) if "pos" in on else (0, [])
    assets.append({"key": "cash", "label": "Kassalardagi naqd", "amount": cash, "rows": cash_rows, "route": "/pos"})
    if "inventory" in on:
        from modules.inventory.models import Ingredient
        v = 0
        for stock, price in Ingredient.objects.filter(deleted_at__isnull=True, is_active=True, stock__gt=0).values_list("stock", "price"):
            v += Decimal(stock) * Decimal(price)
        assets.append({"key": "stock", "label": "Ombordagi mahsulot", "amount": int(v), "rows": [], "route": "/inventory"})
        if branch_id:
            notes.append("Ombor qoldig'i hamma filiallar uchun umumiy hisoblanadi.")
    if "assets" in on:
        from modules.assets.services import book_value, live_assets
        v = sum(book_value(a) for a in live_assets(branch_id).select_related("category"))
        assets.append({"key": "fixed", "label": "Jihoz va inventar (eskirish ayirilgan)", "amount": v, "rows": [], "route": "/assets?tab=report"})
    d = debts(branch_id, tenant=tenant)
    for x in d["owed_to_us"]:
        assets.append({"key": x["kind"], "label": "Bozorchilardagi pul" if x["kind"] == "buyer" else "To'lanmagan ochiq cheklar", "amount": x["amount"], "rows": [], "route": x["route"]})
    # bir xil turdagilarni birlashtirish (bir nechta bozorchi)
    merged: dict[str, dict] = {}
    for a in assets:
        m = merged.setdefault(a["key"], {**a, "amount": 0})
        m["amount"] += a["amount"]
    assets = list(merged.values())
    liab = defaultdict(int)
    label = {"supplier": "Ta'minotchilarga qarz", "salary": "Xodimlarga to'lanmagan oylik", "bonus": "Mijozlar bonusi"}
    route = {"supplier": "/procurement", "salary": "/hr?tab=payroll", "bonus": "/crm"}
    for x in d["we_owe"]:
        liab[x["kind"]] += x["amount"]
    liabilities = [{"key": k, "label": label[k], "amount": v, "route": route[k]} for k, v in liab.items()]
    ta, tl = sum(a["amount"] for a in assets), sum(x["amount"] for x in liabilities)
    if branch_id:
        notes.append("Ta'minotchilar qarzi va mijozlar bonusi filialga bog'lanmagan — filial tanlanganda ko'rsatilmaydi.")
    return {"as_of": timezone.localdate(), "assets": assets, "liabilities": liabilities, "assets_total": ta, "liabilities_total": tl,
            "equity": ta - tl, "debts": d, "notes": notes}


# ------------------------------------------------------------------ filiallar foydasi
def _labor_by_branch(start: date, end: date) -> dict:
    try:
        from modules.hr.models import Payslip
    except Exception:
        return {}
    out = defaultdict(int)
    for slip in Payslip.objects.filter(period__gte=start.replace(day=1), period__lte=end).select_related("employee"):
        m_start = slip.period
        m_end = (m_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        dim = (m_end - m_start).days + 1
        overlap = (min(end, m_end) - max(start, m_start)).days + 1
        if overlap > 0:
            out[slip.employee.branch_id] += int(slip.total * overlap / dim)
    return out


def branches(start: date, end: date, *, tenant=None) -> dict:
    """Har filial: savdo − tannarx − mehnat − o'z xarajati − umumiy xarajat ulushi (savdoga mutanosib) = sof foyda."""
    from core.models import Branch

    from .control import collect
    rev = {r["branch_id"]: r for r in _orders(start, end).values("branch_id").annotate(s=Sum("total"), c=Sum("cost_total"), n=Count("id"))}
    total_rev = sum(int(r["s"] or 0) for r in rev.values()) or 0
    exp = defaultdict(int)
    for r in Expense.objects.filter(date__gte=start, date__lte=end).values("branch_id").annotate(s=Sum("amount")):
        exp[r["branch_id"]] += int(r["s"] or 0)
    common = exp.pop(None, 0)
    labor = _labor_by_branch(start, end)
    common_labor = labor.pop(None, 0)
    losses = defaultdict(int)
    for r in collect(start, end, None, tenant=tenant):
        if r["branch"]:
            losses[r["branch"]] += r["loss"]
    rows = []
    for b in Branch.objects.filter(deleted_at__isnull=True).order_by("id"):
        r = rev.get(b.pk) or {}
        s, c, n = int(r.get("s") or 0), int(r.get("c") or 0), r.get("n") or 0
        share = s / total_rev if total_rev else 0
        own, shared = exp.get(b.pk, 0), int((common + common_labor) * share)
        lab = labor.get(b.pk, 0)
        net = s - c - lab - own - shared
        pct = lambda x, s=s: round(100 * x / s, 1) if s else 0.0  # noqa: E731
        rows.append({"branch_id": b.pk, "name": b.name, "revenue": s, "orders": n, "avg_check": s // n if n else 0, "cogs": c,
                     "food_cost_percent": pct(c), "labor": lab, "labor_percent": pct(lab), "expenses": own, "shared": shared,
                     "net": net, "net_percent": pct(net), "share_percent": round(100 * share, 1), "losses": losses.get(b.name, 0), "losses_percent": pct(losses.get(b.name, 0))})
    rows.sort(key=lambda x: -x["net"])
    return {"period": {"start": start, "end": end}, "rows": rows, "common_expenses": common + common_labor,
            "total": {k: sum(r[k] for r in rows) for k in ("revenue", "orders", "cogs", "labor", "expenses", "shared", "net", "losses")}}
