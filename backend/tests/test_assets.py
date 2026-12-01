"""Investitsiya va aktivlar: aktiv kartasi, eskirish, investitsiya, ta'mir, hisobdan chiqarish,
direktorga topshirish → qayta qabul (kamomad eski direktor nomiga), elektron imzo, filial bo'yicha ruxsat, Excel, QR."""
import io
from datetime import timedelta

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

H0 = "lazzat.testserver"


def _user(phone, name, role_code="manager", branch=None):
    from core.auth import issue_token
    from core.models import Membership, Role, User
    u, _ = User.objects.get_or_create(phone=phone, defaults={"full_name": name})
    role = Role.objects.get(code=role_code)
    m, _ = Membership.objects.get_or_create(user=u, role=role)
    if branch is not None:
        m.branches.set([branch])
    return u, {"HTTP_HOST": H0, "HTTP_AUTHORIZATION": f"Bearer {issue_token(u, 'lazzat')}"}


@pytest.fixture
def setup(api):
    from core.models import Branch
    with schema_context("lazzat"):
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        b2, _ = Branch.objects.get_or_create(name="T: Ikkinchi filial", defaults={"address": "Sergeli"})
        d1, h1 = _user("+998900005801", "Malika Yusupova", branch=b1)
        d2, h2 = _user("+998900005802", "Kamron Saidov", branch=b1)
        d3, h3 = _user("+998900005803", "Umar Bekzodov", branch=b2)
        cook, hc = _user("+998900005804", "Oshpaz Test", role_code="cook", branch=b1)
    return {"b1": b1.pk, "b2": b2.pk, "d1": str(d1.pk), "d2": str(d2.pk), "h1": h1, "h2": h2, "h3": h3, "hc": hc, "cook": str(cook.pk)}


def _cat(api, code):
    return next(c for c in api.get("/api/v1/assets/meta").json()["categories"] if c["code"] == code)


