"""
v73 — xavfsizlik tuzatishlari:
  • /me va PUT /tenant sirlarni (Payme/Click kaliti, bot tokeni) chiqarmaydi va buzmaydi;
  • Click: maxfiy kalit kiritilmagan bo'lsa imzo hech qachon o'tmaydi;
  • Telegram webhook: hammaga ma'lum standart sir yo'q;
  • eski /roles orqali «*» rol yaratib huquqni oshirib bo'lmaydi;
  • kassa: qo'shimcha (modifikator) narxi bazadan, takror to'lov yo'q, chek raqamlari takrorlanmaydi;
  • mijoz manzili (cheklovlar uchun) soxta X-Forwarded-For bilan almashtirilmaydi;
  • xavfli fayl (.html, .svg) yuklanmaydi; kod so'ralgach o'chirilgan xodim kira olmaydi.
"""
import hashlib
import json
import os

import pytest
from django_tenants.utils import schema_context


def _save(t):
    """Restoran (Tenant) yozuvi faqat public sxemada saqlanadi — oldingi test boshqa sxemani qoldirgan bo'lishi mumkin."""
    with schema_context("public"):
        t.save()

H = {"HTTP_HOST": "lazzat.testserver"}
SECRETS = {"payme_merchant_id": "m1", "payme_key": "PAYME-SIR", "click_service_id": "123", "click_secret_key": "CLICK-SIR"}


def _as(client, phone):
    from core.auth import issue_token
    from core.models import User
    with schema_context("lazzat"):
        tok = issue_token(User.objects.get(phone=phone), "lazzat")

    class C:
        h = {**H, "HTTP_AUTHORIZATION": f"Bearer {tok}"}

        def get(self, url, **kw):
            return client.get(url, **self.h, **kw)

        def post(self, url, data=None):
            return client.post(url, data=data or {}, content_type="application/json", **self.h)

        def put(self, url, data=None):
            return client.put(url, data=data or {}, content_type="application/json", **self.h)
    return C()


@pytest.fixture
def shop(tenant):
    from public.services import set_modules
    with schema_context("public"):
        set_modules(tenant, ["catalog", "cms", "tasks", "pos", "payments", "inventory", "hr", "finance"])
    with schema_context("lazzat"):
        from modules.catalog.models import Category, Modifier, ModifierGroup, Product
        cat, _ = Category.objects.get_or_create(name={"uz": "V73", "ru": "", "en": ""})
        p, _ = Product.objects.get_or_create(name={"uz": "V73 lavash", "ru": "", "en": ""}, defaults={"category": cat, "price": 30_000})
        g, _ = ModifierGroup.objects.get_or_create(name={"uz": "V73 qo'shimcha", "ru": "", "en": ""}, defaults={"max_select": 3})
        m, _ = Modifier.objects.get_or_create(group=g, name={"uz": "Pishloq", "ru": "", "en": ""}, defaults={"price": 5_000})
        other_g, _ = ModifierGroup.objects.get_or_create(name={"uz": "V73 begona", "ru": "", "en": ""})
        other, _ = Modifier.objects.get_or_create(group=other_g, name={"uz": "Begona", "ru": "", "en": ""}, defaults={"price": 9_000})
        p.modifier_groups.set([g])
        yield {"product": p, "mod": m, "other": other}


@pytest.fixture
def with_secrets(tenant):
    old = dict(tenant.settings or {})
    tenant.settings = {**old, "payments": dict(SECRETS), "receipt_footer": "Rahmat!",
                       "modules": {**(old.get("modules") or {}), "telegram": {"bot_token": "111:BOT-SIR", "webhook_secret": "WH-SIR", "bot_username": "lazzat_bot"}}}
    _save(tenant)
    yield tenant
    tenant.settings = old
    _save(tenant)


