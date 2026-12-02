"""Yetkazib berish: telefon buyurtmasi → tayyor → kuryerga berish → yetkazildi → chekni yopish; kuryer navbati va o'z sahifasi;
kassadan tushgan «yetkazib berish» buyurtmasi o'zi taxtaga chiqadi; ruxsatlar; demo «jonli» qadam."""
from datetime import timedelta

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

H0 = "lazzat.testserver"
B = "/api/v1/delivery"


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
    from modules.catalog.models import Product
    from public.services import set_modules
    with schema_context("lazzat"):
        if "delivery" not in tenant.enabled_modules:
            set_modules(tenant, [*tenant.enabled_modules, "delivery"])
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        b2, _ = Branch.objects.get_or_create(name="T: Ikkinchi filial", defaults={"address": "Sergeli"})
        _, hk = _user("+998900006101", "Kuryer Ali", "courier", b1)
        _, hw = _user("+998900006102", "Ofitsiant Test", "waiter", b1)
        _, hm2 = _user("+998900006103", "Direktor Ikki", "manager", b2)
        from modules.catalog.models import Category
        cat = Category.objects.first() or Category.objects.create(name={"uz": "Taomlar", "ru": "", "en": ""})
        pids = [Product.objects.create(category=cat, name={"uz": n, "ru": "", "en": ""}, price=pr, cost=pr // 3).pk for n, pr in (("T: Osh", 45000), ("T: Somsa", 9000))]
    return {"b1": b1.pk, "b2": b2.pk, "hk": hk, "hw": hw, "hm2": hm2, "pids": pids}


def _courier(api, branch_id, name, phone=""):
    r = api.post(f"{B}/couriers", {"name": name, "phone": phone, "branch_id": branch_id, "transport": "moto"})
    assert r.status_code == 200, r.content
    api.post(f"{B}/couriers/{r.json()['id']}/state", {"state": "queue"})
    return r.json()["id"]


def _order(api, s, phone="90 111 22 33", address="Chilonzor 1-kvartal, 1-uy"):
    r = api.post(f"{B}/orders", {"branch_id": s["b1"], "phone": phone, "name": "Aziz", "address": address, "landmark": "2-podyezd",
                                 "pay_method": "cash", "change_from": 200000, "items": [{"product_id": s["pids"][0], "qty": 2}]})
    assert r.status_code == 200, r.content
    return r.json()


@pytest.mark.django_db
def test_phone_order_to_delivered_and_closed(api, setup):
    c1, c2 = _courier(api, setup["b1"], "Sherzod"), _courier(api, setup["b1"], "Jahongir")
    assert api.post(f"{B}/orders", {"branch_id": setup["b1"], "phone": "12", "address": "Chilonzor 1", "items": []}).status_code == 400
    o = _order(api, setup)
    assert o["status"] == "cooking" and o["phone"] == "+998901112233" and o["left_min"] in (44, 45) and not o["paid"] and o["source"] == "call"
    brd = api.get(f"{B}/board").json()
    assert [x["number"] for x in brd["orders"]] == [o["number"]] and [c["name"] for c in brd["couriers"] if c["state"] == "queue"] == ["Sherzod", "Jahongir"]
    assert api.post(f"{B}/orders/{o['id']}/done").status_code == 400                       # kuryersiz yetkazib bo'lmaydi
    assert api.post(f"{B}/orders/{o['id']}/ready").json()["status"] == "ready"
    a = api.post(f"{B}/orders/{o['id']}/assign", {"courier_id": c1}).json()
    assert a["status"] == "way" and a["courier"]["name"] == "Sherzod"
    c = next(x for x in api.get(f"{B}/board").json()["couriers"] if x["id"] == c1)
    assert c["state"] == "way" and c["orders"] == [o["number"]] and c["back_min"] >= 28
    assert api.post(f"{B}/couriers/{c1}/state", {"state": "off"}).status_code == 400       # yo'ldagi buyurtma bilan keta olmaydi
    # boshqa kuryerga o'tkazish: birinchisi navbatga qaytadi
    assert api.post(f"{B}/orders/{o['id']}/assign", {"courier_id": c2}).json()["courier"]["name"] == "Jahongir"
    st = {x["id"]: x["state"] for x in api.get(f"{B}/board").json()["couriers"]}
    assert st[c1] == "back" and st[c2] == "way"
    d = api.post(f"{B}/orders/{o['id']}/done").json()
    assert d["status"] == "done" and d["minutes"] == 0 and not d["paid"]
    brd = api.get(f"{B}/board").json()
    assert not brd["orders"] and [x["id"] for x in brd["unclosed"]] == [o["id"]] and brd["stats"]["count"] == 1 and brd["stats"]["fast_pct"] == 100
    assert api.post(f"{B}/orders/{o['id']}/close", {"payment_method": "cash"}).json()["paid"] is True
    assert not api.get(f"{B}/board").json()["unclosed"]
    h = api.get(f"{B}/history").json()
    assert h["rows"][0]["number"] == o["number"] and h["couriers"] == [{"name": "Jahongir", "count": 1, "avg_min": 0}]
    # qaytish vaqti o'tgach kuryer o'zi navbat oxiriga turadi
    with schema_context("lazzat"):
        from modules.delivery.models import Courier
        Courier.objects.filter(pk=c2).update(back_at=timezone.now() - timedelta(minutes=1))
    assert next(x for x in api.get(f"{B}/board").json()["couriers"] if x["id"] == c2)["state"] == "queue"
    # doimiy mijoz: telefon bo'yicha ism va manzil
    k = api.get(f"{B}/customer?phone=901112233").json()
    assert k["name"] == "Aziz" and k["addresses"][0] == {"address": "Chilonzor 1-kvartal, 1-uy", "landmark": "2-podyezd"}


@pytest.mark.django_db
def test_courier_own_page_and_cancel(api, client, setup):
    cid = _courier(api, setup["b1"], "Kuryer Ali", "+998900006101")       # telefon xodimniki bilan bir xil — bog'lanadi
    assert next(c for c in api.get(f"{B}/couriers").json() if c["id"] == cid)["user_id"]
    me = client.get(f"{B}/my", **setup["hk"]).json()
    assert me["courier"]["state"] == "queue" and me["queue_pos"] == 1 and me["orders"] == []
    o = _order(api, setup)
    api.post(f"{B}/orders/{o['id']}/assign", {"courier_id": cid})
    me = client.get(f"{B}/my", **setup["hk"]).json()
    assert [x["number"] for x in me["orders"]] == [o["number"]] and me["orders"][0]["change_from"] == 200000
    assert client.post(f"{B}/my/state", {"state": "off"}, content_type="application/json", **setup["hk"]).status_code == 400
    me = client.post(f"{B}/my/orders/{o['id']}/done", **setup["hk"]).json()
    assert me["orders"] == [] and me["done_count"] == 1 and me["courier"]["state"] == "back"
    assert client.get(f"{B}/board", **setup["hk"]).status_code == 403                      # kuryer taxtani ko'rmaydi
    assert client.get(f"{B}/my", **setup["hw"]).status_code == 403                         # ofitsiant kuryer emas
    assert api.get(f"{B}/my").json()["courier"] is None                                    # rahbar ochsa — tushuntirish, xato emas
    # bekor qilish: sabab shart, kassadagi buyurtma ham bekor bo'ladi
    o2 = _order(api, setup, phone="90 222 33 44")
    assert api.post(f"{B}/orders/{o2['id']}/cancel", {"reason": ""}).status_code == 400
    assert api.post(f"{B}/orders/{o2['id']}/cancel", {"reason": "Mijoz rad etdi"}).json()["status"] == "cancelled"
    with schema_context("lazzat"):
        from modules.pos.models import Order
        assert Order.objects.get(number=o2["number"]).status == "cancelled"


@pytest.mark.django_db
def test_pos_delivery_order_appears_scope_and_module_off(api, client, setup, tenant):
    # kassadan/Telegram'dan tushgan «yetkazib berish» buyurtmasi — manzil izohdan olinadi
    r = api.post("/api/v1/pos/orders", {"items": [{"product_id": setup["pids"][0], "qty": 1}], "type": "delivery", "branch_id": setup["b1"],
                                        "customer_phone": "+998903334455", "note": "Manzil: Yunusobod 4-mavze, 15-uy · tez", "source": "telegram"})
    assert r.status_code == 200, r.content
    row = api.get(f"{B}/board").json()["orders"][0]
    assert row["address"] == "Yunusobod 4-mavze, 15-uy" and row["source"] == "telegram" and row["number"] == r.json()["number"]
    # oddiy (zal) buyurtma taxtaga chiqmaydi
    api.post("/api/v1/pos/orders", {"items": [{"product_id": setup["pids"][0], "qty": 1}], "type": "dine_in", "branch_id": setup["b1"]})
    assert len(api.get(f"{B}/board").json()["orders"]) == 1
    # boshqa filial direktori ko'rmaydi va tegolmaydi
    assert client.get(f"{B}/board", **setup["hm2"]).json()["orders"] == []
    assert client.post(f"{B}/orders/{row['id']}/ready", **setup["hm2"]).status_code == 403
    assert client.get(f"{B}/board?branch_id={setup['b1']}", **setup["hm2"]).status_code == 403
    # demo «jonli» qadam: kuryerlar paydo bo'ladi, buyurtmalar oldinga siljiydi — xatosiz
    with schema_context("lazzat"):
        from modules.delivery import demo
        from modules.delivery.models import Courier, Delivery
        demo.live_now(tenant, timezone.now().replace(hour=9, minute=0))        # 14:00 (Toshkent) — ish vaqti
        assert Courier.objects.count() >= 4 and Delivery.objects.count() >= 2
    from public.services import set_modules
    set_modules(tenant, [m for m in tenant.enabled_modules if m != "delivery"])
    assert api.get(f"{B}/board").status_code == 404
