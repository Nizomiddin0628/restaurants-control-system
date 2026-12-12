"""
Buxgalteriya (v71) — bir joyda: kunlik kassa kitobi, oylik va avanslar, soliq uchun oylik Excel hisobot.

Kassa kitobi — davrdagi har bir pul harakati alohida qator (sana, vaqt, nima, usul, kirim yoki chiqim):
  kirim  — savdo (har kun, to'lov usuli bo'yicha bitta qator), kassaga kiritilgan pul, bozorchi qaytargan pul;
  chiqim — xarajatlar (ombor kirimidan avtomatik yozilganlari bundan mustasno — ular ta'minotchi to'lovida bor),
           kassadan olingan pul, ta'minotchilarga to'lov, bozorchiga avans, xodimga avans, to'langan oylik, jihoz xaridi;
  ichki  — kassir smena oxirida rahbarga topshirgan naqd (pul kompaniyadan chiqmaydi, jamiga qo'shilmaydi).
Qatorlar yangi ma'lumot yaratmaydi — boshqa bo'limlarda yozilganlarni yig'adi (bir joyda yozilgan narsa ikki marta sanalmaydi).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.db.models import Count, Sum
from django.utils import timezone

from .models import Expense

METHOD = {"cash": "Naqd", "card": "Karta", "click": "Click", "payme": "Payme", "uzum": "Uzum", "transfer": "O'tkazma",
          "aggregator": "Agregator", "": "Naqd"}
SALE_METHODS = ["cash", "card", "click", "payme", "uzum", "transfer", "aggregator"]


def _on(tenant) -> set:
    return set(getattr(tenant, "enabled_modules", None) or []) if tenant is not None else {"pos", "procurement", "hr", "assets"}


def _dt(d: date, t: time | None = None) -> datetime:
    return timezone.make_aware(datetime.combine(d, t or time(0, 0)))


def month_bounds(m: date) -> tuple[date, date]:
    s = m.replace(day=1)
    e = (s.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return s, e


def _row(at, kind, group, label, amount, method="", note="", route="") -> dict:
    if isinstance(at, date) and not isinstance(at, datetime):
        at = _dt(at, time(23, 59))
    at = timezone.localtime(at)
    return {"at": at, "date": at.date(), "time": at.strftime("%H:%M"), "kind": kind, "group": group, "label": label,
            "method": method, "method_label": METHOD.get(method, method), "amount": int(amount), "note": note, "route": route}


def _stamp(x):
    """Yozuv o'sha kuni kiritilgan bo'lsa — aniq vaqti, aks holda (o'tgan sanaga yozilgan) — faqat sanasi.
    v73: kun mahalliy vaqt bo'yicha solishtiriladi (ilgari UTC bo'yicha edi — yarim tundan 05:00 gacha kiritilgan yozuv 23:59 bo'lib ko'rinardi)."""
    return x.created_at if timezone.localtime(x.created_at).date() == x.date else x.date


# ------------------------------------------------------------------ kassa kitobi
def cashbook(start: date, end: date, branch_id=None, *, tenant=None) -> dict:
    on = _on(tenant)
    rows: list[dict] = []
    if "pos" in on:
        from modules.pos.models import CashMove, CashShift, Order, OrderStatus
        oq = Order.objects.filter(status=OrderStatus.PAID, paid_at__date__gte=start, paid_at__date__lte=end)
        if branch_id:
            oq = oq.filter(branch_id=branch_id)
        for r in oq.values("paid_at__date", "payment_method").annotate(s=Sum("total"), n=Count("id")):
            m = r["payment_method"] or "cash"
            rows.append(_row(_dt(r["paid_at__date"], time(23, 0)), "in", "Savdo", f"Savdo — {METHOD.get(m, m).lower()}",
                             r["s"] or 0, m, f"{r['n']} ta chek", "/reports?tab=sales"))
        mq = CashMove.objects.filter(created_at__date__gte=start, created_at__date__lte=end).select_related("shift", "user")
        if branch_id:
            mq = mq.filter(shift__branch_id=branch_id)
        for x in mq:
            rows.append(_row(x.created_at, x.kind, "Kassa", ("Kassaga kiritildi: " if x.kind == "in" else "Kassadan olindi: ") + x.reason,
                             x.amount, "cash", x.user.full_name if x.user_id else "", "/pos"))
        sq = CashShift.objects.filter(closed_at__date__gte=start, closed_at__date__lte=end, handed_amount__gt=0).select_related("handed_to", "branch")
        if branch_id:
            sq = sq.filter(branch_id=branch_id)
        for s in sq:
            who = s.handed_to.full_name if s.handed_to_id else "rahbar"
            rows.append(_row(s.closed_at, "transfer", "Kassa", f"Smena naqdi topshirildi — {who}", s.handed_amount, "cash",
                             (s.branch.name if s.branch_id else "") + (" · qabul qilindi" if s.accepted_at else " · qabul kutilmoqda"), "/pos"))
    eq = Expense.objects.filter(date__gte=start, date__lte=end).exclude(source="purchase").select_related("category")
    if branch_id:
        eq = eq.filter(branch_id=branch_id)
    for x in eq:
        rows.append(_row(_stamp(x), "out", "Xarajat", x.category.name, x.amount,
                         "", x.note, "/reports?tab=expenses"))
    if "procurement" in on:
        from modules.procurement.models import Payment, Trip, TripStatus
        if not branch_id:     # ta'minotchi to'lovi filialga bog'lanmagan
            for p in Payment.objects.filter(date__gte=start, date__lte=end).select_related("supplier"):
                rows.append(_row(_stamp(p), "out", "Xomashyo",
                                 f"Ta'minotchiga to'lov — {p.supplier.name}", p.amount, p.method, p.note, "/procurement"))
        tq = Trip.objects.filter(date__gte=start, date__lte=end).exclude(status=TripStatus.CANCELLED).select_related("buyer")
        if branch_id:
            tq = tq.filter(branch_id=branch_id)
        for t in tq:
            if t.advance:
                rows.append(_row(_stamp(t), "out", "Xomashyo",
                                 f"Bozorlik #{t.number} — bozorchiga avans ({t.buyer.full_name})", t.advance, "cash", "", "/market"))
            if t.status == TripStatus.CLOSED and t.returned:
                rows.append(_row(t.closed_at or t.date, "in", "Xomashyo", f"Bozorlik #{t.number} — qaytgan pul", t.returned, "cash", "", "/market"))
    if "hr" in on:
        from modules.hr.models import PayrollStatus, Payslip, SalaryAdvance
        aq = SalaryAdvance.objects.filter(date__gte=start, date__lte=end).select_related("employee__user")
        if branch_id:
            aq = aq.filter(employee__branch_id=branch_id)
        for a in aq:
            rows.append(_row(_stamp(a), "out", "Xodimlar",
                             f"Avans — {a.employee.user.full_name}", a.amount, a.method, a.note, "/accounting?tab=payroll"))
        pq = Payslip.objects.filter(status=PayrollStatus.PAID, paid_at__date__gte=start, paid_at__date__lte=end).select_related("employee__user")
        if branch_id:
            pq = pq.filter(employee__branch_id=branch_id)
        for p in pq:
            rows.append(_row(p.paid_at, "out", "Xodimlar", f"Oylik ({p.period:%m.%Y}) — {p.employee.user.full_name}", max(0, p.total), "",
                             "", "/accounting?tab=payroll"))
    if "assets" in on:
        from modules.assets.models import Asset
        from modules.assets.models import Expense as OpenExpense
        aq = Asset.objects.filter(purchase_date__gte=start, purchase_date__lte=end)
        xq = OpenExpense.objects.filter(date__gte=start, date__lte=end)
        if branch_id:
            aq, xq = aq.filter(branch_id=branch_id), xq.filter(branch_id=branch_id)
        for a in aq:
            rows.append(_row(a.purchase_date, "out", "Investitsiya", f"Jihoz — {a.name}", a.unit_cost * a.qty, "", f"{a.qty} dona", "/assets"))
        for x in xq:
            rows.append(_row(x.date, "out", "Investitsiya", f"Ochilish xarajati — {x.title}",
                             x.amount, "", "", "/assets"))
    rows = [r for r in rows if r["amount"]]
    rows.sort(key=lambda r: (r["at"], 0 if r["kind"] == "in" else 1))

    days: dict[date, dict] = {}
    cum = 0
    for r in rows:
        d = days.setdefault(r["date"], {"date": r["date"], "in": 0, "out": 0, "transfer": 0, "rows": []})
        if r["kind"] == "in":
            d["in"] += r["amount"]
            cum += r["amount"]
        elif r["kind"] == "out":
            d["out"] += r["amount"]
            cum -= r["amount"]
        else:
            d["transfer"] += r["amount"]
        r["balance"] = cum
        d["rows"].append(r)
    out_days = []
    for d in sorted(days.values(), key=lambda x: x["date"], reverse=True):
        d["net"] = d["in"] - d["out"]
        d["rows"].reverse()          # kun ichida eng yangisi tepada
        out_days.append(d)
    groups = defaultdict(lambda: {"in": 0, "out": 0})
    by_method = defaultdict(lambda: {"in": 0, "out": 0})
    for r in rows:
        if r["kind"] in ("in", "out"):
            groups[r["group"]][r["kind"]] += r["amount"]
            by_method[r["method_label"] or "Ko'rsatilmagan"][r["kind"]] += r["amount"]
    tin = sum(d["in"] for d in out_days)
    tout = sum(d["out"] for d in out_days)
    notes = []
    if branch_id and "procurement" in on:
        notes.append("Ta'minotchilarga to'lovlar filialga bog'lanmagan — filial tanlanganda ko'rsatilmaydi.")
    return {"period": {"start": start, "end": end}, "total_in": tin, "total_out": tout, "net": tin - tout,
            "transfer": sum(d["transfer"] for d in out_days), "count": len(rows),
            "groups": [{"label": k, **v} for k, v in sorted(groups.items(), key=lambda kv: -(kv[1]["in"] + kv[1]["out"]))],
            "methods": [{"label": k, **v} for k, v in sorted(by_method.items(), key=lambda kv: -(kv[1]["in"] + kv[1]["out"]))],
            "days": out_days, "notes": notes}


def _strip(r: dict) -> dict:
    r = dict(r)
    r.pop("at", None)
    return r


def cashbook_out(cb: dict) -> dict:
    """API uchun: datetime olib tashlanadi (sana va soat alohida bor)."""
    return {**cb, "days": [{**d, "rows": [_strip(r) for r in d["rows"]]} for d in cb["days"]]}


# ------------------------------------------------------------------ oylik va avanslar
def payroll_month(period: date, branch_id=None) -> dict:
    """Har xodim: hisoblangan oylik, shu oy berilgan avanslar, to'langan, to'lanishi kerak bo'lgan qoldiq."""
    from modules.hr.models import Employee, PayrollStatus, Payslip, SalaryAdvance
    s, e = month_bounds(period)
    emps = Employee.objects.filter(is_active=True).select_related("user", "position", "branch")
    if branch_id:
        emps = emps.filter(branch_id=branch_id)
    slips = {p.employee_id: p for p in Payslip.objects.filter(period=s)}
    adv = defaultdict(list)
    for a in SalaryAdvance.objects.filter(date__gte=s, date__lte=e).select_related("created_by").order_by("date", "id"):
        adv[a.employee_id].append({"id": a.pk, "date": a.date, "amount": a.amount, "method": a.method,
                                   "method_label": METHOD.get(a.method, a.method), "note": a.note,
                                   "by": a.created_by.full_name if a.created_by_id else ""})
    rows = []
    ids = {x.pk for x in emps} | set(adv)
    for emp in Employee.objects.filter(pk__in=ids).select_related("user", "position", "branch"):
        if branch_id and emp.branch_id != branch_id:
            continue
        sl = slips.get(emp.pk)
        given = sum(a["amount"] for a in adv[emp.pk])
        gross = (sl.base + sl.bonus - sl.penalty) if sl else None
        paid = sl.total if sl and sl.status == PayrollStatus.PAID else 0
        due = max(0, gross - given) if gross is not None and not paid else 0
        rows.append({"employee_id": emp.pk, "name": emp.user.full_name, "position": emp.position.name if emp.position_id else "",
                     "branch": emp.branch.name if emp.branch_id else "", "is_active": emp.is_active,
                     "payslip_id": sl.pk if sl else None, "status": sl.status if sl else None,
                     "gross": gross, "advances": adv[emp.pk], "advance_total": given,
                     "slip_advance": sl.advance if sl else 0, "paid": paid, "paid_at": sl.paid_at if sl else None, "due": due})
    rows.sort(key=lambda r: (r["status"] == PayrollStatus.PAID, r["name"]))
    computed = [r for r in rows if r["gross"] is not None]
    return {"period": s, "rows": rows,
            "totals": {"gross": sum(r["gross"] for r in computed), "advances": sum(r["advance_total"] for r in rows),
                       "paid": sum(r["paid"] for r in rows), "due": sum(r["due"] for r in rows),
                       "employees": len(rows), "computed": len(computed), "not_computed": len(rows) - len(computed)}}