# ------------------------------------------------------------------ sirlar
@pytest.mark.django_db
def test_me_does_not_leak_secrets(api, client, with_secrets):
    api.post("/api/v1/access/users", {"phone": "+998 90 730 00 01", "full_name": "Kassir Sinov", "role_codes": ["cashier"], "branch_ids": []})
    for who in (api, _as(client, "+998907300001")):
        raw = who.get("/api/v1/me").content.decode()
        for secret in ("PAYME-SIR", "CLICK-SIR", "BOT-SIR", "WH-SIR"):
            assert secret not in raw
    s = api.get("/api/v1/me").json()["tenant"]["settings"]
    assert s["receipt_footer"] == "Rahmat!" and "payments" not in s and "modules" not in s


@pytest.mark.django_db
def test_put_tenant_keeps_secrets_and_ignores_foreign_keys(api, with_secrets):
    r = api.put("/api/v1/tenant", {"name": "Lazzat", "settings": {"receipt_footer": "Yana keling", "payments": {"payme_key": "x"},
                                                                 "modules": {}, "demo": True, "demo_live": True}})
    assert r.status_code == 200 and r.json()["settings"]["receipt_footer"] == "Yana keling"
    assert "CLICK-SIR" not in r.content.decode()
    with_secrets.refresh_from_db()
    s = with_secrets.settings
    assert s["payments"]["payme_key"] == "PAYME-SIR" and s["modules"]["telegram"]["bot_token"] == "111:BOT-SIR"
    assert "demo" not in s and "demo_live" not in s
    # tarix: sirlar ko'rinmaydi (eski yozuvlarda qolgan bo'lsa ham)
    with schema_context("lazzat"):
        from core.models import AuditLog
        AuditLog.objects.create(action="update", model="Tenant", before={"settings": {"payments": {"payme_key": "ESKI-SIR"}}}, after={})
    raw = api.get("/api/v1/audit?model=Tenant").content.decode()
    assert "ESKI-SIR" not in raw and "PAYME-SIR" not in raw


# ------------------------------------------------------------------ to'lovlar
def _click(d, key, with_prepare=False):
    parts = [d["click_trans_id"], d["service_id"], key, d["merchant_trans_id"]]
    if with_prepare:
        parts.append(d["merchant_prepare_id"])
    return hashlib.md5("".join(parts + [d["amount"], d["action"], d["sign_time"]]).encode()).hexdigest()


@pytest.mark.django_db
def test_click_rejects_when_secret_not_configured(api, client, tenant, shop):
    """Modul yoqilgan, kalit kiritilmagan: bo'sh kalit bilan hisoblangan imzo o'tmaydi — chek «to'landi» bo'lmaydi."""
    tenant.settings = {k: v for k, v in (tenant.settings or {}).items() if k != "payments"}
    _save(tenant)
    o = api.post("/api/v1/pos/orders", {"items": [{"product_id": shop["product"].pk, "qty": 1}]}).json()
    d = {"click_trans_id": "v73-1", "service_id": "1", "merchant_trans_id": str(o["number"]), "amount": "30000.00", "action": "0",
         "error": "0", "sign_time": "2026-12-13 10:00:00"}
    d["sign_string"] = _click(d, "")
    assert client.post("/api/v1/payments/click/prepare", d, **H).json()["error"] == -1
    c = {**d, "action": "1", "merchant_prepare_id": "1"}
    c["sign_string"] = _click(c, "", True)
    assert client.post("/api/v1/payments/click/complete", c, **H).json()["error"] == -1
    assert api.get(f"/api/v1/pos/orders/{o['id']}").json()["status"] == "open"


