"""v67: ishlab chiqarish — yarim tayyor tex-kartasi va tannarxi, partiya (xomashyo kamayadi, chiqim %), kunlik reja,
smena topshirishdagi zagotovka holati, hisobdan chiqarish, ruxsatlar, xarid rejasida yarim tayyor yoyilishi, demo."""
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

H0 = "lazzat.testserver"
P = "/api/v1/inventory/production"


def _user(phone, name, role_code):
    from core.auth import issue_token
    from core.models import Membership, Role, User
    u, _ = User.objects.get_or_create(phone=phone, defaults={"full_name": name})
    Membership.objects.get_or_create(user=u, role=Role.objects.get(code=role_code))
    return u, {"HTTP_HOST": H0, "HTTP_AUTHORIZATION": f"Bearer {issue_token(u, 'lazzat')}"}


@pytest.fixture
def setup(api, tenant, monkeypatch):
    from core.models import Branch
    from modules.catalog.models import Category, Product
    from modules.forecast import weather
    from modules.inventory.models import Ingredient
    from public.services import set_modules
    monkeypatch.setattr(weather, "_http_get", lambda url: (_ for _ in ()).throw(OSError("testda internet yo'q")))
    with schema_context("public"):
        set_modules(tenant, sorted({*tenant.enabled_modules, "inventory", "pos", "shift", "forecast"}))
    with schema_context("lazzat"):
        from modules.forecast.models import Holiday
        Holiday.objects.update(is_active=False)            # bayram koeffitsienti hisobni o'zgartirmasin
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        cat = Category.objects.first() or Category.objects.create(name={"uz": "Taomlar", "ru": "", "en": ""})
        meat = Ingredient.objects.create(name={"uz": "P: Go'sht", "ru": "", "en": ""}, unit="kg", price=100000, stock=20, min_stock=2)
        onion = Ingredient.objects.create(name={"uz": "P: Piyoz", "ru": "", "en": ""}, unit="kg", price=5000, stock=20)
        manti = Product.objects.create(category=cat, name={"uz": "P: Manti", "ru": "", "en": ""}, price=36000, cost=0)
    return {"b1": b1.pk, "meat": meat.pk, "onion": onion.pk, "manti": manti.pk}


def _semi(api, s, **kw):
    body = {"name": {"uz": "P: Qiyma", "ru": "", "en": ""}, "unit": "kg", "output_qty": 4, "shelf_hours": 24, "prep_minutes": 30, "yield_norm": 95,
            "station": "Go'sht sexi", "lines": [{"ingredient_id": s["meat"], "qty": 3000}, {"ingredient_id": s["onion"], "qty": 2000}], **kw}
    r = api.post(f"{P}/semis", json.dumps(body))
    assert r.status_code == 200, r.content
    return r.json()


def _dish(semi_id, product_id, grams=200):
    from modules.inventory.models import Recipe, RecipeLine
    from modules.inventory.services import recompute_recipe
    r, _ = Recipe.objects.get_or_create(product_id=product_id)
    RecipeLine.objects.create(recipe=r, ingredient_id=semi_id, qty=Decimal(grams))
    recompute_recipe(r)
    return r