def add_advance(*, employee_id: int, amount: int, day: date | None = None, method: str = "cash", note: str = "", actor=None):
    """Avans yozadi; shu oyning qoralama oyligi bo'lsa — darhol qayta hisoblanadi. To'langan oyga avans yozilmaydi."""
    from modules.hr.models import Employee, PayrollStatus, Payslip, SalaryAdvance, advances_total
    if amount <= 0:
        raise ValueError("Avans summasi musbat bo'lsin.")
    if method not in dict(SalaryAdvance.METHODS):
        raise ValueError("To'lov usuli noto'g'ri.")
    emp = Employee.objects.filter(pk=employee_id).first()
    if emp is None:
        raise ValueError("Xodim topilmadi.")
    day = day or timezone.localdate()
    sl = Payslip.objects.filter(employee=emp, period=day.replace(day=1)).first()
    if sl and sl.status == PayrollStatus.PAID:
        raise ValueError("Bu oyning oyligi to'langan — avansni keyingi oyga yozing.")
    a = SalaryAdvance.objects.create(employee=emp, date=day, amount=amount, method=method, note=note[:160], created_by=actor)
    _sync_slip(sl, advances_total)
    return a


def delete_advance(aid: int) -> None:
    from modules.hr.models import PayrollStatus, Payslip, SalaryAdvance, advances_total
    a = SalaryAdvance.objects.filter(pk=aid).first()
    if a is None:
        raise ValueError("Avans topilmadi.")
    sl = Payslip.objects.filter(employee_id=a.employee_id, period=a.date.replace(day=1)).first()
    if sl and sl.status == PayrollStatus.PAID:
        raise ValueError("Bu oyning oyligi to'langan — avansni o'chirib bo'lmaydi.")
    a.delete()
    _sync_slip(sl, advances_total)


