"""v66: internetsiz kassa (oflayn cheklarni yuborish, takror yozilmaslik), kiosk (havola, buyurtma, oshxona), agregator komissiyasi."""
import json
from datetime import timedelta

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

H0 = "lazzat.testserver"


@pytest.fixture
def setup(api, tenant):
    from core.models import Branch
    from modules.catalog.models import Category, Product
    with schema_context("lazzat"):
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        cat = Category.objects.first() or Category.objects.create(name={"uz": "Taomlar", "ru": "", "en": ""})
        osh = Product.objects.create(category=cat, name={"uz": "K: Osh", "ru": "", "en": ""}, price=45000, cost=15000)
        choy = Product.objects.create(category=cat, name={"uz": "K: Choy", "ru": "", "en": ""}, price=5000, cost=1000)
    return {"b1": b1.pk, "osh": osh.pk, "choy": choy.pk}


def _off(s, cid, **kw):
    return {"client_id": cid, "created_at": (timezone.now() - timedelta(minutes=40)).isoformat(), "payment_method": "cash",
            "type": "takeaway", "branch_id": s["b1"], "local_no": "O-1", "total": 95000,
            "items": [{"product_id": s["osh"], "qty": 2, "price": 45000}, {"product_id": s["choy"], "qty": 1, "price": 5000}], **kw}


@pytest.mark.django_db
def test_offline_sync_once_with_time_and_stock(api, setup):
    from modules.kds.models import Ticket
    from modules.pos.models import Order, OrderEvent
    r = api.post("/api/v1/pos/offline/sync", {"orders": [_off(setup, "dev1-aaaa-0001")]})
    assert r.status_code == 200, r.content
    res = r.json()["results"][0]
    assert res["ok"] and res["total"] == 95000 and not res.get("dup")
    # ikkinchi marta yuborilsa — yangi chek yozilmaydi
    r2 = api.post("/api/v1/pos/offline/sync", {"orders": [_off(setup, "dev1-aaaa-0001")]}).json()["results"][0]
    assert r2["ok"] and r2["dup"] and r2["number"] == res["number"]
    with schema_context("lazzat"):
        o = Order.objects.get(client_id="dev1-aaaa-0001")
        assert Order.objects.filter(client_id="dev1-aaaa-0001").count() == 1
        assert o.status == "paid" and o.payment_method == "cash" and "Oflayn" in o.note
        assert timezone.now() - o.paid_at > timedelta(minutes=30) and timezone.now() - o.created_at > timedelta(minutes=30)
        assert not Ticket.objects.filter(order=o).exists()          # oshxonaga tushmaydi
        assert not OrderEvent.objects.filter(order=o).exists()      # narx to'g'ri — nazoratga yozuv yo'q


@pytest.mark.django_db
def test_offline_old_price_logged_and_bad_rows(api, setup):
    from modules.pos.models import Order, OrderEvent
    d = _off(setup, "dev1-aaaa-0002", items=[{"product_id": setup["osh"], "qty": 2, "price": 40000}])
    bad = {**_off(setup, "x"), "client_id": "short"}
    wrong = _off(setup, "dev1-aaaa-0003", payment_method="bitcoin")
    future = _off(setup, "dev1-aaaa-0004", created_at=(timezone.now() + timedelta(days=3)).isoformat())
    r = api.post("/api/v1/pos/offline/sync", {"orders": [d, bad, wrong, future]}).json()
    ok = [x["ok"] for x in r["results"]]
    assert ok == [True, False, False, True] and r["synced"] == 2
    with schema_context("lazzat"):
        o = Order.objects.get(client_id="dev1-aaaa-0002")
        assert o.total == 80000                                   # qaysi narxda sotilgan bo'lsa — shu
        ev = OrderEvent.objects.get(order=o)
        assert ev.kind == "discount" and ev.amount == 10000 and "eski narx" in ev.note
        assert Order.objects.get(client_id="dev1-aaaa-0004").paid_at <= timezone.now()   # kelajak vaqti qabul qilinmaydi


@pytest.mark.django_db
def test_online_create_is_idempotent_then_offline_pays(api, setup):
    from modules.pos.models import Order
    body = {"branch_id": setup["b1"], "type": "takeaway", "items": [{"product_id": setup["choy"], "qty": 2}], "client_id": "dev1-bbbb-0001"}
    a = api.post("/api/v1/pos/orders", body).json()
    b = api.post("/api/v1/pos/orders", body).json()
    assert a["id"] == b["id"]
    # to'lov javobi kelmay qolgan — kassa chekni oflayn navbatga qo'ygan: yuborilganda o'sha chek to'lanadi
    r = api.post("/api/v1/pos/offline/sync", {"orders": [_off(setup, "dev1-bbbb-0001")]}).json()["results"][0]
    assert r["ok"] and r["dup"] and r["id"] == a["id"]
    with schema_context("lazzat"):
        o = Order.objects.get(pk=a["id"])
        assert o.status == "paid" and o.total == 10000