@pytest.mark.django_db
def test_click_complete_checks_amount_and_order_state(api, client, tenant, shop):
    tenant.settings = {**(tenant.settings or {}), "payments": {"click_service_id": "123", "click_secret_key": "sec"}}
    _save(tenant)
    o = api.post("/api/v1/pos/orders", {"items": [{"product_id": shop["product"].pk, "qty": 1}]}).json()
    d = {"click_trans_id": "v73-2", "service_id": "123", "merchant_trans_id": str(o["number"]), "amount": "30000.00", "action": "0",
         "error": "0", "sign_time": "2026-12-13 10:00:00"}
    d["sign_string"] = _click(d, "sec")
    pid = client.post("/api/v1/payments/click/prepare", d, **H).json()["merchant_prepare_id"]
    # boshqa xizmat (service_id) nomidan kelgan so'rov — rad
    bad = {**d, "service_id": "999"}
    bad["sign_string"] = _click(bad, "sec")
    assert client.post("/api/v1/payments/click/prepare", bad, **H).json()["error"] == -1
    # yakunlashda kam summa — rad, chek ochiq qoladi
    c = {**d, "action": "1", "merchant_prepare_id": str(pid), "amount": "1000.00"}
    c["sign_string"] = _click(c, "sec", True)
    assert client.post("/api/v1/payments/click/complete", c, **H).json()["error"] == -2
    assert api.get(f"/api/v1/pos/orders/{o['id']}").json()["status"] == "open"
    # kassir naqd yopib bo'lgan — Click ikkinchi marta «to'landi» qilmaydi
    assert api.post(f"/api/v1/pos/orders/{o['id']}/pay", {"payment_method": "cash"}).status_code == 200
    c = {**d, "action": "1", "merchant_prepare_id": str(pid)}
    c["sign_string"] = _click(c, "sec", True)
    assert client.post("/api/v1/payments/click/complete", c, **H).json()["error"] == -4
    assert api.get(f"/api/v1/pos/orders/{o['id']}").json()["payment_method"] == "cash"
    # mavjud bo'lmagan buyurtmaga havola — 500 emas
    assert api.post("/api/v1/payments/link", {"order_id": 99999999, "provider": "click"}).json()["ok"] is False


# ------------------------------------------------------------------ telegram webhook
@pytest.mark.django_db
def test_webhook_has_no_default_secret(client, tenant, monkeypatch):
    seen = []
    monkeypatch.setattr("integrations.telegram.api.process_update", lambda *a, **k: seen.append(1))
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)

    def hook(secret):
        kw = {"HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN": secret} if secret is not None else {}
        return client.post("/api/v1/telegram/webhook", data=json.dumps({"update_id": 1}), content_type="application/json", **kw, **H).status_code

    assert hook("restopos") == 403 and hook("") == 403 and hook(None) == 403 and not seen
    old = dict(tenant.settings or {})
    tenant.settings = {**old, "modules": {**(old.get("modules") or {}), "telegram": {"webhook_secret": "faqat-shu-restoran"}}}
    _save(tenant)
    try:
        assert hook("restopos") == 403 and hook("faqat-shu-restoran") == 200 and seen == [1]
    finally:
        tenant.settings = old
        _save(tenant)
    assert os.environ.get("TELEGRAM_WEBHOOK_SECRET") is None


# ------------------------------------------------------------------ rollar
@pytest.mark.django_db
def test_legacy_roles_cannot_escalate(client, api):
    api.post("/api/v1/access/users", {"phone": "+998 90 730 00 02", "full_name": "Filial Rahbar", "role_codes": ["manager"], "branch_ids": []})
    mgr = _as(client, "+998907300002")
    assert mgr.post("/api/v1/roles", {"code": "hammasi", "name": "Hammasi", "permissions": ["*"]}).status_code == 403
    with schema_context("lazzat"):
        from core.models import Role
        cashier = Role.objects.get(code="cashier")
        before = list(cashier.permissions)
    assert mgr.put(f"/api/v1/roles/{cashier.pk}", {"code": "cashier", "name": cashier.name, "permissions": ["*"]}).status_code == 403
    # egasi ham bu yo'l bilan «*» qo'sha olmaydi — «*» jimgina tashlab yuboriladi
    r = api.post("/api/v1/roles", {"code": "v73_rol", "name": "V73 rol", "permissions": ["*", "pos.sell", "yoq.narsa"]})
    assert r.status_code == 200 and r.json()["permissions"] == ["pos.sell"]
    r = api.put(f"/api/v1/roles/{cashier.pk}", {"code": "cashier", "name": cashier.name, "permissions": [*before, "*"]})
    assert r.status_code == 200 and "*" not in r.json()["permissions"] and set(before) <= set(r.json()["permissions"])


