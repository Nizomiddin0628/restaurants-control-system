"""Moliya va hisobotlar API — /api/v1/finance/..."""
from __future__ import annotations

from datetime import date, timedelta
from io import BytesIO
from typing import Optional

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import File, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile

from core.audit import record
from core.auth import auth, require_module, require_perm

from . import accounting, control, money, reports
from .models import Expense, ExpenseCategory, ensure_categories

router = Router(tags=["finance"])


def _guard(request, perm: str):
    require_module(request, "finance")
    require_perm(request, perm)


def _bid(request, branch_id: Optional[int]) -> Optional[int]:
    """Filial cheklovi (v65): faqat o'z filiallari bor xodim (filial direktori) boshqa filial moliyasini ko'rmaydi.
    Filial tanlanmasa — o'z filiali (bir nechta bo'lsa, birinchisi)."""
    sc = request.auth.branch_scope()
    if sc is None:
        return branch_id
    if branch_id:
        if branch_id not in sc:
            raise HttpError(403, "Bu filialning moliyasi sizga ochiq emas.")
        return branch_id
    return sorted(sc)[0] if sc else branch_id


def _period(start: Optional[date], end: Optional[date]) -> tuple[date, date]:
    end = end or timezone.localdate()
    start = start or (end - timedelta(days=29))
    if start > end:
        raise HttpError(400, "Boshlanish sanasi tugashdan keyin.")
    return start, end


class ExpenseIn(Schema):
    date: Optional[date] = None
    branch_id: Optional[int] = None
    category_id: int
    amount: int
    note: str = ""


class ExpenseOut(Schema):
    id: int
    date: date
    branch_id: Optional[int] = None
    branch_name: Optional[str] = None
    category_id: int
    category_name: str = ""
    amount: int
    note: str
    receipt: Optional[str] = None
    source: str
    ref: str
    created_by: Optional[str] = None

    @staticmethod
    def resolve_branch_name(obj):
        return obj.branch.name if obj.branch_id else None

    @staticmethod
    def resolve_category_name(obj):
        return obj.category.name

    @staticmethod
    def resolve_receipt(obj):
        return obj.receipt.url if obj.receipt else None

    @staticmethod
    def resolve_created_by(obj):
        return obj.created_by.full_name if obj.created_by_id else None


class CategoryIn(Schema):
    name: str
    is_fixed: bool = False
    kind: str = "opex"


# ------------------------------------------------------------------ hisobotlar
@router.get("/pnl", auth=auth)
def pnl(request, start: Optional[date] = None, end: Optional[date] = None, branch_id: Optional[int] = None):
    """Foyda-zarar: daromad − tannarx − mehnat − chiqimlar. Food cost %, prime cost %, sof marja."""
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    s, e = _period(start, end)
    return reports.pnl(s, e, branch_id)


@router.get("/dashboard", auth=auth)
def dashboard(request, start: Optional[date] = None, end: Optional[date] = None, branch_id: Optional[int] = None):
    """Hisobotlar sahifasi uchun hammasi bir so'rovda."""
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    s, e = _period(start, end)
    days = (e - s).days + 1
    prev_s, prev_e = s - timedelta(days=days), s - timedelta(days=1)
    cur, prev = reports.pnl(s, e, branch_id), reports.pnl(prev_s, prev_e, branch_id)
    def delta(k):  # oldingi davr bo'sh yoki juda kichik bo'lsa foiz ma'nosiz — None
        if not prev.get(k) or prev[k] < 0:
            return None
        v = round(100 * (cur[k] - prev[k]) / prev[k], 1)
        return v if abs(v) <= 500 else None
    return {
        "pnl": cur, "prev": {k: prev[k] for k in ("revenue", "net_profit", "orders", "avg_check", "food_cost_percent", "labor_percent", "prime_cost_percent")},
        "prev_period": {"start": prev_s, "end": prev_e},
        "delta": {"revenue": delta("revenue"), "net_profit": delta("net_profit"), "orders": delta("orders"), "avg_check": delta("avg_check")},
        "daily": reports.daily_series(s, e, branch_id),
        "hourly": reports.hourly_profile(s, e, branch_id),
        # o'tgan davr (grafikdagi punktir chiziq): kunma-kun va soatma-soat
        "prev_daily": reports.daily_series(prev_s, prev_e, branch_id),
        "prev_hourly": reports.hourly_profile(prev_s, prev_e, branch_id),
        "top_products": reports.top_products(s, e, branch_id),
        "by_method": reports.by_payment_method(s, e, branch_id),
        "by_branch": reports.by_branch(s, e),
        "menu_engineering": reports.menu_engineering(s, e, branch_id),
    }