@pytest.mark.django_db
def test_semi_cost_flows_into_dish(api, setup):
    from modules.inventory.models import Ingredient, Recipe
    from modules.inventory.services import recompute_for_ingredient
    s = _semi(api, setup)
    assert s["card"]["batch_cost"] == 310000 and s["card"]["cost"] == 77500 and s["price"] == 77500
    with schema_context("lazzat"):
        _dish(s["id"], setup["manti"])
        assert Recipe.objects.get(product_id=setup["manti"]).cost == Decimal("15500")
        meat = Ingredient.objects.get(pk=setup["meat"])
        meat.price = Decimal("120000")
        meat.save()
        recompute_for_ingredient(meat)                     # go'sht qimmatladi → qiyma → manti
        assert Ingredient.objects.get(pk=s["id"]).price == Decimal("92500.00")
        assert Recipe.objects.get(product_id=setup["manti"]).cost == Decimal("18500")
    # o'zidan o'zi tayyorlanmaydi, tex-kartasiz saqlanmaydi, taomda ishlatilgani o'chmaydi
    r = api.put(f"{P}/semis/{s['id']}", json.dumps({"name": {"uz": "P: Qiyma"}, "output_qty": 4, "lines": [{"ingredient_id": s["id"], "qty": 100}]}))
    assert r.status_code == 400
    assert api.post(f"{P}/semis", json.dumps({"name": {"uz": "X"}, "lines": []})).status_code == 400
    assert api.delete(f"{P}/semis/{s['id']}").status_code == 400


@pytest.mark.django_db
def test_batch_moves_stock_and_controls_yield(api, setup):
    from modules.inventory.models import Ingredient, StockMovement
    s = _semi(api, setup)
    b = api.post(f"{P}/batches", json.dumps({"semi_id": s["id"], "qty": 8})).json()
    assert b["status"] == "planned" and [i["qty"] for i in b["inputs"]] == [6.0, 4.0]
    assert api.post(f"{P}/batches/{b['id']}/start", {}).json()["status"] == "cooking"
    # normadan kam (7 / 8 = 87,5% < 95%) — sababsiz qabul qilinmaydi
    r = api.post(f"{P}/batches/{b['id']}/done", json.dumps({"produced_qty": 7}))
    assert r.status_code == 400 and "sababini" in r.json()["detail"]
    d = api.post(f"{P}/batches/{b['id']}/done", json.dumps({"produced_qty": 7, "note": "Suyak ko'p chiqdi"})).json()
    assert d["status"] == "done" and d["yield"] == 87.5 and d["cost"] == 620000 and d["expires_at"]
    with schema_context("lazzat"):
        assert Ingredient.objects.get(pk=setup["meat"]).stock == Decimal("14.000")
        assert Ingredient.objects.get(pk=setup["onion"]).stock == Decimal("16.000")
        assert Ingredient.objects.get(pk=s["id"]).stock == Decimal("7.000")
        assert StockMovement.objects.filter(kind="produce", ref=f"Partiya #{d['number']}").count() == 3
    assert api.post(f"{P}/batches/{b['id']}/done", json.dumps({"produced_qty": 7})).status_code == 400      # ikki marta yopilmaydi
    rep = api.get(f"{P}/report?days=7").json()
    assert rep["batches"] == 1 and rep["low_n"] == 1 and rep["low"][0]["note"] == "Suyak ko'p chiqdi" and rep["loss"] == 77500
    # bekor qilish faqat ochiq partiyaga
    b2 = api.post(f"{P}/batches", json.dumps({"semi_id": s["id"], "qty": 4})).json()
    assert api.post(f"{P}/batches/{b2['id']}/cancel", json.dumps({"reason": "kerak emas"})).json()["status"] == "cancelled"
    assert api.post(f"{P}/batches/{b['id']}/cancel", json.dumps({})).status_code == 400


