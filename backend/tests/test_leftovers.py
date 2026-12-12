"""
v70: qoldiq hisobi va ertangi xarid ro'yxati.
Xodim ortib qolganini yozadi → ombor qoldig'i tenglanadi; taom miqdori (osh — 100 porsiya) × tex-karta − qoldiq = olish kerak;
miqdorni me'yor qilib saqlash; noto'g'ri qoldiq rad etiladi.
"""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context


@pytest.fixture
def lo(tenant):
    from public.services import set_modules
    with schema_context("public"):
        set_modules(tenant, sorted({*tenant.enabled_modules, "inventory", "procurement"}))
        mods = dict(tenant.settings.get("modules") or {})
        mods["procurement"] = {**(mods.get("procurement") or {}), "tomorrow_safety_percent": 0}
        tenant.settings = {**tenant.settings, "modules": mods}
        tenant.save()
    with schema_context("lazzat"):
        from modules.catalog.models import Category, Product
        from modules.inventory.models import Ingredient, Recipe, RecipeLine
        from modules.procurement.models import DishNorm, LeftoverCount
        LeftoverCount.objects.all().delete()
        DishNorm.objects.all().delete()
        cat, _ = Category.objects.get_or_create(name={"uz": "LT test", "ru": "", "en": ""})
        p = Product.objects.create(category=cat, name={"uz": "LT osh", "ru": "", "en": ""}, price=30000)
        rice = Ingredient.objects.create(name={"uz": "LT guruch", "ru": "", "en": ""}, category="Quruq", unit="kg", price=15000, stock=10)
        meat = Ingredient.objects.create(name={"uz": "LT go'sht", "ru": "", "en": ""}, category="Go'sht", unit="kg", price=90000, stock=1)
        rc = Recipe.objects.create(product=p, yield_qty=1)
        RecipeLine.objects.create(recipe=rc, ingredient=rice, qty=150)     # 150 g / porsiya
        RecipeLine.objects.create(recipe=rc, ingredient=meat, qty=100)     # 100 g / porsiya
        yield {"product": p.pk, "rice": rice.pk, "meat": meat.pk}


@pytest.mark.django_db
def test_leftover_count_sets_stock(api, lo):
    r = api.post("/api/v1/procurement/leftovers", {"lines": [{"ingredient_id": lo["rice"], "qty": 3}, {"ingredient_id": lo["meat"], "qty": 0.5},
                                                              {"ingredient_id": lo["rice"] + 100000, "qty": None}], "note": "ertalab"})
    assert r.status_code == 200, r.content
    c = r.json()
    assert c["items"] == 2 and c["changed"] == 2
    rice = next(x for x in c["lines"] if x["ingredient_id"] == lo["rice"])
    assert rice["system_qty"] == 10 and rice["qty"] == 3 and rice["diff"] == -7
    with schema_context("lazzat"):
        from modules.inventory.models import Ingredient, StockMovement
        assert Ingredient.objects.get(pk=lo["rice"]).stock == Decimal("3")
        assert StockMovement.objects.filter(ingredient_id=lo["rice"], kind="adjust", note__startswith="Qoldiq hisobi").exists()
    sheet = api.get("/api/v1/procurement/leftovers").json()
    row = next(x for x in sheet["items"] if x["id"] == lo["rice"])
    assert row["stock"] == 3 and row["last"]["qty"] == 3
    assert sheet["counts"][0]["number"] == c["number"]


@pytest.mark.django_db
def test_leftover_validation(api, lo):
    assert api.post("/api/v1/procurement/leftovers", {"lines": []}).status_code == 400
    assert api.post("/api/v1/procurement/leftovers", {"lines": [{"ingredient_id": lo["rice"], "qty": -1}]}).status_code == 400


@pytest.mark.django_db
def test_tomorrow_list_from_portions_minus_leftovers(api, lo):
    api.post("/api/v1/procurement/leftovers", {"lines": [{"ingredient_id": lo["rice"], "qty": 3}, {"ingredient_id": lo["meat"], "qty": 0.5}]})
    t = api.get("/api/v1/procurement/tomorrow").json()
    assert t["counted_today"] is True
    dishes = [{"product_id": d["product_id"], "portions": 100 if d["product_id"] == lo["product"] else 0} for d in t["dishes"]]
    r = api.post("/api/v1/procurement/tomorrow", {"dishes": dishes, "save": True})
    assert r.status_code == 200, r.content
    t = r.json()
    lines = {ln["ingredient_id"]: ln for ln in t["lines"]}
    assert lines[lo["rice"]]["need"] == 15 and lines[lo["rice"]]["have"] == 3 and lines[lo["rice"]]["buy"] == 12
    assert lines[lo["meat"]]["need"] == 10 and lines[lo["meat"]]["buy"] == 9.5
    assert "LT osh" in lines[lo["rice"]]["dishes"]
    assert {p["ingredient_id"] for p in t["plan"]} >= {lo["rice"], lo["meat"]}
    # me'yor saqlandi — keyingi safar 100 porsiyadan boshlanadi
    again = api.get("/api/v1/procurement/tomorrow").json()
    osh = next(d for d in again["dishes"] if d["product_id"] == lo["product"])
    assert osh["norm"] == 100 and osh["portions"] == 100


def test_round_buy():
    from modules.procurement.planning import round_buy
    assert round_buy(0, "kg") == 0 and round_buy(-2, "kg") == 0
    assert round_buy(0.23, "kg") == 0.3 and round_buy(1.2, "kg") == 1.5 and round_buy(2.5, "l") == 2.5
    assert round_buy(3.1, "dona") == 4


@pytest.mark.django_db
def test_demo_leftovers_fill_is_idempotent(api, lo, tenant):
    """Demo: 7 kechki hisob (6 tasi tarix, bugungisi omborni tenglaydi), takror chaqirilsa hech narsa qo'shilmaydi;
    jonli demo hisobi (exact) ombor qoldig'ini o'zgartirmaydi."""
    from datetime import timedelta

    from django.utils import timezone
    with schema_context("lazzat"):
        from modules.inventory.models import Ingredient
        from modules.procurement import demo_leftovers
        from modules.procurement.models import DishNorm, LeftoverCount
        DishNorm.objects.create(product_id=lo["product"], portions=100)
        r = demo_leftovers.fill(tenant)
        assert r["history"] == 6 and r["today"] >= 2
        assert LeftoverCount.objects.count() == 7
        rice = Ingredient.objects.get(pk=lo["rice"])
        assert rice.stock <= Decimal("15") * Decimal("1.6")          # qoldiq ertangi ehtiyojning bir qismi
        again = demo_leftovers.fill(tenant)
        assert again == {"norms": 0, "history": 0, "today": 0} and LeftoverCount.objects.count() == 7
        LeftoverCount.objects.filter(date=timezone.localdate()).delete()
        before = Ingredient.objects.get(pk=lo["rice"]).stock
        import random
        assert demo_leftovers.count_day(timezone.localdate(), random.Random(1), tenant, exact=True) >= 2
        assert Ingredient.objects.get(pk=lo["rice"]).stock == before
        assert LeftoverCount.objects.filter(date=timezone.localdate() - timedelta(days=6)).exists()
    t = api.get("/api/v1/procurement/tomorrow").json()
    assert t["counted_today"] is True and any(ln["buy"] > 0 for ln in t["lines"])