@router.get("/losses", auth=auth)
def losses(request, start: Optional[date] = None, end: Optional[date] = None, branch_id: Optional[int] = None):
    """Yo'qotishlar nazorati: chegirma, qaytarish, o'chirilgan taom, bekor chek, kassa/ombor/bozorlik kamomadi, aktiv yo'qotishi."""
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    s, e = _period(start, end)
    return control.report(s, e, branch_id, tenant=request.tenant)


class ControlSettingsIn(Schema):
    discount_reason_required: bool = True
    alert_discount_percent: int = 20
    alert_refund: bool = True
    alert_void_amount: int = 50000


@router.get("/losses/settings", auth=auth)
def losses_settings(request):
    """Kassa nazorati sozlamalari (kassa modulida saqlanadi): chegirma sababi, Telegram ogohlantirish chegaralari."""
    _guard(request, "finance.view")
    from modules.pos.control import conf
    return {**conf(request.tenant), "can_edit": request.auth.has_perm_code("finance.edit") or request.auth.has_perm_code("core.settings.edit")}


@router.put("/losses/settings", auth=auth)
def save_losses_settings(request, data: ControlSettingsIn):
    _guard(request, "finance.view")
    if not (request.auth.has_perm_code("finance.edit") or request.auth.has_perm_code("core.settings.edit")):
        raise HttpError(403, "Sozlamalarni faqat rahbar o'zgartiradi.")
    from modules.pos.control import conf
    t = request.tenant
    st = dict(t.settings or {})
    mods = dict(st.get("modules") or {})
    mods["pos"] = {**(mods.get("pos") or {}), "discount_reason_required": data.discount_reason_required,
                   "alert_discount_percent": max(0, min(100, data.alert_discount_percent)), "alert_refund": data.alert_refund,
                   "alert_void_amount": max(0, min(10_000_000, data.alert_void_amount))}
    st["modules"] = mods
    t.settings = st
    t.save(update_fields=["settings"])
    record(request, "update", model="Tenant", after={"pos_control": mods["pos"]})
    return conf(t)


@router.get("/cashflow", auth=auth)
def cashflow(request, start: Optional[date] = None, end: Optional[date] = None, branch_id: Optional[int] = None):
    """Pul oqimi: davrda qancha pul kirdi (to'lov usullari) va qayerga chiqdi (xarajat, ta'minotchi, bozorlik, oylik, investitsiya)."""
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    s, e = _period(start, end)
    return money.cashflow(s, e, branch_id, tenant=request.tenant)


@router.get("/balance", auth=auth)
def balance(request, branch_id: Optional[int] = None):
    """Boshqaruv balansi (bugun): nimamiz bor, qancha qarzimiz bor; kim kimga qarzdor."""
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    return money.balance(branch_id, tenant=request.tenant)


@router.get("/branches", auth=auth)
def branches(request, start: Optional[date] = None, end: Optional[date] = None):
    """Filiallar foydasi: savdo − tannarx − mehnat − xarajat (umumiy xarajat savdoga mutanosib bo'linadi)."""
    _guard(request, "finance.view")
    s, e = _period(start, end)
    out = money.branches(s, e, tenant=request.tenant)
    sc = request.auth.branch_scope()
    if sc is not None and isinstance(out, dict) and isinstance(out.get("rows"), list):      # filial direktori — faqat o'z filiali
        out["rows"] = [r for r in out["rows"] if r.get("branch_id") in sc]
        out["total"] = {k: sum(r.get(k, 0) for r in out["rows"]) for k in (out.get("total") or {})}
        out["common_expenses"] = None
    return out


