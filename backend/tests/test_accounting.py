"""
v71: buxgalteriya — kunlik kassa kitobi, oylik va avans, soliq uchun Excel.
Avans shu oyning qoralama oyligidan o'zi ayriladi; to'langan oyga avans yozilmaydi; kassa kitobida xarajat va avans
chiqim bo'lib ko'rinadi, ombor kirimi (source=purchase) ikki marta sanalmaydi; Excel 5 varaqli.
"""
import io

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context


@pytest.fixture
def acc(tenant):
    from public.services import set_modules
    with schema_context("public"):
        set_modules(tenant, sorted({*tenant.enabled_modules, "hr", "finance"}))
    with schema_context("lazzat"):
        from core.models import User
        from modules.finance.models import Expense, ExpenseCategory, ensure_categories
        from modules.hr.models import Employee, Payslip, SalaryAdvance
        SalaryAdvance.objects.all().delete()
        ensure_categories()
        u = User.objects.create_user("+998901110071", full_name="Avans Testov")
        e = Employee.objects.create(user=u, salary_type="monthly", rate=5_000_000)
        today = timezone.localdate()
        first = today.replace(day=1)
        sl = Payslip(employee=e, period=first, salary_type="monthly", rate=5_000_000)
        sl.compute()
        sl.save()
        cat = ExpenseCategory.objects.order_by("id").first()
        Expense.objects.create(date=today, category=cat, amount=1_234_000, note="ACC ijara")
        Expense.objects.create(date=today, category=cat, amount=777_000, note="ACC ombor", source="purchase")
        yield {"emp": e.pk, "slip": sl.pk, "gross": sl.total, "today": today}


@pytest.mark.django_db
def test_advance_reduces_draft_payslip(api, acc):
    r = api.post("/api/v1/finance/accounting/advances", {"employee_id": acc["emp"], "amount": 1_500_000, "note": "oila uchun"})
    assert r.status_code == 200, r.content
    aid = r.json()["id"]
    with schema_context("lazzat"):
        from modules.hr.models import Payslip
        sl = Payslip.objects.get(pk=acc["slip"])
        assert sl.advance == 1_500_000 and sl.total == acc["gross"] - 1_500_000
    p = api.get("/api/v1/finance/accounting/payroll").json()
    row = next(x for x in p["rows"] if x["employee_id"] == acc["emp"])
    assert row["advance_total"] == 1_500_000 and row["due"] == acc["gross"] - 1_500_000
    assert api.delete(f"/api/v1/finance/accounting/advances/{aid}").status_code == 200
    with schema_context("lazzat"):
        from modules.hr.models import Payslip
        assert Payslip.objects.get(pk=acc["slip"]).advance == 0


@pytest.mark.django_db
def test_advance_rules(api, acc):
    assert api.post("/api/v1/finance/accounting/advances", {"employee_id": acc["emp"], "amount": 0}).status_code == 400
    assert api.post("/api/v1/finance/accounting/advances", {"employee_id": acc["emp"], "amount": 10, "method": "crypto"}).status_code == 400
    with schema_context("lazzat"):
        from modules.hr.models import Payslip
        Payslip.objects.filter(pk=acc["slip"]).update(status="paid", paid_at=timezone.now())
    r = api.post("/api/v1/finance/accounting/advances", {"employee_id": acc["emp"], "amount": 100_000})
    assert r.status_code == 400 and "to'langan" in r.json()["detail"]


@pytest.mark.django_db
def test_cashbook_rows(api, acc):
    api.post("/api/v1/finance/accounting/advances", {"employee_id": acc["emp"], "amount": 400_000})
    cb = api.get("/api/v1/finance/accounting/cashbook").json()
    rows = [r for d in cb["days"] for r in d["rows"]]
    labels = " | ".join(r["label"] for r in rows)
    assert any(r["kind"] == "out" and r["amount"] == 1_234_000 for r in rows), labels
    assert not any(r["amount"] == 777_000 for r in rows), "ombor kirimi ikki marta sanaldi"
    assert any(r["group"] == "Xodimlar" and r["amount"] == 400_000 for r in rows), labels
    assert cb["total_out"] >= 1_634_000
    assert api.get("/api/v1/finance/accounting/cashbook?start=2025-01-01&end=2026-01-01").status_code == 400
    s = api.get("/api/v1/finance/accounting/summary").json()
    assert s["can_payroll"] and s["today"]["total_out"] >= 1_634_000


@pytest.mark.django_db
def test_tax_summary_and_excel(api, acc):
    t = api.get("/api/v1/finance/accounting/tax").json()
    assert t["tax_percent"] == 4 and t["tax_estimate"] == round(t["revenue"] * 0.04)
    assert t["expenses_total"] >= 1_234_000
    r = api.get("/api/v1/finance/accounting/tax.xlsx")
    assert r.status_code == 200
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Umumiy", "Savdo kunlar bo'yicha", "Xarajatlar", "Oyliklar", "Kassa kitobi"]


@pytest.mark.django_db
def test_demo_advances_idempotent(acc):
    with schema_context("lazzat"):
        import random

        from modules.finance import demo_accounting
        from modules.hr.models import SalaryAdvance
        day = acc["today"].replace(day=20)
        n1 = demo_accounting.advances(random.Random(1), today=day)
        n2 = demo_accounting.advances(random.Random(1), today=day)
        assert n2 == 0 and SalaryAdvance.objects.count() == n1
        assert demo_accounting.advances(today=acc["today"].replace(day=5)) == 0