def _sync_slip(sl, advances_total) -> None:
    from modules.hr.models import PayrollStatus
    if sl is None or sl.status != PayrollStatus.DRAFT:
        return
    sl.advance = advances_total(sl.employee_id, sl.period)
    sl.compute()
    sl.save(update_fields=["advance", "total", "updated_at"])


# ------------------------------------------------------------------ soliq uchun oylik hisobot
def tax_summary(month: date, branch_id=None, *, tenant=None, tax_percent: float = 4.0) -> dict:
    from . import reports
    s, e = month_bounds(month)
    on = _on(tenant)
    sales = {m: 0 for m in SALE_METHODS}
    days = []
    if "pos" in on:
        oq = reports._orders(s, e, branch_id)
        per_day = defaultdict(lambda: {m: 0 for m in SALE_METHODS} | {"orders": 0, "discount": 0})
        for r in oq.values("paid_at__date", "payment_method").annotate(t=Sum("total"), n=Count("id"), dsc=Sum("discount")):
            m = r["payment_method"] or "cash"
            row = per_day[r["paid_at__date"]]
            row[m] = row.get(m, 0) + int(r["t"] or 0)
            row["orders"] += r["n"]
            row["discount"] += int(r["dsc"] or 0)
            sales[m] = sales.get(m, 0) + int(r["t"] or 0)
        for d in sorted(per_day):
            row = per_day[d]
            days.append({"date": d, **row, "total": sum(row.get(m, 0) for m in SALE_METHODS)})
    revenue = sum(sales.values())
    eq = Expense.objects.filter(date__gte=s, date__lte=e)
    if branch_id:
        eq = eq.filter(branch_id=branch_id)
    expenses = [{"category": r["category__name"], "amount": int(r["t"] or 0)} for r in
                eq.values("category__name").annotate(t=Sum("amount")).order_by("-t")]
    payroll = payroll_month(s, branch_id) if "hr" in on else None
    refunded = 0
    if "pos" in on:
        from modules.pos.models import Order, OrderStatus
        rq = Order.objects.filter(status=OrderStatus.CANCELLED, paid_at__date__gte=s, paid_at__date__lte=e)
        if branch_id:
            rq = rq.filter(branch_id=branch_id)
        refunded = int(rq.aggregate(t=Sum("total"))["t"] or 0)
    return {"period": {"start": s, "end": e}, "revenue": revenue, "sales": sales, "orders": sum(d["orders"] for d in days),
            "discount": sum(d["discount"] for d in days), "refunded": refunded, "days": days,
            "expenses": expenses, "expenses_total": sum(x["amount"] for x in expenses),
            "payroll": payroll["totals"] if payroll else None,
            "tax_percent": tax_percent, "tax_estimate": int(round(revenue * tax_percent / 100))}