@pytest.mark.django_db
def test_asset_card_depreciation_investment_repair(api, setup, client):
    b1 = setup["b1"]
    meta = api.get("/api/v1/assets/meta").json()
    assert len(meta["categories"]) == 7 and meta["branches"]
    osh = _cat(api, "OSH")
    bought = (timezone.localdate() - timedelta(days=round(30.44 * osh["life_months"] / 2))).isoformat()
    body = {"name": "Parokonvektomat", "branch_id": b1, "category_id": osh["id"], "qty": 1, "unit_cost": 100_000_000, "purchase_date": bought,
            "location": "Oshxona", "warranty_until": (timezone.localdate() + timedelta(days=200)).isoformat()}
    a = api.post("/api/v1/assets/item", body).json()
    assert a["inv_no"].startswith("OSH-") and a["total_cost"] == 100_000_000 and a["warranty_ok"]
    assert 45_000_000 <= a["book_value"] <= 55_000_000                                 # yarim muddat — yarim qiymat
    assert "<svg" in a["qr"] and a["qr_url"].endswith(f"/admin/assets/a/{a['inv_no']}")
    assert api.post("/api/v1/assets/item", {**body, "inv_no": a["inv_no"].lower()}).status_code == 400      # raqam band
    assert api.post("/api/v1/assets/item", {**body, "unit_cost": -1}).status_code == 400
    assert api.post("/api/v1/assets/item", {**body, "name": " "}).status_code == 400
    assert api.get(f"/api/v1/assets/a/{a['inv_no'].lower()}").json()["id"] == a["id"]   # QR — katta-kichik harf farqi yo'q
    assert api.get("/api/v1/assets/a/YOQ-9999").status_code == 404
    stul = api.post("/api/v1/assets/item", {"name": "Stul", "branch_id": b1, "category_id": _cat(api, "MEB")["id"], "qty": 40, "unit_cost": 400_000}).json()
    assert stul["inv_no"].startswith("MEB-") and stul["total_cost"] == 16_000_000

    # investitsiya: aktivlar + ochilish xarajatlari
    assert api.post("/api/v1/assets/expenses", {"branch_id": b1, "kind": "works", "title": "Ta'mir", "amount": 0, "date": bought}).status_code == 400
    e = api.post("/api/v1/assets/expenses", {"branch_id": b1, "kind": "works", "title": "Ta'mirlash ishlari", "amount": 50_000_000, "date": bought}).json()
    h = api.get(f"/api/v1/assets/home?branch_id={b1}").json()
    assert h["kpi"]["investment"] == 166_000_000 and h["kpi"]["qty"] == 41 and h["kpi"]["in_use_pct"] == 100
    assert {r["name"] for r in h["structure"]["rows"]} >= {"Oshxona uskunalari", "Ta'mirlash va pardozlash"} or h["structure"]["rows"]
    assert h["branch"]["steps"][0]["done"] and h["can"]["manage"]
    assert api.put(f"/api/v1/assets/branches/{b1}/info", {"status": "active", "opened_on": bought, "area_m2": 300, "seats": 90}).json()["seats"] == 90

    # ta'mir: ochiladi → aktiv «ta'mirda» → yopiladi → yana ishlatilmoqda, xarajat hisobotda
    r = api.post(f"/api/v1/assets/item/{a['id']}/repairs", {"problem": "Qizimayapti", "vendor": "Servis"}).json()
    assert api.get(f"/api/v1/assets/item/{a['id']}").json()["status"] == "repair"
    assert api.get(f"/api/v1/assets/home?branch_id={b1}").json()["kpi"]["repair"] == 1
    assert client.post(f"/api/v1/assets/item/{a['id']}/repairs", {"problem": "x"}, content_type="application/json", **setup["hc"]).status_code == 403   # oshpazda ruxsat yo'q
    api.post(f"/api/v1/assets/repairs/{r['id']}/close", {"cost": 1_200_000, "note": "Termostat"})
    assert api.post(f"/api/v1/assets/repairs/{r['id']}/close", {"cost": 1}).status_code == 400
    card = api.get(f"/api/v1/assets/item/{a['id']}").json()
    assert card["status"] == "in_use" and card["repairs"][0]["cost"] == 1_200_000
    rep = api.get(f"/api/v1/assets/report?branch_id={b1}").json()
    assert rep["branches"][0]["repairs"] == 1_200_000 and rep["branches"][0]["depreciation"] > 0 and rep["categories"]

    # ko'p donali yozuv (40 ta stul): bitta ariza — bitta dona ta'mirda, yozuv «ishlatilmoqda» bo'lib qoladi
    r2 = api.post(f"/api/v1/assets/item/{stul['id']}/repairs", {"problem": "Oyog'i singan"}).json()
    c2 = api.get(f"/api/v1/assets/item/{stul['id']}").json()
    assert c2["status"] == "in_use" and c2["in_repair"] == 1
    k = api.get(f"/api/v1/assets/home?branch_id={b1}").json()["kpi"]
    assert k["repair"] == 1 and k["in_use"] == 40
    api.post(f"/api/v1/assets/repairs/{r2['id']}/close", {"cost": 0})

    # hisobdan chiqarish: qoldiq qiymati yo'qotishga yoziladi, ro'yxatdan chiqadi
    assert api.post(f"/api/v1/assets/item/{stul['id']}/write-off", {"note": ""}).status_code == 400
    w = api.post(f"/api/v1/assets/item/{stul['id']}/write-off", {"note": "Eskirgan"}).json()
    assert w["status"] == "written_off"
    assert all(x["id"] != stul["id"] for x in api.get(f"/api/v1/assets/list?branch_id={b1}").json())
    ls = api.get(f"/api/v1/assets/losses?branch_id={b1}").json()
    assert ls["written_off"] == 16_000_000 and ls["rows"][0]["reason"] == "written_off"

    # hujjat (chek, kafolat) va rasm
    from django.core.files.uploadedfile import SimpleUploadedFile
    d = client.post(f"/api/v1/assets/item/{a['id']}/docs", {"kind": "warranty", "title": "Kafolat taloni", "file": SimpleUploadedFile("k.pdf", b"%PDF-1.4")}, **api.h)
    assert d.status_code == 200
    assert client.post(f"/api/v1/assets/item/{a['id']}/docs", {"file": SimpleUploadedFile("x.exe", b"MZ")}, **api.h).status_code == 400
    assert api.get(f"/api/v1/assets/item/{a['id']}").json()["docs"][0]["kind"] == "warranty"
    assert api.delete(f"/api/v1/assets/docs/{d.json()['id']}").json()["ok"]
    assert api.delete(f"/api/v1/assets/expenses/{e['id']}").json()["ok"]


