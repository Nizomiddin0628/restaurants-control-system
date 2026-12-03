"""v63: yo'qotishlar nazorati (kassa: chegirma sababi, o'chirilgan taom, bekor qilish, qaytarish → hisobot),
pul oqimi, balans, filiallar; xodim maoshi faqat ruxsati borga; kirish kodi va ro'yxatdan o'tish cheklovi; demo."""
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone
from django_tenants.utils import schema_context

H0 = "lazzat.testserver"


def _user(phone, name, role_code, branch=None):
    from core.auth import issue_token
    from core.models import Membership, Role, User
    u, _ = User.objects.get_or_create(phone=phone, defaults={"full_name": name})
    m, _ = Membership.objects.get_or_create(user=u, role=Role.objects.get(code=role_code))
    if branch is not None:
        m.branches.set([branch])
    return u, {"HTTP_HOST": H0, "HTTP_AUTHORIZATION": f"Bearer {issue_token(u, 'lazzat')}"}


@pytest.fixture
def setup(api, tenant):
    from core.models import Branch
    from modules.catalog.models import Category, Product
    with schema_context("lazzat"):
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        cat = Category.objects.first() or Category.objects.create(name={"uz": "Taomlar", "ru": "", "en": ""})
        osh = Product.objects.create(category=cat, name={"uz": "T: Osh", "ru": "", "en": ""}, price=45000, cost=15000)
        choy = Product.objects.create(category=cat, name={"uz": "T: Choy", "ru": "", "en": ""}, price=5000, cost=1000)
    return {"b1": b1.pk, "osh": osh.pk, "choy": choy.pk}


def _order(api, s, items, **kw):
    r = api.post("/api/v1/pos/orders", {"branch_id": s["b1"], "type": "dine_in", "items": items, **kw})
    return r


def _events(kind=None):
    from modules.pos.models import OrderEvent
    qs = OrderEvent.objects.all()
    return list(qs.filter(kind=kind) if kind else qs)


@pytest.mark.django_db
def test_discount_needs_reason_and_is_logged(api, setup):
    items = [{"product_id": setup["osh"], "qty": 2}]
    r = _order(api, setup, items, discount=10000)
    assert r.status_code == 400 and "sabab" in r.json()["detail"].lower()
    o = _order(api, setup, items, discount=10000, discount_reason="Doimiy mijoz").json()
    assert o["discount"] == 10000 and o["total"] == 80000 and o["discount_reason"] == "Doimiy mijoz"
    with schema_context("lazzat"):
        ev = _events("discount")
        assert len(ev) == 1 and ev[0].amount == 10000 and ev[0].user.phone == "+998901234567" and ev[0].note == "Doimiy mijoz"
    # to'lovda chegirma oshirilsa — farqi yoziladi
    p = api.post(f"/api/v1/pos/orders/{o['id']}/pay", {"payment_method": "cash", "discount": 15000, "discount_reason": "Taom kech chiqdi"}).json()
    assert p["status"] == "paid" and p["total"] == 75000
    with schema_context("lazzat"):
        assert sorted(e.amount for e in _events("discount")) == [5000, 10000]


@pytest.mark.django_db
def test_void_after_kitchen_cancel_and_refund(api, setup):
    o = _order(api, setup, [{"product_id": setup["osh"], "qty": 2}, {"product_id": setup["choy"], "qty": 1}]).json()
    # oshxonaga ketgan buyurtmadan 1 ta osh va choy olib tashlandi
    r = api.put(f"/api/v1/pos/orders/{o['id']}", {"branch_id": setup["b1"], "type": "dine_in", "items": [{"product_id": setup["osh"], "qty": 1}]})
    assert r.status_code == 200 and r.json()["total"] == 45000
    with schema_context("lazzat"):
        v = _events("void")
        assert len(v) == 1 and v[0].amount == 50000 and v[0].cost == 16000 and "1 × T: Osh" in v[0].note and "1 × T: Choy" in v[0].note
    # bekor qilish: sababsiz — yo'q; sabab bilan — «bekor», kim bekor qilgani yoziladi
    assert api.post(f"/api/v1/pos/orders/{o['id']}/cancel", {"reason": ""}).status_code == 400
    c = api.post(f"/api/v1/pos/orders/{o['id']}/cancel", {"reason": "Mijoz kutmadi"}).json()
    assert c["status"] == "cancelled" and c["cancel_reason"] == "Mijoz kutmadi"
    assert api.post(f"/api/v1/pos/orders/{o['id']}/cancel", {"reason": "yana"}).status_code == 400
    # to'langan chek bekor qilinsa — pul qaytarildi
    o2 = _order(api, setup, [{"product_id": setup["choy"], "qty": 4}]).json()
    api.post(f"/api/v1/pos/orders/{o2['id']}/pay", {"payment_method": "cash"})
    api.post(f"/api/v1/pos/orders/{o2['id']}/cancel", {"reason": "Ikki marta urildi"})
    with schema_context("lazzat"):
        from modules.pos.models import Order
        assert Order.objects.get(pk=o["id"]).cancelled_by.phone == "+998901234567"
        rf = _events("refund")
        assert len(rf) == 1 and rf[0].amount == 20000 and len(_events("cancel")) == 1