def tax_xlsx(month: date, branch_id=None, *, tenant=None, tax_percent: float = 4.0, branch_name: str = "") -> bytes:
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    t = tax_summary(month, branch_id, tenant=tenant, tax_percent=tax_percent)
    s, e = t["period"]["start"], t["period"]["end"]
    wb = Workbook()
    bold, head = Font(bold=True), PatternFill("solid", fgColor="E8EEF5")
    money = '#,##0'

    def header(ws, cols):
        ws.append(cols)
        for c in ws[ws.max_row]:
            c.font, c.fill = bold, head

    ws = wb.active
    ws.title = "Umumiy"
    ws.append([f"Oylik hisobot: {s:%m.%Y}" + (f" — {branch_name}" if branch_name else "")]); ws["A1"].font = Font(bold=True, size=13)
    ws.append([f"Davr: {s:%d.%m.%Y} — {e:%d.%m.%Y}"])
    ws.append([])
    header(ws, ["Ko'rsatkich", "Summa, so'm"])
    ws.append(["Savdo (tushum) jami", t["revenue"]])
    for m in SALE_METHODS:
        if t["sales"].get(m):
            ws.append([f"  shundan {METHOD[m].lower()}", t["sales"][m]])
    ws.append(["Cheklar soni", t["orders"]])
    ws.append(["Berilgan chegirmalar", t["discount"]])
    ws.append(["Qaytarilgan (bekor qilingan) cheklar", t["refunded"]])
    ws.append(["Xarajatlar jami", t["expenses_total"]])
    if t["payroll"]:
        ws.append(["Hisoblangan oylik fondi", t["payroll"]["gross"]])
        ws.append(["Berilgan avanslar", t["payroll"]["advances"]])
        ws.append(["To'langan oyliklar", t["payroll"]["paid"]])
    ws.append([f"Taxminiy aylanma solig'i ({t['tax_percent']}% — sozlamadagi foiz)", t["tax_estimate"]])
    ws.append([])
    ws.append(["Eslatma: taxminiy hisob. Soliq stavkasi va imtiyozlarni buxgalteringiz bilan tekshiring."])
    for row in ws.iter_rows(min_row=5, max_col=2):
        row[1].number_format = money

    ws2 = wb.create_sheet("Savdo kunlar bo'yicha")
    header(ws2, ["Sana", "Cheklar", *[METHOD[m] for m in SALE_METHODS], "Chegirma", "Jami"])
    for d in t["days"]:
        ws2.append([d["date"], d["orders"], *[d.get(m, 0) for m in SALE_METHODS], d["discount"], d["total"]])
    ws2.append(["Jami", t["orders"], *[t["sales"].get(m, 0) for m in SALE_METHODS], t["discount"], t["revenue"]])
    for c in ws2[ws2.max_row]:
        c.font = bold

    ws3 = wb.create_sheet("Xarajatlar")
    header(ws3, ["Sana", "Toifa", "Summa", "Izoh", "Filial", "Manba"])
    eq = Expense.objects.filter(date__gte=s, date__lte=e).select_related("category", "branch").order_by("date", "id")
    if branch_id:
        eq = eq.filter(branch_id=branch_id)
    src = {"manual": "qo'lda", "purchase": "ombor kirimi", "payroll": "oylik"}
    for x in eq:
        ws3.append([x.date, x.category.name, x.amount, x.note, x.branch.name if x.branch_id else "", src.get(x.source, x.source)])
    ws3.append(["Jami", "", t["expenses_total"]])
    for c in ws3[ws3.max_row]:
        c.font = bold

    if t["payroll"] is not None:
        pm = payroll_month(s, branch_id)
        ws4 = wb.create_sheet("Oyliklar")
        header(ws4, ["Xodim", "Lavozim", "Filial", "Hisoblangan", "Avanslar", "To'langan", "Qoldiq (to'lanadi)", "Holati"])
        st = {"draft": "qoralama", "approved": "tasdiqlangan", "paid": "to'langan", None: "hisoblanmagan"}
        for r in pm["rows"]:
            ws4.append([r["name"], r["position"], r["branch"], r["gross"] if r["gross"] is not None else "", r["advance_total"], r["paid"], r["due"],
                        st.get(r["status"], r["status"])])
        tt = pm["totals"]
        ws4.append(["Jami", "", "", tt["gross"], tt["advances"], tt["paid"], tt["due"], ""])
        for c in ws4[ws4.max_row]:
            c.font = bold

    cb = cashbook(s, e, branch_id, tenant=tenant)
    ws5 = wb.create_sheet("Kassa kitobi")
    header(ws5, ["Sana", "Vaqt", "Bo'lim", "Nima", "Usul", "Kirim", "Chiqim", "Izoh"])
    for d in reversed(cb["days"]):
        for r in reversed(d["rows"]):
            ws5.append([r["date"], r["time"], r["group"], r["label"], r["method_label"],
                        r["amount"] if r["kind"] == "in" else "", r["amount"] if r["kind"] == "out" else "",
                        ("ichki: jamiga qo'shilmaydi · " if r["kind"] == "transfer" else "") + r["note"]])
    ws5.append(["Jami", "", "", "", "", cb["total_in"], cb["total_out"], f"Sof: {cb['net']}"])
    for c in ws5[ws5.max_row]:
        c.font = bold

    for w in wb.worksheets:
        for col in w.columns:
            w.column_dimensions[col[0].column_letter].width = 16
        w.column_dimensions["A"].width = 26 if w.title != "Umumiy" else 48
        for row in w.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value, int) and not isinstance(c.value, bool):
                    c.number_format = money
                c.alignment = Alignment(vertical="top")
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