@pytest.mark.django_db
def test_plan_from_sales_and_shift_prep(api, setup, tenant):
    from modules.inventory import production as prod
    from modules.pos.models import Order, OrderItem
    s = _semi(api, setup)
    today = timezone.localdate()
    with schema_context("lazzat"):
        _dish(s["id"], setup["manti"], 250)                # 0,25 kg qiyma bir porsiyaga
        for w in (7, 14, 21, 28):                          # o'tgan 4 hafta shu kuni 40 tadan manti
            at = timezone.now() - timedelta(days=w)
            o = Order.objects.create(branch_id=setup["b1"], status="paid", paid_at=at)
            OrderItem.objects.create(order=o, product_id=setup["manti"], name="P: Manti", price=36000, qty=40)
    ov = api.get(f"{P}/overview").json()
    row = next(r for r in ov["plan"]["rows"] if r["semi_id"] == s["id"])
    assert row["need"] == 10 and row["target"] == 11 and row["to_make"] == 11 and row["status"] == "make" and row["dishes"] == ["P: Manti"]
    assert ov["can_produce"] and ov["can_edit"]
    with schema_context("lazzat"):
        st = prod.prep_status(tenant)
        assert not st["ok"] and st["short"][0]["to_make"] == 11
    pv = api.get("/api/v1/shift/handovers/preview").json()
    assert pv["snapshot"]["prep"]["ok"] is False and any(i["code"] == "prep" for i in pv["items"])
    # rejadan partiyaga → tayyor: yetarli bo'ladi
    made = api.post(f"{P}/plan/apply", json.dumps({"items": [{"semi_id": s["id"], "qty": row["to_make"]}]})).json()
    assert made["created"] == 1
    row = next(r for r in api.get(f"{P}/overview").json()["plan"]["rows"] if r["semi_id"] == s["id"])
    assert row["in_work"] == 11 and row["to_make"] == 0
    bid = made["batches"][0]["id"]
    api.post(f"{P}/batches/{bid}/done", json.dumps({"produced_qty": 10.8}))
    with schema_context("lazzat"):
        assert prod.prep_status(tenant)["ok"] is True
    assert api.get(f"{P}/overview?date={(today + timedelta(days=1)).isoformat()}").json()["plan"]["date"] == (today + timedelta(days=1)).isoformat()


@pytest.mark.django_db
def test_expired_stock_and_write_off(api, setup):
    from modules.inventory import production as prod
    from modules.inventory.models import Ingredient, ProductionBatch
    s = _semi(api, setup)
    with schema_context("lazzat"):
        semi = Ingredient.objects.get(pk=s["id"])
        old = prod.create_batch(semi, 4)
        prod.finish_batch(old, 4, at=timezone.now() - timedelta(hours=30))          # 24 soat saqlanadi → o'tgan
        new = prod.create_batch(semi, 4)
        prod.finish_batch(new, 3, note="test", at=timezone.now() - timedelta(hours=1))
        semi.refresh_from_db()
        assert semi.stock == Decimal("7.000")
        fr = prod.freshness(semi)
        assert fr["fresh"] == 3 and fr["expired"] == 4
        assert ProductionBatch.objects.filter(semi=semi, status="done").count() == 2
    row = next(r for r in api.get(f"{P}/overview").json()["plan"]["rows"] if r["semi_id"] == s["id"])
    assert row["status"] == "expired" and row["expired"] == 4
    r = api.post(f"{P}/writeoff", json.dumps({"semi_id": s["id"], "qty": 4, "reason": "muddati o'tdi"})).json()
    assert r["ok"] and r["stock"] == 3
    rep = api.get(f"{P}/report").json()
    assert rep["writeoffs"][0]["qty"] == 4 and rep["writeoff_value"] == 310000
    assert api.post(f"{P}/writeoff", json.dumps({"semi_id": s["id"], "qty": 0})).status_code == 400


@pytest.mark.django_db
def test_permissions_cook_and_cashier(api, setup, client):
    s = _semi(api, setup)
    with schema_context("lazzat"):
        _, cook = _user("+998905550671", "Oshpaz P", "cook")
        _, cashier = _user("+998905550672", "Kassir P", "cashier")
    ov = client.get(f"{P}/overview", **cook).json()
    assert ov["can_produce"] and not ov["can_edit"]
    r = client.post(f"{P}/batches", data=json.dumps({"semi_id": s["id"], "qty": 4}), content_type="application/json", **cook)
    assert r.status_code == 200
    assert client.post(f"{P}/semis", data=json.dumps({"name": {"uz": "Y"}, "lines": [{"ingredient_id": setup["meat"], "qty": 1}]}),
                       content_type="application/json", **cook).status_code == 403
    assert client.post(f"{P}/batches", data=json.dumps({"semi_id": s["id"], "qty": 4}), content_type="application/json", **cashier).status_code == 403