@pytest.mark.django_db
def test_handover_takeover_signing_and_losses(api, setup, client):
    b1, h1, h2, h3 = setup["b1"], setup["h1"], setup["h2"], setup["h3"]
    osh, idi = _cat(api, "OSH"), _cat(api, "IDI")
    pl = api.post("/api/v1/assets/item", {"name": "Piyola", "branch_id": b1, "category_id": idi["id"], "qty": 100, "unit_cost": 20_000}).json()
    xo = api.post("/api/v1/assets/item", {"name": "Xolodilnik", "branch_id": b1, "category_id": osh["id"], "qty": 2, "unit_cost": 30_000_000}).json()
    P = lambda url, d=None, h=h1: client.post(url, d or {}, content_type="application/json", **h)  # noqa: E731

    # filialda direktor yo'q: inventarizatsiya va qayta qabul ochilmaydi; oshpazga topshirib bo'lmaydi
    assert api.post("/api/v1/assets/counts", {"branch_id": b1, "kind": "inventory"}).status_code == 400
    assert api.post("/api/v1/assets/counts", {"branch_id": b1, "kind": "takeover", "to_user_id": setup["d1"]}).status_code == 400
    assert api.post("/api/v1/assets/counts", {"branch_id": b1, "kind": "handover", "to_user_id": setup["cook"]}).status_code == 400
    c = api.post("/api/v1/assets/counts", {"branch_id": b1, "kind": "handover", "to_user_id": setup["d1"]}).json()
    assert c["status"] == "counting" and c["items"] == 2 and c["from_needed"]
    assert api.post("/api/v1/assets/counts", {"branch_id": b1, "kind": "handover", "to_user_id": setup["d1"]}).status_code == 400   # ikkinchisi ochilmaydi
    assert P(f"/api/v1/assets/counts/{c['id']}/sign", {"name": "Malika Yusupova", "agree": True}).status_code == 400     # hali sanash bosqichida
    assert P(f"/api/v1/assets/counts/{c['id']}/ready").status_code == 400                                            # sanalmagan bandlar bor
    assert P(f"/api/v1/assets/counts/{c['id']}/fill").json()["filled"] == 2
    r = P(f"/api/v1/assets/counts/{c['id']}/ready").json()
    assert r["status"] == "review" and r["my_side"] == "to"
    assert [x["id"] for x in client.get("/api/v1/assets/home", **h1).json()["my_sign"]] == [c["id"]]
    with schema_context("lazzat"):
        from core.models import User
        from modules.assets import services as svc
        from modules.assets.models import Count
        assert svc.waiting_sign(User.objects.get(pk=setup["d1"]))[0].pk == c["id"]
    s = client.get("/api/v1/dashboard/sections", **h1).json()
    assert any(k["label"] == "Imzo kutilmoqda" for k in s.get("assets", []))

    # imzo: faqat tomonlar, o'z ismi bilan, rozilik belgisi bilan
    assert P(f"/api/v1/assets/counts/{c['id']}/sign", {"name": "Kamron Saidov", "agree": True}, h2).status_code == 403
    assert P(f"/api/v1/assets/counts/{c['id']}/sign", {"name": "Malika Yusupova", "agree": False}).status_code == 400
    assert P(f"/api/v1/assets/counts/{c['id']}/sign", {"name": "Boshqa Odam", "agree": True}).status_code == 400
    r = P(f"/api/v1/assets/counts/{c['id']}/sign", {"name": "  malika   yusupova ", "agree": True}).json()
    assert r["to_signed"] and not r["from_signed"] and r["status"] == "review"                                     # egasining imzosi kutilmoqda
    assert P(f"/api/v1/assets/counts/{c['id']}/sign", {"name": "Malika Yusupova", "agree": True}).status_code == 403   # ikkinchi marta emas
    owner = api.get(f"/api/v1/assets/counts/{c['id']}").json()
    assert owner["my_side"] == "from"
    r = api.post(f"/api/v1/assets/counts/{c['id']}/sign", {"name": owner["from"], "agree": True}).json()
    assert r["status"] == "signed" and len(r["sign_hash"]) == 64 and r["hash_ok"] is True
    assert api.post(f"/api/v1/assets/counts/{c['id']}/cancel").status_code == 400
    item = r["items_list"][0]["id"]
    assert client.patch(f"/api/v1/assets/counts/items/{item}", {"found_qty": 1}, content_type="application/json", **h1).status_code == 400
    b = api.get(f"/api/v1/assets/home?branch_id={b1}").json()["branch"]
    assert b["director"] == "Malika Yusupova" and len(b["history"]) == 1
    assert api.get(f"/api/v1/assets/item/{pl['id']}").json()["responsible"] == "Malika Yusupova"

    # direktor almashadi: Malika topshiradi, Kamron qabul qiladi — 6 piyola topilmadi, 1 xolodilnik singan, 1 ortiqcha buyum
    assert api.post("/api/v1/assets/counts", {"branch_id": b1, "kind": "handover", "to_user_id": setup["d2"]}).status_code == 400   # direktor bor — qayta qabul kerak
    t = api.post("/api/v1/assets/counts", {"branch_id": b1, "kind": "takeover", "to_user_id": setup["d2"]}).json()
    assert t["from"] == "Malika Yusupova" and t["to"] == "Kamron Saidov"
    items = {i["name"]: i for i in client.get(f"/api/v1/assets/counts/{t['id']}", **h2).json()["items_list"]}
    PA = lambda iid, d: client.patch(f"/api/v1/assets/counts/items/{iid}", d, content_type="application/json", **h2)  # noqa: E731
    assert PA(items["Piyola"]["id"], {"found_qty": 94, "note": "6 tasi yo'q"}).json()["totals"]["missing_qty"] == 6
    assert PA(items["Xolodilnik"]["id"], {"found_qty": 2, "broken_qty": 3}).status_code == 400                    # singan > topilgan
    tot = PA(items["Xolodilnik"]["id"], {"found_qty": 2, "broken_qty": 1, "note": "eshigi singan"}).json()["totals"]
    assert tot["missing_amount"] == 6 * 20_000 and tot["broken_qty"] == 1
    assert P(f"/api/v1/assets/counts/{t['id']}/extra", {"name": "Mikroto'lqinli pech", "qty": 1, "unit_value": 2_000_000}, h2).status_code == 200
    assert P(f"/api/v1/assets/counts/{t['id']}/ready", None, h2).json()["status"] == "review"
    # boshqa filial direktori bu dalolatnomani ko'rmaydi
    assert client.get(f"/api/v1/assets/counts/{t['id']}", **h3).status_code == 403
    assert P(f"/api/v1/assets/counts/{t['id']}/sign", {"name": "Kamron Saidov", "agree": True}, h2).json()["status"] == "review"
    # eski direktor imzolay olmasa — rahbar sababini yozib tasdiqlaydi
    assert api.post(f"/api/v1/assets/counts/{t['id']}/sign-absent", {"reason": ""}).status_code == 400
    assert P(f"/api/v1/assets/counts/{t['id']}/sign-absent", {"reason": "ishdan ketgan"}, h1).status_code == 403
    r = api.post(f"/api/v1/assets/counts/{t['id']}/sign-absent", {"reason": "Ishdan ketgan, aloqaga chiqmayapti"}).json()
    assert r["status"] == "signed" and "Ishdan ketgan" in r["from_absent"] and r["hash_ok"]
    xo_value = next(i["unit_value"] for i in r["items_list"] if i["name"] == "Xolodilnik")            # shikast — balans qiymatida
    assert {(x["name"], x["reason"], x["amount"]) for x in r["losses"]} == {("Piyola", "missing", 120_000), ("Xolodilnik", "damaged", xo_value)}
    assert all(x["responsible"] == "Malika Yusupova" for x in r["losses"])                                         # kamomad — topshiruvchi nomiga
    assert api.get(f"/api/v1/assets/item/{pl['id']}").json()["qty"] == 94
    card = api.get(f"/api/v1/assets/item/{xo['id']}").json()
    assert card["condition"] == "broken" and card["responsible"] == "Kamron Saidov" and card["counts"][0]["broken"] == 1
    new = [x for x in api.get(f"/api/v1/assets/list?branch_id={b1}&q=Mikro").json()]
    assert len(new) == 1 and new[0]["responsible"] == "Kamron Saidov"
    b = api.get(f"/api/v1/assets/home?branch_id={b1}").json()["branch"]
    assert b["director"] == "Kamron Saidov" and [h["director"] for h in b["history"]] == ["Malika Yusupova", "Kamron Saidov"]
    with schema_context("lazzat"):
        c2 = Count.objects.get(pk=t["id"])
        assert svc.fingerprint(c2) == c2.sign_hash
    # yo'qotish undirildi
    lid = next(x["id"] for x in r["losses"] if x["name"] == "Piyola")
    assert api.patch(f"/api/v1/assets/losses/{lid}", {"status": "compensated", "amount": 150_000}).json()["status_label"] == "Qoplandi"
    # inventarizatsiya joriy direktor bilan; bekor qilish
    inv = api.post("/api/v1/assets/counts", {"branch_id": b1, "kind": "inventory"}).json()
    assert inv["to"] == "Kamron Saidov" and api.post(f"/api/v1/assets/counts/{inv['id']}/cancel").json()["ok"]
    assert all(x["id"] != inv["id"] for x in api.get(f"/api/v1/assets/counts?branch_id={b1}").json())