@router.get("/export.xlsx", auth=auth)
def export_xlsx(request, start: Optional[date] = None, end: Optional[date] = None, branch_id: Optional[int] = None):
    """Excel: P&L + kunlik savdo + top taomlar + chiqimlar — buxgalter/investor uchun."""
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    from openpyxl import Workbook
    from openpyxl.styles import Font

    s, e = _period(start, end)
    p = reports.pnl(s, e, branch_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    bold = Font(bold=True)
    ws.append([f"Foyda-zarar hisoboti {s} — {e}"]); ws["A1"].font = bold
    for label, key, pkey in [("Daromad", "revenue", None), ("Buyurtmalar", "orders", None), ("O'rtacha chek", "avg_check", None),
                             ("Tannarx (COGS)", "cogs", "food_cost_percent"), ("Yalpi foyda", "gross_profit", "gross_margin_percent"),
                             ("Mehnat (oylik)", "labor", "labor_percent"), ("Chiqimlar", "expenses_total", "expenses_percent"),
                             ("Prime cost", "prime_cost", "prime_cost_percent"), ("Sof foyda", "net_profit", "net_margin_percent")]:
        ws.append([label, p[key], f"{p[pkey]}%" if pkey else ""])
    ws.append([]); ws.append(["Chiqimlar bo'yicha"]); ws[f"A{ws.max_row}"].font = bold
    for x in p["expenses"]:
        ws.append([x["category"], x["amount"]])
    ws2 = wb.create_sheet("Kunlik savdo"); ws2.append(["Sana", "Daromad", "Tannarx", "Buyurtmalar"])
    for d in reports.daily_series(s, e, branch_id):
        ws2.append([d["date"], d["revenue"], d["cogs"], d["orders"]])
    ws3 = wb.create_sheet("Top taomlar"); ws3.append(["Taom", "Soni", "Daromad", "Tannarx", "Marja", "Ulush %", "Sinf"])
    for t in reports.menu_engineering(s, e, branch_id):
        ws3.append([t["name"], t["qty"], t["revenue"], t["cost"], t["margin"], t["share"], t["class"]])
    ws4 = wb.create_sheet("Chiqimlar"); ws4.append(["Sana", "Kategoriya", "Summa", "Izoh", "Manba"])
    for x in Expense.objects.filter(date__gte=s, date__lte=e).select_related("category"):
        ws4.append([x.date, x.category.name, x.amount, x.note, x.source])
    for w in wb.worksheets:
        for col in w.columns:
            w.column_dimensions[col[0].column_letter].width = 22
    buf = BytesIO(); wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="hisobot_{s}_{e}.xlsx"'
    return resp


# ------------------------------------------------------------------ chiqimlar
@router.get("/categories", auth=auth)
def categories(request):
    _guard(request, "finance.view")
    ensure_categories()
    return [{"id": c.id, "code": c.code, "name": c.name, "is_fixed": c.is_fixed, "kind": c.kind} for c in ExpenseCategory.objects.all()]


@router.post("/categories", auth=auth)
def create_category(request, data: CategoryIn):
    _guard(request, "finance.edit")
    base = "".join(ch if ch.isalnum() else "_" for ch in data.name.lower())[:30] or "cat"
    code, i = base, 1
    while ExpenseCategory.objects.filter(code=code).exists():
        i += 1; code = f"{base}_{i}"
    c = ExpenseCategory.objects.create(code=code, name=data.name, is_fixed=data.is_fixed, kind=data.kind, sort_order=ExpenseCategory.objects.count())
    return {"id": c.id, "code": c.code, "name": c.name, "is_fixed": c.is_fixed, "kind": c.kind}


@router.get("/expenses", response=list[ExpenseOut], auth=auth)
def list_expenses(request, start: Optional[date] = None, end: Optional[date] = None, branch_id: Optional[int] = None, limit: int = 300):
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    s, e = _period(start, end)
    qs = Expense.objects.filter(date__gte=s, date__lte=e).select_related("category", "branch", "created_by")
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    return qs[:limit]


@router.post("/expenses", response=ExpenseOut, auth=auth)
def create_expense(request, data: ExpenseIn):
    _guard(request, "finance.edit")
    if data.amount <= 0:
        raise HttpError(400, "Summa musbat bo'lsin.")
    x = Expense.objects.create(date=data.date or timezone.localdate(), branch_id=data.branch_id, category_id=data.category_id,
                               amount=data.amount, note=data.note, created_by=request.auth)
    record(request, "create", x)
    return x


@router.put("/expenses/{xid}", response=ExpenseOut, auth=auth)
def update_expense(request, xid: int, data: ExpenseIn):
    _guard(request, "finance.edit")
    x = get_object_or_404(Expense, pk=xid)
    for k, v in data.dict().items():
        if k == "date" and v is None:
            continue
        setattr(x, k, v)
    x.save()
    return x


@router.delete("/expenses/{xid}", auth=auth)
def delete_expense(request, xid: int):
    _guard(request, "finance.edit")
    x = get_object_or_404(Expense, pk=xid)
    record(request, "delete", x)
    x.delete()
    return {"ok": True}


@router.post("/expenses/{xid}/receipt", response=ExpenseOut, auth=auth)
def upload_receipt(request, xid: int, file: UploadedFile = File(...)):
    _guard(request, "finance.edit")
    x = get_object_or_404(Expense, pk=xid)
    x.receipt.save(file.name, file, save=True)
    return x


# ------------------------------------------------------------------ buxgalteriya (v71)
def _payroll_guard(request):
    """Oylik — maxfiy: buxgalter (finance.edit) yoki oylik bilan ishlaydigan (hr.payroll)."""
    _guard(request, "finance.view")
    u = request.auth
    if not (u.has_perm_code("finance.edit") or u.has_perm_code("hr.payroll")):
        raise HttpError(403, "Oylik ma'lumotlari faqat buxgalter yoki oylik bilan ishlaydigan xodimga ochiq.")
    if not request.tenant.module_enabled("hr"):
        raise HttpError(400, "Xodimlar moduli yoqilmagan.")


def _tax_percent(request) -> float:
    cfg = ((request.tenant.settings or {}).get("modules") or {}).get("finance") or {}
    try:
        return max(0.0, float(cfg.get("turnover_tax_percent", 4)))
    except (TypeError, ValueError):
        return 4.0


@router.get("/accounting/summary", auth=auth)
def accounting_summary(request, branch_id: Optional[int] = None):
    """Buxgalteriya bosh sahifasi: bugun va shu oy pul harakati, kassadagi naqd, qarzlar, oylik holati."""
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    today = timezone.localdate()
    ms, _ = accounting.month_bounds(today)
    t = accounting.cashbook(today, today, branch_id, tenant=request.tenant)
    m = accounting.cashbook(ms, today, branch_id, tenant=request.tenant)
    cash_total, cash_rows = money._cash_in_kassa(branch_id)
    d = money.debts(branch_id, tenant=request.tenant)
    u = request.auth
    pay = None
    if request.tenant.module_enabled("hr") and (u.has_perm_code("finance.edit") or u.has_perm_code("hr.payroll")):
        pay = accounting.payroll_month(today, branch_id)["totals"]
    return {"today": {k: t[k] for k in ("total_in", "total_out", "net", "transfer", "count")},
            "month": {k: m[k] for k in ("total_in", "total_out", "net", "transfer", "count")} | {"start": ms, "groups": m["groups"]},
            "cash": {"total": cash_total, "rows": cash_rows}, "debts": d, "payroll": pay,
            "tax_percent": _tax_percent(request), "can_edit": u.has_perm_code("finance.edit"),
            "can_payroll": pay is not None, "can_pay": request.tenant.module_enabled("hr") and u.has_perm_code("hr.payroll")}


@router.get("/accounting/cashbook", auth=auth)
def accounting_cashbook(request, start: Optional[date] = None, end: Optional[date] = None, branch_id: Optional[int] = None):
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    s, e = _period(start, end or timezone.localdate())
    if not start:
        s = e - timedelta(days=6)
    if (e - s).days > 92:
        raise HttpError(400, "Kassa kitobi uchun eng ko'pi 3 oylik davr tanlang.")
    cb = accounting.cashbook(s, e, branch_id, tenant=request.tenant)
    if not (request.auth.has_perm_code("finance.edit") or request.auth.has_perm_code("hr.payroll")):
        for d in cb["days"]:          # oylik va avans summasi maxfiy — kim olgani ko'rinmaydi
            for r in d["rows"]:
                if r["group"] == "Xodimlar":
                    r["label"] = "Oylik / avans"
                    r["note"] = ""
    return accounting.cashbook_out(cb)


@router.get("/accounting/payroll", auth=auth)
def accounting_payroll(request, period: Optional[date] = None, branch_id: Optional[int] = None):
    _payroll_guard(request)
    branch_id = _bid(request, branch_id)
    r = accounting.payroll_month(period or timezone.localdate(), branch_id)
    r["can_pay"] = request.auth.has_perm_code("hr.payroll")
    return r


def _employee_scope(request, employee_id) -> None:
    """v73: filial direktori faqat o'z filiali xodimiga avans yozadi/o'chiradi (ko'rish allaqachon cheklangan edi)."""
    sc = request.auth.branch_scope()
    if sc is None or not employee_id:
        return
    from modules.hr.models import Employee
    emp = Employee.objects.filter(pk=employee_id).first()
    if emp is not None and emp.branch_id not in sc:
        raise HttpError(403, "Bu xodim boshqa filialda — unga avans yoza olmaysiz.")


class AdvanceIn(Schema):
    employee_id: int
    amount: int
    date: Optional[date] = None
    method: str = "cash"
    note: str = ""


@router.post("/accounting/advances", auth=auth)
def accounting_add_advance(request, data: AdvanceIn):
    _payroll_guard(request)
    _employee_scope(request, data.employee_id)
    try:
        a = accounting.add_advance(employee_id=data.employee_id, amount=data.amount, day=data.date, method=data.method,
                                   note=data.note.strip(), actor=request.auth)
    except ValueError as e:
        raise HttpError(400, str(e)) from e
    record(request, "create", a, after={"employee_id": a.employee_id, "amount": a.amount, "date": str(a.date)})
    return {"id": a.pk, "employee_id": a.employee_id, "date": a.date, "amount": a.amount, "method": a.method, "note": a.note}


@router.delete("/accounting/advances/{aid}", auth=auth)
def accounting_delete_advance(request, aid: int):
    _payroll_guard(request)
    from modules.hr.models import SalaryAdvance
    a = SalaryAdvance.objects.filter(pk=aid).first()
    _employee_scope(request, a.employee_id if a else None)
    try:
        accounting.delete_advance(aid)
    except ValueError as e:
        raise HttpError(400, str(e)) from e
    if a:
        record(request, "delete", a, before={"employee_id": a.employee_id, "amount": a.amount, "date": str(a.date)})
    return {"ok": True}


@router.get("/accounting/tax", auth=auth)
def accounting_tax(request, month: Optional[date] = None, branch_id: Optional[int] = None):
    _guard(request, "finance.view")
    branch_id = _bid(request, branch_id)
    r = accounting.tax_summary(month or timezone.localdate(), branch_id, tenant=request.tenant, tax_percent=_tax_percent(request))
    u = request.auth
    if not (u.has_perm_code("finance.edit") or u.has_perm_code("hr.payroll")):
        r["payroll"] = None
    r.pop("days", None)
    return r


@router.get("/accounting/tax.xlsx", auth=auth)
def accounting_tax_xlsx(request, month: Optional[date] = None, branch_id: Optional[int] = None):
    """Soliq va buxgalter uchun oylik Excel: umumiy, kunlik savdo (to'lov usuli bo'yicha), xarajatlar, oyliklar, kassa kitobi."""
    _guard(request, "finance.view")
    u = request.auth
    if not (u.has_perm_code("finance.edit") or u.has_perm_code("hr.payroll")):
        raise HttpError(403, "Oylik hisobotini yuklab olish faqat buxgalterga ochiq.")
    branch_id = _bid(request, branch_id)
    m = (month or timezone.localdate()).replace(day=1)
    bname = ""
    if branch_id:
        from core.models import Branch
        bname = Branch.objects.filter(pk=branch_id).values_list("name", flat=True).first() or ""
    data = accounting.tax_xlsx(m, branch_id, tenant=request.tenant, tax_percent=_tax_percent(request), branch_name=bname)
    resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="buxgalteriya_{m:%Y_%m}.xlsx"'
    return resp


# ------------------------------------------------------------------ valyuta (Markaziy bank — real API)
@router.get("/rates", auth=auth)
def rates(request):
    """O'zbekiston Markaziy banki kurslari (cbu.uz) — import xomashyo narxini so'mga o'girish uchun."""
    _guard(request, "finance.view")
    from integrations.currency import get_rates

    return get_rates()