@pytest.mark.django_db
def test_forecast_buys_raw_instead_of_semi(api, setup, tenant):
    from modules.forecast import services as fc
    from modules.pos.models import Order, OrderItem
    s = _semi(api, setup)
    with schema_context("lazzat"):
        _dish(s["id"], setup["manti"], 250)
        for k in range(1, 15):
            o = Order.objects.create(branch_id=setup["b1"], status="paid", paid_at=timezone.now() - timedelta(days=k))
            OrderItem.objects.create(order=o, product_id=setup["manti"], name="P: Manti", price=36000, qty=40)
        lines = {ln["ingredient_id"]: ln for ln in fc.plan(tenant)["lines"]}
        assert s["id"] not in lines                           # qiyma sotib olinmaydi
        assert lines[setup["meat"]]["need"] > 0               # uning go'shti xarid rejasida


@pytest.mark.django_db
def test_demo_links_only_untouched_recipes(api, setup, tenant):
    from modules.catalog.models import Category, Product
    from modules.inventory import demo_v67
    from modules.inventory.models import Ingredient, ProductionBatch, Recipe, RecipeLine
    with schema_context("lazzat"):
        ings = {}
        for n, unit, price in [("Qo'y go'shti", "kg", 115000), ("Dumba", "kg", 85000), ("Piyoz", "kg", 5000), ("Ziravorlar", "kg", 60000),
                               ("Tuz", "kg", 3000), ("Un", "kg", 6500), ("Tuxum", "dona", 1500)]:
            ings[n] = Ingredient.objects.filter(name__uz=n).first() or Ingredient.objects.create(name={"uz": n, "ru": n, "en": n}, unit=unit, price=price, stock=50)
        cat = Category.objects.first()
        somsa = Product.objects.create(category=cat, name={"uz": "Tandir somsa", "ru": "", "en": ""}, price=13000)
        manti = Product.objects.create(category=cat, name={"uz": "Manti (5 dona)", "ru": "", "en": ""}, price=36000)
        r1 = Recipe.objects.create(product=somsa)
        for i, (n, q) in enumerate([("Un", 70), ("Qo'y go'shti", 30), ("Dumba", 10), ("Piyoz", 40)]):
            RecipeLine.objects.create(recipe=r1, ingredient=ings[n], qty=q, waste_percent=5 if n == "Qo'y go'shti" else 0, sort_order=i)
        r2 = Recipe.objects.create(product=manti)          # foydalanuvchi go'shtni 100 g qilgan — tegilmasligi kerak
        for i, (n, q) in enumerate([("Un", 120), ("Qo'y go'shti", 100), ("Dumba", 20), ("Piyoz", 100), ("Ziravorlar", 2)]):
            RecipeLine.objects.create(recipe=r2, ingredient=ings[n], qty=q, sort_order=i)
        n = demo_v67.fill(tenant)
        assert n > 0
        semis = set(Ingredient.objects.filter(is_semi=True).values_list("name__uz", flat=True))
        assert {"Qiyma (manti, somsa)", "Xamir (lag'mon, manti, somsa)", "Marinadlangan go'sht (kabob)"} <= semis
        assert "To'g'ralgan sabzi (osh)" not in semis      # sabzi yo'q restoranda yaratilmaydi
        assert sorted(RecipeLine.objects.filter(recipe=r1).values_list("ingredient__name__uz", flat=True)) == ["Qiyma (manti, somsa)", "Xamir (lag'mon, manti, somsa)"]
        assert RecipeLine.objects.filter(recipe=r2, ingredient__is_semi=True).count() == 0
        assert ProductionBatch.objects.exists()
        assert demo_v67.fill(tenant) == 0                  # ikkinchi marta hech narsa qo'shilmaydi