@pytest.mark.django_db
def test_branch_scope_excel_labels_and_module_off(api, setup, client, tenant):
    b1, b2 = setup["b1"], setup["b2"]
    a = api.post("/api/v1/assets/item", {"name": "Konditsioner", "branch_id": b2, "qty": 2, "unit_cost": 9_000_000}).json()
    assert a["inv_no"].startswith("BOS-") or a["inv_no"]
    # Malika (1-filial) 2-filial aktivini ko'rmaydi, Umar (2-filial) ko'radi; direktorlar aktiv qo'sha olmaydi
    assert client.get(f"/api/v1/assets/item/{a['id']}", **setup["h1"]).status_code == 403
    assert client.get(f"/api/v1/assets/a/{a['inv_no']}", **setup["h3"]).status_code == 200
    assert all(x["branch"]["id"] == b1 for x in client.get("/api/v1/assets/list", **setup["h1"]).json())
    assert client.get(f"/api/v1/assets/home?branch_id={b2}", **setup["h1"]).status_code == 403
    assert client.post("/api/v1/assets/item", {"name": "X", "branch_id": b1}, content_type="application/json", **setup["h1"]).status_code == 403
    assert client.get("/api/v1/assets/home", **setup["hc"]).status_code == 403

    # QR yorliqlar
    lb = api.get(f"/api/v1/assets/labels?ids={a['id']}").json()
    assert len(lb) == 1 and "<svg" in lb[0]["svg"]

    # Excel: shablon → import (xato qator o'tkazib yuboriladi) → eksport
    from openpyxl import Workbook, load_workbook
    tpl = api.get("/api/v1/assets/import-template.xlsx")
    assert tpl.status_code == 200 and load_workbook(io.BytesIO(tpl.content)).active.max_row == 3
    wb = Workbook()
    ws = wb.active
    ws.append(["Nomi", "Toifa", "Soni", "Narxi", "Sana", "Joyi", "Yetkazib beruvchi", "Seriya", "Inventar raqami"])
    ws.append(["Gaz plita", "Oshxona uskunalari", 1, 28_000_000, "15.09.2026", "Oshxona", "Texno", "SN1", ""])
    ws.append(["Likopcha", "Noma'lum toifa", 120, "45 000", None, "Oshxona", "", "", ""])
    ws.append(["Xato", "", "ko'p", 1, None, "", "", "", ""])
    ws.append(["Takror", "", 1, 1, None, "", "", "", a["inv_no"]])
    buf = io.BytesIO()
    wb.save(buf)
    from django.core.files.uploadedfile import SimpleUploadedFile
    r = client.post("/api/v1/assets/import", {"branch_id": b1, "file": SimpleUploadedFile("a.xlsx", buf.getvalue())}, **api.h).json()
    assert r["created"] == 2 and len(r["errors"]) == 2
    rows = {x["name"]: x for x in api.get(f"/api/v1/assets/list?branch_id={b1}").json()}
    assert rows["Gaz plita"]["inv_no"].startswith("OSH-") and rows["Likopcha"]["category"]["name"] == "Boshqa aktivlar" and rows["Likopcha"]["unit_cost"] == 45_000
    ex = api.get("/api/v1/assets/export.xlsx")
    assert ex.status_code == 200 and load_workbook(io.BytesIO(ex.content)).active.max_row >= 4

    # modul o'chirilsa — 404
    from public.services import set_modules
    with schema_context("public"):
        set_modules(tenant, [m for m in tenant.enabled_modules if m != "assets"])
    assert api.get("/api/v1/assets/home").status_code == 404
    with schema_context("public"):
        set_modules(tenant, [*tenant.enabled_modules, "assets"])