@pytest.mark.django_db
def test_losses_report_and_people(api, setup):
    o = _order(api, setup, [{"product_id": setup["osh"], "qty": 2}], discount=9000, discount_reason="Tug'ilgan kun").json()
    api.post(f"/api/v1/pos/orders/{o['id']}/pay", {"payment_method": "cash"})
    o2 = _order(api, setup, [{"product_id": setup["choy"], "qty": 2}]).json()
    api.post(f"/api/v1/pos/orders/{o2['id']}/pay", {"payment_method": "card"})
    api.post(f"/api/v1/pos/orders/{o2['id']}/cancel", {"reason": "Noto'g'ri taom"})
    with schema_context("lazzat"):
        from core.models import User
        from modules.pos.models import CashShift
        u = User.objects.get(phone="+998901234567")
        s = CashShift.objects.create(branch_id=setup["b1"], opened_by=u, opened_at=timezone.now() - timedelta(hours=8), cash_start=100000)
        CashShift.objects.filter(pk=s.pk).update(closed_at=timezone.now(), closed_by=u, cash_end=70000)   # 30 000 kam
    d = api.get("/api/v1/finance/losses").json()
    k = {x["key"]: x for x in d["kinds"]}
    assert k["discount"]["loss"] == 9000 and k["refund"]["loss"] == 10000 and k["cash"]["loss"] == 30000
    assert d["total"] >= 49000 and d["revenue"] >= 81000 and d["percent"] > 0
    me = next(p for p in d["people"] if p["name"])
    assert me["discount_n"] == 1 and me["refund_n"] == 1 and me["cash"] == 30000
    kinds = {r["kind"] for r in d["feed"]}
    assert {"discount", "refund", "cash"} <= kinds
    assert any(a["title"].startswith("1 ta to'langan chek") for a in d["attention"])
    # filial bo'yicha va sozlamalar
    assert api.get(f"/api/v1/finance/losses?branch_id={setup['b1']}").status_code == 200
    st = api.get("/api/v1/finance/losses/settings").json()
    assert st["discount_reason_required"] is True and st["can_edit"]
    st = api.put("/api/v1/finance/losses/settings", {"discount_reason_required": False, "alert_discount_percent": 30, "alert_refund": True, "alert_void_amount": 0}).json()
    assert st["discount_reason_required"] is False and st["alert_discount_percent"] == 30
    assert _order(api, setup, [{"product_id": setup["choy"], "qty": 1}], discount=1000).status_code == 200   # endi sababsiz ham


@pytest.mark.django_db
def test_cashflow_balance_branches(api, setup):
    o = _order(api, setup, [{"product_id": setup["osh"], "qty": 1}]).json()
    api.post(f"/api/v1/pos/orders/{o['id']}/pay", {"payment_method": "payme"})
    with schema_context("lazzat"):
        from modules.finance.models import Expense, ExpenseCategory, ensure_categories
        ensure_categories()
        Expense.objects.create(category=ExpenseCategory.objects.get(code="rent"), amount=20000, branch_id=setup["b1"])
    cf = api.get("/api/v1/finance/cashflow").json()
    assert cf["inflow"]["total"] >= 45000 and any(r["key"] == "payme" for r in cf["inflow"]["rows"])
    assert any(r["label"] == "Ijara" and r["amount"] >= 20000 for r in cf["outflow"]["rows"])
    assert cf["net"] == cf["inflow"]["total"] - cf["outflow"]["total"] and len(cf["series"]) == 30
    b = api.get("/api/v1/finance/balance").json()
    assert {"assets", "liabilities", "equity", "debts"} <= set(b) and b["equity"] == b["assets_total"] - b["liabilities_total"]
    br = api.get("/api/v1/finance/branches").json()
    row = next(r for r in br["rows"] if r["branch_id"] == setup["b1"])
    assert row["revenue"] >= 45000 and row["expenses"] >= 20000