# ------------------------------------------------------------------ kassa
@pytest.mark.django_db
def test_pos_modifier_prices_come_from_database(api, shop):
    p, m = shop["product"], shop["mod"]
    r = api.post("/api/v1/pos/orders", {"items": [{"product_id": p.pk, "qty": 2, "modifiers": [
        {"name": "Chegirma", "price": -29_000},                 # erkin matn: narxi 0
        {"id": m.pk, "name": "Pishloq", "price": -5_000},        # bazadagi narx: +5 000
        {"id": shop["other"].pk, "name": "Begona", "price": 0},  # bu taomga tegishli emas — tashlanadi
    ]}]})
    assert r.status_code == 200, r.content
    o = r.json()
    assert o["total"] == (30_000 + 5_000) * 2 and o["discount"] == 0
    mods = o["items"][0]["modifiers"]
    assert [x["price"] for x in mods] == [0, 5_000] and all(x["price"] >= 0 for x in mods)
    # tahrirlashda ham
    r = api.put(f"/api/v1/pos/orders/{o['id']}", {"items": [{"product_id": p.pk, "qty": 1, "modifiers": [{"name": "x", "price": -1}]}], "type": "yoq-tur"})
    assert r.status_code == 200 and r.json()["total"] == 30_000 and r.json()["type"] == "takeaway"


@pytest.mark.django_db
def test_pos_double_pay_and_unique_numbers(api, shop):
    seen = []
    from core.events import on

    @on("pos.order_paid")
    def _count(payload):
        seen.append(payload["order_id"])

    a = api.post("/api/v1/pos/orders", {"items": [{"product_id": shop["product"].pk, "qty": 1}]}).json()
    b = api.post("/api/v1/pos/orders", {"items": [{"product_id": shop["product"].pk, "qty": 1}]}).json()
    assert b["number"] == a["number"] + 1
    assert api.post(f"/api/v1/pos/orders/{a['id']}/pay", {"payment_method": "cash"}).status_code == 200
    assert api.post(f"/api/v1/pos/orders/{a['id']}/pay", {"payment_method": "card"}).status_code == 404
    assert seen.count(a["id"]) == 1
    assert api.get(f"/api/v1/pos/orders/{a['id']}").json()["payment_method"] == "cash"
    assert len(api.get("/api/v1/pos/orders?limit=100000").json()) <= 500


# ------------------------------------------------------------------ cheklovlar va kirish
def test_client_ip_ignores_spoofed_forwarded_for(rf):
    from core.ratelimit import client_ip
    # mijoz o'zi «1.1.1.1» deb yozgan; proksi haqiqiy manzilni oxiriga qo'shgan
    assert client_ip(rf.get("/", HTTP_X_FORWARDED_FOR="1.1.1.1, 203.0.113.7", REMOTE_ADDR="127.0.0.1")) == "203.0.113.7"
    assert client_ip(rf.get("/", HTTP_X_FORWARDED_FOR="203.0.113.7", REMOTE_ADDR="127.0.0.1")) == "203.0.113.7"
    assert client_ip(rf.get("/", REMOTE_ADDR="198.51.100.4")) == "198.51.100.4"


@pytest.mark.django_db
def test_otp_of_deactivated_user_does_not_log_in(api, client):
    api.post("/api/v1/access/users", {"phone": "+998 90 730 00 03", "full_name": "Ketgan Xodim", "role_codes": ["cashier"], "branch_ids": []})
    r = client.post("/api/v1/auth/otp", {"phone": "+998907300003"}, content_type="application/json", **H)
    code = r.json()["dev_code"]
    with schema_context("lazzat"):
        from core.models import User
        User.objects.filter(phone="+998907300003").update(is_active=False)
    r = client.post("/api/v1/auth/verify", {"phone": "+998907300003", "code": code}, content_type="application/json", **H)
    assert r.status_code == 404