@pytest.mark.django_db
def test_kiosk_link_order_and_kitchen_after_payment(api, client, setup):
    from modules.kds.models import Ticket
    r = api.post("/api/v1/pos/kiosks", {"branch_id": setup["b1"], "name": "Kirish"})
    assert r.status_code == 200, r.content
    k = r.json()
    assert k["path"].startswith("/kiosk/") and len(k["token"]) >= 16
    page = client.get(k["path"], HTTP_HOST=H0)
    assert page.status_code == 200 and b"Kiosk" in page.content
    m = client.get(f"/api/v1/pos/kiosk/{k['token']}/menu", HTTP_HOST=H0).json()
    ids = [p["id"] for c in m["categories"] for p in c["products"]]
    assert setup["osh"] in ids
    post = lambda d: client.post(f"/api/v1/pos/kiosk/{k['token']}/order", data=json.dumps(d), content_type="application/json", HTTP_HOST=H0)  # noqa: E731
    assert post({"items": []}).status_code == 400
    o = post({"items": [{"product_id": setup["osh"], "qty": 1}, {"product_id": setup["choy"], "qty": 2}], "type": "dine_in", "phone": "90 123 45 67"})
    assert o.status_code == 200, o.content
    o = o.json()
    assert o["total"] == 55000
    lst = api.get("/api/v1/pos/orders", QUERY_STRING="status=open&source=kiosk").json()
    mine = [x for x in lst if x["number"] == o["number"]][0]
    assert mine["source"] == "kiosk" and mine["customer_phone"] == "+998901234567"
    with schema_context("lazzat"):
        assert not Ticket.objects.filter(order_id=mine["id"]).exists()     # to'lanmaguncha oshxonaga tushmaydi
    assert api.post(f"/api/v1/pos/orders/{mine['id']}/pay", {"payment_method": "card"}).status_code == 200
    with schema_context("lazzat"):
        assert Ticket.objects.filter(order_id=mine["id"]).exists()
    # havola yangilansa — eskisi ishlamaydi; o'chirilsa — kiosk to'xtaydi
    k2 = api.post(f"/api/v1/pos/kiosks/{k['id']}/token").json()
    assert client.get(f"/api/v1/pos/kiosk/{k['token']}/menu", HTTP_HOST=H0).status_code == 404
    assert client.get(k2["path"], HTTP_HOST=H0).status_code == 200
    api.patch(f"/api/v1/pos/kiosks/{k['id']}", {"is_active": False})
    assert client.get(k2["path"], HTTP_HOST=H0).status_code == 404
    assert api.get("/api/v1/pos/kiosks").json()["today"]["orders"] >= 1


@pytest.mark.django_db
def test_kiosk_admin_needs_manager(client, setup, tenant):
    from core.auth import issue_token
    from core.models import Membership, Role, User
    for phone, role in (("+998901119901", "waiter"), ("+998901119902", "cashier")):      # kassir ham emas — faqat rahbar
        with schema_context("lazzat"):
            u, _ = User.objects.get_or_create(phone=phone, defaults={"full_name": f"Xodim {role}"})
            Membership.objects.get_or_create(user=u, role=Role.objects.get(code=role))
            tok = issue_token(u, "lazzat")
        r = client.get("/api/v1/pos/kiosks", HTTP_HOST=H0, HTTP_AUTHORIZATION=f"Bearer {tok}")
        assert r.status_code == 403, role


@pytest.mark.django_db
def test_aggregator_commission_in_pnl(api, setup, tenant):
    from modules.delivery.models import Delivery
    with schema_context("lazzat"):
        st = dict(tenant.settings)
        st.setdefault("modules", {}).setdefault("pos", {})["agg_uzum_fee"] = 20
        tenant.settings = st
        tenant.save()
    menu = api.get("/api/v1/pos/menu").json()
    assert [a["code"] for a in menu["aggregators"]] == ["uzum"] and any(m["code"] == "aggregator" for m in menu["payment_methods"])
    o = api.post("/api/v1/pos/orders", {"branch_id": setup["b1"], "type": "delivery", "source": "uzum", "items": [{"product_id": setup["osh"], "qty": 2}]}).json()
    assert api.post(f"/api/v1/pos/orders/{o['id']}/pay", {"payment_method": "aggregator"}).status_code == 200
    with schema_context("lazzat"):
        assert not Delivery.objects.filter(order_id=o["id"]).exists()        # agregator kuryeri olib ketadi
        from modules.finance.reports import pnl
        today = timezone.localdate()
        p = pnl(today, today)
    row = [e for e in p["expenses"] if e["code"] == "aggregator"][0]
    assert row["amount"] == 18000 and row["detail"][0]["orders"] == 1