@pytest.mark.django_db
def test_employee_salary_hidden_from_staff(api, setup):
    with schema_context("lazzat"):
        from core.models import Branch
        b = Branch.objects.get(pk=setup["b1"])
        _, hw = _user("+998900006301", "Ofitsiant Vali", "waiter", b)
    r = api.post("/api/v1/hr/employees", {"full_name": "Kassir Gulnora", "phone": "+998900006302", "role_code": "cashier", "branch_id": setup["b1"],
                                          "rate": 4200000, "passport": "AA1234567", "card_number": "8600 1234"})
    assert r.status_code == 200, r.content
    mine = api.post("/api/v1/hr/employees", {"full_name": "Ofitsiant Vali", "phone": "+998900006301", "role_code": "waiter", "rate": 3000000})
    from django.test import Client
    c = Client()
    rows = {e["full_name"]: e for e in c.get("/api/v1/hr/employees", **hw).json()}
    g = rows["Kassir Gulnora"]
    assert g["rate"] == 0 and g["passport"] == "" and g["card_number"] == "" and g.get("private_hidden")
    assert rows["Ofitsiant Vali"]["rate"] == 3000000 and not rows["Ofitsiant Vali"].get("private_hidden")   # o'zinikini ko'radi
    gid = g["id"]
    assert c.get(f"/api/v1/hr/employees/{gid}/card", **hw).json()["payslips"] == []
    assert c.get(f"/api/v1/hr/employees/{gid}/profile", **hw).json()["documents"] == []
    owner = {e["full_name"]: e for e in api.get("/api/v1/hr/employees").json()}
    assert owner["Kassir Gulnora"]["rate"] == 4200000 and owner["Kassir Gulnora"]["passport"] == "AA1234567"
    assert mine.status_code == 200


@pytest.mark.django_db
def test_otp_and_signup_rate_limits(client, settings, tenant):
    settings.OTP_DEV_ECHO = False
    h = {"HTTP_HOST": H0, "REMOTE_ADDR": "10.63.0.1"}
    try:
        codes = [client.post("/api/v1/auth/otp", {"phone": "+998900006399"}, content_type="application/json", **h).status_code for _ in range(6)]
        assert codes[:5] == [404] * 5 and codes[5] == 429
        cache.set("signup:ip:10.63.0.2", 5, 60)
        r = client.post("/api/v1/signup", {"name": "Spam", "slug": "spam-resto", "phone": "+998900006398", "preset": "cafe"},
                        content_type="application/json", HTTP_HOST="testserver", REMOTE_ADDR="10.63.0.2")
        assert r.status_code == 429
    finally:
        cache.clear()


@pytest.mark.django_db
def test_dashboard_profit_uses_last_30_days(api, setup):
    k = {x["key"]: x for x in api.get("/api/v1/dashboard/overview?period=today").json()["kpis"]}
    assert k["net"]["norm"].endswith("30 kun") and k["labor"]["norm"].endswith("30 kun")
    k = {x["key"]: x for x in api.get("/api/v1/dashboard/overview?period=month").json()["kpis"]}
    assert k["net"]["norm"].endswith("oy")


@pytest.mark.django_db
def test_demo_backfill_and_live(api, setup, tenant):
    """Demo: tarixdagi cheklarga nazorat yozuvlari, ombor tarixi, narx o'zgarishlari; qayta yurganda takrorlanmaydi."""
    with schema_context("lazzat"):
        from core.models import User
        from modules.inventory.models import Ingredient
        from modules.pos import demo_control
        from modules.pos.models import Order, OrderEvent, OrderItem, OrderStatus
        u = User.objects.get(phone="+998901234567")
        Ingredient.objects.create(name={"uz": "T: Guruch", "ru": "", "en": ""}, unit="kg", price=18000, stock=50)
        now = timezone.now()
        for i in range(400):
            at = now - timedelta(days=i % 20, hours=2)
            o = Order.objects.create(branch_id=setup["b1"], type="dine_in", status=OrderStatus.PAID, payment_method="cash", paid_at=at, cashier=u)
            OrderItem.objects.create(order=o, product_id=setup["osh"], name="T: Osh", qty=2, price=45000, cost=15000)
            o.recalc()
            o.save()
            Order.objects.filter(pk=o.pk).update(created_at=at - timedelta(minutes=15))
        n = demo_control.backfill(tenant, days=25)
        assert n > 0
        kinds = set(OrderEvent.objects.values_list("kind", flat=True))
        assert "discount" in kinds
        before = OrderEvent.objects.count()
        demo_control.live_now(tenant, now - timedelta(hours=2), now)
        assert OrderEvent.objects.count() == before                     # o'sha cheklar qayta «bezatilmaydi»
    d = api.get("/api/v1/finance/losses").json()
    assert d["total"] > 0 and d["counts"]["price"] >= 1