# ------------------------------------------------------------------ fayllar
@pytest.mark.django_db
def test_dangerous_uploads_are_rejected(api, client, shop):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from core.storage import UnsafeUpload, check_name
    for bad in ("x.html", "rasm.SVG", "a.jpg.js", ".htaccess", "shell.php", "y.HTM "):
        with pytest.raises(UnsafeUpload):
            check_name(bad)
    for ok in ("rasm.jpg", "hujjat.html.pdf", "video.mp4", "jadval.xlsx", "nomsiz"):
        check_name(ok)
    url = f"/api/v1/catalog/products/{shop['product'].pk}/image"
    r = client.post(url, {"file": SimpleUploadedFile("x.html", b"<script>alert(1)</script>", content_type="text/html")}, **api.h)
    assert r.status_code == 400 and "yuklab bo'lmaydi" in r.json()["detail"]
    with schema_context("lazzat"):
        shop["product"].refresh_from_db()
        assert not shop["product"].image


# ------------------------------------------------------------------ buxgalteriya
@pytest.mark.django_db
def test_branch_director_cannot_give_advance_in_other_branch(api, client, tenant):
    from public.services import set_modules
    with schema_context("public"):
        set_modules(tenant, sorted({*tenant.enabled_modules, "hr", "finance"}))
    with schema_context("lazzat"):
        from core.models import Branch, User
        from modules.hr.models import Employee
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        b2, _ = Branch.objects.get_or_create(name="V73 ikkinchi filial")
        mine = Employee.objects.create(user=User.objects.create_user("+998907300011", full_name="O'z Filial"), branch=b1, salary_type="monthly", rate=1_000_000)
        other = Employee.objects.create(user=User.objects.create_user("+998907300012", full_name="Begona Filial"), branch=b2, salary_type="monthly", rate=1_000_000)
    r = api.post("/api/v1/access/users", {"phone": "+998 90 730 00 10", "full_name": "Filial Direktor", "role_codes": ["manager"], "branch_ids": [b1.pk],
                                          "extra_permissions": ["finance.view", "finance.edit"]})
    assert r.status_code == 200, r.content
    d = _as(client, "+998907300010")
    assert d.post("/api/v1/finance/accounting/advances", {"employee_id": other.pk, "amount": 100_000}).status_code == 403
    ok = d.post("/api/v1/finance/accounting/advances", {"employee_id": mine.pk, "amount": 100_000})
    assert ok.status_code == 200, ok.content
    # egasi boshqa filial xodimiga yozgan avansni filial direktori o'chira olmaydi
    aid = api.post("/api/v1/finance/accounting/advances", {"employee_id": other.pk, "amount": 50_000}).json()["id"]
    assert client.delete(f"/api/v1/finance/accounting/advances/{aid}", **d.h).status_code == 403


@pytest.mark.django_db
def test_cashbook_uses_local_day_for_entry_time(tenant):
    """Mahalliy vaqt bilan 02:00 da kiritilgan xarajat (UTC'da hali kechagi kun) kassa kitobida 02:00 bo'lib chiqadi, 23:59 emas."""
    from datetime import datetime, time, timedelta

    from django.utils import timezone
    with schema_context("lazzat"):
        from modules.finance import accounting
        from modules.finance.models import Expense, ExpenseCategory, ensure_categories
        ensure_categories()
        day = timezone.localdate() - timedelta(days=3)
        x = Expense.objects.create(date=day, category=ExpenseCategory.objects.order_by("id").first(), amount=111_000, note="V73 tungi xarajat")
        Expense.objects.filter(pk=x.pk).update(created_at=timezone.make_aware(datetime.combine(day, time(2, 0))))
        cb = accounting.cashbook(day, day, tenant=tenant)
        row = next(r for d in cb["days"] for r in d["rows"] if r["note"] == "V73 tungi xarajat")
        assert row["time"] == "02:00"
